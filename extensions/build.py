"""Build local AI Tweaker plugins and the portable stdio server on this host."""

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
WORK = ROOT / "build" / "agent-extensions"
TARGET = f"{sys.platform}-{platform.machine().lower()}"
DIST = ROOT / "artifacts" / "extensions" / TARGET


def build_server():
    package = ROOT / "src" / "ai_agent_cleaner"
    work = WORK / "runtime"
    work.mkdir(parents=True, exist_ok=True)
    # Avoid per-launch extraction and OS semaphores in short-lived or sandboxed clients.
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--onedir",
        "--console", "--noupx",
        "--noconfirm", "--log-level", "WARN", "--name", "ai-tweaker-mcp",
        "--specpath", str(work), "--workpath", str(work / "work"),
        "--distpath", str(work / "dist"), "--paths", str(package.parent),
        "--add-data", f"{package / 'agents.json'}:ai_agent_cleaner",
        "--copy-metadata", "mcp", str(HERE / "ai_tweaker_mcp.py"),
    ], check=True, cwd=ROOT, env={**os.environ, "PYINSTALLER_CONFIG_DIR": str(WORK)})
    return work / "dist" / "ai-tweaker-mcp"


def copy_runtime(folder, runtime):
    # Client plugin caches may drop links. Copy their file targets and omit
    # directory aliases from macOS frameworks to avoid recursive duplication.
    def skip_aliases(directory, names):
        return [name for name in names if (Path(directory) / name).is_symlink()
                and (Path(directory) / name).is_dir()]

    shutil.copytree(runtime, folder / "bin", ignore=skip_aliases)


def copy_shared(folder):
    shutil.copy2(ROOT / "LICENSE", folder)
    for skill in sorted((HERE / "skills").glob("*/SKILL.md")):
        target = folder / "skills" / skill.parent.name
        target.mkdir(parents=True)
        shutil.copy2(skill, target)


def codex_marketplace(root, executable):
    source = HERE / "codex"
    plugin = root / "plugins" / "ai-tweaker"
    index = root / ".agents" / "plugins"
    index.mkdir(parents=True)
    (plugin / ".codex-plugin").mkdir(parents=True)
    (plugin / "assets").mkdir()
    shutil.copy2(source / "marketplace.json", index)
    shutil.copy2(source / "plugin.json", plugin / ".codex-plugin")
    shutil.copy2(ROOT / "assets" / "ai-tweaker-icon.png", plugin / "assets" / "icon.png")
    mcp = json.loads((source / "mcp.json").read_text(encoding="utf-8"))
    mcp["mcpServers"]["ai-tweaker"]["command"] = f"./bin/{executable}"
    write_json(plugin / ".mcp.json", mcp)
    return plugin


def public_metadata(info):
    if not (info.isdir() or info.isfile()):
        raise ValueError(f"Unexpected link or special file in plugin: {info.name}")
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


