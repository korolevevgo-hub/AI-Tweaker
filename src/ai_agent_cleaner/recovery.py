"""Opt-in encrypted local undo history. No renderer-supplied file or backup paths."""

import base64
import hashlib
import json
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import PurePosixPath

from Cryptodome.Cipher import AES

from . import config_formats, new_file, private_store, rules
from .permissions import AGENTS as PERMISSION_AGENTS
from .profiles import _owner
from .workspace import MAX_BYTES, PERSONAL, Conflict, _read, _replace, _root


_HISTORY = "recovery.json"
_PERMISSION_SOURCES = tuple(source for _, source, _ in PERMISSION_AGENTS.values())
_KEY = "recovery-key.json"
_FORMAT = b"ai-tweaker/recovery/v1"
_LIMIT = 20
_MAX_PLAIN = 3 * MAX_BYTES - 1024  # Leave room for the tag, nonce and JSON wrapper.
_STORAGE = "Cannot access local recovery history."
_CHANGED = "Cannot safely restore this change. Refresh and check the file."
_FAILURES = (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError)
_SCHEMAS = {"list": set(), "clear": set(), "configure": {"enabled"}, "restore": {"key"}}


def _encode(data):
    return base64.b64encode(data).decode("ascii")


def _decode(text):
    return base64.b64decode(text, validate=True)


def _key(home, *, create=False):
    # The key protects a copied history file, not an attacker with access to
    # the user's entire profile. Keep both files out of project and sync data.
    secret = private_store.load(home, _KEY)
    try:
        key = _decode(secret)
        if len(key) == 32:
            return key
    except (ValueError, TypeError):
        pass
    if not create:
        raise ValueError(_STORAGE)
    # A damaged key can be replaced only after the old history was disabled.
    key = secrets.token_bytes(32)
    private_store.save(home, _KEY, _encode(key), secret)
    return key


def _valid_row(row):
    """Check the decrypted schema before exposing even display metadata."""
    kinds = {"permissions": ("restrict",), "mcp": ("add", "enable", "disable"),
             "extensions": ("add", "enable", "disable"), "rules": ("add", "enable", "disable")}
    if not isinstance(row, dict) or type(row.get("created")) is not bool:
        return False
    created, source, kind = row["created"], row["source"], row["kind"]
    expected = {"owner", "source", "kind", "action", "created", "time", "before", "after", "original"}
    if created:
        expected.update(("digest", "parents"))
    if (set(row) != expected or row["action"] not in kinds.get(kind, ()) or not isinstance(source, str)
            or not all(re.fullmatch(r"[0-9a-f]{64}", row[field])
                       for field in ("owner", "after", "digest" if created else "before"))
            or not datetime.fromisoformat(row["time"]).tzinfo):
        return False
    if kind == "rules":
        path = PurePosixPath(source)
        if (path.as_posix() != source or not rules._agent(path.parent.as_posix(), _logical(path.name))
                or any(new_file._invalid_part(part) for part in path.parts)):
            return False
    elif kind == "permissions":
        if source not in _PERMISSION_SOURCES:
            return False
    elif source not in (*PERSONAL, *config_formats.CONFIGS):
        return False
    if created:
        return (row["action"] == "add" and row["original"] is None and row["before"] is None
                and isinstance(row["parents"], list) and len(row["parents"]) == len(source.split("/")))
    if kind == "rules":
        return row["action"] != "add" and row["original"] is None
    return isinstance(row["original"], str) and len(_decode(row["original"])) <= MAX_BYTES


def _load(home, previous):
    if previous is None or previous == "off":
        return None, []
    key = _key(home)
    data = _decode(previous)
    if len(data) < 28:
        raise ValueError(_STORAGE)
    cipher = AES.new(key, AES.MODE_GCM, nonce=data[:12])
    cipher.update(_FORMAT)
    rows = json.loads(cipher.decrypt_and_verify(data[12:-16], data[-16:]))
    if not isinstance(rows, list) or len(rows) > _LIMIT or not all(_valid_row(row) for row in rows):
        raise ValueError(_STORAGE)
    return key, rows


def _save(home, previous, key, rows):
    if _key(home) != key:
        raise ValueError(_STORAGE)
    rows = rows[:_LIMIT]
    while True:
        plain = json.dumps(rows, separators=(",", ":")).encode()
        if len(plain) <= _MAX_PLAIN:
            break
        if len(rows) == 1:
            raise ValueError(_STORAGE)
        rows.pop()
    nonce = secrets.token_bytes(12)
    cipher = AES.new(key, AES.MODE_GCM, nonce=nonce)
    cipher.update(_FORMAT)
    ciphertext, tag = cipher.encrypt_and_digest(plain)
    encrypted = nonce + ciphertext + tag
    private_store.save(home, _HISTORY, _encode(encrypted), previous)


