import codecs
import json

import pytest
import tomlkit

from ai_agent_cleaner import config_formats as formats
from ai_agent_cleaner.config_formats import (
    CLAUDE, CLAUDE_PERSONAL, CODEX, CONFIGS, GEMINI, DuplicateEntry, insert, parse, toggle,
)


URL = {"url": "https://example.test/mcp"}
COMMAND = {"command": r"C:\Program Files\demo.exe", "args": ['a"b', "one two", "文档", "", "$(never)"]}
SOURCES = [
    (CODEX, "mcp_servers", "Codex", True),
    (GEMINI, "mcpServers", "Gemini CLI", True),
    (formats.ANTIGRAVITY, "mcpServers", "Google Antigravity", True),
    (formats.ANTIGRAVITY_PROJECT, "mcpServers", "Google Antigravity", True),
    (".cursor/mcp.json", "mcpServers", "Cursor", None),
    (".vscode/mcp.json", "servers", "VS Code", None),
    (".mcp.json", "mcpServers", "Claude Code / Copilot", None),
    (CLAUDE_PERSONAL, "mcpServers", "Claude Code", None),
]


def decode(source, raw):
    return tomlkit.loads(raw.decode("utf-8-sig")).unwrap() if source == CODEX else json.loads(raw)


@pytest.mark.parametrize(("source", "section", "agent", "enabled"), SOURCES)
@pytest.mark.parametrize("values", [URL, COMMAND])
def test_new_mcp_document(source, section, agent, enabled, values):
    original = json.loads(json.dumps(values))
    data = insert(source, None, "mcp", "docs.team", values)
    assert values == original
    expected = original
    if source == GEMINI and "url" in original:
        expected = {"httpUrl": original["url"]}
    if source in formats.ANTIGRAVITY_CONFIGS and "url" in original:
        expected = {"serverUrl": original["url"]}
    if source in (".mcp.json", CLAUDE_PERSONAL, ".vscode/mcp.json"):
        expected = {"type": "http" if "url" in original else "stdio", **original}
    assert decode(source, data) == {section: {"docs.team": expected}}
    entry, = parse(source, data)
    assert (entry.kind, entry.agent, entry.name, entry.enabled) == ("mcp", agent, "docs.team", enabled)
    assert "example.test" not in repr(entry) and "demo.exe" not in repr(entry)
    if enabled is None:
        with pytest.raises(ValueError):
            toggle(source, data, entry)
    else:
        disabled, = parse(source, toggle(source, data, entry))
        assert disabled.enabled is False
    for duplicate in ("docs.team", "DoCs.Team"):
        with pytest.raises(DuplicateEntry):
            insert(source, data, "mcp", duplicate, COMMAND)


@pytest.mark.parametrize("source", [CODEX, *CLAUDE])
@pytest.mark.parametrize("enabled", [True, False])
def test_new_plugin_document_and_duplicate(source, enabled):
    name = "my.dev@local"
    data = insert(source, None, "extensions", name, {"enabled": enabled})
    expected = {"plugins": {name: {"enabled": enabled}}} if source == CODEX else {"enabledPlugins": {name: enabled}}
    assert decode(source, data) == expected
    entry, = parse(source, data)
    assert entry.name == name and entry.kind == "extensions" and entry.enabled is enabled
    changed, = parse(source, toggle(source, data, entry))
    assert changed.enabled is not enabled
    with pytest.raises(DuplicateEntry):
        insert(source, data, "extensions", name.upper(), {"enabled": not enabled})


@pytest.mark.parametrize("key", [b"", b'"mcpServers":{},', b'"mcp\\u0053ervers":{"old":{"command":"private"}},'])
def test_personal_claude_keeps_nested_state_and_json_literals_byte_for_byte(key):
    assert CLAUDE_PERSONAL not in CONFIGS
    nested = (b'"projects":{"private/path":{"mcpServers":{"same":{"command":"secret"}}}},\r\n'
              b'  "large":123456789012345678901234567890, "rate":0.12345678901234567890,\r\n'
              b'  "escaped":"\\u0041", "array":[{}, [true, false, null]]')
    raw = codecs.BOM_UTF8 + b' \r\n{' + key + nested + b'}\r\n'
    assert [entry.name for entry in parse(CLAUDE_PERSONAL, raw)] == (["old"] if b"old" in key else [])
    updated = insert(CLAUDE_PERSONAL, raw, "mcp", "same", URL)
    assert updated.startswith(codecs.BOM_UTF8 + b" \r\n{") and updated.endswith(nested + b"}\r\n")
    assert updated.count(b"\n") == raw.count(b"\n") == updated.count(b"\r\n")
    expected = json.loads(raw)
    expected.setdefault("mcpServers", {})["same"] = {"type": "http", **URL}
    assert json.loads(updated) == expected
    assert all(entry.enabled is None and entry.agent == "Claude Code" for entry in parse(CLAUDE_PERSONAL, updated))
    if b"old" in key:
        assert b'"mcp\\u0053ervers":' in updated and b'"old":{"command":"private"}' in updated


def test_insert_targets_exact_json_parent_and_does_not_change_gemini_policy():
    raw = (b'{"mcp":{"allowed":["only"],"excluded":["docs"]},"other":{"mcpServers":{"docs":3}},'
           b'"mcpServers":{"old":{"command":"original"}}}')
    updated = insert(GEMINI, raw, "mcp", "docs", URL)
    assert updated.replace(b'"docs": {"httpUrl": "https://example.test/mcp"},', b"") == raw
    added = next(entry for entry in parse(GEMINI, updated) if entry.name == "docs")
    assert added.enabled is False and "absent from mcp.allowed" in added.hint


