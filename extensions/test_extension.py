"""Exercise the actual MCP protocol against source or AI_TWEAKER_TEST_BINARY."""

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest


mcp = pytest.importorskip("mcp")
HERE = Path(__file__).resolve().parent
MIB = 1024 * 1024


def _client(home):
    binary = os.environ.get("AI_TWEAKER_TEST_BINARY")
    return mcp.Client(mcp.StdioServerParameters(
        command=str(Path(binary).resolve()) if binary else sys.executable,
        args=[] if binary else [str(HERE / "ai_tweaker_mcp.py")],
        cwd=home, env={"HOME": str(home), "USERPROFILE": str(home),
                       "PYTHONPATH": str(HERE.parent / "src"), "PYTHONDONTWRITEBYTECODE": "1"},
    ))


def _write(home, name, data):
    path = home / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, int):
        with path.open("wb") as stream:
            stream.truncate(data)
    else:
        path.write_text(data, encoding="utf-8")
    return path


async def _call(client, name, **args):
    response = await client.call_tool(name, args, read_timeout_seconds=15)
    assert not response.is_error, response.content
    assert "private_marker" not in response.model_dump_json()
    return json.loads(response.content[0].text)


async def _exercise(home):
    async with _client(home) as client:
        tools = (await client.list_tools()).tools
        manifest = json.loads((HERE / "extension.json").read_text(encoding="utf-8"))
        caps = await _call(client, "get_capabilities")
        assert caps["version"] == manifest["version"]
        assert caps["read_only"] is True and caps["scope"] == "personal"
        assert set(caps["tools"]) == {tool.name for tool in tools} == {
            "get_capabilities", "list_agents", "diagnose_mcp", "audit_permissions",
            "scan_storage", "preview_cleanup",
        }
        assert all(t.annotations.read_only_hint and not t.annotations.destructive_hint for t in tools)
        assert (await _call(client, "list_agents"))["detected"] == []
        assert (await _call(client, "diagnose_mcp"))["entries"] == 0
        assert (await _call(client, "audit_permissions"))["missing"] == 4
        assert not list(home.iterdir())
        assert (await client.call_tool("scan_storage", {"agent": "../../other"})).is_error

        servers = {"private_marker": {"command": "private_marker", "args": ["private_marker"]}}
        qwen = _write(home, ".qwen/settings.json", json.dumps({"mcpServers": servers}))
        servers["second_private_marker"] = {"httpUrl": "https://example.invalid/?token=private_marker"}
        giga = _write(home, ".gigacode/settings.json", json.dumps({"mcpServers": servers}))
        codex = _write(home, ".codex/config.toml", 'sandbox_mode = "danger-full-access"')
        claude = _write(home, ".claude/settings.json", "{private_marker")
        original = {file: file.read_bytes() for file in (qwen, giga, codex, claude)}
        assert set((await _call(client, "list_agents"))["detected"]) == {"codex", "claude", "qwen", "gigacode"}
        report = await _call(client, "diagnose_mcp")
        assert report["entries"] == 3 and report["incomplete"] and report["score"] is None
        assert {f["code"] for f in report["findings"]} >= {"duplicate", "credentials", "invalid"}
        audit = await _call(client, "audit_permissions")
        assert audit["checked"] == 1 and audit["incomplete"]
        assert "codex_full_access" in {f["id"] for f in audit["findings"]}
        for key in ("qwen", "gigacode"):
            result = await _call(client, "scan_storage", agent=key)
            assert result["protected_bytes"] > 0 and result["candidates"] == []

        cache = _write(home, ".claude/cache/private_marker", 36 * MIB)
        _write(home, ".claude/debug/private_marker", 19 * MIB)
        _write(home, ".claude/child-logs/private_marker", 13 * MIB)
        if sys.platform == "darwin":
            _write(home, "Library/Caches/claude-cli-nodejs/private_marker", 428 * MIB)
        expected = 496 if sys.platform == "darwin" else 68
        scan = await _call(client, "scan_storage", agent="claude")
        assert scan["eligible_bytes"] == expected * MIB
        assert scan["protected_bytes"] == len(original[claude])
        ids = [row["id"] for row in scan["candidates"] if not row["debug"]]
        preview = await _call(client, "preview_cleanup", item_ids=ids)
        assert preview == dict(selected=len(ids), logical_bytes=(expected - 19) * MIB,
                               excluded_changed=0, incomplete=False)
        assert len(ids) == (3 if sys.platform == "darwin" else 2)
        assert all(path.read_bytes() == data for path, data in original.items())
        assert cache.stat().st_size == 36 * MIB
        cache.write_bytes(b"changed")
        changed = await _call(client, "preview_cleanup", item_ids=ids)
        assert changed["incomplete"] and changed["excluded_changed"] == 1
        assert changed["logical_bytes"] == (expected - 19 - 36) * MIB
        assert (await _call(client, "preview_cleanup", item_ids=ids * 2))["error"] == "invalid_selection"
        await _call(client, "scan_storage", agent="qwen")
        assert (await _call(client, "preview_cleanup", item_ids=ids))["error"] == "unknown_or_expired_id"
        if os.name == "posix":
            (home / ".kimi").symlink_to(home / ".claude", target_is_directory=True)
            linked = await _call(client, "scan_storage", agent="kimi")
            assert linked["incomplete"] and not linked["eligible_bytes"]
            assert linked["logical_bytes"] < MIB