def _stamp(kind, version):
    if version is None:
        return None
    if kind == "rules":
        # Renaming does not read instruction contents. An added rule also
        # requires a matching content digest before it can be removed.
        info = version[0][:5] if len(version) == 2 else version
        fields = info[:4] if os.name == "nt" else info
    else:
        fields = (version[0], version[1].hex())
    return hashlib.sha256(json.dumps(fields).encode()).hexdigest()


def _logical(source):
    return source.removesuffix(rules.SUFFIX)


def _consume(rows, owner, source, before, after):
    """Once a step is undone, rebind only its exact predecessor to the new inode."""
    for index, row in enumerate(rows):
        if row["owner"] == owner and _logical(row["source"]) == _logical(source):
            if row["after"] != before:
                return False
            rows.pop(index)
            if after is not None:
                for prior in rows[index:]:
                    if prior["owner"] == owner and _logical(prior["source"]) == _logical(source):
                        if prior["after"] == row["before"]:
                            prior["after"] = after
                        break
            return True
    return False


def _guard(root, path, is_rule):
    parents = [root]
    for part in path.relative_to(root).parts[:-1]:
        parents.append(parents[-1] / part)
    identities = tuple((folder, new_file._identity(folder.lstat())) for folder in parents)
    return new_file.Guard(path, identities, rules.SUFFIX if is_rule else "")


def _target(scope, root, row, discovered):
    """Resolve only known files in the selected scope. Never join a stored user path."""
    source, kind = row["source"], row["kind"]
    if kind == "rules":
        rule = discovered.get(source) if scope == "project" else None
        if rule is None or _stamp(kind, rule._snapshot) != row["after"]:
            raise Conflict(_CHANGED)
        if not row["created"]:
            return rule, None
        path = root / rule.source
    else:
        allowed = PERSONAL if scope == "personal" else config_formats.CONFIGS
        if kind == "permissions":
            allowed = _PERMISSION_SOURCES if scope == "personal" else ()
        known = next((name for name in allowed if name == source), None)
        if not known or kind not in ("permissions", "mcp", "extensions"):
            raise Conflict(_CHANGED)
        path = root / known
    _, version = _read(path)
    if _stamp(kind, version) != row["after"]:
        raise Conflict(_CHANGED)
    if row["created"]:
        if row["action"] != "add" or row["digest"] != version[1].hex():
            raise Conflict(_CHANGED)
        guard = _guard(root, path, kind == "rules")
        if [list(pair) for _, pair in guard.parents] != row["parents"]:
            raise Conflict(_CHANGED)
        return new_file.Receipt(guard, version), None
    return path, version


