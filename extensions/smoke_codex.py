"""Install a trusted local marketplace and exercise AI Tweaker in a disposable Codex."""

import argparse
import asyncio
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


MARKET = "ai-tweaker-local"
PLUGIN = f"ai-tweaker@{MARKET}"
SKILLS = {f"ai-tweaker:ai-tweaker-{name}" for name in ("cleanup", "security", "mcp-doctor")}
TOOLS = {"get_capabilities", "list_agents", "diagnose_mcp", "audit_permissions",
         "scan_storage", "preview_cleanup"}
MIB = 1024 * 1024
MARKER = "private_marker"


def fixtures(home):
    servers = {MARKER: {"command": MARKER, "args": [MARKER]}}
    data = {
        ".qwen/settings.json": json.dumps({"mcpServers": servers}),
        ".gigacode/settings.json": json.dumps({"mcpServers": {
            **servers, "second": {"httpUrl": f"https://example.invalid/?token={MARKER}"}}}),
        ".codex/config.toml": 'sandbox_mode = "danger-full-access"',
        ".claude/settings.json": "{" + MARKER,
        f".claude/cache/{MARKER}": 36,
        f".claude/debug/{MARKER}": 19,
        f".claude/child-logs/{MARKER}": 13,
    }
    if sys.platform == "darwin":
        data[f"Library/Caches/claude-cli-nodejs/{MARKER}"] = 428
    for name, value in data.items():
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(value, int):
            with path.open("wb") as stream:
                stream.truncate(value * MIB)
        else:
            path.write_text(value, encoding="utf-8")
    return [home / name for name in data]


def snapshot(paths):
    return [(s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns) for s in map(Path.stat, paths)]


async def exercise(proc, cwd):
    ids = itertools.count(1)

    async def request(method, **params):
        message = {"jsonrpc": "2.0", "method": method, "params": params}
        if method != "initialized":
            message["id"] = next(ids)
        proc.stdin.write(json.dumps(message).encode() + b"\n")
        await proc.stdin.drain()
        if method == "initialized":
            return
        async with asyncio.timeout(45):
            while line := await proc.stdout.readline():
                reply = json.loads(line)
                if reply.get("id") == message["id"]:
                    if "error" in reply:
                        raise RuntimeError(f"{method} failed with code {reply['error']['code']}")
                    return reply["result"]
        raise RuntimeError(f"Codex closed the connection during {method}")

    await request("initialize", clientInfo={"name": "ai_tweaker_smoke", "version": "1.0"},
                  capabilities={"experimentalApi": True})
    await request("initialized")
    skills = await request("skills/list", cwds=[str(cwd)], forceReload=True)
    assert SKILLS <= {s["name"] for d in skills["data"] for s in d["skills"] if s["enabled"]}
    # No turn/start is sent. The thread exists only to host an MCP connection.
    thread = await request("thread/start", cwd=str(cwd), ephemeral=True,
                           sandbox="read-only", approvalPolicy="never")
    tid = thread["thread"]["id"]
    status = await request("mcpServerStatus/list", threadId=tid, serverName="ai-tweaker")
    server, = status["data"]
    assert server["pluginId"] == PLUGIN and server["runtimeStatus"] == "connected", server["toolsError"]
    assert set(server["tools"]) == TOOLS
    assert all(t["annotations"]["readOnlyHint"] for t in server["tools"].values())
    print("Codex OK — three enabled skills and six read-only tools from the installed plugin")

    async def call(tool, **arguments):
        result = await request("mcpServer/tool/call", threadId=tid, server="ai-tweaker",
                               tool=tool, arguments=arguments)
        assert MARKER not in json.dumps(result), f"{tool} exposed a fixture marker"
        assert not result.get("isError"), f"{tool} failed"
        return json.loads(result["content"][0]["text"])

    caps = await call("get_capabilities")
    assert caps["read_only"] and caps["scope"] == "personal" and set(caps["tools"]) == TOOLS
    assert set((await call("list_agents"))["detected"]) == {"codex", "claude", "qwen", "gigacode"}
    report = await call("diagnose_mcp")
    assert report["entries"] == 3 and report["incomplete"] and report["score"] is None
    findings = {row["code"]: row for row in report["findings"]}
    assert {"invalid", "credentials", "duplicate"} <= findings.keys()
    pair = findings["duplicate"]
    assert {pair["source"], pair["other"]["source"]} == {".qwen/settings.json", ".gigacode/settings.json"}
    audit = await call("audit_permissions")
    assert audit["checked"] == 1 and audit["incomplete"]
    assert "codex_full_access" in {row["id"] for row in audit["findings"]}
    print("MCP OK — Qwen/GigaCode duplicate, credentials, malformed JSON and Codex full access detected")
    scan = await call("scan_storage", agent="claude")
    expected = 496 if sys.platform == "darwin" else 68
    assert not scan["incomplete"] and scan["eligible_bytes"] == expected * MIB
    chosen = [row["id"] for row in scan["candidates"] if not row["debug"]]
    assert len(chosen) == (3 if sys.platform == "darwin" else 2)
    preview = await call("preview_cleanup", item_ids=chosen)
    assert preview == dict(incomplete=False, selected=len(chosen), excluded_changed=0,
                           logical_bytes=(expected - 19) * MIB)
    print(f"Preview OK — {expected} MiB total, {expected - 19} MiB in {len(chosen)} folders, debug excluded")


