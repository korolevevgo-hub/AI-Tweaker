"""Install a local archive with the real agy CLI in an isolated profile, without a model."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import mcp


SKILLS = {f"ai-tweaker-{name}" for name in ("cleanup", "security", "mcp-doctor")}


async def exercise(root, env):
    # agy mcp list only shows user settings. Check the installed plugin and
    # connect directly to the stdio command copied by agy, without a login.
    data = json.loads((root / "mcp_config.json").read_text(encoding="utf-8"))
    entry = data["mcpServers"]["ai-tweaker"]
    assert entry["cwd"] == "${PLUGIN_ROOT}" and entry["args"] == []
    binary = "ai-tweaker-mcp.exe" if os.name == "nt" else "ai-tweaker-mcp"
    assert entry["command"] == f"./bin/{binary}"
    params = mcp.StdioServerParameters(command=str(root / entry["command"]), args=[], cwd=root, env=env)
    async with mcp.Client(params) as client:
        tools = (await client.list_tools()).tools
        assert len(tools) == 6 and all(tool.annotations.read_only_hint for tool in tools)
        result = await client.call_tool("scan_storage", {"agent": "antigravity"}, read_timeout_seconds=20)
        assert not result.is_error and json.loads(result.content[0].text)["protected_bytes"] > 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Local bundle built with extensions/build.py --bundle")
    args = parser.parse_args()
    agy = shutil.which("agy")
    if not agy:
        parser.error("Install Antigravity CLI first.")
    with tempfile.TemporaryDirectory(prefix="AI Tweaker agy ") as temp:
        base = Path(temp).resolve()
        home, cwd = base / "home", base / "project"
        home.mkdir()
        cwd.mkdir()
        env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR", "PATHEXT", "LANG") if k in os.environ}
        env.update(HOME=str(home), USERPROFILE=str(home), APPDATA=str(home / "AppData/Roaming"),
                   LOCALAPPDATA=str(home / "AppData/Local"), TMPDIR=str(base), TMP=str(base), TEMP=str(base))
        def run(*cmd):
            return json.loads(subprocess.check_output([agy, "plugin", *cmd, "--json"], cwd=cwd,
                                                      env=env, stdin=subprocess.DEVNULL, timeout=60))

        with tempfile.TemporaryDirectory(dir=base) as src:
            import tarfile
            with tarfile.open(args.archive) as archive:
                archive.extractall(src, filter="data")
            folder = Path(src) / "clients/antigravity/ai-tweaker"
            (Path(src) / "bin").rename(folder / "bin")
            report = run("validate", "--strict", str(folder))
            assert not report["findings"] and report["components"]["mcpServers"] == 1
            subprocess.run([agy, "plugin", "install", str(folder)], cwd=cwd, env=env,
                           stdin=subprocess.DEVNULL, check=True, timeout=60)
        [plugin] = [row for row in run("list") if row["name"] == "ai-tweaker"]
        assert plugin["enabled"] and set(plugin["skills"]) == SKILLS and plugin["mcpServers"] == ["ai-tweaker"]
        root = Path(plugin["path"]).resolve()
        assert root.is_relative_to(home)
        asyncio.run(exercise(root, env))
        print("Antigravity validated and installed three skills and the MCP server. Six read-only tools verified.")


if __name__ == "__main__":
    main()
