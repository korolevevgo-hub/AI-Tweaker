"""Local configuration adapters. Inventory exposes only display metadata."""

import codecs
import json
from dataclasses import dataclass
from typing import Optional

import tomlkit


CODEX = ".codex/config.toml"
CLAUDE = (".claude/settings.json", ".claude/settings.local.json")
CLAUDE_PERSONAL = ".claude.json"
GEMINI = ".gemini/settings.json"
ANTIGRAVITY = ".gemini/config/mcp_config.json"
ANTIGRAVITY_PROJECT = ".agents/mcp_config.json"
ANTIGRAVITY_CONFIGS = (ANTIGRAVITY, ANTIGRAVITY_PROJECT)
ANTIGRAVITY_NAME = "Google Antigravity"
READ_ONLY = {
    ".cursor/mcp.json": ("Cursor", "mcpServers"),
    ".vscode/mcp.json": ("VS Code", "servers"),
    ".mcp.json": ("Claude Code / Copilot", "mcpServers"),
}
CONFIGS = (CODEX, *CLAUDE, GEMINI, ANTIGRAVITY_PROJECT, *READ_ONLY)
# Personal Claude state can include an unrelated per-project server map. Only
# inspect its top-level declarations, never a project-local .claude.json.
_INVENTORY = {**READ_ONLY, CLAUDE_PERSONAL: ("Claude Code", "mcpServers")}


class DuplicateEntry(ValueError):
    """Insertion would replace or shadow an existing declaration."""


@dataclass(frozen=True)
class Entry:
    kind: str
    agent: str
    name: str
    enabled: Optional[bool]
    hint: str
    client_managed: bool = False

    @property
    def editable(self):
        return self.enabled is not None and not self.client_managed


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


def antigravity_plugin_override(server):
    # agy mcp disable writes a flag without copying a plugin's transport into
    # the user's file. The client removes the entire override when re-enabling.
    return server.keys() == {"disabled"} and server["disabled"] is True


def antigravity_enabled(server):
    """Validate an explicit server in mcp_config.json and read its own switch."""
    if antigravity_plugin_override(server):
        return False
    # Antigravity accepts url as a serverUrl alias. Gemini's httpUrl and the
    # legacy SSE transport cannot be used here, even in a shared .gemini tree.
    if ("httpUrl" in server or "sseUrl" in server or "enabled" in server
            or not _transport(server, ("command", "serverUrl", "url"))):
        raise ValueError("Invalid Antigravity server transport or switch.")
    if "type" in server:
        expected = ("stdio",) if "command" in server else ("http", "streamable-http")
        if server["type"] not in expected:
            raise ValueError("Unsupported Antigravity transport.")
    return not _boolean(server.get("disabled", False))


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
    elif source in ANTIGRAVITY_CONFIGS:
        for name, server in _named(config, "mcpServers"):
            if antigravity_plugin_override(server):
                yield Entry("mcp", ANTIGRAVITY_NAME, name, False, "Manage this server in the client.",
                            client_managed=True)
            else:
                yield Entry("mcp", ANTIGRAVITY_NAME, name, antigravity_enabled(server),
                            "Sets disabled for this MCP server.")
    else:
        agent, key = _INVENTORY[source]
        for name, _ in _named(config, key):
            yield Entry("mcp", agent, name, None, "Manage this server in the client.")


def _decode(source, text):
    if source == CODEX:
        return tomlkit.loads(text).unwrap()
    if source not in CONFIGS and source not in (CLAUDE_PERSONAL, ANTIGRAVITY):
        raise ValueError("Unknown format.")
    config = json.loads(text, object_pairs_hook=_object, parse_constant=_invalid_constant)
    if not isinstance(config, dict):
        raise ValueError("Expected an object.")
    return config


def parse(source: str, data: bytes) -> list[Entry]:
    try:
        config = _decode(source, data.decode("utf-8-sig"))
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
            # Create only the missing suffix, leaving the parent and siblings intact.
            for missing in reversed(path[depth:]):
                value = {missing: value}
            insert = json.dumps(value)[1:-1]
            comma = "" if text[skip(start + 1)] == "}" else ","
            return text[:start + 1] + insert + comma + text[start + 1:]
    return text[:start] + json.dumps(value) + text[end:]