def test_stdio(tmp_path):
    home = tmp_path.resolve() / "Тест профиля private_marker"
    home.mkdir()
    asyncio.run(_exercise(home))


def test_client_exports(tmp_path):
    import subprocess

    home = tmp_path.resolve() / "Тест профиля private_marker"
    home.mkdir()
    executable = os.environ.get("AI_TWEAKER_TEST_BINARY")
    launch = ([str(Path(executable).resolve())] if executable
              else [sys.executable, str(HERE / "ai_tweaker_mcp.py")])

    def run(*args):
        env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home)}
        env.pop("PYTHONPATH", None)
        return json.loads(subprocess.check_output([*launch, *args], env=env, cwd=home, timeout=20))

    for fmt, section in (("mcp", "mcpServers"), ("antigravity", "mcpServers"), ("zed", "context_servers"), ("vscode", "servers")):
        entry = run("--config", fmt)[section]["ai-tweaker"]
        assert [entry["command"], *entry["args"]] == launch
        if fmt == "vscode":
            assert entry["type"] == "stdio"
    for fmt in ("opencode", "opencode-v1", "kilo"):
        block = run("--config", fmt)["mcp"]
        servers = block["servers"] if fmt == "opencode" else block
        assert servers == {"ai-tweaker": {"type": "local", "command": launch}}
    assert not list(home.iterdir())
    _write(home, ".claude/cache/private_marker", MIB)
    config = _write(home, ".qwen/settings.json", '{"mcpServers":{"private_marker":{"command":"private_marker"}}}')
    before = config.read_bytes()
    reports = [run("--report", name) for name in ("agents", "mcp", "permissions")]
    assert set(reports[0]["detected"]) == {"claude", "qwen"}
    assert reports[1]["entries"] == 1 and reports[2]["missing"] == 4
    storage = run("--storage", "claude")
    assert storage["eligible_bytes"] == MIB and storage["candidate_count"] == 1
    assert "candidates" not in storage and "private_marker" not in json.dumps([reports, storage])
    assert config.read_bytes() == before


def test_antigravity_stdio(tmp_path):
    home = tmp_path.resolve() / "agy private_marker"
    settings = _write(home, ".gemini/antigravity-cli/settings.json",
                      '{"toolPermission":"always-proceed","allowNonWorkspaceAccess":true}')
    servers = _write(home, ".gemini/config/mcp_config.json",
                     '{"mcpServers":{"private_marker":{"serverUrl":"http://example.invalid"}}}')
    history = _write(home, ".gemini/antigravity-cli/cache/last_conversations.json", "private_marker")
    log = _write(home, ".gemini/antigravity-cli/log/old.log", "log")
    original = {file: file.read_bytes() for file in (settings, servers, history, log)}

    async def verify():
        async with _client(home) as client:
            caps = await _call(client, "get_capabilities")
            for key in ("storage_agents", "mcp_agents", "permission_agents"):
                assert "antigravity" in caps[key]
            assert (await _call(client, "list_agents"))["detected"] == ["antigravity"]
            scan = await _call(client, "scan_storage", agent="antigravity")
            assert scan["logical_bytes"] == sum(map(len, original.values()))
            assert scan["eligible_bytes"] == 3 and not scan["incomplete"]
            preview = await _call(client, "preview_cleanup", item_ids=[c["id"] for c in scan["candidates"]])
            assert preview["logical_bytes"] == 3 and preview["selected"] == 1
            issues = await _call(client, "audit_permissions")
            assert issues["checked"] == issues["missing"] == 2 and not issues["incomplete"]
            assert {row["id"] for row in issues["findings"]} >= {
                "antigravity_proceed", "antigravity_workspace", "agymcp_http"}
            mcp = await _call(client, "diagnose_mcp")
            assert mcp["entries"] == 1 and not mcp["incomplete"]
            assert "http" in {row["code"] for row in mcp["findings"]}

    asyncio.run(verify())
    assert all(path.read_bytes() == data for path, data in original.items())
