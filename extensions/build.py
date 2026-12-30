"""Package AI Tweaker for Codex, Qwen Code and GigaCode on this host."""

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


def build_server(*, codex=False):
    package = ROOT / "src" / "ai_agent_cleaner"
    work = WORK / "codex" if codex else WORK
    work.mkdir(parents=True, exist_ok=True)
    # Avoid onefile's temporary extraction and OS semaphore during Codex startup.
    subprocess.run([
        sys.executable, "-m", "PyInstaller", "--onedir" if codex else "--onefile",
        "--console", "--noupx",
        "--noconfirm", "--log-level", "WARN", "--name", "ai-tweaker-mcp",
        "--specpath", str(work), "--workpath", str(work / "work"),
        "--distpath", str(work / "dist"), "--paths", str(package.parent),
        "--add-data", f"{package / 'agents.json'}:ai_agent_cleaner",
        "--copy-metadata", "mcp", str(HERE / "ai_tweaker_mcp.py"),
    ], check=True, cwd=ROOT, env={**os.environ, "PYINSTALLER_CONFIG_DIR": str(WORK)})
    if codex:
        return work / "dist" / "ai-tweaker-mcp"
    return work / "dist" / ("ai-tweaker-mcp.exe" if os.name == "nt" else "ai-tweaker-mcp")


def copy_shared(folder):
    shutil.copy2(ROOT / "LICENSE", folder)
    for skill in sorted((HERE / "skills").glob("*/SKILL.md")):
        target = folder / "skills" / skill.parent.name
        target.mkdir(parents=True)
        shutil.copy2(skill, target)


def codex_marketplace(root, runtime):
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
    if os.name == "nt":
        mcp["mcpServers"]["ai-tweaker"]["command"] += ".exe"
    (plugin / ".mcp.json").write_text(json.dumps(mcp, indent=2) + "\n", encoding="utf-8")
    # Codex skips links when copying to the plugin cache. Materialize runtime
    # libraries (including _internal/Python) but skip framework alias directories.
    def skip_aliases(directory, names):
        return [name for name in names if (Path(directory) / name).is_symlink()
                and (Path(directory) / name).is_dir()]

    shutil.copytree(runtime, plugin / "bin", ignore=skip_aliases)
    copy_shared(plugin)


def public_metadata(info):
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def package(binary=None, codex_runtime=None):
    manifest = json.loads((HERE / "extension.json").read_text(encoding="utf-8"))
    if os.name == "nt":
        manifest["mcpServers"]["ai-tweaker"]["command"] += ".exe"
    DIST.mkdir(parents=True, exist_ok=True)
    version = manifest["version"]
    if codex_runtime:
        plugin = json.loads((HERE / "codex" / "plugin.json").read_text(encoding="utf-8"))
        if plugin["version"] != version or plugin["name"] != manifest["name"]:
            raise ValueError("Inconsistent extension name or version")
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        for client in ("qwen", "gigacode", "codex"):
            if client == "codex":
                if not codex_runtime:
                    continue
                folder = Path(tmp) / "ai-tweaker-codex"
                codex_marketplace(folder, codex_runtime)
            else:
                if not binary:
                    continue
                folder = Path(tmp) / client / "ai-tweaker"
                (folder / "bin").mkdir(parents=True)
                shutil.copy2(binary, folder / "bin" / binary.name)
                copy_shared(folder)
                (folder / f"{client}-extension.json").write_text(
                    json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
            archive = DIST / f"ai-tweaker-{client}-{version}-{TARGET}.tar.gz"
            with tarfile.open(archive, "w:gz") as bundle:
                bundle.add(folder, arcname=folder.name, filter=public_metadata)
            print(archive)
    sums = []
    for archive in sorted(DIST.glob(f"ai-tweaker-*-{version}-{TARGET}.tar.gz")):
        with archive.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        sums.append(f"{digest}  {archive.name}\n")
    (DIST / "SHA256SUMS").write_text("".join(sums), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codex-only", action="store_true")
    options = parser.parse_args()
    package(None if options.codex_only else build_server(), build_server(codex=True))
