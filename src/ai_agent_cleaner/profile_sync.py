"""Explicit, immutable handoffs through a locally selected sync folder.

No cloud client, local folder preference, background transfer or deletion. Files
are untrusted portable profiles. A pull can only create a new local profile.
"""

import hashlib
import json
import os
import re
import secrets
import stat
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import config_formats
from . import profiles as portable
from .scanner import _is_link, has_link
from .workspace import Conflict


_FOLDER = "AI-Tweaker"
_FORMAT = "ai-tweaker/snapshot-v1"
_PATTERN = re.compile(r"profile-([0-9]{8}T[0-9]{12}Z)-[a-f0-9]{32}\.json")
_DATE = "%Y%m%dT%H%M%S%fZ"
_MAX_ENTRIES = 4096
_MAX_FILES = 256
_MAX_BYTES = 8 * 1024 * 1024
_MAX_FILE = portable._MAX_PORTABLE + 4096
_MAX_SECONDS = 2.0
_PICK = "Choose a shared folder first."
_UNSAFE = "Choose an existing folder without links or junctions."
_STALE = "The shared folder or snapshot changed. Refresh and review again."
_READ = "Could not read the shared folder. Check access and try again."
_WRITE = "Could not publish the snapshot. No existing snapshot was replaced."
_RELOAD = "The transfer completed, but the list could not be refreshed. Refresh before starting another transfer."
_BAD = "Unsupported sync action."
_READ_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)


def _identity(info):
    if _is_link(info) or not stat.S_ISDIR(info.st_mode):
        raise ValueError(_UNSAFE)
    return info.st_dev, info.st_ino


def _at(directory, child):
    # A directory is a pinned descriptor on POSIX and a vetted Path on Windows.
    if isinstance(directory, Path):
        if has_link(directory, Path(directory.anchor)):
            raise ValueError(_UNSAFE)
        return directory / child, None
    return child, directory


@contextmanager
def _pin(path, identity, parent=None):
    if has_link(path, Path(path.anchor)) or _identity(path.lstat()) != identity:
        raise Conflict(_STALE)
    if os.name != "posix":
        yield path
        return
    fd = os.open(path if parent is None else path.name, _READ_FLAGS | os.O_DIRECTORY, dir_fd=parent)
    try:
        if _identity(os.fstat(fd)) != identity:
            raise Conflict(_STALE)
        yield fd
    finally:
        os.close(fd)


class _Folder:
    def __init__(self, selection):
        if not isinstance(selection, (str, Path)):
            raise ValueError(_UNSAFE)
        root = Path(selection)
        if (not root.is_absolute() or root == Path(root.anchor) or ".." in root.parts or "\x00" in str(root)
                or root.drive.startswith("\\") or has_link(root, Path(root.anchor))):
            raise ValueError(_UNSAFE)
        self.root = root
        self.identity = _identity(root.lstat())
        self.path = root / _FOLDER
        self.child = None

    @contextmanager
    def open(self, *, observe=False, create=False):
        with _pin(self.root, self.identity) as parent:
            name, fd = _at(parent, _FOLDER)
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                if self.child is not None:
                    raise Conflict(_STALE) from None
                if not create:
                    yield None
                    return
                # Only a confirmed publication is allowed to create anything.
                os.mkdir(name, mode=0o700, dir_fd=fd)
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                self.child = _identity(info)
            identity = _identity(info)
            if self.child is None and observe:
                self.child = identity
            if identity != self.child:
                raise Conflict(_STALE)
            with _pin(self.path, identity, fd) as directory:
                yield directory


