"""Bounded local event logs. Callers supply fixed event codes, never free text."""

import json
import os
import re
import stat
import sys
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .scanner import _is_link, has_link


_CHANNELS = ("activity", "security", "errors")
_MAX_BYTES = 1024 * 1024
_BACKUPS = 2
_HEADER = b'{"app":"AI Tweaker",'
_LOCK = threading.RLock()
_EVENT = re.compile(r"[a-z][a-z0-9._]{0,63}")
_CODE = re.compile(r"[a-zA-Z_][a-zA-Z0-9_.-]{0,63}")
_CODE_FIELDS = {
    "agent", "control", "error", "scope", "kind", "panel", "reason", "operation",
    "severity", "code", "component", "rule", "source", "action",
}
_NUMERIC_FIELDS = {"checked", "missing", "findings", "count", "warnings", "moved", "status", "code", "errno", "line"}


def _entry(event, fields):
    row = dict(app="AI Tweaker", timestamp=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
               app_version=__version__, platform=sys.platform, event=event)
    for key, value in fields.items():
        if key in _NUMERIC_FIELDS and type(value) is int and -(2**63) <= value < 2**63:
            row[key] = value
        elif key in _CODE_FIELDS and type(value) is str and _CODE.fullmatch(value):
            row[key] = value
    return (json.dumps(row, separators=(",", ":")) + "\n").encode()


def _adjacent(executable):
    parent = executable.parent
    # Never write inside the signed macOS application bundle.
    if (parent.name == "MacOS" and parent.parent.name == "Contents"
            and parent.parent.parent.suffix.lower() == ".app"):
        parent = parent.parent.parent.parent
    return parent / ".Tweaker"


def _check(info, directory=False):
    expected = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    if _is_link(info) or not expected:
        raise ValueError("Unsafe log destination.")
    if os.name == "posix":
        wanted = 0o700 if directory else 0o600
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != wanted:
            raise ValueError("Log destination is not private.")


def _check_parent(folder):
    if (not folder.is_absolute() or folder.drive.startswith("\\")
            or has_link(folder, Path(folder.anchor))):
        raise ValueError("Invalid log location.")
    parent = folder.parent.lstat()
    if os.name == "posix" and (parent.st_uid != os.geteuid() or parent.st_mode & 0o022):
        raise ValueError("Shared log location.")


def _create_folder(folder):
    _check_parent(folder)
    try:
        folder.mkdir(mode=0o700)
    except FileExistsError:
        return
    if os.name == "nt":
        # A leading dot alone does not hide a directory in Explorer.
        import ctypes
        info = folder.lstat()
        _check(info, directory=True)
        ctypes.windll.kernel32.SetFileAttributesW(str(folder), info.st_file_attributes | stat.FILE_ATTRIBUTE_HIDDEN)


@contextmanager
def _open_directory(folder, original):
    _check_parent(folder)
    current = folder.lstat()
    _check(current, directory=True)
    if not os.path.samestat(current, original):
        raise ValueError("Log directory changed.")
    if os.name != "posix":
        yield None
        return
    # Pin all opens and renames to the verified folder even if it is moved.
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if not os.path.samestat(os.fstat(fd), original):
            raise ValueError("Log directory changed.")
        yield fd
    finally:
        os.close(fd)


@contextmanager
def _file(path, directory_fd, *, create=False):
    name = path if directory_fd is None else path.name
    flags = (os.O_RDWR | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
             | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
    try:
        original = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        if not create:
            yield None
            return
        original = None
        flags |= os.O_CREAT | os.O_EXCL
    else:
        _check(original)
    fd = os.open(name, flags, 0o600, dir_fd=directory_fd)
    try:
        current = os.fstat(fd)
        _check(current)
        if original and not os.path.samestat(original, current):
            raise ValueError("Log file changed.")
        # Refuse to append to, or rotate away, an unrelated file with the same name.
        if current.st_size:
            os.lseek(fd, 0, os.SEEK_SET)
            if os.read(fd, len(_HEADER)) != _HEADER:
                raise ValueError("Unknown log format.")
        yield fd
    finally:
        os.close(fd)


def _append(path, directory_fd, data):
    with _file(path, directory_fd, create=True) as fd:
        size = os.fstat(fd).st_size
        # Archive a truncated last line after a crash instead of merging two events.
        if size:
            os.lseek(fd, -1, os.SEEK_END)
        if size + len(data) <= _MAX_BYTES and (not size or os.read(fd, 1) == b"\n"):
            if os.write(fd, data) != len(data):
                raise OSError("Incomplete log entry.")
            return
    # Validate all destinations before replacing anything. Windows also needs
    # file handles to be closed before a rename.
    files = [path] + [path.with_name(f"{path.name}.{i}") for i in range(1, _BACKUPS + 1)]
    present = [True]
    for backup in files[1:]:
        with _file(backup, directory_fd) as fd:
            present.append(fd is not None)
    for i in reversed(range(_BACKUPS)):
        if present[i]:
            source, target = files[i], files[i + 1]
            if directory_fd is None:
                os.replace(source, target)
            else:
                os.replace(source.name, target.name, src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
    with _file(path, directory_fd, create=True) as fd:
        if os.write(fd, data) != len(data):
            raise OSError("Incomplete log entry.")


class LocalLogs:
    """Best-effort local files. Storage failures must not interrupt an operation."""

    def __init__(self, home, *, executable=None):
        self._home = Path(home) / ".Tweaker"
        self.directory = None
        self._original = None
        with _LOCK:
            if executable is not None:
                portable = _adjacent(Path(executable))
                # Windows portable apps can live on shared drives or in Public.
                # Only inherit folder ACLs within the active user's own profile.
                if os.name != "nt" or portable.is_relative_to(self._home.parent):
                    self._prepare(portable)
            if self.directory is None:
                self._prepare(self._home)

    def _prepare(self, folder):
        try:
            _create_folder(folder)
            original = folder.lstat()
            with _open_directory(folder, original) as directory_fd:
                for channel in _CHANNELS:
                    with _file(folder / f"{channel}.log", directory_fd, create=True):
                        pass
        except (ValueError, OSError):
            return
        self.directory, self._original = folder, original

    def validated_directory(self):
        with _LOCK:
            if self.directory is not None:
                try:
                    with _open_directory(self.directory, self._original):
                        return self.directory
                except (ValueError, OSError):
                    return None
        return None

    def status(self):
        folder = self.validated_directory()
        if folder is None:
            return dict(available=False, directory=None, location="unavailable")
        return dict(available=True, directory=str(folder), location="home" if folder == self._home else "adjacent")

    def record(self, channel, event, **fields):
        if type(channel) is not str or channel not in _CHANNELS or type(event) is not str or not _EVENT.fullmatch(event):
            return False
        data = _entry(event, fields)
        with _LOCK:
            while self.directory is not None:
                try:
                    with _open_directory(self.directory, self._original) as directory_fd:
                        _append(self.directory / f"{channel}.log", directory_fd, data)
                    return True
                except (ValueError, OSError):
                    failed, self.directory = self.directory, None
                    if failed != self._home:
                        self._prepare(self._home)
        return False