async def smoke(codex, market, root):
    home, profile, cwd, tmp = (root / name for name in (MARKER, "codex-profile", "project", "tmp"))
    for folder in (home, profile, cwd, tmp):
        folder.mkdir()
    # Keep the mock risk setting in HOME/.codex separate from the CLI's actual CODEX_HOME.
    (profile / "config.toml").write_text(
        'model_provider = "offline"\n[model_providers.offline]\nname = "Offline test"\n'
        'base_url = "http://127.0.0.1:1/v1"\nwire_api = "responses"\nsupports_websockets = false\n',
        encoding="utf-8")
    env = {"HOME": str(home), "USERPROFILE": str(home), "CODEX_HOME": str(profile),
           "TMPDIR": str(tmp), "TEMP": str(tmp), "TMP": str(tmp), "NO_COLOR": "1",
           "DO_NOT_TRACK": "1", "LANG": "en_US.UTF-8", "PATH": os.defpath}
    if os.name == "nt":
        env.update({k: os.environ[k] for k in ("SystemRoot", "ComSpec", "PATHEXT") if k in os.environ})

    def plugin(*args):
        return json.loads(subprocess.check_output([codex, "plugin", *args, "--json"],
                          env=env, cwd=cwd, stdin=subprocess.DEVNULL, timeout=60))

    paths = fixtures(home)
    before = snapshot(paths)
    assert plugin("marketplace", "add", str(market))["marketplaceName"] == MARKET
    assert plugin("add", PLUGIN)["pluginId"] == PLUGIN
    try:
        proc = await asyncio.create_subprocess_exec(
            codex, "app-server", "--stdio", env=env, cwd=cwd, limit=4 * MIB,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
        try:
            await exercise(proc, cwd)
        finally:
            proc.stdin.close()
            try:
                await asyncio.wait_for(proc.wait(), 5)
            except TimeoutError:
                proc.kill()
                await proc.wait()
    finally:
        plugin("remove", PLUGIN)
    assert not plugin("list", "--marketplace", MARKET)["installed"]
    assert snapshot(paths) == before
    print("Privacy OK — no fixture marker in tool results, files unchanged, plugin removed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("marketplace", type=Path, help="Unpacked trusted AI Tweaker marketplace directory")
    parser.add_argument("--codex", type=Path, default=shutil.which("codex"))
    args = parser.parse_args()
    if not args.codex or not __debug__:
        parser.error("Use a Python interpreter without -O and supply the Codex executable")
    with TemporaryDirectory(prefix="AI Tweaker тест ") as directory:
        asyncio.run(smoke(args.codex.absolute(), args.marketplace.resolve(), Path(directory).resolve()))
