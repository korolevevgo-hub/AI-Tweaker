"""Install trusted local release archives in disposable CLI profiles, without model calls."""

import argparse
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


SKILLS = {"ai-tweaker-cleanup", "ai-tweaker-security", "ai-tweaker-mcp-doctor"}


def smoke(client: str, executable: Path, archive: Path) -> None:
    with TemporaryDirectory(prefix="AI Tweaker тест ") as directory:
        root = Path(directory).resolve()
        home, cwd, tmp = root / "home", root / "project", root / "tmp"
        for path in (home, cwd, tmp):
            path.mkdir()
        env = {
            "HOME": str(home), "USERPROFILE": str(home),
            "APPDATA": str(home / "Roaming"), "LOCALAPPDATA": str(home / "Local"),
            "TMPDIR": str(tmp), "TEMP": str(tmp), "TMP": str(tmp),
            "PATH": os.pathsep.join((str(executable.parent), os.defpath, "/opt/homebrew/bin")),
            "LANG": "en_US.UTF-8", "CI": "true", "NO_COLOR": "1", "DO_NOT_TRACK": "1",
            "QWEN_TELEMETRY_ENABLED": "false", "GIGACODE_TELEMETRY_ENABLED": "false",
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
                raise RuntimeError(f"{client} {' '.join(args)} failed\n{result.stdout}")
            return result.stdout

        run("extensions", "install", "--consent", str(archive))
        try:
            listing = run("extensions", "list")
            missing = SKILLS.difference(line.strip() for line in listing.splitlines())
            if missing:
                raise RuntimeError(f"{client} missing skills {sorted(missing)}\n{listing}")
            servers = run("mcp", "list")
            if not any("ai-tweaker:" in line and "(stdio) - Connected" in line
                       for line in servers.splitlines()):
                raise RuntimeError(f"{client} MCP connection failed\n{servers}")
        finally:
            run("extensions", "uninstall", "ai-tweaker")
        if "ai-tweaker" in run("extensions", "list"):
            raise RuntimeError(f"{client} still lists ai-tweaker after uninstall")
        print(f"{client} OK — three skills, MCP stdio connected, extension removed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, required=True, help="Local directory of trusted archives")
    parser.add_argument("--qwen", type=Path, help="Path to the Qwen Code CLI")
    parser.add_argument("--gigacode", type=Path, help="Path to the GigaCode CLI")
    args = parser.parse_args()
    if not (args.qwen or args.gigacode):
        parser.error("provide at least one of --qwen or --gigacode")
    version = json.loads(Path(__file__).with_name("extension.json").read_text(encoding="utf-8"))["version"]
    for client in ("qwen", "gigacode"):
        executable = getattr(args, client)
        if executable is None:
            continue
        archives = list(args.dist.resolve().glob(f"ai-tweaker-{client}-{version}-*.tar.gz"))
        if len(archives) != 1:
            parser.error(f"expected exactly one {client} archive in {args.dist}, got {len(archives)}")
        smoke(client, executable.absolute(), archives[0])


if __name__ == "__main__":
    main()
