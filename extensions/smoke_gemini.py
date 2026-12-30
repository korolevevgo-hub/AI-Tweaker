"""Verify a trusted unpacked AI Tweaker extension in a disposable Gemini CLI profile."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory


SKILLS = {"ai-tweaker-cleanup", "ai-tweaker-security", "ai-tweaker-mcp-doctor"}


def smoke(executable: Path, extension: Path) -> None:
    manifest = json.loads((extension / "gemini-extension.json").read_text(encoding="utf-8"))
    if manifest.get("name") != "ai-tweaker" or set(manifest.get("mcpServers", {})) != {"ai-tweaker"}:
        raise ValueError("Expected the unpacked AI Tweaker Gemini extension")

    with TemporaryDirectory(prefix="AI Tweaker тест ") as directory:
        root = Path(directory).resolve()
        home, cwd, tmp = root / "home", root / "project", root / "tmp"
        config = home / ".gemini"
        for path in (config, cwd / ".gemini", tmp):
            path.mkdir(parents=True)
        # Stop .env discovery here, even if TMPDIR is inside a developer's checkout.
        (cwd / ".gemini" / ".env").touch()
        (config / "settings.json").write_text(json.dumps({
            "privacy": {"usageStatisticsEnabled": False},
            "telemetry": {"enabled": False},
            "general": {"enableAutoUpdate": False, "enableAutoUpdateNotification": False},
        }), encoding="utf-8")
        (config / "trustedFolders.json").write_text(json.dumps({
            str(cwd): "TRUST_FOLDER", str(extension): "TRUST_FOLDER",
        }), encoding="utf-8")
        paths = [str(executable.parent), os.defpath]
        if node := shutil.which("node"):
            paths.insert(0, str(Path(node).parent))
        env = {
            "HOME": str(home), "USERPROFILE": str(home), "GEMINI_CLI_HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"), "XDG_CACHE_HOME": str(home / ".cache"),
            "APPDATA": str(home / "Roaming"), "LOCALAPPDATA": str(home / "Local"),
            "TMPDIR": str(tmp), "TEMP": str(tmp), "TMP": str(tmp),
            "PATH": os.pathsep.join(paths), "LANG": "en_US.UTF-8", "NO_COLOR": "1",
            "CI": "true", "NO_BROWSER": "true", "DO_NOT_TRACK": "1",
            "GEMINI_TELEMETRY_ENABLED": "false", "GEMINI_CLI_NO_RELAUNCH": "1",
        }
        if os.name == "nt":
            env.update({k: os.environ[k] for k in ("SystemRoot", "ComSpec", "PATHEXT") if k in os.environ})

        def run(*args: str) -> str:
            result = subprocess.run(
                [str(executable), *args], env=env, cwd=cwd, timeout=60,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
            )
            if result.returncode:
                raise RuntimeError(f"gemini {' '.join(args)} failed\n{result.stdout}")
            return result.stdout

        run("extensions", "validate", str(extension))
        run("extensions", "install", "--consent", str(extension))
        try:
            listing = run("extensions", "list")
            if f"ai-tweaker ({manifest['version']})" not in listing:
                raise RuntimeError(f"Missing installed Gemini extension\n{listing}")
            skills = run("skills", "list")
            enabled = set(re.findall(r"^\s*(ai-tweaker-[a-z-]+)\s+\[Enabled\]", skills, re.MULTILINE))
            if enabled != SKILLS:
                raise RuntimeError(f"Unexpected enabled Gemini skills: {sorted(enabled)}\n{skills}")
            servers = run("mcp", "list")
            if not any(re.search(r"\bai-tweaker(?: \(from ai-tweaker\))?: .*\(stdio\) - Connected$", line)
                       for line in servers.splitlines()):
                raise RuntimeError(f"Gemini MCP connection failed\n{servers}")
        finally:
            run("extensions", "uninstall", "ai-tweaker")
        if "ai-tweaker" in run("extensions", "list"):
            raise RuntimeError("Gemini still lists ai-tweaker after uninstall")
        print("Gemini CLI OK — manifest validated, three skills enabled, MCP stdio connected, extension removed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("extension", type=Path, help="Trusted local directory containing gemini-extension.json")
    parser.add_argument("--gemini", type=Path, default=shutil.which("gemini"), help="Path to Gemini CLI")
    args = parser.parse_args()
    if args.gemini is None or not args.gemini.is_file():
        parser.error("provide --gemini or put Gemini CLI on PATH")
    smoke(args.gemini.absolute(), args.extension.resolve(strict=True))


if __name__ == "__main__":
    main()
