"""One local scope at a time. Clients receive names and opaque actions only."""

import hashlib
import os
import secrets
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import config_formats, rules
from .scanner import has_link


PERSONAL = (config_formats.CODEX, config_formats.CLAUDE_PERSONAL, config_formats.CLAUDE[0],
            config_formats.GEMINI, config_formats.ANTIGRAVITY, ".cursor/mcp.json")
CONFIG_OWNERS = {
    config_formats.CODEX: "Codex",
    config_formats.CLAUDE_PERSONAL: "Claude Code",
    **dict.fromkeys(config_formats.CLAUDE, "Claude Code"),
    config_formats.GEMINI: "Gemini CLI",
    **dict.fromkeys(config_formats.ANTIGRAVITY_CONFIGS, config_formats.ANTIGRAVITY_NAME),
    ".cursor/mcp.json": "Cursor",
    ".vscode/mcp.json": "VS Code",
}
MAX_BYTES = 1024 * 1024


class Conflict(ValueError):
    """The operation can no longer be performed as reviewed."""


def _version(info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_BYTES:
        raise ValueError("Unsafe file.")
    # Windows exposes different ctime semantics for path and handle queries.
    ctime = 0 if os.name == "nt" else info.st_ctime_ns
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, ctime, info.st_mode)


def _read(path):
    if has_link(path, Path(path.anchor)):
        raise ValueError("Linked configuration.")
    before = _version(path.lstat())
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if _version(os.fstat(stream.fileno())) != before:
            raise ValueError("Changed file.")
        data = stream.read(MAX_BYTES + 1)
        if len(data) != before[2] or _version(os.fstat(stream.fileno())) != before:
            raise ValueError("Changed file.")
    return data, (before, hashlib.sha256(data).digest())


def _replace(path, version, data):
    if len(data) > MAX_BYTES or _read(path)[1] != version:
        raise ValueError("Changed file.")
    info = path.lstat()
    if not info.st_mode & stat.S_IWUSR or (hasattr(os, "geteuid") and info.st_uid != os.geteuid()):
        raise ValueError("Configuration is read-only or belongs to another user.")
    # The temporary file stays private until written and is on the same volume
    # as the original. Optional encrypted history lives outside the project.
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".ai-tweaker-")
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as temp:
            temp.write(data)
            temp.flush()
            if os.name != "nt":
                if os.fstat(fd).st_gid != info.st_gid:
                    os.fchown(fd, -1, info.st_gid)
                os.fchmod(fd, info.st_mode & 0o777)
            os.fsync(temp.fileno())
        if _read(path)[1] != version or _read(temporary)[0] != data:
            raise ValueError("Changed file.")
        if os.name == "nt":
            # Keep the original file's Windows access control list.
            import ctypes
            replace = ctypes.WinDLL("kernel32", use_last_error=True).ReplaceFileW
            if not replace(str(path), str(temporary), None, 0, None, None):
                raise ctypes.WinError(ctypes.get_last_error())
        else:
            os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    actual, stamp = _read(path)
    if actual != data:
        raise ValueError("File changed during save.")
    return stamp


@dataclass(frozen=True)
class Setting:
    path: Path
    version: tuple
    entry: config_formats.Entry
    source: str
    original: Optional[bytes] = None

    def toggle(self):
        if self.original is not None:
            return _replace(self.path, self.version, self.original)
        data, stamp = _read(self.path)
        if stamp != self.version:
            raise ValueError("Changed file.")
        updated = config_formats.toggle(self.source, data, self.entry)
        new_stamp = _replace(self.path, stamp, updated)
        return Setting(self.path, new_stamp, self.entry, self.source, data)


def _root(home, scope, value):
    if scope == "personal" and value is None:
        root = home
    elif scope == "project" and isinstance(value, str) and value.strip():
        root = Path(value)
        if root.parts and root.parts[0] == "~":
            root = home.joinpath(*root.parts[1:])
    else:
        raise ValueError("Choose a project folder or Personal settings.")
    if (not root.is_absolute() or root == Path(root.anchor) or ".." in root.parts
            or root.drive.startswith("\\") or "\0" in str(root)
            or has_link(root, Path(root.anchor)) or not root.is_dir()):
        raise ValueError("Choose an existing local folder using its full path, without links.")
    if scope == "project" and root.samefile(home):
        raise ValueError("Choose a project inside your home folder or switch to Personal.")
    return root


