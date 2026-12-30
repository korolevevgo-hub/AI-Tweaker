"""Check the real archive layouts without PyInstaller or a coding agent."""

import hashlib
import json
import os
import sys
import tarfile

import pytest

from extensions import build


def test_archives(tmp_path, monkeypatch):
    if sys.version_info < (3, 11):
        pytest.skip("The extension builder requires Python 3.11+")
    output = tmp_path / "dist"
    monkeypatch.setattr(build, "WORK", tmp_path / "work")
    monkeypatch.setattr(build, "DIST", output)
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    exe = "ai-tweaker-mcp.exe" if os.name == "nt" else "ai-tweaker-mcp"
    binary = runtime / exe
    binary.write_bytes(b"test runtime")
    binary.chmod(0o755)
    (runtime / "_internal").mkdir()
    (runtime / "_internal" / "data.bin").write_bytes(b"support file")
    build.package(runtime, clients=("agent-plugin",))
    assert len(list(output.glob("*.tar.gz"))) == 1
    assert next(output.glob("*.tar.gz")).name.startswith("ai-tweaker-agent-plugin-")
    build.package(runtime)
    expected = json.loads((build.HERE / "extension.json").read_text(encoding="utf-8"))
    clients = {
        "codex": (".codex-plugin/plugin.json", ".mcp.json", "."),
        "claude": (".claude-plugin/plugin.json", ".mcp.json", "${CLAUDE_PLUGIN_ROOT}"),
        "cursor": (".cursor-plugin/plugin.json", "mcp.json", "${CURSOR_PLUGIN_ROOT}"),
        "agent-plugin": ("plugin.json", "mcp.json", "."),
        "kimi": ("kimi.plugin.json", None, "."),
        "gemini": ("gemini-extension.json", None, "${extensionPath}"),
        "gigacode": ("gigacode-extension.json", None, "${extensionPath}"),
        "qwen": ("qwen-extension.json", None, "${extensionPath}"),
    }
    hashes = {name: digest for digest, name in
              (line.split("  ") for line in (output / "SHA256SUMS").read_text().splitlines())}
    assert len(hashes) == len(clients)
    for client, (manifest, config, prefix) in clients.items():
        archive = output / f"ai-tweaker-{client}-{expected['version']}-{build.TARGET}.tar.gz"
        assert hashlib.sha256(archive.read_bytes()).hexdigest() == hashes[archive.name]
        with tarfile.open(archive) as bundle:
            members = bundle.getmembers()
            assert all((m.isdir() or m.isfile()) and not m.uid and not m.gid for m in members)
            root = members[0].name
            plugin = f"{root}/plugins/ai-tweaker" if client in ("claude", "codex") else root

            def read(name):
                return json.load(bundle.extractfile(f"{plugin}/{name}"))

            meta = read(manifest)
            assert meta["name"] == "ai-tweaker" and meta["version"] == expected["version"]
            connection = read(config) if config else meta
            assert set(connection["mcpServers"]) == {"ai-tweaker"}
            entry = connection["mcpServers"]["ai-tweaker"]
            assert entry["command"] == f"{prefix}/bin/{exe}" and entry["args"] == []
            server = bundle.getmember(f"{plugin}/bin/{exe}")
            assert bundle.extractfile(server).read() == binary.read_bytes()
            assert bundle.extractfile(f"{plugin}/bin/_internal/data.bin").read() == b"support file"
            if os.name != "nt":
                assert server.mode & 0o111
            assert {m.name for m in members if m.name.endswith("/SKILL.md")} == {
                f"{plugin}/skills/ai-tweaker-{skill}/SKILL.md" for skill in ("cleanup", "mcp-doctor", "security")
            }
            if client == "agent-plugin":
                assert meta["$schema"] == build.SCHEMA + "/plugin.schema.json"
                assert connection["$schema"] == build.SCHEMA + "/mcp.schema.json"
                assert entry["type"] == "stdio"
                assert read(".github/plugin/marketplace.json")["plugins"][0]["source"] == "./"
            if client == "claude":
                market = json.load(bundle.extractfile(f"{root}/.claude-plugin/marketplace.json"))
                assert market["name"] == root
                assert market["plugins"][0]["source"] == "./plugins/ai-tweaker"
