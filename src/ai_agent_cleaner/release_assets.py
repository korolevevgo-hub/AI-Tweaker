"""Select a matching desktop download from an already checked stable GitHub release."""

import ctypes
import platform
import re
import sys


REPO = "korolevevgo-hub/AI-Tweaker"
SITE = "https://github.com/" + REPO
_TARGETS = {
    ("darwin", "arm64"): ("ai-tweaker-macos-arm64.dmg", "macOS · Apple silicon"),
    ("darwin", "x86_64"): ("ai-tweaker-macos-x86_64.dmg", "macOS · Intel"),
    ("win32", "x86_64"): ("ai-tweaker-windows-x86_64.exe", "Windows · x64"),
    ("linux", "x86_64"): ("ai-tweaker-linux-x86_64.tar.gz", "Linux · x64"),
}
_NUMBER = r"(?:0|[1-9][0-9]{0,8})"
_STABLE = re.compile("v" + r"\.".join([_NUMBER] * 3))


def _translated_mac():
    # Under Rosetta, uname describes the process. Only prefer the native ARM
    # build if macOS positively identifies this process as translated.
    try:
        sysctl = ctypes.CDLL(None).sysctlbyname
        sysctl.argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t),
                           ctypes.c_void_p, ctypes.c_size_t]
        sysctl.restype = ctypes.c_int
        translated = ctypes.c_int()
        size = ctypes.c_size_t(ctypes.sizeof(translated))
        code = sysctl(b"sysctl.proc_translated", ctypes.byref(translated), ctypes.byref(size), None, 0)
        return code == 0 and size.value == ctypes.sizeof(translated) and translated.value == 1
    except (AttributeError, OSError):
        return False


def _target():
    machine = platform.machine().lower()
    arch = {"amd64": "x86_64", "aarch64": "arm64"}.get(machine, machine)
    if sys.platform == "darwin" and arch == "x86_64" and _translated_mac():
        arch = "arm64"
    return _TARGETS.get((sys.platform, arch))


def _asset(assets, name, url):
    matches = [item for item in assets if isinstance(item, dict) and item.get("name") == name]
    if len(matches) != 1:
        return None
    item = matches[0]
    size = item.get("size")
    if (item.get("state") != "uploaded" or type(size) is not int or size <= 0
            or item.get("browser_download_url") != url):
        return None
    return item


def select_package(release):
    """Return local metadata and fixed destinations, or None for a manual download."""
    if not isinstance(release, dict) or release.get("immutable") is not True:
        return None
    tag, assets = release.get("tag_name"), release.get("assets")
    if not isinstance(tag, str) or not _STABLE.fullmatch(tag) or not isinstance(assets, list):
        return None
    target = _target()
    if target is None:
        return None
    name, label = target
    url = f"{SITE}/releases/download/{tag}/{name}"
    checksum_url = url + ".sha256"
    package = _asset(assets, name, url)
    if not package or not _asset(assets, name + ".sha256", checksum_url):
        return None
    digest = package.get("digest")
    if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        return None
    return dict(name=name, size=package["size"], sha256=digest[7:], platform=label,
                url=url, checksum_url=checksum_url)
