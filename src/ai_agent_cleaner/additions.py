"""Plan one local addition. The client cannot choose a path or submit a file to overwrite."""

import ipaddress
import os
import re
import secrets
import stat
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit

from . import config_formats as formats, new_file, rules
from .scanner import windows_reserved
from .workspace import CONFIG_OWNERS, MAX_BYTES, PERSONAL, Conflict, _read, _replace, _root


_INVALID = "Choose a supported entry and location."
_STALE = "The preview expired or the location changed. Refresh and review again."
_EXISTS = "This entry already exists. Choose a different name or file."
_UNSAFE = "Cannot safely edit this file. Check its format, size, links and permissions."
_MCP_NAME = "Use 1–64 letters A–Z, digits, hyphens or underscores for the server name."
_PLUGIN_NAME = "Use plugin@marketplace with letters A–Z, digits, dots, hyphens or underscores."
_URL = "Enter an HTTPS URL without credentials, query or fragment. HTTP is allowed only on loopback."
_COMMAND = "Enter one executable and put each argument on a separate line."
_RULE_NAME = "Choose a short file name without a path, extension or reserved characters."
_RULE_TEXT = "Enter rule text up to 64 KiB without control characters."
_PLUGIN = re.compile(r"[a-zA-Z0-9_-][a-zA-Z0-9._-]{0,63}")
_HOST = re.compile(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?")


def targets(scope):
    """The same allowlist drives both the dialog and request validation."""
    options = []

    def add(kind, agent, source):
        options.append(dict(kind=kind, agent=agent, source=source, named="{name}" in source))

    for source in PERSONAL if scope == "personal" else formats.CONFIGS:
        agent = CONFIG_OWNERS.get(source, "Claude Code / Copilot")
        if source not in formats.CLAUDE:
            add("mcp", agent, source)
        if source == formats.CODEX or source in formats.CLAUDE:
            add("extensions", agent, source)
    if scope == "project":
        for folder, files in rules.FILES.items():
            for name, agent in files.items():
                add("rules", agent, (Path(folder) / name).as_posix())
        for folder, (extension, agent) in rules.RULE_DIRS.items():
            add("rules", agent, folder + "/{name}" + extension)
    return options


def _endpoint(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 2048 or not value.isprintable()
            or re.search(r"[\s\\?#]", value)):
        raise ValueError(_URL)
    try:
        parts = urlsplit(value)
        host = parts.hostname
        if (not host or parts.username is not None or "%" in host or parts.port == 0
                or parts.netloc.endswith(":") or parts.scheme not in ("http", "https")):
            raise ValueError
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            ascii_host = host.encode("idna").decode("ascii")
            if len(ascii_host) > 253 or not all(_HOST.fullmatch(s) for s in ascii_host.split(".")):
                raise ValueError
            loopback = host == "localhost"
        else:
            loopback = address.is_loopback
        if parts.scheme == "http" and not loopback:
            raise ValueError
    except ValueError:
        raise ValueError(_URL) from None
    return {"url": value}


def _stdio(command, args):
    if (not isinstance(command, str) or not 1 <= len(command) <= 1024
            or not command.isprintable() or command.strip() != command
            or any(c in command for c in '"|;&<>$`')
            or (" " in command and not (command.startswith("/") or PureWindowsPath(command).is_absolute()))
            or not isinstance(args, list) or len(args) > 64
            or any(not isinstance(a, str) or not 1 <= len(a) <= 2048 or not a.isprintable() for a in args)):
        raise ValueError(_COMMAND)
    return {"command": command, "args": list(args)}


def _definition(kind, fields):
    name = fields.get("name")
    if kind == "extensions":
        if fields.keys() != {"name", "enabled"} or type(fields["enabled"]) is not bool:
            raise ValueError(_INVALID)
        if (not isinstance(name, str) or name.count("@") != 1
                or not all(_PLUGIN.fullmatch(part) and not part.endswith(".") for part in name.split("@"))):
            raise ValueError(_PLUGIN_NAME)
        return name, {"enabled": fields["enabled"]}
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name):
        raise ValueError(_MCP_NAME)
    if fields.keys() == {"name", "url"}:
        return name, _endpoint(fields["url"])
    if fields.keys() == {"name", "command", "args"}:
        return name, _stdio(fields["command"], fields["args"])
    raise ValueError(_INVALID)


def _rule(target, fields):
    source = target["source"]
    if fields.keys() != ({"name", "text"} if target["named"] else {"text"}):
        raise ValueError(_INVALID)
    if target["named"]:
        name = fields["name"]
        if (not isinstance(name, str) or not 1 <= len(name) <= 64
                or not all(c.isalnum() or c in "-_." for c in name)
                or name[0] == "." or name.endswith(".") or ".." in name
                or name.casefold().endswith((".md", ".mdc"))
                or windows_reserved(name + ".md")):
            raise ValueError(_RULE_NAME)
        source = source.replace("{name}", name)
    text = fields["text"]
    if (not isinstance(text, str) or not text.strip()
            or any(not c.isprintable() and c not in "\r\n\t" for c in text)):
        raise ValueError(_RULE_TEXT)
    data = text.encode("utf-8")
    if len(data) > 65536:
        raise ValueError(_RULE_TEXT)
    return source, data


