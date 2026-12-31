import json
import os

import pytest

from ai_agent_cleaner.security_audit import audit
from ai_agent_cleaner.workspace import MAX_BYTES


@pytest.fixture
def home(tmp_path):
    return tmp_path.resolve()


def _file(root, source, data):
    path = root / source
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _ids(result):
    return [f["id"] for f in result["findings"]]


@pytest.mark.parametrize("extra", [b'profile="work"', b'[permissions]', b'default_permissions=":workspace"'])
def test_full_access_with_a_custom_profile_only_offers_manual_review(home, extra):
    _file(home, ".codex/config.toml", b'sandbox_mode="danger-full-access"\n' + extra)
    finding = audit(home)["findings"][0]
    assert finding["id"] == "codex_full_access" and finding["tab"] == "manual"


def test_missing_agents_are_not_created(home):
    assert audit(home) == {"scope": "personal", "checked": 0, "missing": 4, "findings": []}
    assert not list(home.iterdir())


@pytest.mark.parametrize("setting", [b'sandbox_mode="danger-full-access"', b'default_permissions=":danger-full-access"'])
def test_personal_risks_are_static_bounded_and_read_only(home, setting):
    codex = setting + b'''
[mcp_servers.private_key]
url = "http://secret_user:secret_pass@secret_host:9123/secret_path"
[mcp_servers.secret_name]
url = "http://example.invalid"
'''
    claude = b'''{
      "permissions": {"defaultMode":"bypassPermissions", "allow":["Bash(*)","PowerShell","Edit(secret_path)"]},
      "enableAllProjectMcpServers":true, "env":{"TOKEN":"secret_value"}
    }'''
    a = _file(home, ".codex/config.toml", codex)
    b = _file(home, ".claude/settings.json", claude)
    report = audit(home)
    assert report["checked"] == 2 and report["missing"] == 2
    assert report["findings"][0]["tab"] == "codex"
    assert _ids(report) == ["codex_full_access", "claude_bypass", "claude_auto_mcp",
                            "codex_http", "claude_bash", "claude_powershell"]
    assert [row["severity"] for row in report["findings"]] == ["high"] * 3 + ["warning"] * 3
    assert all(set(row) == {"id", "severity", "agent", "title", "description", "advice", "tab"}
               for row in report["findings"])
    for value in ("secret_", "private_key", "example.invalid", home.name):
        assert value not in json.dumps(report)
    assert a.read_bytes() == codex and b.read_bytes() == claude
    assert audit(home) == report


def test_project_excludes_personal_layers_and_never_targets_personal_restrictions(home):
    _file(home, ".claude/settings.json", b'{"permissions":{"defaultMode":"bypassPermissions"}}')
    project = home / "secret_project"
    _file(project, ".claude/settings.json", b'{"permissions":{"allow":["Bash"]}}')
    _file(project, ".claude/settings.local.json",
          b'{"permissions":{"allow":["Bash"], "defaultMode":"bypassPermissions"}}')
    _file(project, ".mcp.json", b'{"mcpServers":{"secret_server":{"url":"http://192.0.2.1:8000"}}}')
    _file(project, ".codex/config.toml", b'[sandbox_workspace_write]\nnetwork_access=true')
    assert _ids(audit(home)) == ["claude_bypass"]
    report = audit(home, project)
    assert report["scope"] == "project" and report["checked"] == 4 and report["missing"] == 1
    assert _ids(report) == ["codex_network", "claude_bash", "claude_local_bash", "shared_mcp_http",
                            "claude_local_bypass"]
    assert report["findings"][-1]["severity"] == "info"
    assert all(row["tab"] in ("manual", "mcp") for row in report["findings"])
    assert "secret_" not in json.dumps(report)
    with pytest.raises(ValueError):
        audit(home, home)
    with pytest.raises(ValueError):
        audit(home, project / "..")


def test_no_alarm_for_disabled_servers_loopback_and_narrow_or_denied_shell_rules(home):
    _file(home, ".codex/config.toml", b'''
sandbox_mode = "read-only"
approval_policy = "never"
[sandbox_workspace_write]
network_access = true
[mcp_servers.disabled]
enabled = false
url = "http://example.invalid"
[mcp_servers.loopback]
url = "http://127.0.0.4"
[mcp_servers.ipv6]
url = "http://[::1]:8876"
[mcp_servers.local]
url = "HTTP://LOCALHOST.:9000"
[mcp_servers.https]
url = "https://example.invalid"
''')
    _file(home, ".claude/settings.json", b'''{"permissions":{
        "defaultMode":"bypassPermissions", "disableBypassPermissionsMode":"disable",
        "allow":["Bash(git status)","Bash","PowerShell(*)"], "deny":["Bash(*)"], "ask":["PowerShell"]
    }}''')
    assert audit(home) == {"scope": "personal", "checked": 2, "missing": 2, "findings": []}


@pytest.mark.parametrize("data", [
    b'{"permissions":false}', b'{"permissions":{},"permissions":{"secret":1}}', b'{"secret":NaN}',
    b'{"permissions":{"allow":"secret"}}', b'{"enableAllProjectMcpServers":"secret"}',
    b'{"permissions":{"defaultMode":["secret"]}}', b'{"secret":', b'\xffsecret',
])
def test_invalid_private_settings_have_no_raw_parser_output(home, data):
    _file(home, ".claude/settings.json", data)
    report = audit(home)
    assert _ids(report) == ["claude_invalid"] and report["checked"] == 0 and report["missing"] == 3
    assert "secret" not in repr(report)


@pytest.mark.parametrize("data", [
    b'[private', b'sandbox_mode = ["private"]', b'[mcp_servers.private]\nurl = 3',
    b'[mcp_servers.private]\nenabled = "yes"', b'[mcp_servers.private]\nurl = "http://[private"',
])
def test_invalid_codex_files_warn_without_private_values(home, data):
    _file(home, ".codex/config.toml", data)
    report = audit(home)
    assert _ids(report) == ["codex_invalid"] and report["checked"] == 0 and report["missing"] == 3
    assert "private" not in repr(report)


def test_unsafe_files_are_skipped_and_never_include_their_content(home):
    config = _file(home, ".codex/config.toml", b'default_permissions=":danger-full-access"')
    os.link(config, home / "alias")
    _file(home, ".claude/settings.json", b'{}' + b' ' * MAX_BYTES)
    report = audit(home)
    assert _ids(report) == ["codex_unreadable", "claude_unreadable"]
    assert not report["checked"] and report["missing"] == 2


@pytest.mark.skipif(os.name != "posix", reason="POSIX mode bits only")
def test_world_writable_config_is_reported_without_changing_mode(home):
    config = _file(home, ".codex/config.toml", b'default_permissions="secret_profile"')
    config.chmod(0o606)
    report = audit(home)
    assert _ids(report) == ["codex_writable", "codex_profile"]
    assert "secret" not in repr(report)
    assert config.stat().st_mode & 0o777 == 0o606
