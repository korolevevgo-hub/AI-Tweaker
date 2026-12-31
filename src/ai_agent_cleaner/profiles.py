"""Private switch snapshots. Imported metadata is never a path or an executable action."""

import hashlib
import json
import os
import re
import secrets
from pathlib import PurePosixPath

from . import config_formats, private_store, rules
from .workspace import PERSONAL, Conflict, _root


_FILE = "profiles.json"
_FORMAT = "ai-tweaker/profile-v1"
_MAX_PROFILES = 48
_MAX_ENTRIES = 512
_MAX_PORTABLE = 256 * 1024
_INVALID = "Invalid profile or wrong scope."
_CHANGED = "The profile or workspace changed. Refresh and review again."
_STORAGE = "Could not access local profiles. Check the storage folder."
_TOO_LARGE = "This profile exceeds the local limits."
_NAME = "Use a unique profile name with 1 to 48 characters."
_UNSUPPORTED = "Unsupported profile action."
_FIELDS = ("kind", "agent", "source", "name")
_SCHEMAS = {
    "save": {"name"}, "import": {"name", "text"}, "delete": {"id"},
    "review": {"id"}, "apply": {"key"}, "export": {"id"},
}
_SETTINGS = {
    config_formats.CODEX: ("Codex", ("mcp", "extensions")),
    config_formats.GEMINI: ("Gemini CLI", ("mcp",)),
    **dict.fromkeys(config_formats.ANTIGRAVITY_CONFIGS, (config_formats.ANTIGRAVITY_NAME, ("mcp",))),
    **dict.fromkeys(config_formats.CLAUDE, ("Claude Code", ("extensions",))),
}
_SECRET = re.compile(r"(?:^|[ .@])(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA|AIza|eyJ|bearer )"
                     r"|[a-zA-Z0-9_+-]{40,}", re.I)


def _safe_name(value, limit, plugin=False):
    if (not isinstance(value, str) or not 1 <= len(value) <= limit or value.strip() != value
            or value in {".", ".."} or _SECRET.search(value)):
        return False
    if plugin and (value.count("@") != 1 or not all(value.split("@"))):
        return False
    punctuation = " _.-+()" + ("@" if plugin else "")
    return all(c.isalnum() or c in punctuation for c in value)


def _key(entry):
    return tuple(entry[field] for field in _FIELDS)


def _valid_entry(entry, scope):
    if (not isinstance(entry, dict) or set(entry) != {*_FIELDS, "enabled"}
            or type(entry["enabled"]) is not bool
            or not all(isinstance(entry[field], str) for field in _FIELDS)):
        return False
    kind, agent, source, name = _key(entry)
    if not _safe_name(name, 160, plugin=kind == "extensions"):
        return False
    if kind == "rules":
        # A rule has the same logical source while paused. Only Workspace
        # constructs the real path or performs an exclusive rename.
        path = PurePosixPath(source)
        return (scope == "project" and path.as_posix() == source and path.name == name
                and rules._agent(path.parent.as_posix(), name) == agent)
    if source not in (PERSONAL if scope == "personal" else config_formats.CONFIGS):
        return False
    owner, kinds = _SETTINGS.get(source, (None, ()))
    return agent == owner and kind in kinds


def _validate_entries(entries, scope):
    if not isinstance(entries, list) or not entries or len(entries) > _MAX_ENTRIES:
        raise ValueError(_INVALID)
    seen = set()
    for entry in entries:
        if not _valid_entry(entry, scope) or _key(entry) in seen:
            raise ValueError(_INVALID)
        seen.add(_key(entry))


def _portable(scope, entries):
    text = json.dumps(dict(format=_FORMAT, scope=scope, entries=entries), ensure_ascii=False, indent=2)
    if len(text.encode("utf-8")) > _MAX_PORTABLE:
        raise ValueError(_TOO_LARGE)
    return text


def _import(text, scope):
    try:
        if len(text.encode("utf-8")) > _MAX_PORTABLE:
            raise ValueError
        data = json.loads(text, object_pairs_hook=config_formats._object, parse_constant=config_formats._invalid_constant)
        if (not isinstance(data, dict) or set(data) != {"format", "scope", "entries"}
                or data["format"] != _FORMAT or data["scope"] != scope):
            raise ValueError
        _validate_entries(data["entries"], scope)
        return data["entries"]
    except (ValueError, RecursionError, OverflowError):
        raise ValueError(_INVALID) from None


def _load(home):
    try:
        rows = private_store.load(home, _FILE)
        if rows is None:
            return None
        if not isinstance(rows, list) or len(rows) > _MAX_PROFILES:
            raise ValueError
        ids, names = set(), set()
        for row in rows:
            if (not isinstance(row, dict) or set(row) != {"id", "owner", "scope", "name", "entries"}
                    or not _safe_name(row["name"], 48) or row["scope"] not in ("personal", "project")
                    or not isinstance(row["owner"], str) or not re.fullmatch("[a-f0-9]{64}", row["owner"])
                    or not isinstance(row["id"], str) or not re.fullmatch("[a-f0-9]{32}", row["id"])
                    or row["id"] in ids or (row["owner"], row["name"].casefold()) in names):
                raise ValueError
            _validate_entries(row["entries"], row["scope"])
            ids.add(row["id"])
            names.add((row["owner"], row["name"].casefold()))
        return rows
    except (OSError, ValueError, RecursionError, OverflowError):
        raise ValueError(_STORAGE) from None


