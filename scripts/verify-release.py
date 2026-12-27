"""Offline release checks for Python 3.11+. Never import the application or open its archives."""

import argparse
import ast
import hashlib
import os
import re
import stat
import tomllib
from pathlib import Path


TAG_PREFIX = "v"
PACKAGES = (
    "ai-tweaker-macos-arm64.dmg",
    "ai-tweaker-macos-x86_64.dmg",
    "ai-tweaker-windows-x86_64.exe",
    "ai-tweaker-linux-x86_64.tar.gz",
    "ai-agent-cleaner-macos-arm64.tar.gz",
    "ai-agent-cleaner-macos-x86_64.tar.gz",
)

ROOT = Path(__file__).resolve().parents[1]
NUMBER = r"(?:0|[1-9][0-9]*)"
TAG = re.compile(re.escape(TAG_PREFIX) + rf"({NUMBER}\.{NUMBER}\.{NUMBER})(?:-rc\.([1-9][0-9]*))?")
FILES = tuple(name for package in PACKAGES for name in (package, package + ".sha256"))


class InvalidRelease(ValueError):
    """Only trusted, fixed diagnostics are printed to the workflow log."""


def check_tag(tag):
    match = TAG.fullmatch(tag)
    if not match:
        raise InvalidRelease("Expected a stable version tag or a numbered release candidate.")
    number, candidate = match.groups()
    expected = number + ("rc" + candidate if candidate else "")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    if project["version"] != expected:
        raise InvalidRelease("Tag does not match pyproject.toml.")

    module = ast.parse((ROOT / "src/ai_agent_cleaner/__init__.py").read_text(encoding="utf-8"))
    assignments = [node for node in ast.walk(module) if isinstance(node, ast.Name)
                   and node.id == "__version__" and isinstance(node.ctx, (ast.Store, ast.Del))]
    if len(assignments) != 1 or not any(
        isinstance(node, ast.Assign) and node.targets == assignments
        and isinstance(node.value, ast.Constant) and node.value.value == expected
        for node in module.body
    ):
        raise InvalidRelease("Expected one matching literal __version__ in __init__.py.")


def _stamp(info, *, directory=False):
    valid = stat.S_ISDIR(info.st_mode) if directory else (
        stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size > 0
    )
    if not valid or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise InvalidRelease("Expected an ordinary release directory and separate nonempty regular files.")
    # Windows path and handle queries can report different creation times.
    change = info.st_ctime_ns if os.name == "posix" else 0
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, change


def _snapshot(folder, directory):
    names = os.listdir(folder if directory is None else directory)
    if len(names) != len(FILES) or set(names) != set(FILES):
        raise InvalidRelease("The directory must contain exactly the expected packages and checksum files.")
    entries = {}
    for name in FILES:
        path = folder / name if directory is None else name
        entries[name] = _stamp(os.stat(path, dir_fd=directory, follow_symlinks=False))
    return entries


def _read(folder, directory, name, stamp):
    path = folder / name if directory is None else name
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags, dir_fd=directory), "rb") as stream:
        if _stamp(os.fstat(stream.fileno())) != stamp:
            raise InvalidRelease("A file changed before verification.")
        if name.endswith(".sha256"):
            # Read at most one byte beyond the exact expected line length.
            result = stream.read(64 + 2 + len(name.removesuffix(".sha256")) + 2)
        else:
            result = hashlib.file_digest(stream, "sha256").hexdigest()
        if _stamp(os.fstat(stream.fileno())) != stamp:
            raise InvalidRelease("A file changed during verification.")
        return result


def check_files(folder):
    initial = _stamp(folder.lstat(), directory=True)
    directory = None
    if os.name == "posix":
        directory = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if directory is not None and _stamp(os.fstat(directory), directory=True) != initial:
            raise InvalidRelease("The release directory changed.")
        entries = _snapshot(folder, directory)
        for package in PACKAGES:
            checksum = package + ".sha256"
            digest = _read(folder, directory, package, entries[package])
            # Compare the complete canonical line. Never use a path from a sidecar.
            expected = f"{digest}  {package}\n".encode("ascii")
            if _read(folder, directory, checksum, entries[checksum]) != expected:
                raise InvalidRelease(f"Incorrect checksum or filename in {checksum}.")
        if _snapshot(folder, directory) != entries or _stamp(folder.lstat(), directory=True) != initial:
            raise InvalidRelease("The release directory or its contents changed.")
    finally:
        if directory is not None:
            os.close(directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=("tag", "files"))
    parser.add_argument("value", help="Release tag or directory of final release files.")
    args = parser.parse_args()
    try:
        if args.check == "tag":
            check_tag(args.value)
            print("Release tag matches both versions.")
        else:
            check_files(Path(args.value))
            # Output a fixed allowlist for the uploader, only after all checks pass.
            print(*FILES, sep="\n")
    except InvalidRelease as error:
        parser.exit(1, f"Release verification failed. {error}\n")
    except (OSError, ValueError, KeyError, TypeError, SyntaxError):
        parser.exit(1, "Release verification failed. Check the release files and version metadata.\n")


if __name__ == "__main__":
    main()
