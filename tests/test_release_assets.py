import ctypes
from unittest.mock import Mock

import pytest

from ai_agent_cleaner import release_assets as downloads


SITE = "https://github.com/korolevevgo-hub/AI-Tweaker"
BASE = SITE + "/releases/download/v1.1.0/"
DIGEST = "0123456789abcdef" * 4
LINUX = "ai-tweaker-linux-x86_64.tar.gz"


def release(name=LINUX):
    def file(filename, size):
        return dict(name=filename, browser_download_url=BASE + filename, state="uploaded", size=size)

    return dict(immutable=True, tag_name="v1.1.0", assets=[
        file("ai-agent-cleaner-macos-arm64.tar.gz", 100),
        dict(file(name, 10000000), digest="sha256:" + DIGEST),
        file(name + ".sha256", 96),
    ])


@pytest.mark.parametrize("system,machine,translated,name,label", [
    ("darwin", "arm64", False, "ai-tweaker-macos-arm64.dmg", "macOS · Apple silicon"),
    ("darwin", "aarch64", False, "ai-tweaker-macos-arm64.dmg", "macOS · Apple silicon"),
    ("darwin", "x86_64", True, "ai-tweaker-macos-arm64.dmg", "macOS · Apple silicon"),
    ("darwin", "x86_64", False, "ai-tweaker-macos-x86_64.dmg", "macOS · Intel"),
    ("win32", "AMD64", False, "ai-tweaker-windows-x86_64.exe", "Windows · x64"),
    ("win32", "x86_64", False, "ai-tweaker-windows-x86_64.exe", "Windows · x64"),
    ("linux", "x86_64", False, LINUX, "Linux · x64"),
    ("linux", "amd64", False, LINUX, "Linux · x64"),
])
def test_select_exact_desktop_package(monkeypatch, system, machine, translated, name, label):
    monkeypatch.setattr(downloads.sys, "platform", system)
    monkeypatch.setattr(downloads.platform, "machine", lambda: machine)
    monkeypatch.setattr(downloads, "_translated_mac", lambda: translated)
    data = release(name)
    if name != LINUX:
        data["assets"].extend(release()["assets"][1:])
    assert downloads.select_package(data) == dict(name=name, size=10000000, sha256=DIGEST,
        platform=label, url=BASE + name, checksum_url=BASE + name + ".sha256")


@pytest.mark.parametrize("system,machine", [
    ("linux", "aarch64"), ("win32", "ARM64"), ("freebsd", "x86_64"), ("linux", "i386"), ("linux", ""),
])
def test_no_fallback_to_wrong_platform(monkeypatch, system, machine):
    monkeypatch.setattr(downloads.sys, "platform", system)
    monkeypatch.setattr(downloads.platform, "machine", lambda: machine)
    assert downloads.select_package(release()) is None


@pytest.mark.parametrize("code,value,expected", [(0, 1, True), (0, 0, False), (-1, 1, False)])
def test_rosetta_requires_positive_detection(monkeypatch, code, value, expected):
    def sysctl(name, output, size, new, length):
        assert name == b"sysctl.proc_translated" and new is None and length == 0
        ctypes.cast(output, ctypes.POINTER(ctypes.c_int))[0] = value
        return code

    kernel = Mock()
    kernel.sysctlbyname.side_effect = sysctl
    monkeypatch.setattr(ctypes, "CDLL", lambda handle: kernel)
    assert downloads._translated_mac() is expected


@pytest.fixture
def linux(monkeypatch):
    monkeypatch.setattr(downloads.sys, "platform", "linux")
    monkeypatch.setattr(downloads.platform, "machine", lambda: "x86_64")
    return release()


@pytest.mark.parametrize("changes", [
    dict(immutable=1), dict(immutable=False), dict(assets=None), dict(assets={}), dict(assets=[None]),
    dict(tag_name="plugins-v0.4.0"), dict(tag_name="v1.1.0/../v1.1.0"), dict(tag_name=[]),
])
def test_require_immutable_stable_release(linux, changes):
    assert downloads.select_package(dict(linux, **changes)) is None


@pytest.mark.parametrize("index", [1, 2])
@pytest.mark.parametrize("changes", [
    dict(name="ai-tweaker-windows-x86_64.exe"), dict(state="new"), dict(size=True), dict(size=1.2),
    dict(size=0), dict(size=-1), dict(size="100"), dict(browser_download_url="https://example.com/"),
])
def test_invalid_package_or_sidecar(linux, index, changes):
    linux["assets"][index].update(changes)
    assert downloads.select_package(linux) is None


@pytest.mark.parametrize("index", [1, 2])
def test_only_canonical_url_and_one_copy_per_asset(linux, index):
    asset = linux["assets"].pop(index)
    assert downloads.select_package(linux) is None
    linux["assets"].append(dict(asset, browser_download_url=asset["browser_download_url"] + "?download=1"))
    assert downloads.select_package(linux) is None
    linux["assets"].append(asset)
    assert downloads.select_package(linux) is None


@pytest.mark.parametrize("digest", [
    None, [], DIGEST, "sha256:" + DIGEST.upper(), "sha256:" + DIGEST[:63], "sha256:" + DIGEST + "\n",
])
def test_require_exact_sha256(linux, digest):
    linux["assets"][1]["digest"] = digest
    assert downloads.select_package(linux) is None