def _declaration(source, kind, values):
    """Map one validated transport or plugin flag to the client's own schema."""
    if kind == "extensions" and set(values) == {"enabled"}:
        enabled = _boolean(values["enabled"])
        if source == CODEX:
            return "plugins", {"enabled": enabled}
        if source in CLAUDE:
            return "enabledPlugins", enabled
    if kind != "mcp" or source in CLAUDE:
        raise ValueError
    if set(values) == {"url"}:
        transport = "http"
    elif (set(values) == {"command", "args"} and isinstance(values["args"], list)
          and all(isinstance(arg, str) for arg in values["args"])):
        transport = "stdio"
    else:
        raise ValueError
    if not _transport(values, ("url", "command")):
        raise ValueError
    if source == CODEX:
        return "mcp_servers", values
    if source == GEMINI:
        return "mcpServers", {"httpUrl": values["url"]} if transport == "http" else values
    if source in ANTIGRAVITY_CONFIGS:
        return "mcpServers", {"serverUrl": values["url"]} if transport == "http" else values
    section = _INVENTORY[source][1]
    if source in (".vscode/mcp.json", ".mcp.json", CLAUDE_PERSONAL):
        return section, {"type": transport, **values}
    return section, values


def _toml_insert(text, section, name, value):
    document = tomlkit.loads(text)
    if isinstance(document.get(section), tomlkit.items.InlineTable):
        # Inline tables are closed to later [section.name] declarations.
        item = tomlkit.inline_table()
        item.update(value)
        document[section][name] = item
        updated = tomlkit.dumps(document)
    else:
        # Append an independently encoded table so unrelated comments, numeric
        # literals, dotted keys and table order are byte-for-byte unchanged.
        prefix = text if not text or text.endswith("\n") else text + "\n"
        updated = prefix + tomlkit.dumps({section: {name: value}})
    if "\r\n" in text and "\n" not in text.replace("\r\n", ""):
        updated = updated.replace("\r\n", "\n").replace("\n", "\r\n")
    return updated


def insert(source: str, data: Optional[bytes], kind: str, name: str, values: dict) -> bytes:
    """Produce a new configuration without modifying or executing any files."""
    try:
        if not isinstance(values, dict) or not isinstance(name, str):
            raise ValueError
        section, value = _declaration(source, kind, values)
        if data is None:
            data = b"" if source == CODEX else b"{}\n"
        text = data.decode("utf-8-sig")
        expected = _decode(source, text)
        if any(key != section and key.casefold() == section.casefold() for key in expected):
            raise ValueError
        # Check the raw map as well as inventory. Partial Codex declarations
        # (e.g. just a list of disabled tools) are deliberately absent there.
        table = _table(expected, section)
        folded = {key.casefold() for key in table}
        if name.casefold() in folded:
            raise DuplicateEntry("An entry with this name already exists.")
        if len(folded) != len(table):
            raise ValueError
        expected.setdefault(section, {})[name] = value
        if source == CODEX:
            updated = _toml_insert(text, section, name, value)
        else:
            updated = _json_edit(text, (section, name), value)
        actual = _decode(source, updated)
        # Consume the entire inventory, including siblings after the new key.
        entries = list(_entries(source, actual))
        if actual != expected or not any(e.kind == kind and e.name == name for e in entries):
            raise ValueError
        encoding = "utf-8-sig" if data.startswith(codecs.BOM_UTF8) else "utf-8"
        return updated.encode(encoding)
    except DuplicateEntry:
        raise
    except Exception:
        raise ValueError("Could not safely update the configuration.") from None


def toggle(source: str, data: bytes, entry: Entry) -> bytes:
    if not entry.editable or entry not in parse(source, data):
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
        elif source in ANTIGRAVITY_CONFIGS:
            # The next disabled value equals the previous enabled state.
            updated = _json_edit(text, ("mcpServers", entry.name, "disabled"), entry.enabled)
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