@dataclass(frozen=True)
class _Restore:
    path: Path
    version: tuple
    original: bytes

    def toggle(self):
        return _replace(self.path, self.version, self.original)


@dataclass(frozen=True)
class _Plan:
    key: str
    source: str
    kind: str
    name: str
    values: object
    version: object
    guard: object


def _checked_root(workspace):
    if workspace.current is None:
        raise Conflict(_STALE)
    scope, root = workspace.current
    try:
        _root(workspace.home, scope, str(root) if scope == "project" else None)
        info = root.lstat()
        if (info.st_dev, info.st_ino) != workspace.directory_id:
            raise Conflict(_STALE)
    except (OSError, ValueError):
        raise Conflict(_STALE) from None
    return root


def _preview(workspace, payload):
    if not workspace.add_context or payload.get("context") != workspace.add_context:
        raise Conflict(_STALE)
    root = _checked_root(workspace)
    workspace.pending_add = None
    kind, source = payload.get("kind"), payload.get("source")
    option = next((t for t in targets(workspace.current[0])
                   if t["kind"] == kind and t["source"] == source), None)
    if not option:
        raise ValueError(_INVALID)
    fields = {k: v for k, v in payload.items() if k not in ("action", "context", "kind", "source")}
    version = guard = None
    if kind == "rules":
        source, values = _rule(option, fields)
        name = Path(source).name
        snippet = values.decode("utf-8")
    else:
        name, values = _definition(kind, fields)
    try:
        if kind == "rules":
            guard = new_file.capture(root, source, sibling_suffix=rules.SUFFIX)
        else:
            try:
                path = root / source
                original, version = _read(path)
            except FileNotFoundError:
                original = None
                guard = new_file.capture(root, source)
            else:
                info = path.lstat()
                if (not info.st_mode & stat.S_IWUSR
                        or (hasattr(os, "geteuid") and info.st_uid != os.geteuid())):
                    raise ValueError(_UNSAFE)
            updated = formats.insert(source, original, kind, name, values)
            if len(updated) > MAX_BYTES:
                raise ValueError(_UNSAFE)
            # Render only the proposed addition, never the existing credentials or adjacent settings.
            snippet = formats.insert(source, None, kind, name, values).decode("utf-8")
    except (formats.DuplicateEntry, FileExistsError):
        raise ValueError(_EXISTS) from None
    except (OSError, ValueError, RecursionError, OverflowError):
        raise ValueError(_UNSAFE) from None
    key = secrets.token_hex(16)
    workspace.pending_add = _Plan(key, source, kind, name, values, version, guard)
    return dict(key=key, source=source, kind=kind, agent=option["agent"], name=name,
                snippet=snippet, created=guard is not None)


def dispatch(workspace, payload):
    """Use only the single-use preview handle at commit time, never a renderer-supplied path."""
    action = payload.get("action")
    if action == "preview":
        return _preview(workspace, payload)
    if action not in ("apply", "cancel") or payload.keys() != {"action", "key"}:
        raise ValueError(_INVALID)
    plan = workspace.pending_add
    if not plan or payload["key"] != plan.key:
        raise Conflict(_STALE)
    workspace.pending_add = None
    if action == "cancel":
        return {"canceled": True}
    root = _checked_root(workspace)
    path = root / plan.source
    try:
        if plan.guard is not None:
            data = (plan.values if plan.kind == "rules" else
                    formats.insert(plan.source, None, plan.kind, plan.name, plan.values))
            inverse = new_file.create(plan.guard, data)
        else:
            original, version = _read(path)
            if version != plan.version:
                raise Conflict(_STALE)
            data = formats.insert(plan.source, original, plan.kind, plan.name, plan.values)
            inverse = _Restore(path, _replace(path, version, data), original)
    except (OSError, ValueError, RecursionError, OverflowError):
        raise Conflict(_STALE) from None
    workspace.actions.clear()
    workspace.add_context = None
    workspace.last_change_kind = plan.kind
    workspace.last_change_action = "add"
    details = dict(id=secrets.token_hex(16), name=plan.name, source=plan.source,
                   kind=plan.kind, added=True, created=plan.guard is not None)
    workspace.undo = workspace.current, details, inverse
    if workspace.recovery:
        workspace.recovery.record(workspace.current, plan.source, plan.kind, "add",
                                  plan.version, inverse.version, None if plan.guard else original)
    return {"changed": True, **workspace.recovery_notice()}
