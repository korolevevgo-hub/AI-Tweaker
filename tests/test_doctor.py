import json
import os
import socket
import subprocess

import pytest

from ai_agent_cleaner import config_formats, doctor
from ai_agent_cleaner.workspace import MAX_BYTES, Workspace


@pytest.fixture
def home(tmp_path):
    return tmp_path.resolve()


def _write(root, source, content):
    path = root / source
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
    return path


def _codes(report):
    return [row["code"] for row in report["findings"]]


def test_empty_and_approval_only_are_never_scored(home):
    empty = doctor.diagnose(home)
    assert empty["score"] is None and empty["files"] == [] and not list(home.iterdir())
    _write(home, ".claude/settings.json", {"enableAllProjectMcpServers": True})
    result = doctor.diagnose(home)
    assert result["score"] is None and _codes(result) == ["approval"]


def test_optional_cli_sources_personal_only(home):
    target = {"httpUrl": "https://private_host.example/private_api"}
    _write(home, ".qwen/settings.json", {"mcpServers": {"private_name": target}})
    _write(home, ".gigacode/settings.json", {"mcpServers": {"other": dict(target, trust=True)}})
    assert doctor.diagnose(home)["files"] == []
    result = doctor.diagnose(home, include_cli=True)
    assert result["files"] == [".qwen/settings.json", ".gigacode/settings.json"]
    assert _codes(result) == ["trusted", "duplicate"]
    assert "private_" not in json.dumps(result)
    project = home / "project"
    _write(project, ".qwen/settings.json", {"mcpServers": {"private_name": target}})
    assert doctor.diagnose(home, project, include_cli=True)["files"] == []


def test_antigravity_diagnostics_respect_scope_and_recognize_remote_aliases(home):
    personal, project = ".gemini/config/mcp_config.json", ".agents/mcp_config.json"
    endpoint = "http://private-host.invalid/api?token=private-key"
    repo = home / "repo"
    _write(home, personal, {"mcpServers": {"private-a": {"serverUrl": endpoint}}})
    _write(home, ".gemini/settings.json", {"mcpServers": {"private-b": {"httpUrl": endpoint}}})
    _write(home, project, "bad file outside selected scope")
    _write(repo, personal, "bad file outside selected scope")
    _write(repo, project, {"mcpServers": {"private-c": {"url": "https://private.example/mcp"}}})
    result = doctor.diagnose(home, include_cli=True)
    assert result["files"] == [".gemini/settings.json", personal]
    assert _codes(result) == ["credentials", "credentials", "http", "http", "duplicate"]
    assert "private" not in json.dumps(result)
    scoped = doctor.diagnose(home, repo)
    assert scoped["files"] == [project] and scoped["entries"] == 1 and scoped["score"] == 100


def test_antigravity_plugin_disable_override_is_managed_by_the_client(home):
    source = config_formats.ANTIGRAVITY
    file = _write(home, source, {"mcpServers": {"plugin": {"disabled": True}, "local": {"command": "private"}}})
    workspace = Workspace(home)
    view = workspace.inspect("personal")
    plugin, local = view["items"]
    assert not view["warnings"] and plugin["enabled"] is False and plugin["id"] is None
    assert local["enabled"] is True and local["id"]
    assert doctor.diagnose(home)["findings"] == []
    with pytest.raises(ValueError):
        config_formats.toggle(source, file.read_bytes(), config_formats.parse(source, file.read_bytes())[0])
    workspace.apply(local["id"])
    assert json.loads(file.read_bytes())["mcpServers"]["plugin"] == {"disabled": True}


@pytest.mark.parametrize("server", [
    {"httpUrl": "https://private.example"}, {"sseUrl": "https://private.example"},
    {"command": "private", "serverUrl": "https://private.example"},
    {"url": "https://private.example", "serverUrl": "https://private.example"},
    {"serverUrl": "https://private.example", "type": "sse"},
    {"command": "private", "disabled": 1}, {"command": "private", "enabled": False},
    {"disabled": 1}, {"disabled": False}, {"disabled": True, "headers": {}},
])
def test_antigravity_fails_closed_for_ambiguous_mcp_settings(home, server):
    source = config_formats.ANTIGRAVITY
    file = _write(home, source, {"mcpServers": {"test": server}})
    result = doctor.diagnose(home)
    assert result["score"] is None and _codes(result) == ["transport"]
    assert "private" not in json.dumps(result)
    with pytest.raises(ValueError):
        config_formats.parse(source, file.read_bytes())
    with pytest.raises(ValueError):
        config_formats.insert(source, file.read_bytes(), "mcp", "additional", {"url": "https://example.test"})


