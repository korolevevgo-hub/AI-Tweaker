"""Project config adapters. Return only display metadata, never server definitions."""

import codecs
import json
from dataclasses import dataclass
from typing import Optional

import tomlkit


CODEX = ".codex/config.toml"
CLAUDE = (".claude/settings.json", ".claude/settings.local.json")
GEMINI = ".gemini/settings.json"
READ_ONLY = {
    ".cursor/mcp.json": ("Cursor", "mcpServers"),
    ".vscode/mcp.json": ("VS Code", "servers"),
    ".mcp.json": ("Claude Code / Copilot", "mcpServers"),
}
CONFIGS = (CODEX, *CLAUDE, GEMINI, *READ_ONLY)


@dataclass(frozen=True)
class Entry:
    kind: str
    agent: str
    name: str
    enabled: Optional[bool]
    hint: str


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate key.")
    return result


def _invalid_constant(_):
    raise ValueError("Invalid JSON number.")


def _table(data, key):
    value = data.get(key, {})
    if not isinstance(value, dict):
        raise ValueError("Expected an object.")
    return value


def _named(data, key, *, plugins=False):
    for name, value in _table(data, key).items():
        if not name or len(name) > 160 or not name.isprintable() or name.strip() != name:
            raise ValueError("Invalid entry name.")
        if plugins and (name.count("@") != 1 or not all(name.split("@"))):
            raise ValueError("Expected a plugin and marketplace.")
        if not isinstance(value, dict) and key != "enabledPlugins":
            raise ValueError("Expected a server or plugin table.")
        yield name, value


def _boolean(value):
    if type(value) is not bool:
        raise ValueError("Expected a Boolean.")
    return value


def _transport(server, keys):
    values = [server[key] for key in keys if key in server]
    if not values:
        return False
    if len(values) != 1 or not isinstance(values[0], str) or not values[0].strip():
        raise ValueError("Invalid or ambiguous server transport.")
    return True


def _entries(source, config):
    if source == CODEX:
        for name, server in _named(config, "mcp_servers"):
            if not _transport(server, ("command", "url")) and "enabled" not in server:
                continue
            enabled = _boolean(server.get("enabled", True))
            yield Entry("mcp", "Codex", name, enabled, "Sets enabled for this MCP server.")
        for name, plugin in _named(config, "plugins", plugins=True):
            if "enabled" in plugin:
                enabled = _boolean(plugin["enabled"])
                yield Entry("extensions", "Codex", name, enabled, "Sets enabled for this plugin.")
    elif source in CLAUDE:
        hint = "Updates enabledPlugins in this file."
        for name, enabled in _named(config, "enabledPlugins", plugins=True):
            yield Entry("extensions", "Claude Code", name, _boolean(enabled), hint)
    elif source == GEMINI:
        mcp = _table(config, "mcp")
        for key in ("excluded", "allowed"):
            names = mcp.get(key, [])
            if (not isinstance(names, list) or not all(isinstance(s, str) for s in names)
                    or len(set(names)) != len(names)):
                raise ValueError("Expected unique server names.")
        excluded = set(mcp.get("excluded", []))
        allowed = set(mcp.get("allowed", []))
        for name, server in _named(config, "mcpServers"):
            if not _transport(server, ("command", "url", "httpUrl")):
                raise ValueError("Missing server transport.")
            enabled = name not in excluded
            hint = "Not excluded in this file." if enabled else "Excluded in this file."
            if "allowed" in mcp and name not in allowed:
                hint += " Also absent from mcp.allowed."
            yield Entry("mcp", "Gemini CLI", name, enabled, hint + " Restart Gemini CLI after changes.")
    else:
        agent, key = READ_ONLY[source]
        for name, _ in _named(config, key):
            yield Entry("mcp", agent, name, None, "Manage this server in the client.")


def parse(source: str, data: bytes) -> list[Entry]:
    try:
        if source not in CONFIGS:
            raise ValueError("Unknown format.")
        text = data.decode("utf-8-sig")
        if source == CODEX:
            config = tomlkit.loads(text).unwrap()
        else:
            config = json.loads(text, object_pairs_hook=_object, parse_constant=_invalid_constant)
        if not isinstance(config, dict):
            raise ValueError("Expected an object.")
        return list(_entries(source, config))
    except Exception:
        # Parser diagnostics can include raw lines from a config containing tokens.
        raise ValueError("Invalid or unsupported configuration. Check the file format and keys.") from None


def _json_edit(text, path, value):
    """Find a validated JSON member by path, preserving unrelated bytes and number precision."""
    decode = json.JSONDecoder().raw_decode

    def skip(index):
        while text[index] in " \t\r\n":
            index += 1
        return index

    start = skip(0)
    for depth, key in enumerate(path):
        index = skip(start + 1)
        while text[index] != "}":
            name, after_name = decode(text, index)
            begin = skip(skip(after_name) + 1)
            _, end = decode(text, begin)
            if name == key:
                start = begin
                break
            index = skip(end)
            if text[index] == ",":
                index = skip(index + 1)
        else:
            # Only Gemini's optional mcp.excluded path may need creating.
            for missing in reversed(path[depth:]):
                value = {missing: value}
            insert = json.dumps(value)[1:-1]
            comma = "" if text[skip(start + 1)] == "}" else ","
            return text[:start + 1] + insert + comma + text[start + 1:]
    return text[:start] + json.dumps(value) + text[end:]


def toggle(source: str, data: bytes, entry: Entry) -> bytes:
    if entry.enabled is None or entry not in parse(source, data):
        raise ValueError("Read-only or outdated entry. Inspect the project again.")
    text = data.decode("utf-8-sig")
    try:
        if source == CODEX:
            document = tomlkit.loads(text)
            section = "mcp_servers" if entry.kind == "mcp" else "plugins"
            expected = document.unwrap()
            expected[section][entry.name]["enabled"] = not entry.enabled
            document[section][entry.name]["enabled"] = not entry.enabled
            updated = tomlkit.dumps(document)
            if "\r\n" in text and "\n" not in text.replace("\r\n", ""):
                updated = updated.replace("\r\n", "\n").replace("\n", "\r\n")
            if tomlkit.loads(updated).unwrap() != expected:
                raise ValueError("Unexpected change in TOML content.")
        elif source in CLAUDE:
            updated = _json_edit(text, ("enabledPlugins", entry.name), not entry.enabled)
        elif source == GEMINI:
            excluded = json.loads(text).get("mcp", {}).get("excluded", [])
            if entry.enabled:
                excluded.append(entry.name)
            else:
                excluded.remove(entry.name)
            updated = _json_edit(text, ("mcp", "excluded"), excluded)
        else:
            raise ValueError("Read-only configuration.")
        encoding = "utf-8-sig" if data.startswith(codecs.BOM_UTF8) else "utf-8"
        result = updated.encode(encoding)
        if not any(e.kind == entry.kind and e.name == entry.name and e.enabled is not entry.enabled
                   for e in parse(source, result)):
            raise ValueError("Change failed validation.")
        return result
    except Exception:
        raise ValueError("Could not safely update the configuration.") from None