def _version(info):
    if (_is_link(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or not 0 < info.st_size <= _MAX_FILE):
        raise ValueError(_STALE)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _read(directory, filename, version):
    name, fd = _at(directory, filename)
    with os.fdopen(os.open(name, _READ_FLAGS, dir_fd=fd), "rb") as stream:
        if _version(os.fstat(stream.fileno())) != version:
            raise Conflict(_STALE)
        data = stream.read(version[2] + 1)
        if len(data) != version[2] or _version(os.fstat(stream.fileno())) != version:
            raise Conflict(_STALE)
    return data


def _stamp(directory, filename):
    name, fd = _at(directory, filename)
    return _version(os.stat(name, dir_fd=fd, follow_symlinks=False))


def _decode(filename, data):
    stamp = datetime.strptime(_PATTERN.fullmatch(filename)[1], _DATE).replace(tzinfo=timezone.utc)
    snapshot = json.loads(data.decode("utf-8"), object_pairs_hook=config_formats._object,
                          parse_constant=config_formats._invalid_constant)
    if (not isinstance(snapshot, dict) or set(snapshot) != {"format", "created", "name", "profile"}
            or snapshot["format"] != _FORMAT or not portable._safe_name(snapshot["name"], 48)
            or snapshot["created"] != _iso(stamp)):
        raise ValueError(_STALE)
    profile = snapshot["profile"]
    if not isinstance(profile, dict) or profile.get("scope") not in ("personal", "project"):
        raise ValueError(_STALE)
    # Share the exact import allowlist with manual JSON transfer. This also
    # rejects duplicate entries and all command, credential or path fields.
    entries = portable._import(json.dumps(profile, ensure_ascii=False), profile["scope"])
    portable._portable(profile["scope"], entries)
    return snapshot


def _iso(stamp):
    return stamp.isoformat(timespec="microseconds").replace("+00:00", "Z")


def _list(folder, scope):
    snapshots, files = [], {}
    skipped, remaining = 0, _MAX_BYTES
    deadline = time.monotonic() + _MAX_SECONDS
    incomplete = False
    with folder.open(observe=True) as directory:
        if directory is None:
            return snapshots, files, skipped, incomplete
        names = []
        # The filename begins with a UTC version time. Inspect the newest
        # candidates first, without relying on possibly changed cloud mtimes.
        with os.scandir(directory) as entries:
            for index, entry in enumerate(entries):
                if index >= _MAX_ENTRIES or time.monotonic() >= deadline:
                    incomplete = True
                    break
                if _PATTERN.fullmatch(entry.name):
                    names.append(entry.name)
        for index, filename in enumerate(sorted(names, reverse=True)):
            if index >= _MAX_FILES or time.monotonic() >= deadline:
                incomplete = True
                break
            try:
                version = _stamp(directory, filename)
                if version[2] > remaining:
                    incomplete = True
                    break
                remaining -= version[2]
                data = _read(directory, filename, version)
                doc = _decode(filename, data)
            except (OSError, ValueError, RecursionError, OverflowError):
                skipped += 1
                continue
            if doc["profile"]["scope"] != scope:
                continue
            key = secrets.token_hex(16)
            files[key] = (filename, version, hashlib.sha256(data).digest())
            snapshots.append(dict(id=key, name=doc["name"], created=doc["created"],
                                  count=len(doc["profile"]["entries"])))
    return snapshots, files, skipped, incomplete


def _pull(folder, source):
    filename, version, digest = source
    try:
        with folder.open() as directory:
            if directory is None or _stamp(directory, filename) != version:
                raise Conflict(_STALE)
            data = _read(directory, filename, version)
            if hashlib.sha256(data).digest() != digest:
                raise Conflict(_STALE)
            return _decode(filename, data)
    except (OSError, ValueError, RecursionError, OverflowError):
        raise Conflict(_STALE) from None


def _publish(folder, filename, snapshot):
    data = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    if len(data) > _MAX_FILE:
        raise ValueError(_WRITE)
    try:
        with folder.open(create=True) as directory:
            name, fd = _at(directory, filename)
            flags = os.O_WRONLY | os.O_EXCL | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
            with os.fdopen(os.open(name, flags, 0o600, dir_fd=fd), "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
                written = _version(os.fstat(stream.fileno()))
            # Windows may not finalize the last-write timestamp until close.
            version = _stamp(directory, filename)
            if written[:3] != version[:3] or _read(directory, filename, version) != data:
                raise Conflict(_STALE)
    except OSError:
        # Never delete files in a synchronized folder, even on a partial write.
        # An incomplete snapshot fails validation when read.
        raise ValueError(_WRITE) from None


class ProfileSync:
    """One explicitly selected local folder and one pending confirmation per server."""

    def __init__(self, profiles):
        self.profiles = profiles
        self.folder = self._pending = self._state = self._local = self._owner = None
        self._files = {}

    def select(self, folder):
        # The server obtains this value from its native folder picker only.
        self._pending = None
        if folder is None:
            return dict(self._refresh(), canceled=True)
        try:
            candidate = _Folder(folder)
            with candidate.open(observe=True):
                pass
        except (OSError, ValueError):
            raise ValueError(_UNSAFE) from None
        self.folder = candidate
        return self._refresh()

    def _unavailable(self, local, message):
        # A disconnected mount must not trap the UI or leave the previous
        # snapshot handles usable. Keep only the labels needed for recovery.
        self._pending = self._local = self._owner = None
        self._files = {}
        self._state = dict(scope=local["scope"], root=local["root"], context=secrets.token_hex(16),
                           folder=str(self.folder.path), profiles=[], snapshots=[], skipped=0,
                           incomplete=True, review=None, error=message)
        return dict(self._state)

    def _refresh(self):
        self._pending = self._state = None
        self._files = {}
        local = self.profiles.dispatch({})
        self._owner = self.profiles._scope()[2]
        self._local = local["context"]
        snapshots, skipped, incomplete = [], 0, False
        if self.folder:
            try:
                snapshots, self._files, skipped, incomplete = _list(self.folder, local["scope"])
            except Conflict:
                return self._unavailable(local, _STALE)
            except (OSError, ValueError):
                return self._unavailable(local, _READ)
        self._state = dict(scope=local["scope"], root=local["root"], context=secrets.token_hex(16),
                           folder=str(self.folder.path) if self.folder else None,
                           profiles=local["profiles"], snapshots=snapshots, skipped=skipped,
                           incomplete=incomplete, review=None)
        return dict(self._state)

    def _export(self, key):
        data = self.profiles.dispatch(dict(action="export", context=self._local, id=key))
        return json.loads(data["text"])

    def _preview(self, direction, key):
        self._pending = None
        if direction == "publish":
            source = next((p for p in self._state["profiles"] if p["id"] == key), None)
            if not source:
                raise Conflict(_STALE)
            with self.folder.open():
                pass
            stamp = datetime.now(timezone.utc)
            filename = "profile-" + stamp.strftime(_DATE) + "-" + secrets.token_hex(16) + ".json"
            doc = dict(format=_FORMAT, created=_iso(stamp), name=source["name"], profile=self._export(key))
        elif direction == "pull" and key in self._files:
            filename = None
            doc = _pull(self.folder, self._files[key])
        else:
            raise ValueError(_BAD)
        self._state["context"] = secrets.token_hex(16)
        token = secrets.token_hex(16)
        self._pending = (token, direction, key, filename, doc)
        entries = doc["profile"]["entries"]
        review = dict(key=token, direction=direction, name=doc["name"], created=doc["created"],
                      count=len(entries), entries=entries)
        return dict(self._state, review=review)

    def _confirm(self, payload):
        if not self._pending or payload.get("key") != self._pending[0]:
            raise Conflict(_STALE)
        _, direction, key, filename, doc = self._pending
        required = {"action", "context", "key"}
        if direction == "pull":
            required.add("name")
        if set(payload) != required:
            raise ValueError(_BAD)
        if direction == "publish":
            if self._export(key) != doc["profile"]:
                raise Conflict(_STALE)
            self._pending = None
            _publish(self.folder, filename, doc)
        else:
            if _pull(self.folder, self._files[key]) != doc:
                raise Conflict(_STALE)
            # Local import validates again and only creates a new named profile.
            self.profiles.dispatch(dict(action="import", context=self._local, name=payload["name"],
                                        text=json.dumps(doc["profile"], ensure_ascii=False)))
        # The transfer is already committed. A second read can fail, e.g. if
        # removable storage disappears. Do not invite a duplicate transfer.
        previous = self._state
        try:
            return self._refresh()
        except (OSError, ValueError):
            return self._unavailable(previous, _RELOAD)

    def dispatch(self, payload):
        if not isinstance(payload, dict) or not all(isinstance(v, str) for v in payload.values()):
            raise ValueError(_BAD)
        if not payload:
            return self._refresh()
        if not self._state or self._state["context"] != payload.get("context"):
            raise Conflict(_STALE)
        action = payload.get("action")
        if action == "disconnect" and set(payload) == {"action", "context"}:
            self.folder = None
            return self._refresh()
        if action == "cancel" and set(payload) == {"action", "context", "key"}:
            if not self._pending or payload["key"] != self._pending[0]:
                raise Conflict(_STALE)
            self._pending = None
            self._state["context"] = secrets.token_hex(16)
            return dict(self._state)
        if self._state.get("error"):
            raise Conflict(_STALE)
        if not self.folder:
            raise ValueError(_PICK)
        if self._owner != self.profiles._scope()[2]:
            raise Conflict(_STALE)
        try:
            if action == "preview" and set(payload) == {"action", "context", "direction", "id"}:
                return self._preview(payload["direction"], payload["id"])
            if action == "confirm":
                return self._confirm(payload)
        except OSError:
            raise ValueError(_READ) from None
        raise ValueError(_BAD)
