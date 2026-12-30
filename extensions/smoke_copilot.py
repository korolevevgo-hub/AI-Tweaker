"""Check an unpacked, trusted Agent Plugins package in a disposable GitHub Copilot CLI profile."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory


PLUGIN = "ai-tweaker"
MARKET = "ai-tweaker-local"
QUALIFIED = f"{PLUGIN}@{MARKET}"
SKILLS = {f"{PLUGIN}-{name}" for name in ("cleanup", "mcp-doctor", "security")}
TOOLS = {"get_capabilities", "list_agents", "diagnose_mcp", "audit_permissions",
         "scan_storage", "preview_cleanup"}


def isolated_environment(root: Path) -> dict[str, str]:
    home, tmp, bin_dir = root / "home", root / "tmp", root / "bin"
    for folder in (home, tmp, bin_dir):
        folder.mkdir(mode=0o700)
    # Pass no account tokens, agents, Git configuration, or real profile directories.
    env = {
        "HOME": str(home), "USERPROFILE": str(home), "COPILOT_HOME": str(home / ".copilot"),
        "COPILOT_CACHE_HOME": str(home / "cache"), "GH_CONFIG_DIR": str(home / "gh"),
        "XDG_CONFIG_HOME": str(home / ".config"), "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_DATA_HOME": str(home / "data"), "XDG_STATE_HOME": str(home / "state"),
        "XDG_RUNTIME_DIR": str(tmp), "TMPDIR": str(tmp), "TMP": str(tmp), "TEMP": str(tmp),
        "APPDATA": str(home / "Roaming"), "LOCALAPPDATA": str(home / "Local"),
        "COPILOT_AUTO_UPDATE": "false", "DO_NOT_TRACK": "1", "OTEL_SDK_DISABLED": "true",
        "CI": "true", "NO_COLOR": "1", "LANG": "en_US.UTF-8", "TERM": "dumb",
        "HTTP_PROXY": "http://127.0.0.1:1", "HTTPS_PROXY": "http://127.0.0.1:1",
        "PATH": str(bin_dir),
    }
    # The npm launcher needs node. Keep git and gh out of the test PATH.
    node = shutil.which("node")
    if os.name == "nt":
        env.update({k: os.environ[k] for k in ("SystemRoot", "ComSpec", "PATHEXT") if k in os.environ})
        if node:
            env["PATH"] = str(Path(node).parent)
    elif node:
        (bin_dir / "node").symlink_to(node)
    return env


async def check_stdio(command: Path, plugin: Path, env: dict[str, str], version: str) -> None:
    # "copilot mcp get" reports the resolved launch configuration, not a connection.
    # Exercise that executable directly without starting a chat or signing in.
    proc = await asyncio.create_subprocess_exec(
        command, cwd=plugin, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)

    async def request(method, ident=None, **params):
        payload = {"jsonrpc": "2.0", "method": method, "params": params}
        if ident is not None:
            payload["id"] = ident
        proc.stdin.write(json.dumps(payload).encode() + b"\n")
        await proc.stdin.drain()
        if ident is not None:
            while line := await proc.stdout.readline():
                reply = json.loads(line)
                if reply.get("id") == ident:
                    return reply["result"]
            raise RuntimeError(f"MCP server closed stdout during {method}")

    try:
        async with asyncio.timeout(45):
            await request("initialize", 1, protocolVersion="2025-03-26", capabilities={},
                          clientInfo={"name": "copilot-smoke", "version": "1.0"})
            await request("notifications/initialized")
            tools = (await request("tools/list", 2))["tools"]
            assert {t["name"] for t in tools} == TOOLS
            assert all(t["annotations"]["readOnlyHint"] and not t["annotations"]["destructiveHint"]
                       for t in tools)
            result = await request("tools/call", 3, name="get_capabilities", arguments={})
            assert not result.get("isError")
            caps = json.loads(result["content"][0]["text"])
            assert caps["read_only"] and caps["version"] == version and set(caps["tools"]) == TOOLS
    finally:
        proc.stdin.close()
        try:
            await asyncio.wait_for(proc.wait(), 5)
        except TimeoutError:
            proc.kill()
            await proc.wait()


def smoke(copilot: Path, source: Path, root: Path) -> None:
    env = isolated_environment(root)
    cwd = root / "project"
    cwd.mkdir()
    plugin = shutil.copytree(source, root / PLUGIN)
    manifest = json.loads((plugin / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["$schema"] == "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
    assert manifest["name"] == PLUGIN

    def run(*args):
        return subprocess.check_output(
            [copilot, *args], env=env, cwd=cwd, stdin=subprocess.DEVNULL, timeout=60, encoding="utf-8")

    def installed():
        return [p for p in json.loads(run("plugin", "list", "--json")) if p["name"] == PLUGIN]

    assert not installed(), "Expected an empty Copilot test profile"
    run("plugin", "marketplace", "add", str(plugin))
    try:
        run("plugin", "install", QUALIFIED)
        try:
            entry, = installed()
            assert entry["enabled"] and entry["marketplace"] == MARKET
            assert entry["version"] == manifest["version"]
            skills = json.loads(run("skill", "list", "--json"))
            assert SKILLS <= {s["name"] for s in skills if s["source"] == "plugin" and s["enabled"]}
            server = json.loads(run("mcp", "get", PLUGIN, "--json"))[PLUGIN]
            assert server["enabled"] and server["sourcePluginSpec"] and server["sourcePlugin"] == PLUGIN
            assert not server["args"]
            command = Path(server["command"])
            binary = "ai-tweaker-mcp.exe" if os.name == "nt" else "ai-tweaker-mcp"
            assert command.resolve(strict=True) == plugin / "bin" / binary
            asyncio.run(check_stdio(command, plugin, env, manifest["version"]))
        finally:
            run("plugin", "uninstall", QUALIFIED)
    finally:
        run("plugin", "marketplace", "remove", MARKET)
    assert not installed(), "AI Tweaker still listed after marketplace removal"
    print("Copilot OK — local marketplace, three enabled skills, MCP registered, plugin removed")
    print("Direct stdio OK — six read-only tools and get_capabilities from the resolved executable")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plugin", type=Path, help="Unpacked trusted AI Tweaker Agent Plugins directory")
    parser.add_argument("--copilot", type=Path, default=shutil.which("copilot"))
    args = parser.parse_args()
    if not args.copilot or not __debug__:
        parser.error("Use a Python interpreter without -O and supply the Copilot CLI executable")
    with TemporaryDirectory(prefix="AI Tweaker тест ") as directory:
        smoke(args.copilot.absolute(), args.plugin.resolve(), Path(directory).resolve())
