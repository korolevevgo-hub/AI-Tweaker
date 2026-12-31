"""Small bounded private JSON documents with application-owned fixed names."""

import json
import os
import secrets
from contextlib import contextmanager

from .local_logs import _check, _create_folder, _open_directory

_LIMIT = 1024 * 1024


def _limit(filename):
    # One encrypted envelope can hold a full-size configuration plus encoding.
    return 4 * _LIMIT if filename == "recovery.json" else _LIMIT


@contextmanager
def _directory(home, filename, create=False):
    if filename not in {"rates.json", "profiles.json", "recovery.json", "recovery-key.json", "updates.json"}:
        raise ValueError("Unknown settings document.")
    folder = home / ".ai-tweaker"
    if create:
        _create_folder(folder)
    with _open_directory(folder, folder.lstat()) as directory:
        yield (folder / filename if directory is None else filename), directory


def _read(name, directory, filename):
    try:
        info = os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return None
    _check(info)
    if info.st_size > _limit(filename):
        raise ValueError("Oversized preference file.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(name, flags, dir_fd=directory), "rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ValueError("Preferences changed.")
        data = stream.read(_limit(filename) + 1)
    if len(data) != info.st_size:
        raise ValueError("Preferences changed.")
    doc = json.loads(data)
    if not isinstance(doc, dict) or doc.get("format") != "ai-tweaker/v1/" + filename or "value" not in doc:
        raise ValueError("Unexpected settings format.")
    return doc["value"]


def load(home, filename):
    try:
        with _directory(home, filename) as (name, directory):
            return _read(name, directory, filename)
    except FileNotFoundError:
        return None


def save(home, filename, value, previous):
    """Refuse unrelated files, symlinks, hardlinks and stale edits."""
    data = json.dumps({"format": "ai-tweaker/v1/" + filename, "value": value}, allow_nan=False).encode()
    if len(data) > _limit(filename):
        raise ValueError("Preferences are too large.")
    with _directory(home, filename, create=True) as (name, directory):
        temporary = str(name) + "." + secrets.token_hex(10)
        fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0),
                     0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if _read(name, directory, filename) != previous:
                raise ValueError("Preferences changed.")
            os.replace(temporary, name, src_dir_fd=directory, dst_dir_fd=directory)
        except Exception:
            os.unlink(temporary, dir_fd=directory)
            raise