@pytest.mark.parametrize("raw", [
    b"# docs\r\n[mcp_servers.docs]\r\ncommand = 'first' # keep",
    b'mcp_servers.docs.command="x"\r\n',
    b"mcp_servers = { docs = { command = 'first' } } # keep\r\n",
    b"mcp_servers = {} # keep\r\n",
    b"[mcp_servers]\r\ndocs = { command = 'first' } # keep\r\n",
    b"[mcp_servers.docs.env]\r\nKEY = 'SENSITIVE'\r\n",
    b'[plugins."a@local"]\r\nenabled = false # keep\r\n',
])
def test_toml_preserves_bom_crlf_dotted_and_inline_tables(raw):
    prefix = codecs.BOM_UTF8 + b"# settings\r\nrate=0.123456789012345678901\r\nnumber=1_000\r\n"
    data = prefix + raw
    expected = decode(CODEX, data)
    expected.setdefault("mcp_servers", {})["one.two"] = COMMAND
    result = insert(CODEX, data, "mcp", "one.two", COMMAND)
    assert result.startswith(prefix)
    assert b"\n" not in result.replace(b"\r\n", b"")
    assert result.count(b"# keep") == data.count(b"# keep")
    assert decode(CODEX, result) == expected


def test_existing_inline_toml_plugin_table_and_unparsed_duplicates():
    data = b'plugins = {"Old@local"={custom=4}} # keep\n'
    assert parse(CODEX, data) == []
    with pytest.raises(DuplicateEntry):
        insert(CODEX, data, "extensions", "old@local", {"enabled": True})
    result = insert(CODEX, data, "extensions", "new@local", {"enabled": False})
    assert b"# keep" in result and b"custom=4" in result
    assert decode(CODEX, result)["plugins"]["new@local"] == {"enabled": False}
    with pytest.raises(DuplicateEntry):
        insert(CODEX, b"[mcp_servers.Docs]\ndisabled_tools=['info']", "mcp", "docs", URL)


def test_unicode_casefold_and_escaped_duplicate_keys():
    raw = b'{"mcpServers":{"Stra\\u00dfe":{"command":"SENSITIVE"}}}'
    with pytest.raises(DuplicateEntry) as exc:
        insert(CLAUDE_PERSONAL, raw, "mcp", "STRASSE", URL)
    assert "SENSITIVE" not in str(exc.value) and "STRASSE" not in str(exc.value)


@pytest.mark.parametrize(("source", "data", "kind", "name", "values"), [
    ("unknown.json", None, "mcp", "docs", URL),
    (CLAUDE[0], None, "mcp", "docs", COMMAND),
    (CLAUDE_PERSONAL, None, "extensions", "x@y", {"enabled": True}),
    (GEMINI, None, "extensions", "x@y", {"enabled": True}),
    (CODEX, None, "rules", "rule", URL),
    (CODEX, None, "extensions", "bad", {"enabled": True}),
    (CODEX, None, "extensions", "x@y", {"enabled": 1}),
    (CODEX, None, "extensions", "x@y", {"enabled": True, "unknown": "SENSITIVE"}),
    (CODEX, None, "mcp", "bad\nname", URL),
    (CODEX, None, "mcp", "test", {**COMMAND, **URL}),
    (CODEX, None, "mcp", "test", {"command": "SENSITIVE"}),
    (CODEX, None, "mcp", "test", {"command": "SENSITIVE", "args": [1]}),
    (CODEX, b"[mcp_servers]\nold='SENSITIVE'\n", "mcp", "new", URL),
    (CODEX, b"INVALID SENSITIVE", "mcp", "new", URL),
    (CLAUDE_PERSONAL, b"", "mcp", "new", URL),
    (CLAUDE_PERSONAL, b'["SENSITIVE"]', "mcp", "new", URL),
    (CLAUDE_PERSONAL, b'{"mcpServers":null}', "mcp", "new", URL),
    (CLAUDE_PERSONAL, b'{"mcpServers":{},"mcpServers":{}}', "mcp", "new", URL),
    (CLAUDE_PERSONAL, b'{"McpServers":{}}', "mcp", "new", URL),
    (CLAUDE_PERSONAL, b'{"mcpServers":{"a":{},"A":{}}}', "mcp", "new", URL),
    (CLAUDE_PERSONAL, b'{"projects":{"a":"SENSITIVE","a":"secret"}}', "mcp", "new", URL),
    (CLAUDE_PERSONAL, b'{"SENSITIVE":NaN}', "mcp", "new", URL),
    (CLAUDE_PERSONAL, b'{"SENSITIVE":"\xff"}', "mcp", "new", URL),
    (CLAUDE[1], b'{"enabledPlugins":{"x@y":"SENSITIVE"}}', "extensions", "ok@local", {"enabled": False}),
    (GEMINI, b'{"mcpServers":{"old":{"url":"SENSITIVE","command":"invalid"}}}', "mcp", "new", URL),
    (".vscode/mcp.json", b'{/*SENSITIVE*/"servers":{}}', "mcp", "new", URL),
])
def test_unsafe_insertion_fails_without_exposing_raw_config(source, data, kind, name, values):
    with pytest.raises(ValueError) as exc:
        insert(source, data, kind, name, values)
    assert type(exc.value) is ValueError
    assert "SENSITIVE" not in str(exc.value)


def test_semantic_guard_rejects_unintended_toml_change(monkeypatch):
    dump = tomlkit.dumps
    monkeypatch.setattr(formats.tomlkit, "dumps", lambda doc: "unexpected=42\n" + dump(doc))
    with pytest.raises(ValueError, match="safely"):
        insert(CODEX, b"# SENSITIVE\n", "mcp", "new", URL)
