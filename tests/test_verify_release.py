"""Run the release verifier in isolation with synthetic packages and metadata."""

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


pytestmark = pytest.mark.skipif(sys.version_info < (3, 11), reason="Release tooling uses Python 3.11+")
SCRIPT = Path(__file__).resolve().parents[1] / "scripts/verify-release.py"
TAG_PREFIX = "v"
PACKAGES = (
    "ai-tweaker-macos-arm64.dmg",
    "ai-tweaker-macos-x86_64.dmg",
    "ai-tweaker-windows-x86_64.exe",
    "ai-tweaker-linux-x86_64.tar.gz",
    "ai-agent-cleaner-macos-arm64.tar.gz",
    "ai-agent-cleaner-macos-x86_64.tar.gz",
)


def _run(script, command, argument, *, ok=False):
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(script), command, str(argument)],
        capture_output=True, text=True, timeout=15, check=False,
    )
    if ok:
        assert result.returncode == 0, result.stderr
        return result.stdout.splitlines()
    assert result.returncode != 0
    assert not result.stdout and "Traceback" not in result.stderr
    return result.stderr


def _metadata(tmp_path, project="1.2.3rc4", module='__version__ = "1.2.3rc4"'):
    script = tmp_path / "scripts/verify-release.py"
    script.parent.mkdir()
    shutil.copyfile(SCRIPT, script)
    (tmp_path / "pyproject.toml").write_text(f'[project]\nversion = "{project}"\n', encoding="utf-8")
    init = tmp_path / "src/ai_agent_cleaner/__init__.py"
    init.parent.mkdir(parents=True)
    init.write_text(module + "\n", encoding="utf-8")
    return script


@pytest.mark.parametrize(("tag", "version"), [
    ("0.0.0", "0.0.0"), ("1.20.300", "1.20.300"), ("1.2.3-rc.4", "1.2.3rc4"),
])
def test_tag_agrees_with_both_versions_without_executing_module(tmp_path, tag, version):
    module = f'__version__ = "{version}"\nraise RuntimeError("must not run")'
    script = _metadata(tmp_path, version, module)
    _run(script, "tag", TAG_PREFIX + tag, ok=True)


@pytest.mark.parametrize("tag", [
    "1.2.3-rc.4", "other-v1.2.3-rc.4", TAG_PREFIX + "1.2.3rc4", TAG_PREFIX + "1.2.3-rc.04",
    TAG_PREFIX + "1.2.3-rc.4\n", TAG_PREFIX + "1.2.3-rc.4/extra", TAG_PREFIX + "1.2.3-rc.4+local",
    TAG_PREFIX + "1.2.3-beta.4", TAG_PREFIX + "1.2.3-rc.0", TAG_PREFIX + "1.2", TAG_PREFIX + "1.2.3",
])
def test_only_canonical_tag_matching_package_is_accepted(tmp_path, tag):
    _run(_metadata(tmp_path), "tag", tag)


@pytest.mark.parametrize("version", ["01.2.3", "1.02.3", "1.2.03", "١.2.3"])
def test_noncanonical_digits_rejected_even_if_metadata_matches(tmp_path, version):
    script = _metadata(tmp_path, version, f'__version__ = "{version}"')
    _run(script, "tag", TAG_PREFIX + version)


@pytest.mark.parametrize("module", [
    '__version__ = "1.2.3"', '# __version__ = "1.2.3rc4"', '__version__ = get_version()',
    '__version__ = "1.2.3rc4"\n__version__ = "different"', '__version__ = "1.2.3rc4"\ndel __version__',
    'if True:\n    __version__ = "1.2.3rc4"', '__version__ =',
])
def test_literal_unambiguous_module_version_required(tmp_path, module):
    _run(_metadata(tmp_path, module=module), "tag", TAG_PREFIX + "1.2.3-rc.4")


