"""CI harness for the shipped shell scripts. Only the test driver uses Python."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


SITE = Path(__file__).resolve().parents[2] / "site"
VERSION = "0.4.0"
HOST = f"{sys.platform}-{platform.machine().lower()}"
WINDOWS = os.name == "nt"
EXE = "ai-tweaker-mcp.exe" if WINDOWS else "ai-tweaker-mcp"
HASHES = {
    "darwin-arm64": "87c7d3e25cb23318afd3d9f77dea53fba4bef16d3c6646bf4d805db76513f68e",
    "darwin-x86_64": "b0b034b692c112c00578ee961a4b98133b760f77274c1e100d177eb4dab8d4c8",
    "linux-x86_64": "88e6c17a91de1604700940221ed66568fbfa2e860af6f8968dc3696427c21f99",
    "win32-amd64": "85761d889f41b86211ff3101cd4b18005abc1eb78d3874e9f40c857f42dfd82f",
}


def check(shell, work, bundle, online):
    home, cwd, tmp = (work / name for name in ("test home", "project", "tmp"))
    for folder in (home, cwd, tmp):
        folder.mkdir(parents=True)
    env = dict(HOME=str(home), USERPROFILE=str(home), TMPDIR=str(tmp), TMP=str(tmp), TEMP=str(tmp),
               LANG="en_US.UTF-8", PATH=os.defpath, NO_COLOR="1")
    if WINDOWS:
        for key in ("SystemRoot", "SystemDrive", "WINDIR", "ComSpec", "PATHEXT", "PROCESSOR_ARCHITECTURE",
                    "OS", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData"):
            if key in os.environ:
                env[key] = os.environ[key]
        env.update(PATH=str(Path(env["SystemRoot"]) / "System32"), APPDATA=str(home / "Roaming"),
                   LOCALAPPDATA=str(home / "Local"), SCRIPT=str(SITE / "install.ps1"),
                   POWERSHELL_TELEMETRY_OPTOUT="1")
    # Match the website commands. sh gets the complete script on stdin, while
    # PowerShell runs the downloaded text as a script block without a file path.
    def run(*args, fail=False):
        if WINDOWS:
            invocation = "& ([scriptblock]::Create([IO.File]::ReadAllText($env:SCRIPT))) "
            invocation += " ".join("'" + str(a).replace("'", "''") + "'" if isinstance(a, Path) else a
                                   for a in args)
            command = [shell, "-NoProfile", "-NonInteractive", "-Command", invocation]
            source = b""
        else:
            command = [shell, "-s", "--", *args]
            source = (SITE / "install.sh").read_bytes()
        result = subprocess.run(command, input=source, cwd=cwd, env=env, timeout=180,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        output = result.stdout.decode("utf-8", errors="replace")
        if bool(result.returncode) != fail:
            raise AssertionError(f"{shell} {args} exited {result.returncode}\n{output}")
        return output

    qwen = home / ".qwen/settings.json"
    qwen.parent.mkdir()
    qwen.write_bytes(b'{"private_marker":true}')
    plugin = home / ".cursor/plugins/local/ai-tweaker"
    store = home / ".local/share/ai-tweaker/plugins" / VERSION
    local = ("--bundle", bundle)
    run("cursor", "--dry-run")
    dry = run("agy", "--dry-run")
    assert dry == run("antigravity", "--dry-run") and "antigravity" in dry
    # The CLI stores conversations here. Only the dedicated log folder may be offered.
    agy = home / ".gemini/antigravity-cli"
    (agy / "cache").mkdir(parents=True)
    (agy / "cache/last_conversations.json").write_bytes(b"private_marker")
    (agy / "settings.json").write_bytes(b'{"toolPermission":"always-proceed"}')
    bad = cwd / "bad.tar.gz"
    bad.write_bytes(b"corrupt")
    error = run("cursor", "--bundle", bad, fail=True)
    assert "sha" in error.lower() or "checksum" in error.lower(), error
    assert not plugin.exists() and not store.exists()

    html = cwd / "smoke.html"
    report = ("report", "--lang", "en", "--html", html.name)
    summary = run(*report, *(() if online else local))
    page = html.read_text(encoding="utf-8")
    for text in (summary, page):
        assert "Qwen Code" in text and "private_marker" not in text, text[:400]
        assert "Google Antigravity" in text and "Antigravity CLI" in text and "Gemini CLI" not in text
    assert page.rstrip().endswith("</html>") and "AI Tweaker" in page
    assert "<html" in page and "<script" not in page and str(home) not in page
    assert not plugin.exists() and not store.exists()
    if not WINDOWS:
        assert html.stat().st_mode & 0o077 == 0
    html.write_bytes(b"keep")
    run(*report, *local, fail=True)
    assert html.read_bytes() == b"keep"

    # Exercise the native layout even on runners without the Antigravity CLI.
    # Record the two commands without contacting a real client or account.
    shim = tmp / ("agy.cmd" if WINDOWS else "agy")
    if WINDOWS:
        shim.write_bytes(b'@echo off\r\nif not exist "%~3\\mcp_config.json" exit /b 1\r\necho %1 %2\r\nexit /b 0\r\n')
    else:
        shim.write_bytes(b'#!/bin/sh\ntest -f "$3/mcp_config.json" || exit 1\necho "$1 $2"\n')
        shim.chmod(0o700)
    env["PATH"] = str(tmp) + os.pathsep + env["PATH"]
    registration = run("agy", "--no-report", *local)
    assert registration.index("plugin validate") < registration.index("plugin install")
    native = store / "antigravity/ai-tweaker"
    assert json.loads((native / "plugin.json").read_text(encoding="utf-8"))["version"] == VERSION
    assert len(list((native / "skills").glob("*/SKILL.md"))) == 3
    servers = json.loads((native / "mcp_config.json").read_text(encoding="utf-8"))["mcpServers"]
    entry = servers["ai-tweaker"]
    assert entry["command"] == f"./bin/{EXE}" and entry["cwd"] == "${PLUGIN_ROOT}"
    assert (native / "bin" / EXE).is_file()
    install = ("cursor", "--no-report", *local)
    run(*install)
    manifest = plugin / ".cursor-plugin/plugin.json"
    assert json.loads(manifest.read_text(encoding="utf-8"))["version"] == VERSION
    assert (plugin / "bin" / EXE).is_file()
    assert len(list((plugin / "skills").glob("*/SKILL.md"))) == 3
    run(*install)  # Identical files are safe to reuse.
    manifest.write_bytes(b"user edit")
    run(*install, fail=True)
    assert manifest.read_bytes() == b"user edit"

    output = run("mcp", "--lang", "en", *local)
    assert "Qwen Code" in output, "Expected the first report after setup"
    snippet, _ = json.JSONDecoder().raw_decode(output[output.index("{"):])
    entry = snippet["mcpServers"]["ai-tweaker"]
    expected = store / "mcp/ai-tweaker/bin" / EXE
    assert expected.samefile(entry["command"]) and entry["args"] == []
    assert qwen.read_bytes() == b'{"private_marker":true}'
    assert (agy / "cache/last_conversations.json").read_bytes() == b"private_marker"
    print(f"{HOST} {shell} passed integrity, report, collision, Antigravity, Cursor and MCP checks")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, help="Use a local release archive and skip network checks")
    args = parser.parse_args()
    # Keep nested native library paths below Windows PowerShell 5's MAX_PATH.
    with TemporaryDirectory(prefix="AIT ", dir=os.environ.get("RUNNER_TEMP")) as folder:
        root = Path(folder).resolve()
        if args.bundle:
            bundle = args.bundle.resolve()
        else:
            name = f"ai-tweaker-plugins-{VERSION}-{HOST}.tar.gz"
            url = f"https://github.com/korolevevgo-hub/AI-Tweaker/releases/download/plugins-v{VERSION}/{name}"
            bundle = root / name
            subprocess.run(["curl.exe" if WINDOWS else "curl", "-q", "-fsSL", "--retry", "3",
                            "--proto", "=https", "-o", bundle, url], timeout=180, check=True)
        assert hashlib.sha256(bundle.read_bytes()).hexdigest() == HASHES[HOST]
        shells = ("powershell.exe", "pwsh.exe") if WINDOWS else ("/bin/sh",)
        for index, name in enumerate(shells):
            shell = shutil.which(name)
            assert shell, f"Missing shell {name}"
            check(shell, root / str(index), bundle, not args.bundle)


if __name__ == "__main__":
    main()