class Workspace:
    def __init__(self, home):
        self.home = home
        self.actions = {}
        self.current = None
        self.add_context = self.pending_add = self.directory_id = None
        self.undo = None
        self.last_change_kind = None
        self.last_change_action = None
        self.recovery = None

    def recovery_notice(self):
        return {"recoveryWarning": True} if self.recovery and self.recovery.warning else {}

    def inspect(self, scope, value=None):
        self.actions.clear()
        self.current = None
        self.add_context = self.pending_add = self.directory_id = None
        root = _root(self.home, scope, value)
        location = root.lstat()
        items, warnings = [], []
        # A valid config with no MCP entries still identifies a client. Shared
        # files alone do not tell us which client owns them.
        agents = {}
        versions = {}
        for source in PERSONAL if scope == "personal" else config_formats.CONFIGS:
            path = root / source
            try:
                data, stamp = _read(path)
                entries = config_formats.parse(source, data)
            except FileNotFoundError:
                continue
            except (ValueError, OSError, RecursionError, OverflowError):
                warnings.append(f"Skipped {source}. Check its format, permissions, size and links.")
                continue
            if source in CONFIG_OWNERS:
                agents[CONFIG_OWNERS[source]] = None
            versions[path] = stamp
            for entry in entries:
                key = None
                if entry.editable:
                    key = secrets.token_hex(16)
                    self.actions[key] = Setting(path, stamp, entry, source)
                items.append(dict(id=key, source=source, name=entry.name, agent=entry.agent,
                                  kind=entry.kind, enabled=entry.enabled, hint=entry.hint))
        if scope == "project":
            found, notes = rules.discover(root)
            warnings.extend(notes)
            for rule in found:
                if rule.agent != "Shared":
                    agents[rule.agent] = None
                key = secrets.token_hex(16)
                self.actions[key] = rule
                target = rule.source + rules.SUFFIX if rule.enabled else rule.source.removesuffix(rules.SUFFIX)
                items.append(dict(id=key, source=rule.source, name=rule.name, agent=rule.agent,
                                  kind="rules", enabled=rule.enabled, target=target,
                                  hint="Renames the file in place. Git will see the change."))
        self.current = (scope, root)
        self.add_context = secrets.token_hex(16)
        self.directory_id = location.st_dev, location.st_ino
        previous = None
        if self.undo and self.undo[0] == self.current:
            _, previous, inverse = self.undo
            if previous.get("added") and previous["kind"] == "rules":
                try:
                    versions[inverse.path] = _read(inverse.path)[1]
                except (ValueError, OSError):
                    self.undo = previous = None
            if (previous and (isinstance(inverse, Setting) or previous.get("added"))
                    and versions.get(inverse.path) != inverse.version):
                # Another editor or the Permissions panel replaced this file.
                self.undo = previous = None
        return dict(scope=scope, root=str(root), items=items, warnings=warnings,
                    agents=list(agents), undo=previous, **self.recovery_notice())

    def apply(self, key, undo=False):
        if not isinstance(key, str) or not key or self.current is None:
            raise Conflict("Select an item from the current view.")
        if undo:
            if not self.undo or self.undo[0] != self.current or self.undo[1]["id"] != key:
                raise Conflict("This change can no longer be undone.")
            action = self.undo[2]
        else:
            action = self.actions.get(key)
            if action is None:
                raise Conflict("Refresh and review the current settings.")
        self.actions.clear()
        self.add_context = self.pending_add = None
        try:
            inverse = action.toggle()
        except (ValueError, OSError, RecursionError, OverflowError):
            if undo:
                self.undo = None
            raise Conflict("Could not safely update the file. Check for changes, links or permissions and refresh.") from None
        if undo:
            if self.recovery:
                if isinstance(action, rules.Rule):
                    self.recovery.record(self.current, action.source, "rules", "restore",
                                         action._snapshot, inverse._snapshot)
                else:
                    details = self.undo[1]
                    self.recovery.record(self.current, details["source"], details["kind"], "restore",
                                         action.version, inverse)
            self.undo = None
            self.last_change_action = "restore"
        else:
            entry = action.entry if isinstance(action, Setting) else action
            self.last_change_kind = entry.kind if isinstance(action, Setting) else "rules"
            self.last_change_action = "disable" if entry.enabled else "enable"
            details = dict(id=secrets.token_hex(16), name=entry.name, source=action.source,
                           kind=self.last_change_kind)
            self.undo = self.current, details, inverse
            if self.recovery:
                if isinstance(action, rules.Rule):
                    self.recovery.record(self.current, inverse.source, "rules", self.last_change_action,
                                         action._snapshot, inverse._snapshot)
                else:
                    self.recovery.record(self.current, action.source, self.last_change_kind, self.last_change_action,
                                         action.version, inverse.version, inverse.original)
        return {"changed": True, **self.recovery_notice()}
