"""Only transient image creation errors can be retried, never verification."""

import runpy
import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def image(tmp_path, monkeypatch):
    function = runpy.run_path(str(Path(__file__).parents[1] / "scripts/build-desktop.py"))["disk_image"]
    monkeypatch.setattr(function.__globals__["time"], "sleep", lambda seconds: None)
    folder = tmp_path / "image"
    folder.mkdir()
    return function, folder, tmp_path / "release.dmg"


def test_transient_device_contention_uses_new_file_then_verifies(image, monkeypatch):
    build, folder, destination = image
    seen = []

    def run(tool, action, *args, **options):
        target = args[-1]
        seen.append(action)
        if action == "create":
            assert not target.exists()
            if len(seen) == 1:
                target.write_bytes(b"incomplete")
                raise subprocess.CalledProcessError(1, tool, stderr=b"hdiutil: create failed - Resource busy")
            target.write_bytes(b"new image")
        else:
            assert target.read_bytes() == b"new image" and not destination.exists()

    monkeypatch.setitem(build.__globals__, "run", run)
    build(folder, destination)
    assert seen == ["create", "create", "verify"]
    assert destination.read_bytes() == b"new image"


@pytest.mark.parametrize("stage,reason,attempts", [
    ("create", b"Resource busy", 4), ("create", b"Disk full", 1), ("verify", b"Resource busy", 1)
])
def test_fatal_failure_never_promotes_an_unverified_file(image, monkeypatch, stage, reason, attempts):
    build, folder, destination = image
    destination.write_bytes(b"prior")
    calls = []

    def run(tool, action, *args, **options):
        calls.append(action)
        if action == stage:
            raise subprocess.CalledProcessError(1, tool, stderr=reason)

    monkeypatch.setitem(build.__globals__, "run", run)
    with pytest.raises(subprocess.CalledProcessError):
        build(folder, destination)
    assert calls.count("create") == attempts
    assert destination.read_bytes() == b"prior"
