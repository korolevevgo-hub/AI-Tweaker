"""Release integrity and offline npx package layout."""

import hashlib
import json
import tarfile

import pytest

from extensions import package_setup as setup


def bundle(folder, target):
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / f"ai-tweaker-plugins-{setup.VERSION}-{target}.tar.gz"
    file.write_bytes(f"sample {target}".encode())
    return file


def test_setup_release(tmp_path):
    source, output = tmp_path / "input", tmp_path / "release"
    expected = {}
    for target in setup.TARGETS:
        file = bundle(source / target, target)
        expected[target] = setup.checksum(file)
    setup.package(source, output)
    lines = (output / "SHA256SUMS").read_text().splitlines()
    assert len(lines) == len(setup.TARGETS) + 1
    for line in lines:
        digest, name = line.split("  ")
        assert hashlib.sha256((output / name).read_bytes()).hexdigest() == digest
    launcher = output / setup.LAUNCHER
    with tarfile.open(launcher, "r:gz") as archive:
        assert set(archive.getnames()) == {
            "package/" + name for name in ("package.json", "install.cjs", "bundles.json", "LICENSE")}
        manifest = json.load(archive.extractfile("package/package.json"))
        assert manifest["bin"] == {"ai-tweaker-setup": "install.cjs"}
        assert manifest["version"] == setup.VERSION
        assert "scripts" not in manifest and "dependencies" not in manifest
        assert json.load(archive.extractfile("package/bundles.json")) == expected
        assert archive.getmember("package/install.cjs").mode == 0o755
        assert archive.extractfile("package/install.cjs").readline() == b"#!/usr/bin/env node\n"
    original = launcher.read_bytes()
    setup.package(source, output)
    assert original == launcher.read_bytes()


def test_subset_only_allowed_for_local_smoke(tmp_path):
    source, output = tmp_path / "input", tmp_path / "release"
    with pytest.raises(ValueError):
        setup.package(source, output, local=True)
    bundle(source, setup.TARGETS[0])
    with pytest.raises(ValueError):
        setup.package(source, output)
    setup.package(source, output, local=True)
    assert (output / setup.LAUNCHER).exists()
    bundle(source / "duplicate", setup.TARGETS[0])
    with pytest.raises(ValueError):
        setup.package(source, output, local=True)


def test_launcher_normalizes_windows_checkout(tmp_path, monkeypatch):
    source = tmp_path / "extensions"
    (source / "setup").mkdir(parents=True)
    monkeypatch.setattr(setup, "HERE", source)
    launcher = source / "setup" / "install.cjs"
    license_file = tmp_path / "LICENSE"
    result = tmp_path / "setup.tgz"
    outputs = []
    for ending in (b"\r\n", b"\n"):
        launcher.write_bytes(ending.join([b"#!/usr/bin/env node", b"'use strict'", b""]))
        license_file.write_bytes(b"License" + ending)
        setup.write_launcher(result, {})
        outputs.append(result.read_bytes())
    assert outputs[0] == outputs[1]
