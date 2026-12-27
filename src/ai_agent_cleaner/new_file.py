"""Exclusive publication of reviewed files. Only callers select allowed sources."""

import ctypes
import ntpath
import os
import secrets
import stat
import sys
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from .scanner import _is_link, has_link


_CHANGED = "The file or its folders changed. Review again."
_OCCUPIED = "A file already occupies this location."
_INVALID = "Invalid location for a new file."


@dataclass(frozen=True)
class Guard:
    path: Path
    parents: tuple  # (absolute path, identity), with None for missing directories
    sibling_suffix: str


def _identity(info):
    if _is_link(info) or not stat.S_ISDIR(info.st_mode) or not info.st_ino:
        raise ValueError(_CHANGED)
    return info.st_dev, info.st_ino


def _invalid_part(part):
    if not part or part.endswith((".", " ")) or not part.isprintable() or any(c in part for c in '\\:*?"<>|'):
        return True
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(part)
    return PureWindowsPath(part).is_reserved()  # Python 3.9–3.12


def _absent(path, directory):
    try:
        os.stat(path if directory is None else path.name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return
    raise FileExistsError(_OCCUPIED)


def _check_sibling(guard, directory):
    if guard.sibling_suffix:
        _absent(guard.path.with_name(guard.path.name + guard.sibling_suffix), directory)


def capture(root: Path, source: str, *, sibling_suffix: str = "") -> Guard:
    """Snapshot a missing leaf without creating it or any parent directories."""
    if (not isinstance(root, Path) or not root.is_absolute() or root == Path(root.anchor)
            or root.drive.startswith("\\") or ".." in root.parts or "\0" in str(root)
            or not isinstance(source, str) or not isinstance(sibling_suffix, str)
            or "/" in sibling_suffix or has_link(root, Path(root.anchor))):
        raise ValueError(_INVALID)
    parts = source.split("/")
    if any(_invalid_part(part) for part in parts) or (sibling_suffix and _invalid_part(parts[-1] + sibling_suffix)):
        raise ValueError(_INVALID)
    parents = [(root, _identity(root.lstat()))]
    parent = root
    for part in parts[:-1]:
        parent /= part
        try:
            identity = _identity(parent.lstat()) if parents[-1][1] is not None else None
        except FileNotFoundError:
            identity = None
        parents.append((parent, identity))
    guard = Guard(parent / parts[-1], tuple(parents), sibling_suffix)
    if parents[-1][1] is not None:
        _absent(guard.path, None)
        _check_sibling(guard, None)
    return guard


def _verify(guard):
    if has_link(guard.path.parent, Path(guard.path.anchor)):
        raise ValueError(_CHANGED)
    for folder, expected in guard.parents:
        if _identity(folder.lstat()) != expected:
            raise ValueError(_CHANGED)


def _hold_windows(folder, stack):
    # No FILE_SHARE_DELETE. Hold the reviewed directories against renames
    # while using full paths on platforms without dir_fd operations.
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    open_file = kernel.CreateFileW
    open_file.restype = wintypes.HANDLE
    open_file.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                          wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    flags = 0x02000000 | 0x00200000  # BACKUP_SEMANTICS | OPEN_REPARSE_POINT
    handle = open_file(str(folder), 0, 3, None, 3, flags, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    stack.callback(kernel.CloseHandle, wintypes.HANDLE(handle))


@contextmanager
def _pinned(guard):
    """Descend from the reviewed root, exclusively creating missing parents."""
    root = guard.parents[0][0]
    if has_link(root, Path(root.anchor)):
        raise ValueError(_CHANGED)
    directory = None
    parents = []
    with ExitStack() as stack:
        for folder, expected in guard.parents:
            name = folder if directory is None else folder.name
            if expected is None:
                # A concurrent mkdir counts as a change, even for an empty folder.
                os.mkdir(name, 0o700, dir_fd=directory)
            info = os.stat(name, dir_fd=directory, follow_symlinks=False)
            identity = _identity(info)
            if expected is not None and expected != identity:
                raise ValueError(_CHANGED)
            if os.name == "nt":
                _hold_windows(folder, stack)
                current = folder.lstat()
            else:
                flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                directory = os.open(name, flags, dir_fd=directory)
                stack.callback(os.close, directory)
                current = os.fstat(directory)
            if _identity(current) != identity:
                raise ValueError(_CHANGED)
            parents.append((folder, identity))
        pinned = Guard(guard.path, tuple(parents), guard.sibling_suffix)
        _verify(pinned)
        yield pinned, directory


def _move(source, target, directory):
    # Use the same no-replace semantics as rule switches, here relative to
    # the pinned parent. Never fall back to a check followed by os.replace.
    if os.name == "nt":
        os.rename(source, target)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        rename, flags = libc.renameatx_np, 4  # RENAME_EXCL
    else:
        rename, flags = getattr(libc, "renameat2", None), 1  # RENAME_NOREPLACE
        if rename is None:
            raise OSError("No exclusive rename support.")
    if rename(directory, os.fsencode(source.name), directory, os.fsencode(target.name), flags):
        raise OSError(ctypes.get_errno(), "Could not move file exclusively.")


def _stat(path, directory):
    return os.stat(path if directory is None else path.name, dir_fd=directory, follow_symlinks=False)


def _unlink(path, directory):
    os.unlink(path if directory is None else path.name, dir_fd=directory)


def _temporary(path):
    return path.with_name(".ai-tweaker-" + secrets.token_hex(16))


def _matches(path, version, directory):
    from .workspace import _version

    info = _stat(path, directory)
    if _is_link(info) or _version(info) != version[0]:
        raise ValueError(_CHANGED)


def _moved_version(path, original, directory):
    from .workspace import _read

    # A rename may alter ctime. Require the exact same inode, size, mode,
    # modification time and digest on the other side of the atomic move.
    _, version = _read(path)
    before, after = original[0], version[0]
    if before[:4] != after[:4] or before[5:] != after[5:] or original[1] != version[1]:
        raise ValueError(_CHANGED)
    _matches(path, version, directory)
    return version


@dataclass(frozen=True)
class Receipt:
    _guard: Guard
    version: tuple

    @property
    def path(self):
        return self._guard.path

    def toggle(self) -> None:
        """Undo only our unchanged file. Never remove a containing directory."""
        from .workspace import _read

        with _pinned(self._guard) as (guard, directory):
            if _read(self.path)[1] != self.version:
                raise ValueError(_CHANGED)
            temporary = _temporary(self.path)
            _verify(guard)
            _matches(self.path, self.version, directory)
            # If a replacement wins the final race, restore it without
            # overwriting anything. Never unlink the public name directly.
            _move(self.path, temporary, directory)
            try:
                _verify(guard)
                _moved_version(temporary, self.version, directory)
                _unlink(temporary, directory)
            except Exception:
                _move(temporary, self.path, directory)
                raise


def create(guard: Guard, data: bytes) -> Receipt:
    """Write privately, then publish the complete file without replacing a leaf."""
    from .workspace import MAX_BYTES, _read

    if not isinstance(guard, Guard) or not isinstance(data, bytes) or len(data) > MAX_BYTES:
        raise ValueError("Invalid new file.")
    with _pinned(guard) as (pinned, directory):
        path = pinned.path
        _absent(path, directory)
        _check_sibling(pinned, directory)
        temporary = _temporary(path)
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
        fd = os.open(temporary if directory is None else temporary.name, flags, 0o600, dir_fd=directory)
        original = None
        try:
            with os.fdopen(fd, "wb") as stream:
                original = os.fstat(stream.fileno())
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            _verify(pinned)
            actual, stamp = _read(temporary)
            if actual != data or stamp[0][:2] != (original.st_dev, original.st_ino):
                raise ValueError(_CHANGED)
            _check_sibling(pinned, directory)
            _matches(temporary, stamp, directory)
            _move(temporary, path, directory)
        except Exception:
            # Never clean up a different entry supplied by another writer.
            try:
                current = _stat(temporary, directory)
                if (original is not None and not _is_link(current) and current.st_nlink == 1
                        and os.path.samestat(original, current)):
                    _unlink(temporary, directory)
            except FileNotFoundError:
                pass
            raise
        _verify(pinned)
        receipt = Receipt(pinned, _moved_version(path, stamp, directory))
        try:
            _check_sibling(pinned, directory)
        except OSError:
            receipt.toggle()
            raise
        return receipt
