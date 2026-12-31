"""Read-only, offline checks of MCP declarations in one validated workspace.

The configuration score starts at 100 and subtracts 25 per high-risk finding
and 10 per warning, down to zero. Informational comparisons are not deductions.
A score requires at least one entry and complete coverage of the files present.
This is a checklist, not proof of effective permissions or server availability.
"""

import json
import os
import stat
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qsl, urlsplit

import tomlkit

from . import config_formats as formats
from .security_audit import _remote_http
from .workspace import PERSONAL, _read, _root


_MAX_ENTRIES = 256
_MAX_ROWS = 64
_QWEN = ".qwen/settings.json"
_GIGACODE = ".gigacode/settings.json"
_CLI_CONFIGS = (_QWEN, _GIGACODE)
_LEVELS = {
    "unreadable": "incomplete", "invalid": "incomplete", "limit": "incomplete",
    "transport": "incomplete", "command": "incomplete", "address": "incomplete",
    "credentials": "high", "trusted": "high", "approval": "high", "writable": "high",
    "http": "warning", "duplicate": "info", "conflict": "info",
}
# Keep the most serious findings visible even if malformed declarations fill
# the row budget. The summary always includes the full incomplete count.
_COST = {"high": 25, "incomplete": 0, "warning": 10, "info": 0}
_SECRET_PARAMS = {"access_token", "api_key", "apikey", "key", "secret", "token", "password", "client_secret"}


def _load(source, data):
    text = data.decode("utf-8-sig")
    if source == formats.CODEX:
        config = tomlkit.loads(text).unwrap()
    else:
        config = json.loads(text, object_pairs_hook=formats._object, parse_constant=formats._invalid_constant)
    if not isinstance(config, dict):
        raise ValueError
    if source in formats.CLAUDE:
        # Claude settings control approvals. Project definitions live in .mcp.json.
        return {}, formats._boolean(config.get("enableAllProjectMcpServers", False))
    key = "mcp_servers" if source == formats.CODEX else formats.READ_ONLY.get(source, (None, "mcpServers"))[1]
    return formats._table(config, key), False


def _transport(source, server, flag):
    """Compare only destinations in memory. Never resolve a host, executable or variable."""
    antigravity = source in formats.ANTIGRAVITY_CONFIGS
    try:
        if antigravity:
            if formats.antigravity_plugin_override(server):
                return None  # The endpoint belongs to the plugin, outside the selected config.
            formats.antigravity_enabled(server)
        else:
            keys = ("command", "url", "httpUrl") if source in (formats.GEMINI, *_CLI_CONFIGS) else ("command", "url")
            if ("httpUrl" not in keys and "httpUrl" in server) or not formats._transport(server, keys):
                raise ValueError
        if source == formats.CODEX:
            formats._boolean(server.get("enabled", True))
        if source in (formats.GEMINI, _GIGACODE) and formats._boolean(server.get("trust", False)):
            flag("trusted")
        if not antigravity and "type" in server:
            expected = ("stdio",) if "command" in server else ("http", "sse", "streamable-http")
            if server["type"] not in expected:
                raise ValueError
    except ValueError:
        flag("transport")
        return None

    if "command" in server:
        args = server.get("args", [])
        if (not server["command"].isprintable() or not isinstance(args, list)
                or not all(isinstance(arg, str) and "\x00" not in arg for arg in args)):
            flag("command")
            return None
        return "stdio", server["command"], tuple(args)

    url = server.get("url", server.get("serverUrl" if antigravity else "httpUrl"))
    try:
        if not url.isprintable() or any(char.isspace() or char == "\\" for char in url):
            raise ValueError
        address = urlsplit(url)
        if (address.scheme not in ("http", "https") or not address.hostname
                or any(char in address.hostname for char in "{}$%") or address.port == 0
                or address.netloc.endswith(":")):
            raise ValueError
        params = parse_qsl(address.query, max_num_fields=256)
        if address.username is not None or any(key.casefold().replace("-", "_") in _SECRET_PARAMS for key, _ in params):
            flag("credentials")
        if _remote_http(url):
            flag("http")
        return "url", url
    except ValueError:
        flag("address")
        return None


def diagnose(home: Path, project: Optional[Path] = None, *, include_cli: bool = False) -> dict:
    """Return fixed paths, one-based positions, codes and counts only."""
    scope = "personal" if project is None else "project"
    root = _root(home, scope, None if project is None else str(project))
    files, findings = [], []
    names, destinations = {}, {}
    entries = 0

    def report(code, source, index=None, other=None):
        findings.append(dict(code=code, level=_LEVELS[code], source=source, index=index, other=other))

    sources = PERSONAL if project is None else formats.CONFIGS
    if project is None and include_cli:
        sources += _CLI_CONFIGS
    for source in sources:
        try:
            data, (version, _) = _read(root / source)
        except FileNotFoundError:
            continue
        except (ValueError, OSError):
            report("unreadable", source)
            continue
        try:
            servers, approve_all = _load(source, data)
        except Exception:
            # TOML and JSON exceptions may contain credentials or whole input lines.
            report("invalid", source)
            continue
        if len(servers) + entries > _MAX_ENTRIES:
            report("limit", source)
            continue
        files.append(source)
        if approve_all:
            report("approval", source)
        if os.name == "posix" and version[-1] & stat.S_IWOTH and (servers or source in formats.CLAUDE):
            report("writable", source)
        for index, (name, server) in enumerate(servers.items(), 1):
            entries += 1
            if (not isinstance(name, str) or not name or len(name) > 160 or not name.isprintable()
                    or name.strip() != name or not isinstance(server, dict)):
                report("invalid", source, index)
                continue
            target = _transport(source, server, lambda code: report(code, source, index))
            if target is None:
                continue
            position = dict(source=source, index=index)
            if name in names and names[name][0] != target:
                report("conflict", source, index, names[name][1])
            if target in destinations:
                report("duplicate", source, index, destinations[target])
            names.setdefault(name, (target, position))
            destinations.setdefault(target, position)

    counts = dict.fromkeys(_COST, 0)
    for row in findings:
        counts[row["level"]] += 1
    score = None
    if entries and not counts["incomplete"]:
        score = max(0, 100 - sum(_COST[level] * count for level, count in counts.items()))
    order = {level: index for index, level in enumerate(_COST)}
    findings.sort(key=lambda row: order[row["level"]])
    return dict(scope=scope, files=files, entries=entries, score=score, counts=counts,
                findings=findings[:_MAX_ROWS], omitted=max(0, len(findings) - _MAX_ROWS))