class Recovery:
    """Serialize alongside workspace changes under the local server's operation lock."""

    def __init__(self, home, workspace, permissions, *, logs=None):
        self.home = home
        self.workspace = workspace
        self.permissions = permissions
        self.logs = logs
        self.warning = False
        self._actions = {}
        workspace.recovery = permissions.recovery = self

    def _log(self, event, **fields):
        if self.logs is not None:
            self.logs.record("errors" if event in ("save_failed", "unavailable") else "security",
                             "recovery." + event, **fields)

    def record(self, location, source, kind, action, before, after, original=None):
        """Never report a successful edit as failed because separate history storage failed."""
        self._actions.clear()
        try:
            previous = private_store.load(self.home, _HISTORY)
            key, rows = _load(self.home, previous)
            if key is None:
                self.warning = False
                return
            scope, root = location
            owner = _owner(scope, root)
            start, end = _stamp(kind, before), _stamp(kind, after)
            if action == "restore":
                if not _consume(rows, owner, source, start, end):
                    return
            else:
                row = dict(owner=owner, source=source, kind=kind, action=action, created=before is None,
                           time=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                           before=start, after=end, original=_encode(original) if original is not None else None)
                if before is None:
                    row["digest"] = after[1].hex()
                    guard = _guard(root, root / source, kind == "rules")
                    row["parents"] = [list(pair) for _, pair in guard.parents]
                if not _valid_row(row):
                    raise ValueError(_STORAGE)
                rows.insert(0, row)
            _save(self.home, previous, key, rows)
            self.warning = False
        except _FAILURES:
            self.warning = True
            self._log("save_failed")

    def _location(self, payload):
        scope, root = self.workspace.current or ("personal", self.home)
        if ("scope" in payload and payload["scope"] != scope
                or "expectedRoot" in payload and (scope != "project" or payload["expectedRoot"] != str(root))):
            raise Conflict(_CHANGED)
        try:
            root = _root(self.home, scope, str(root) if scope == "project" else None)
            info = root.lstat()
            if self.workspace.current and (info.st_dev, info.st_ino) != self.workspace.directory_id:
                raise Conflict(_CHANGED)
            return scope, root, _owner(scope, root)
        except _FAILURES:
            raise Conflict(_CHANGED) from None

    def _restore(self, handle, location, previous, key, rows, discovered):
        scope, root, owner = location
        action = self._actions.pop(handle, None)
        self._actions.clear()
        if not action or action[0] != owner or action[1] != hashlib.sha256(previous.encode()).digest():
            raise Conflict(_CHANGED)
        try:
            row = rows[action[2]]
            if row["owner"] != owner:
                raise Conflict(_CHANGED)
            target, version = _target(scope, root, row, discovered)
            if row["created"]:
                target.toggle()
                after = None
            elif row["kind"] == "rules":
                after = target.toggle()._snapshot
            else:
                after = _replace(target, version, _decode(row["original"]))
        except _FAILURES:
            raise Conflict(_CHANGED) from None
        self.workspace.actions.clear()
        self.workspace.add_context = self.workspace.pending_add = None
        self.permissions.actions.clear()
        undo = self.workspace.undo
        if undo and undo[0] == (scope, root) and _logical(undo[1]["source"]) == _logical(row["source"]):
            self.workspace.undo = None
        if scope == "personal":
            for agent, (_, name, _) in PERMISSION_AGENTS.items():
                if row["source"] == name:
                    self.permissions.history.pop(agent, None)
        self._log("restored", scope=scope, kind=row["kind"])
        _consume(rows, owner, row["source"], row["after"], _stamp(row["kind"], after))
        try:
            _save(self.home, previous, key, rows)
            self.warning = False
        except _FAILURES:
            self.warning = True
            self._log("save_failed")

    def _view(self, location, changed):
        scope, root, owner = location
        self._actions.clear()
        result = dict(enabled=False, available=True, scope=scope, limit=_LIMIT, entries=[],
                      changed=changed, warning=self.warning)
        try:
            previous = private_store.load(self.home, _HISTORY)
            result["enabled"] = previous is not None and previous != "off"
            key, rows = _load(self.home, previous)
            if key is None:
                return result
            revision = hashlib.sha256(previous.encode()).digest()
            discovered = self._rules(root, owner, rows)
            seen = set()
            for index, row in enumerate(rows):
                if row["owner"] != owner:
                    continue
                entry = {name: row[name] for name in ("source", "kind", "action", "created", "time")}
                try:
                    name = _logical(row["source"])
                    if name in seen:
                        raise Conflict(_CHANGED)
                    seen.add(name)
                    _target(scope, root, row, discovered)
                except _FAILURES:
                    entry["key"] = None
                else:
                    handle = secrets.token_hex(16)
                    self._actions[handle] = owner, revision, index
                    entry["key"] = handle
                result["entries"].append(entry)
        except _FAILURES:
            self._log("unavailable")
            self._actions.clear()
            result.update(available=False, warning=True, entries=[])
        return result

    @staticmethod
    def _rules(root, owner, rows):
        if any(row["owner"] == owner and row["kind"] == "rules" for row in rows):
            return {rule.source: rule for rule in rules.discover(root)[0]}
        return {}

    def dispatch(self, payload):
        if not isinstance(payload, dict):
            raise ValueError(_STORAGE)
        action = payload.get("action")
        if (not isinstance(action, str) or action not in _SCHEMAS
                or set(payload) - {"scope", "expectedRoot"} != {"action"} | _SCHEMAS[action]
                or action == "configure" and type(payload["enabled"]) is not bool
                or action == "restore" and not isinstance(payload["key"], str)):
            raise ValueError(_STORAGE)
        location = self._location(payload)
        if action == "list":
            return self._view(location, False)
        try:
            previous = private_store.load(self.home, _HISTORY)
            if action == "configure" and not payload["enabled"]:
                if previous is not None and previous != "off":
                    private_store.save(self.home, _HISTORY, "off", previous)
                self.warning = False
                self._log("disabled")
            else:
                key, rows = _load(self.home, previous)
                if action == "configure":
                    if key is None:
                        _save(self.home, previous, _key(self.home, create=True), [])
                    self.warning = False
                    self._log("enabled")
                elif action == "clear":
                    if key is not None:
                        _save(self.home, previous, key, [])
                    self.warning = False
                    self._log("cleared")
                elif key is None:
                    raise Conflict(_CHANGED)
                else:
                    discovered = self._rules(location[1], location[2], rows)
                    self._restore(payload["key"], location, previous, key, rows, discovered)
        except Conflict:
            raise
        except _FAILURES:
            self._log("unavailable")
            raise ValueError(_STORAGE) from None
        return self._view(location, action == "restore")
