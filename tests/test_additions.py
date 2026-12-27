"""End-to-end planning and undo on disposable personal and project configurations."""

import json

import pytest

from ai_agent_cleaner import additions, config_formats, rules
from ai_agent_cleaner.workspace import Conflict, Workspace


def preview(workspace, kind="mcp", source=config_formats.CODEX, **fields):
    return additions.dispatch(workspace, dict(action="preview", context=workspace.add_context,
                                              source=source, kind=kind, **fields))


def apply(workspace, plan):
    return additions.dispatch(workspace, {"action": "apply", "key": plan["key"]})


@pytest.fixture
def personal(tmp_path):
    home = tmp_path.resolve() / "home"
    home.mkdir(mode=0o700)
    workspace = Workspace(home)
    workspace.inspect("personal")
    return workspace


@pytest.mark.parametrize("scope,target", [
    (scope, target) for scope in ("personal", "project") for target in additions.targets(scope)
])
def test_every_offered_target_can_be_created_discovered_and_undone(personal, scope, target):
    root = personal.home
    if scope == "project":
        root = root / "example"
        root.mkdir()
    location = dict(scope=scope, value=str(root) if scope == "project" else None)
    personal.inspect(**location)
    kind = target["kind"]
    if kind == "mcp":
        fields = {"name": "docs", "url": "https://example.com/mcp"}
    elif kind == "extensions":
        fields = {"name": "sample@local", "enabled": False}
    else:
        fields = {"text": "Only add tests.\n"}
        if target["named"]:
            fields["name"] = "code-style"
    plan = preview(personal, kind, target["source"], **fields)
    assert not list(root.iterdir())
    file = root / target["source"].replace("{name}", "code-style")
    assert plan["created"] and file == root / plan["source"] and plan["agent"] == target["agent"]
    assert apply(personal, plan) == {"changed": True}
    assert file.read_text(encoding="utf-8") == plan["snippet"]
    item, = (view := personal.inspect(**location))["items"]
    assert item["source"] == plan["source"] and item["name"] == plan["name"]
    assert view["undo"]["created"] and not view["warnings"]
    with pytest.raises(Conflict):
        apply(personal, plan)
    personal.apply(view["undo"]["id"], undo=True)
    assert not file.exists()


def test_preserve_claude_state_and_conceal_other_projects(personal):
    file = personal.home / ".claude.json"
    original = b'{"oauthAccount":{"secret":"private-token"},"projects":{"private-project":{"mcpServers":{"x":{}}}}}'
    file.write_bytes(original)
    plan = preview(personal, source=file.name, name="docs", command="tool", args=["arg with spaces"])
    assert "private" not in repr(plan) and not plan["created"] and file.read_bytes() == original
    apply(personal, plan)
    view = personal.inspect("personal")
    assert len(view["items"]) == 1 and "private-" not in repr(view)
    config = json.loads(file.read_text())
    assert config["mcpServers"]["docs"]["args"] == ["arg with spaces"]
    assert config["projects"] == json.loads(original)["projects"]
    personal.apply(view["undo"]["id"], undo=True)
    assert file.read_bytes() == original


@pytest.mark.parametrize("source,fields", [
    (".mcp.json", {}), (".vscode/mcp.json", {}), (".claude/settings.json", {}),
    ("../.claude.json", {}), ("/tmp/mcp.json", {}), (".codex/config.toml", {"name": "a.b"}),
    (".codex/config.toml", {"args": ["ignored"]}), (".codex/config.toml", {"overwrite": True}),
    (".codex/config.toml", {"name": "x\r\n[a]"}), (".codex/config.toml", {"name": 123}),
])
def test_reject_out_of_scope_or_invalid_mcp(personal, source, fields):
    fields = {"name": "docs", "url": "https://example.com", **fields}
    with pytest.raises(ValueError):
        preview(personal, source=source, **fields)
    assert not list(personal.home.iterdir())


@pytest.mark.parametrize("url", [
    "http://example.org", "https://username:secret@host.test", "https://host.test/?token=secret",
    "https://host.test#secret", "file:///etc", "https://", "https://[::1", "https://s:99999",
    "https://127.0.0.1:0", "https://x/\n", "https://s\\test", "http://localhost.example",
    "https://s p a c e", "http://10.0.0.1", "https://${TOKEN}/mcp", True, {}, [],
])
def test_remote_validation_never_echoes_input(personal, url):
    with pytest.raises(ValueError) as error:
        preview(personal, name="docs", url=url)
    assert "secret" not in str(error.value)
    assert not list(personal.home.iterdir())


