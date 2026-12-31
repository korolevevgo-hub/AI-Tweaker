"""Antigravity CLI global restrictions, audit privacy and MCP scope separation."""

import codecs
import json
import os

import pytest

from ai_agent_cleaner import antigravity_permissions as agy
from ai_agent_cleaner import config_formats
from ai_agent_cleaner.permissions import Permissions
from ai_agent_cleaner.security_audit import audit
from ai_agent_cleaner.workspace import Conflict


ORIGINAL = codecs.BOM_UTF8 + (
    b'{\r\n  "toolPermission":"always-proceed", "allowNonWorkspaceAccess": true,\r\n'
    b'  "agentMode": "auto", "precise": 0.123456789012345678901,\r\n'
    b'  "permissions":{"deny":["command(private-command)"],"ask":["mcp(private-server/call)"],'
    b'"allow":["mcp(*)","command(*)","write_file(*)","command(private)"]}}\r\n'
)


def _file(home, source, data):
    path = home / source
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _agent(panel):
    return next(row for row in panel.inspect()["agents"] if row["id"] == "antigravity")


def _control(panel, name):
    return next(item for item in _agent(panel)["controls"] if item["id"] == name)


@pytest.mark.parametrize("name", ["strict", "workspace", "command", "mcp"])
def test_review_and_undo_preserve_other_settings(tmp_path, name):
    home = tmp_path.resolve()
    file = _file(home, agy.SOURCE, ORIGINAL)
    panel = Permissions(home)
    control = _control(panel, name)
    assert "private" not in repr(control) and file.read_bytes() == ORIGINAL
    assert panel.apply(control["key"])["changed"]
    saved = file.read_bytes()
    expected = json.loads(ORIGINAL)
    if name == "strict":
        expected["toolPermission"] = "strict"
    elif name == "workspace":
        expected["allowNonWorkspaceAccess"] = False
    else:
        expected["permissions"]["deny"].append(name + "(*)")
    assert json.loads(saved) == expected
    assert saved.startswith(codecs.BOM_UTF8) and b"0.123456789012345678901" in saved
    assert saved.count(b"\r\n") == ORIGINAL.count(b"\r\n")
    restricted = _control(panel, name)
    assert restricted["blocked"] and "key" not in restricted
    with pytest.raises(ValueError):
        agy.restrict(saved, name)
    assert panel.apply(_agent(panel)["undo"]["key"])["changed"]
    assert file.read_bytes() == ORIGINAL


@pytest.mark.parametrize("data", [b'{}', b'{"permissions":{}}', b'{"permissions":{"deny":[]}}'])
def test_deny_missing_lists_and_never_relax_strict_or_unset_defaults(data):
    saved = agy.restrict(agy.restrict(data, "strict"), "command")
    assert json.loads(saved) == {"toolPermission": "strict", "permissions": {"deny": ["command(*)"]}}
    for field in ("unknown", "workspace", "strict", "command"):
        with pytest.raises(ValueError):
            agy.restrict(saved, field)


@pytest.mark.parametrize("data", [
    b'{"toolPermission":"private-mode"}', b'{"toolPermission":"strict","toolPermission":"always-proceed"}',
    b'{"allowNonWorkspaceAccess":1}', b'{"permissions":{"deny":["command(*)",4]}}',
    b'{"permissions":{"ask":"private"}}', b'{"permissions":{"allow":[null]}}', b'{"permissions":false}',
    b'{"a":NaN}', b'{"private":', b'[]', b'\xff',
])
def test_bad_files_generate_no_actions_and_no_raw_messages(tmp_path, data):
    home = tmp_path.resolve()
    path = _file(home, agy.SOURCE, data)
    panel = Permissions(home)
    view = _agent(panel)
    assert view["notice"] and not view["controls"] and not panel.actions
    report = audit(home)
    assert [row["id"] for row in report["findings"]] == ["antigravity_invalid"]
    assert report["missing"] == 3 and not report["checked"]
    assert "private" not in repr((view, report)) and path.read_bytes() == data


def test_reject_stale_or_linked_settings(tmp_path):
    home = tmp_path.resolve()
    file = _file(home, agy.SOURCE, ORIGINAL)
    panel = Permissions(home)
    before = _control(panel, "mcp")["key"]
    file.write_bytes(b"{}")
    with pytest.raises(Conflict):
        panel.apply(before)
    before = _control(panel, "strict")["key"]
    os.link(file, home / "other")
    with pytest.raises(Conflict):
        panel.apply(before)
    assert not _agent(panel)["controls"] and file.read_bytes() == b"{}"


def test_read_only_findings_are_static_and_follow_rule_precedence(tmp_path):
    home = tmp_path.resolve()
    config = _file(home, agy.SOURCE, ORIGINAL)
    report = audit(home)
    assert [row["id"] for row in report["findings"]] == [
        "antigravity_proceed", "antigravity_workspace", "antigravity_command",
        "antigravity_mcp", "antigravity_wildcard",
    ]
    assert report["findings"][0]["severity"] == "high"
    assert all(row["tab"] == "antigravity" for row in report["findings"])
    assert "private" not in repr(report) and config.read_bytes() == ORIGINAL
    config.write_bytes(agy.restrict(agy.restrict(ORIGINAL, "strict"), "workspace"))
    assert not audit(home)["findings"]
    config.write_bytes(b'{"permissions":{"allow":["mcp(*)","command(*)","command(git status)"],'
                       b'"ask":["mcp(*)"],"deny":["command(*)"]}}')
    assert not audit(home)["findings"]


@pytest.mark.parametrize("field", ["serverUrl", "url"])
def test_only_active_remote_antigravity_http_servers_in_the_correct_scope(tmp_path, field):
    home = tmp_path.resolve()
    project = home / "repo"
    risky = json.dumps({"mcpServers": {"private": {field: "http://secret_user:secret_pass@secret.invalid"}}}).encode()
    safe = b'{"mcpServers":{"x":{"serverUrl":"http://127.0.0.1"},"y":{"url":"http://host","disabled":true}}}'
    _file(home, config_formats.ANTIGRAVITY, risky)
    _file(project, config_formats.ANTIGRAVITY_PROJECT, safe)
    _file(project, agy.SOURCE, ORIGINAL)
    result = audit(home)
    assert [row["id"] for row in result["findings"]] == ["agymcp_http"]
    assert result["findings"][0]["tab"] == "mcp"
    assert "private" not in repr(result) and "secret" not in repr(result)
    assert audit(home, project) == {"scope": "project", "checked": 1, "missing": 4, "findings": []}
    _file(home, config_formats.ANTIGRAVITY, safe)
    _file(project, config_formats.ANTIGRAVITY_PROJECT, risky)
    assert [row["id"] for row in audit(home, project)["findings"]] == ["agymcp_http"]
    assert not audit(home)["findings"]