def test_tag_rejects_mismatched_project_version(tmp_path):
    _run(_metadata(tmp_path, project="1.2.3rc5"), "tag", TAG_PREFIX + "1.2.3-rc.4")


def _checksum(package):
    return package.with_name(package.name + ".sha256")


def _package(folder, name, content):
    path = folder / name
    path.write_bytes(content)
    line = f"{hashlib.sha256(content).hexdigest()}  {name}\n"
    _checksum(path).write_bytes(line.encode("ascii"))


@pytest.fixture
def artifacts(tmp_path):
    folder = tmp_path.resolve() / "release files"
    folder.mkdir()
    for name in PACKAGES:
        _package(folder, name, b"\x00\xff" + name.encode("ascii"))
    return folder


def test_exact_release_outputs_only_approved_basenames(artifacts):
    expected = [file for name in PACKAGES for file in (name, name + ".sha256")]
    assert _run(SCRIPT, "files", artifacts, ok=True) == expected


@pytest.mark.parametrize("change", ["missing", "extra", "hidden", "subfolder", "renamed", "substitute", "empty", "edit"])
def test_exact_directory_and_nonempty_packages_required(artifacts, change):
    package = artifacts / PACKAGES[-1]
    if change == "missing":
        _checksum(package).unlink()
    elif change == "extra":
        _package(artifacts, "another.tar.gz", b"extra")
    elif change == "hidden":
        (artifacts / ".hidden").touch()
    elif change == "subfolder":
        (artifacts / "extra").mkdir()
    elif change == "renamed":
        package.rename(artifacts / "unexpected.dmg")
    elif change == "substitute":
        package.unlink()
        _checksum(package).unlink()
        _package(artifacts, "another.tar.gz", b"replacement")
    elif change == "empty":
        _package(artifacts, package.name, b"")
    else:
        package.write_bytes(b"edited")
    _run(SCRIPT, "files", artifacts)


@pytest.mark.parametrize("bad", ["wrong-name", "relative", "swapped", "second-line", "crlf", "upper", "trailing", "oversize"])
def test_checksum_is_exactly_one_canonical_line_for_its_package(artifacts, bad):
    first, second = (artifacts / name for name in PACKAGES[:2])
    checksum = _checksum(first)
    line = checksum.read_bytes()
    name = first.name.encode("ascii")
    changed = {
        "wrong-name": line.replace(name, second.name.encode("ascii")),
        "relative": line.replace(name, b"../" + name),
        "swapped": _checksum(second).read_bytes(),
        "second-line": line + _checksum(second).read_bytes(),
        "crlf": line.replace(b"\n", b"\r\n"),
        "upper": line[:64].upper() + line[64:],
        "trailing": line + b"\x00",
        "oversize": line + b" " * 65536,
    }
    checksum.write_bytes(changed[bad])
    _run(SCRIPT, "files", artifacts)


@pytest.mark.parametrize("target", ["directory", "package", "checksum"])
def test_linked_inputs_rejected_even_if_contents_are_valid(artifacts, target):
    package = artifacts / PACKAGES[0]
    path = {"package": package, "checksum": _checksum(package), "directory": artifacts}[target]
    real = artifacts.parent / "actual"
    path.rename(real)
    try:
        path.symlink_to(real, target_is_directory=target == "directory")
    except OSError as exc:
        pytest.skip(str(exc))
    _run(SCRIPT, "files", artifacts)


@pytest.mark.parametrize("sidecar", [False, True])
def test_hardlinked_entries_are_not_independent_release_files(artifacts, sidecar):
    path = artifacts / PACKAGES[0]
    os.link(_checksum(path) if sidecar else path, artifacts.parent / "other")
    _run(SCRIPT, "files", artifacts)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="POSIX named pipes")
def test_special_file_is_rejected_without_opening_it(artifacts):
    path = artifacts / PACKAGES[0]
    path.unlink()
    os.mkfifo(path)
    _run(SCRIPT, "files", artifacts)