def test_reports_never_return_config_values_or_run_tools(home, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("No network or command execution allowed")

    for module, name in [(socket, "getaddrinfo"), (socket, "create_connection"), (subprocess, "Popen"),
                         (os, "system")]:
        monkeypatch.setattr(module, name, forbidden)
    codex = _write(home, ".codex/config.toml", '''
[mcp_servers.private_name]
command = "private_path"
args = ["private_argument"]
env = {SECRET = "private_env"}
''')
    cursor = _write(home, ".cursor/mcp.json", {"mcpServers": {"private_name": {
        "url": "http://private_login:private_password@private_host.example/private_api?key=private_key"}}})
    gemini = _write(home, ".gemini/settings.json", {"mcpServers": {"another_name": {
        "httpUrl": "https://private_host.example/api?access_token=private_token", "trust": True}}})
    before = {p: p.read_bytes() for p in (codex, cursor, gemini)}
    result = doctor.diagnose(home)
    assert _codes(result) == ["trusted", "credentials", "credentials", "http", "conflict"]
    assert result["score"] == 15 and result["entries"] == 3
    assert "private_" not in json.dumps(result) and "another_name" not in json.dumps(result)
    assert str(home) not in json.dumps(result)
    assert before == {p: p.read_bytes() for p in before}


def test_project_is_isolated_and_compares_names_and_endpoints(home):
    _write(home, ".claude/settings.json", {"enableAllProjectMcpServers": True})
    project = home / "repo"
    command = {"command": "do-not-run", "args": ["private"]}
    _write(project, ".mcp.json", {"mcpServers": {"other": command}})
    _write(project, ".vscode/mcp.json", {"servers": {"vscode": command}})
    _write(project, ".cursor/mcp.json", {"mcpServers": {"vscode": {"url": "https://example.invalid"}}})
    _write(project, ".claude/settings.local.json", {"enableAllProjectMcpServers": True})
    result = doctor.diagnose(home, project)
    assert result["scope"] == "project" and result["entries"] == 3 and result["score"] == 75
    assert _codes(result) == ["approval", "conflict", "duplicate"]
    assert result["findings"][-1]["other"] == {"source": ".vscode/mcp.json", "index": 1}
    assert _codes(doctor.diagnose(home)) == ["approval"]
    with pytest.raises(ValueError):
        doctor.diagnose(home, home)


@pytest.mark.parametrize("server,code", [
    ({}, "transport"), ({"url": 2}, "transport"), ({"command": "  "}, "transport"),
    ({"url": "broken"}, "address"), ({"url": "http://:5000/a"}, "address"),
    ({"url": "https://a:100000"}, "address"), ({"url": "file:///tmp/secret"}, "address"),
    ({"url": "https://bad host"}, "address"), ({"url": "http://[bad"}, "address"),
    ({"command": "foo", "url": "https://example.invalid"}, "transport"),
    ({"command": "foo", "args": "wrong"}, "command"), ({"command": "foo", "args": [7]}, "command"),
    ({"type": "http", "command": "foo"}, "transport"), ({"trust": 1, "command": "abc"}, "transport"),
    ({"httpUrl": "https://example.invalid", "url": "https://example.invalid"}, "transport"),
    (False, "invalid"),
])
def test_bad_entry_with_valid_sibling_has_no_score(home, server, code):
    _write(home, ".gemini/settings.json", {"mcpServers": {"a": {"command": "private"}, "b": server}})
    result = doctor.diagnose(home)
    assert _codes(result) == [code] and result["findings"][0]["index"] == 2
    assert result["score"] is None and result["counts"]["incomplete"]


@pytest.mark.parametrize("bad", ['{"secret":"bad input"', '{"z":1,"z":2}', '[]', '{"mcpServers":[1]}',
                                  '{"mcpServers":{"x":NaN}}', "x" * (MAX_BYTES + 1)])
def test_bad_files_never_raise_a_score_or_leak_parser_errors(home, bad):
    _write(home, ".codex/config.toml", '[mcp_servers.one]\ncommand = "private"\n')
    _write(home, ".cursor/mcp.json", bad)
    result = doctor.diagnose(home)
    assert result["score"] is None and result["entries"] == 1
    assert "secret" not in json.dumps(result) and "private" not in json.dumps(result)


def test_loopback_and_https_have_no_plain_http_warning(home):
    urls = ["http://localhost:8989", "http://127.0.0.1:8080", "http://[::1]:8090", "https://example.invalid"]
    _write(home, ".cursor/mcp.json", {"mcpServers": {str(i): {"url": url} for i, url in enumerate(urls)}})
    result = doctor.diagnose(home)
    assert not result["findings"] and result["score"] == 100


def test_linked_files_are_not_followed(home):
    target = _write(home, "outside", {"mcpServers": {"a": {"command": "unknown"}}})
    folder = home / ".cursor"
    folder.mkdir()
    try:
        (folder / "mcp.json").symlink_to(target)
    except OSError as exc:
        pytest.skip(str(exc))
    result = doctor.diagnose(home)
    assert _codes(result) == ["unreadable"] and result["entries"] == 0 and result["score"] is None


@pytest.mark.skipif(os.name != "posix", reason="POSIX mode only")
def test_world_writable_configuration(home):
    config = _write(home, ".codex/config.toml", '[mcp_servers.one]\ncommand = "demo"\n')
    config.chmod(0o606)
    assert _codes(doctor.diagnose(home)) == ["writable"]


def test_bounded_report_still_scores_all_findings(home):
    servers = {str(i): {"url": f"http://example.invalid/{i}"} for i in range(doctor._MAX_ROWS + 12)}
    _write(home, ".cursor/mcp.json", {"mcpServers": servers})
    result = doctor.diagnose(home)
    assert result["omitted"] == 12 and result["score"] == 0
    assert len(result["findings"]) == doctor._MAX_ROWS and result["counts"]["warning"] == len(servers)
    servers = {str(i): {"command": "runner"} for i in range(doctor._MAX_ENTRIES + 1)}
    _write(home, ".cursor/mcp.json", {"mcpServers": servers})
    assert _codes(doctor.diagnose(home)) == ["limit"]
    assert doctor.diagnose(home)["score"] is None


def test_incomplete_files_cannot_hide_a_later_high_risk(home):
    servers = {str(i): {} for i in range(doctor._MAX_ROWS)}
    servers["unsupported"] = {"httpUrl": "https://example.invalid", "command": "runner"}
    servers["secret"] = {"url": "https://example.invalid/?access_token=hidden"}
    _write(home, ".cursor/mcp.json", {"mcpServers": servers})
    result = doctor.diagnose(home)
    assert result["score"] is None and _codes(result)[0] == "credentials"
    assert result["counts"]["incomplete"] == doctor._MAX_ROWS + 1
    assert "hidden" not in json.dumps(result)