@pytest.mark.parametrize("url", ["http://localhost:3742/mcp", "http://[::1]:8000", "http://127.0.0.1"])
def test_local_http_preview_and_cancel(personal, url):
    plan = preview(personal, name="docs", url=url)
    assert url in plan["snippet"]
    additions.dispatch(personal, {"action": "cancel", "key": plan["key"]})
    with pytest.raises(Conflict):
        apply(personal, plan)
    assert not list(personal.home.iterdir())


@pytest.mark.parametrize("command,args", [
    ("npx -y server", []), ("test; more", []), ("a\x00b", []), ("", []),
    ("server", "--help"), ("server", ["x\ny"]), ("server", [None]), ("server", ["a"] * 65),
])
def test_command_is_not_a_shell_line(personal, command, args):
    with pytest.raises(ValueError):
        preview(personal, name="docs", command=command, args=args)


@pytest.mark.parametrize("name", ["", "foo", "a@b@c", "a@..", "../name@market", "a\n@b", None])
def test_plugin_identifier(personal, name):
    with pytest.raises(ValueError):
        preview(personal, kind="extensions", name=name, enabled=True)
    with pytest.raises(ValueError):
        preview(personal, kind="extensions", name="name@market", enabled=1)


@pytest.mark.parametrize("name", ["../secret", "NUL", ".hidden", "rule.md", "sub/file", "C:\\bad", "a:b", "a\n", "a."])
def test_rule_names_are_stems_only(personal, name):
    project = personal.home / "project"
    project.mkdir()
    personal.inspect("project", str(project))
    with pytest.raises(ValueError):
        preview(personal, "rules", ".claude/rules/{name}.md", name=name, text="Example")
    assert not list(project.iterdir())


def test_rule_collision_with_disabled_version_and_text_limits(personal):
    project = personal.home / "project"
    project.mkdir()
    personal.inspect("project", str(project))
    for content in ("  ", "x" * 65537, "\0", "\ud800"):
        with pytest.raises(ValueError):
            preview(personal, "rules", "AGENTS.md", text=content)
    off = project / ("AGENTS.md" + rules.SUFFIX)
    off.write_text("Existing")
    with pytest.raises(ValueError, match="already exists"):
        preview(personal, "rules", "AGENTS.md", text="New")
    assert off.read_text() == "Existing"


def test_preview_is_one_shot_scoped_and_invalidated_by_inspect(personal):
    first = preview(personal, name="a", url="https://a.com")
    second = preview(personal, name="b", url="https://b.com")
    with pytest.raises(Conflict):
        apply(personal, first)
    with pytest.raises(ValueError):
        additions.dispatch(personal, {"action": "apply", "key": second["key"], "source": "AGENTS.md"})
    project = personal.home / "project"
    project.mkdir()
    personal.inspect("project", str(project))
    with pytest.raises(Conflict):
        apply(personal, second)
    assert not list(project.iterdir())


def test_existing_config_and_undo_detect_concurrent_edits(personal):
    file = personal.home / ".claude.json"
    file.write_bytes(b'{}')
    fields = dict(source=file.name, name="docs", url="https://example.com")
    plan = preview(personal, **fields)
    file.write_bytes(b'{"external":true}')
    with pytest.raises(Conflict):
        apply(personal, plan)
    assert file.read_bytes() == b'{"external":true}'
    apply(personal, preview(personal, **fields))
    view = personal.inspect("personal")
    with pytest.raises(ValueError, match="already exists"):
        preview(personal, **fields)
    file.write_bytes(b'{"external":42}')
    with pytest.raises(Conflict):
        personal.apply(view["undo"]["id"], undo=True)
    assert file.read_bytes() == b'{"external":42}'


def test_new_file_undo_does_not_remove_later_edits(personal):
    plan = preview(personal, name="a", url="https://example.com")
    apply(personal, plan)
    item = personal.inspect("personal")["undo"]
    file = personal.home / plan["source"]
    file.write_text("# user edited")
    assert personal.inspect("personal")["undo"] is None
    with pytest.raises(Conflict):
        personal.apply(item["id"], undo=True)
    assert file.read_text() == "# user edited"