def _save(home, rows, previous):
    if len(rows) > _MAX_PROFILES or len(json.dumps(rows)) + 128 > 1024 * 1024:
        raise ValueError(_TOO_LARGE)
    try:
        private_store.save(home, _FILE, rows, previous)
    except (OSError, ValueError):
        raise ValueError(_STORAGE) from None


def _owner(scope, root):
    # Bind local profiles to one original directory, even when a different
    # directory is later placed at the same path. Never export this digest.
    info = root.lstat()
    identity = (scope, os.path.normcase(str(root)), info.st_dev, info.st_ino)
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def _switches(view):
    found = {}
    skipped = len(view["warnings"])
    for item in view["items"]:
        if not item["id"] or type(item["enabled"]) is not bool:
            continue
        entry = {field: item[field] for field in (*_FIELDS, "enabled")}
        if entry["kind"] == "rules":
            entry["source"] = entry["source"].removesuffix(rules.SUFFIX)
        if not _valid_entry(entry, view["scope"]):
            skipped += 1
            continue
        found[_key(entry)] = (entry, item)
    return found, skipped


class Profiles:
    """One local server's pending preview. The server serializes all operations."""

    def __init__(self, home, workspace):
        self.home = home
        self.workspace = workspace
        self._context = self._owner = self._revision = self._selected = None
        self._actions = {}

    def _scope(self):
        if not self.workspace.current:
            raise ValueError("Open Personal settings or a project first.")
        scope, current = self.workspace.current
        value = str(current) if scope == "project" else None
        try:
            root = _root(self.home, scope, value)
            return scope, value, _owner(scope, root)
        except (ValueError, OSError):
            raise Conflict(_CHANGED) from None

    def _review(self, selected, stored, found):
        if selected == "safe":
            entries = [dict(entry, enabled=False) for entry, _ in found.values() if entry["kind"] != "rules"]
        else:
            entries = stored[selected]["entries"]
        if len(entries) > _MAX_ENTRIES:
            raise ValueError(_TOO_LARGE)
        changes, missing, same = [], [], 0
        for target in entries:
            pair = found.get(_key(target))
            if pair is None:
                missing.append(target)
                continue
            _, current = pair
            if current["enabled"] == target["enabled"]:
                same += 1
                continue
            # The browser only gets this single-use handle. The actual action
            # and target file come exclusively from a fresh workspace inspection.
            key = secrets.token_hex(16)
            self._actions[key] = current["id"]
            changes.append(dict(target, key=key, current=current["enabled"], source=current["source"]))
        return dict(id=selected, changes=changes, missing=missing, same=same)

    def dispatch(self, payload):
        if not isinstance(payload, dict):
            raise ValueError(_UNSUPPORTED)
        action = payload.get("action")
        if payload and (not isinstance(action, str) or action not in _SCHEMAS
                        or set(payload) != _SCHEMAS[action] | {"action", "context"}
                        or not all(isinstance(v, str) for v in payload.values())):
            raise ValueError(_UNSUPPORTED)
        scope, value, owner = self._scope()
        previous = _load(self.home)
        if payload and (payload["context"] != self._context or owner != self._owner or previous != self._revision):
            raise Conflict(_CHANGED)
        rows = list(previous or [])
        stored = {r["id"]: r for r in rows if r["scope"] == scope and r["owner"] == owner}
        selected = payload.get("id")
        if selected is not None and selected not in stored and not (selected == "safe" and action == "review"):
            raise Conflict(_CHANGED)
        if action == "export":
            return {"text": _portable(scope, stored[selected]["entries"])}
        if action in ("save", "import"):
            name = payload["name"]
            if not _safe_name(name, 48) or any(row["name"].casefold() == name.casefold() for row in stored.values()):
                raise ValueError(_NAME)
            if action == "import":
                entries = _import(payload["text"], scope)
        if action == "apply":
            key = self._actions.get(payload["key"])
            if not key:
                raise Conflict(_CHANGED)
            selected = self._selected
            self._actions.clear()
            self.workspace.apply(key)
        view = self.workspace.inspect(scope, value)
        if self._scope()[2] != owner:
            raise Conflict(_CHANGED)
        found, skipped = _switches(view)
        if action in ("save", "import"):
            if action == "save":
                entries = [entry for entry, _ in found.values()]
            if not entries:
                raise ValueError("There are no editable settings to save.")
            if len(entries) > _MAX_ENTRIES:
                raise ValueError(_TOO_LARGE)
            _portable(scope, entries)
            selected = secrets.token_hex(16)
            row = dict(id=selected, owner=owner, scope=scope, name=name, entries=entries)
            rows.append(row)
            stored[selected] = row
            _save(self.home, rows, previous)
        elif action == "delete":
            rows.remove(stored.pop(selected))
            selected = None
            _save(self.home, rows, previous)
        self._actions.clear()
        review = self._review(selected, stored, found) if selected else None
        self._context = secrets.token_hex(16)
        self._owner = owner
        self._revision = rows if rows or action == "delete" else previous
        self._selected = selected
        profiles = [dict(id=row["id"], name=row["name"], count=len(row["entries"])) for row in stored.values()]
        return dict(scope=scope, root=view["root"], context=self._context, profiles=profiles, count=len(found),
                    skipped=skipped, undo=view["undo"], review=review, **self.workspace.recovery_notice())
