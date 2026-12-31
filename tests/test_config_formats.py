import codecs
import json
from dataclasses import replace

import pytest
import tomlkit

from ai_agent_cleaner.config_formats import ANTIGRAVITY_CONFIGS, CLAUDE, CODEX, GEMINI, parse, toggle


def test_codex_keeps_secrets_and_comments_local():
    data = b"""# project
[mcp_servers."one.test"]
command = 'SENSITIVE'
[mcp_servers."one.test".env]
API_TOKEN = "private"
[mcp_servers.unconfigured]
disabled_tools = ["admin"]
[plugins."dev@local"]
enabled = false # explicit
[plugins."other@local"]
custom = 1
"""
    server, plugin = parse(CODEX, data)
    assert (server.kind, server.name, server.enabled) == ("mcp", "one.test", True)
    assert (plugin.kind, plugin.name, plugin.enabled) == ("extensions", "dev@local", False)
    assert "private" not in repr(server) and "SENSITIVE" not in repr(server)
    after = toggle(CODEX, data, server)
    expected = tomlkit.loads(data.decode()).unwrap()
    expected["mcp_servers"]["one.test"]["enabled"] = False
    assert tomlkit.loads(after.decode()).unwrap() == expected
    assert after.startswith(b"# project\n")
    assert toggle(CODEX, data, plugin) == data.replace(b"false # explicit", b"true # explicit")
    with pytest.raises(ValueError):
        toggle(CODEX, after, server)


@pytest.mark.parametrize("data", [
    b"mcp_servers.docs.enabled = false\n",
    b"mcp_servers = { docs = { url = 'SENSITIVE', enabled = false } }\n",
])
def test_codex_dotted_and_inline_tables(data):
    entry, = parse(CODEX, data)
    assert not entry.enabled
    assert toggle(CODEX, data, entry) == data.replace(b"false", b"true")


@pytest.mark.parametrize("source", CLAUDE)
def test_claude_changes_only_the_flag_at_the_exact_path(source):
    data = codecs.BOM_UTF8 + (
        b' \r\n{ "other": {"foo@local":false}, "num": 0.12345678901234567890123,\r\n'
        b'"enabledPlugins" : {"bar@local":true,"foo\\u0040local"  : false  },'
        b'"enabledMcpjsonServers":["unchanged"] }\r\n'
    )
    first, second = parse(source, data)
    assert first.kind == "extensions" and second.name == "foo@local"
    after = toggle(source, data, second)
    assert after == data.replace(b": false  ", b": true  ")
    assert toggle(source, after, parse(source, after)[1]) == data
    with pytest.raises(ValueError):
        toggle(source, data, replace(second, name="does-not-exist@local"))


@pytest.mark.parametrize("settings", [None, {}, {"allowed": ["other"]}, {"excluded": ["other"]}])
def test_gemini_changes_only_exclusion_list(settings):
    config = {"mcpServers": {"example": {"httpUrl": "SENSITIVE", "trust": False}}}
    if settings is not None:
        config["mcp"] = settings
    data = json.dumps(config, indent=4).encode()
    server, = parse(GEMINI, data)
    assert server.enabled and "SENSITIVE" not in repr(server)
    changed = toggle(GEMINI, data, server)
    config.setdefault("mcp", {}).setdefault("excluded", []).append("example")
    assert json.loads(changed) == config
    excluded, = parse(GEMINI, changed)
    assert not excluded.enabled
    restored = toggle(GEMINI, changed, excluded)
    config["mcp"]["excluded"].pop()
    assert json.loads(restored) == config


@pytest.mark.parametrize("source", ANTIGRAVITY_CONFIGS)
def test_antigravity_toggles_exact_inverse_flag_without_rewriting_siblings(source):
    data = codecs.BOM_UTF8 + (
        b'{\r\n"mcpServers":{"docs":{"url":"https://private.invalid/mcp", "disabled":true,'
        b'"headers":{"Authorization":"private-key"},"disabledTools":["private-tool"]},'
        b'"local":{"command":"private-runner","env":{"SECRET":"private-token"}}},'
        b'"other":{"disabled":true},"precise":0.1234567890123456789012}\r\n'
    )
    remote, local = parse(source, data)
    assert not remote.enabled and local.enabled and "private" not in repr((remote, local))
    enabled = toggle(source, data, remote)
    assert enabled == data.replace(b'"disabled":true', b'"disabled":false', 1)
    assert toggle(source, enabled, parse(source, enabled)[0]) == data
    disabled = toggle(source, data, local)
    assert disabled == data.replace(b'"local":{', b'"local":{"disabled": true,')
    with pytest.raises(ValueError):
        toggle(source, disabled, local)


@pytest.mark.parametrize(("source", "key"), [
    (".cursor/mcp.json", "mcpServers"), (".vscode/mcp.json", "servers"), (".mcp.json", "mcpServers"),
])
def test_inventory_does_not_invent_an_enabled_flag(source, key):
    data = json.dumps({key: {"docs": {"command": "SENSITIVE", "enabled": True}}}).encode()
    entry, = parse(source, data)
    assert entry.enabled is None and "SENSITIVE" not in repr(entry)
    with pytest.raises(ValueError):
        toggle(source, data, entry)
    with pytest.raises(ValueError):
        toggle(source, data, replace(entry, enabled=True))


@pytest.mark.parametrize(("source", "data"), [
    ("unknown.json", b"{}"),
    (CODEX, b"[mcp_servers.bad]\nenabled=true\nenabled=false"),
    (CODEX, b"[mcp_servers.bad]\nenabled=1"),
    (CODEX, b"[mcp_servers.bad]\ncommand=1"),
    (CODEX, b"[mcp_servers.bad]\ncommand='run'\nurl='other'"),
    (CODEX, b'[plugins."dev@test"]\nenabled="SENSITIVE"'),
    (CLAUDE[0], b'{"enabledPlugins":{"x@y":true,"x@y":false}}'),
    (CLAUDE[0], b'{"enabledPlugins":{"x@y":1}}'),
    (CLAUDE[0], b'{"enabledPlugins":{"x@y":"SENSITIVE"}}'),
    (CLAUDE[0], b'{"value":NaN}'),
    (GEMINI, b'{"mcp":{"excluded":["x","x"]}}'),
    (GEMINI, b'{"mcp":{"allowed":null}}'),
    (GEMINI, b'{"mcpServers":{"bad":{"trust":true}}}'),
    (".vscode/mcp.json", b'{"servers":{} /*SENSITIVE*/}'),
    (".mcp.json", b'{"mcpServers":{"bad\\nname":{}}}'),
    (".mcp.json", b'{"mcpServers":{"a\\u202eb":{}}}'),
    (".mcp.json", b'{"mcpServers":{"' + b"x"*161 + b'":{}}}'),
    (".mcp.json", b'{"mcpServers":null}'),
    (".mcp.json", b'[]'),
    (".mcp.json", b'\xff'),
])
def test_invalid_or_ambiguous_documents_are_rejected_without_diagnostics(source, data):
    with pytest.raises(ValueError) as error:
        parse(source, data)
    assert "SENSITIVE" not in str(error.value)