# Keep one name, version and set of skills across the native plugin formats.
SCHEMA = "https://agent-plugins.org/schemas/1.0.0"
CLIENTS = ("codex", "qwen", "gigacode", "gemini", "kimi", "claude", "cursor", "agent-plugin", "antigravity")


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def plugin_files(client, folder, manifest, executable):
    identity = {key: manifest[key] for key in ("name", "version", "description")}
    name = identity["name"]
    relative = f"./bin/{executable}"

    def servers(command, **fields):
        return {name: {"command": command, "args": [], **fields}}

    if client in ("qwen", "gigacode", "gemini"):
        config = dict(manifest)
        if client == "gemini":
            config.pop("skills")  # Gemini discovers the skills directory itself.
        write_json(folder / f"{client}-extension.json", config)
    elif client == "kimi":
        write_json(folder / "kimi.plugin.json",
                   dict(identity, skills="./skills/", mcpServers=servers(relative)))
    elif client == "claude":
        # Claude Code and Factory Droid can install the same local marketplace.
        write_json(folder / ".claude-plugin/marketplace.json", {
            "name": folder.name, "owner": {"name": "AI Tweaker"},
            "plugins": [{"name": name, "source": f"./plugins/{name}"}],
        })
        folder = folder / "plugins" / name
        write_json(folder / ".claude-plugin/plugin.json", identity)
        write_json(folder / ".mcp.json", {
            "mcpServers": servers("${CLAUDE_PLUGIN_ROOT}/bin/" + executable),
        })
    elif client == "cursor":
        write_json(folder / ".cursor-plugin/plugin.json", identity)
        write_json(folder / "mcp.json", {
            "mcpServers": servers("${CURSOR_PLUGIN_ROOT}/bin/" + executable),
        })
    elif client == "antigravity":
        # agy can accept a portable manifest yet silently omit its mcp.json.
        # The native format discovers both the skills and the local server.
        logo = "assets/icon.png"
        (folder / "assets").mkdir(parents=True)
        shutil.copy2(ROOT / "assets" / "ai-tweaker-icon.png", folder / logo)
        write_json(folder / "plugin.json", {
            "$schema": "https://antigravity.google/schemas/v1/plugin.json",
            **identity, "displayName": "AI Tweaker", "logo": logo,
        })
        write_json(folder / "mcp_config.json", {
            "mcpServers": servers(relative, cwd="${PLUGIN_ROOT}"),
        })
    elif client == "agent-plugin":
        write_json(folder / ".github/plugin/marketplace.json", {
            "name": "ai-tweaker-local", "owner": {"name": "AI Tweaker"},
            "plugins": [{"name": name, "source": "./", "description": identity["description"]}],
        })
        write_json(folder / "plugin.json", {
            "$schema": f"{SCHEMA}/plugin.schema.json", **identity, "license": "MIT",
            "keywords": ["ai-tweaker", "mcp", "permissions", "cleanup"],
        })
        write_json(folder / "mcp.json", {
            "$schema": f"{SCHEMA}/mcp.schema.json",
            "mcpServers": servers(relative, type="stdio"),
        })
    else:
        raise ValueError(f"Unknown client: {client}")
    return folder


def package(runtime, *, clients=CLIENTS, bundle=False):
    manifest = json.loads((HERE / "extension.json").read_text(encoding="utf-8"))
    executable = "ai-tweaker-mcp.exe" if os.name == "nt" else "ai-tweaker-mcp"
    if not (runtime / executable).is_file():
        raise ValueError(f"Missing MCP executable in {runtime}")
    if os.name == "nt":
        manifest["mcpServers"]["ai-tweaker"]["command"] += ".exe"
    WORK.mkdir(parents=True, exist_ok=True)
    DIST.mkdir(parents=True, exist_ok=True)
    version = manifest["version"]
    codex = json.loads((HERE / "codex" / "plugin.json").read_text(encoding="utf-8"))
    if codex["version"] != version or codex["name"] != manifest["name"]:
        raise ValueError("Inconsistent extension name or version")
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        root = Path(tmp)
        for client in clients:
            base = root / "clients" / client
            if client == "codex":
                folder = base / "ai-tweaker-codex"
                plugin = codex_marketplace(folder, executable)
            else:
                folder = base / ("ai-tweaker-local" if client == "claude" else "ai-tweaker")
                plugin = plugin_files(client, folder, manifest, executable)
            copy_shared(plugin)
            if bundle:
                continue
            copy_runtime(plugin, runtime)
            archive = DIST / f"ai-tweaker-{client}-{version}-{TARGET}.tar.gz"
            with tarfile.open(archive, "w:gz") as output:
                output.add(folder, arcname=folder.name, filter=public_metadata)
            print(archive)
        if bundle:
            # The installer puts this single runtime inside the selected client.
            copy_runtime(root, runtime)
            archive = DIST / f"ai-tweaker-plugins-{version}-{TARGET}.tar.gz"
            with tarfile.open(archive, "w:gz") as output:
                for name in ("bin", "clients"):
                    output.add(root / name, arcname=name, filter=public_metadata)
            print(archive)
    sums = []
    for archive in sorted(DIST.glob(f"ai-tweaker-*-{version}-{TARGET}.tar.gz")):
        with archive.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        sums.append(f"{digest}  {archive.name}\n")
    (DIST / "SHA256SUMS").write_text("".join(sums), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--bundle", action="store_true",
                        help="Package all client templates with one shared runtime for the installer")
    target.add_argument("--client", choices=CLIENTS, help="Build one package instead of the full set")
    target.add_argument("--codex-only", dest="client", action="store_const", const="codex",
                        help="Alias for --client codex")
    options = parser.parse_args()
    package(build_server(), clients=(options.client,) if options.client else CLIENTS,
            bundle=options.bundle)
