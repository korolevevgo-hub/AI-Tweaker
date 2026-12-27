import codecs
import os
import stat

import pytest

from ai_agent_cleaner.workspace import MAX_BYTES, Conflict, Workspace


SOURCE = ".claude/settings.json"
ORIGINAL = codecs.BOM_UTF8 + (
    b'{\r\n  "env": {"TOKEN": "private-value"},\r\n'
    b'  "enabledPlugins": { "docs@tools": true }\r\n}\r\n'
)


@pytest.fixture
def project(tmp_path):
    home = tmp_path.resolve() / "home"
    root = home / "Проект 01"
    config = root / SOURCE
    config.parent.mkdir(parents=True)
    config.write_bytes(ORIGINAL)
    return Workspace(home), root, config


def _link(path, target):
    try:
        path.symlink_to(target, target_is_directory=target.is_dir())
    except OSError as exc:
        pytest.skip(f"Symlinks unavailable: {exc}")


def test_overview_detects_valid_empty_configs_and_rules_once_per_owner(project):
    workspace, root, config = project
    config.write_text("{}")
    (root / ".claude/settings.local.json").write_text("{}")
    (root / "CLAUDE.md").write_text("Private instruction")
    (root / "GEMINI.md").write_text("Private instruction")
    (root / "AGENTS.md").write_text("Private instruction")
    (root / ".mcp.json").write_text('{"mcpServers":{"local":{}}}')
    (root / ".cursor").mkdir()
    (root / ".cursor/mcp.json").write_text("{")
    view = workspace.inspect("project", str(root))
    assert view["agents"] == ["Claude Code", "Gemini CLI"]
    assert len(view["warnings"]) == 1
    assert workspace.inspect("personal")["agents"] == []
    assert "Private instruction" not in repr(view)


def test_overview_drops_stale_undo_after_permission_edit(project):
    workspace, root, config = project
    view = workspace.inspect("project", str(root))
    workspace.apply(view["items"][0]["id"])
    undo = workspace.inspect("project", str(root))["undo"]
    assert undo["kind"] == "extensions"
    config.write_text('{"permissions":{"deny":["Bash"]}}')
    assert workspace.inspect("project", str(root))["undo"] is None
    with pytest.raises(Conflict):
        workspace.apply(undo["id"], undo=True)


def test_toggle_and_undo_restore_bytes_and_mode(project):
    workspace, root, config = project
    if os.name != "nt":
        config.chmod(0o640)
    mode = stat.S_IMODE(config.stat().st_mode)
    view = workspace.inspect("project", "~/Проект 01")
    entry, = view["items"]
    assert entry["enabled"] and entry["source"] == SOURCE and not view["warnings"]
    assert "private-value" not in repr(view)
    assert workspace.apply(entry["id"]) == {"changed": True}
    assert config.read_bytes() == ORIGINAL.replace(b"true", b"false")
    assert stat.S_IMODE(config.stat().st_mode) == mode
    after = workspace.inspect("project", str(root))
    assert not after["items"][0]["enabled"] and "private-value" not in repr(after)
    undo_id = after["undo"]["id"]
    workspace.apply(undo_id, undo=True)
    assert config.read_bytes() == ORIGINAL
    assert stat.S_IMODE(config.stat().st_mode) == mode
    assert list(config.parent.iterdir()) == [config]
    with pytest.raises(Conflict):
        workspace.apply(undo_id, undo=True)


def test_scope_switch_invalidates_actions_and_isolates_undo(project):
    workspace, root, config = project
    personal = workspace.home / SOURCE
    personal.parent.mkdir()
    personal.write_bytes(ORIGINAL)
    key = workspace.inspect("personal")["items"][0]["id"]
    project_id = workspace.inspect("project", str(root))["items"][0]["id"]
    with pytest.raises(Conflict):
        workspace.apply(key)
    workspace.apply(project_id)
    undo_id = workspace.inspect("project", str(root))["undo"]["id"]
    assert workspace.inspect("personal")["undo"] is None
    with pytest.raises(Conflict):
        workspace.apply(undo_id, undo=True)
    assert personal.read_bytes() == ORIGINAL
    assert config.read_bytes() != ORIGINAL


def test_personal_codex_switch_does_not_change_project_or_expose_command(project):
    workspace, root, config = project
    personal = workspace.home / ".codex/config.toml"
    personal.parent.mkdir()
    data = b'[mcp_servers.docs]\ncommand = "private-value"\n'
    personal.write_bytes(data)
    view = workspace.inspect("personal")
    entry, = view["items"]
    assert entry["kind"] == "mcp" and "private-value" not in repr(view)
    workspace.apply(entry["id"])
    assert b"enabled = false" in personal.read_bytes()
    assert workspace.inspect("project", str(root))["undo"] is None
    assert config.read_bytes() == ORIGINAL
    workspace.apply(workspace.inspect("personal")["undo"]["id"], undo=True)
    assert personal.read_bytes() == data


def test_project_rule_undo_consumes_only_the_latest_change(project):
    workspace, root, config = project
    path = root / "AGENTS.md"
    path.write_bytes(b"private-value")
    view = workspace.inspect("project", str(root))
    plugin = next(entry for entry in view["items"] if entry["kind"] == "extensions")
    workspace.apply(plugin["id"])
    view = workspace.inspect("project", str(root))
    rule = next(entry for entry in view["items"] if entry["kind"] == "rules")
    assert "private-value" not in repr(view)
    workspace.apply(rule["id"])
    assert not path.exists() and (root / rule["target"]).read_bytes() == b"private-value"
    with pytest.raises(Conflict):
        workspace.apply(view["undo"]["id"], undo=True)
    workspace.apply(workspace.inspect("project", str(root))["undo"]["id"], undo=True)
    assert path.read_bytes() == b"private-value"
    assert config.read_bytes() != ORIGINAL


def test_failed_inspection_cannot_reuse_previous_selection(project):
    workspace, root, _ = project
    key = workspace.inspect("project", str(root))["items"][0]["id"]
    for bad in (".", str(workspace.home), str(root / ".." / root.name), root.anchor, str(root / "absent")):
        with pytest.raises(ValueError):
            workspace.inspect("project", bad)
        with pytest.raises(Conflict):
            workspace.apply(key)
    with pytest.raises(ValueError):
        workspace.inspect("personal", str(root))


@pytest.mark.parametrize("undo", [False, True])
def test_external_change_with_same_size_and_mtime_is_never_overwritten(project, undo):
    workspace, root, config = project
    key = workspace.inspect("project", str(root))["items"][0]["id"]
    if undo:
        workspace.apply(key)
        key = workspace.inspect("project", str(root))["undo"]["id"]
    external = config.read_bytes().replace(b"private-value", b"someone-elses")
    info = config.stat()
    assert len(external) == info.st_size
    config.write_bytes(external)
    os.utime(config, ns=(info.st_atime_ns, info.st_mtime_ns))
    with pytest.raises(Conflict):
        workspace.apply(key, undo=undo)
    assert config.read_bytes() == external
    assert workspace.inspect("project", str(root))["undo"] is None


@pytest.mark.parametrize("change", ["symlink", "linked-parent", "hardlink", "replacement", "directory"])
def test_changed_file_or_parent_is_not_a_valid_target(project, change):
    workspace, root, config = project
    key = workspace.inspect("project", str(root))["items"][0]["id"]
    external = workspace.home / "outside"
    if change == "linked-parent":
        config.parent.rename(external)
        _link(config.parent, external)
        external = external / config.name
    elif change == "hardlink":
        os.link(config, external)
    else:
        config.rename(external)
        if change == "symlink":
            _link(config, external)
        elif change == "directory":
            config.mkdir()
        else:
            config.write_bytes(ORIGINAL)
    with pytest.raises(Conflict):
        workspace.apply(key)
    assert external.read_bytes() == ORIGINAL
    if change != "replacement":
        view = workspace.inspect("project", str(root))
        assert not view["items"] and view["warnings"]


def test_linked_project_parent_is_rejected(project):
    workspace, root, _ = project
    alias = workspace.home.parent / "alias"
    _link(alias, workspace.home)
    with pytest.raises(ValueError):
        workspace.inspect("project", str(alias / root.name))


def test_invalid_and_oversized_configs_do_not_block_other_files(project):
    workspace, root, config = project
    config.write_bytes(b'{"private-value":')
    (root / ".mcp.json").write_bytes(b" " * (MAX_BYTES + 1))
    (root / ".cursor").mkdir()
    (root / ".cursor/mcp.json").write_bytes(b'{"mcpServers":{"docs":{"command":"private-value"}}}')
    view = workspace.inspect("project", str(root))
    assert len(view["warnings"]) == 2 and "private-value" not in repr(view)
    entry, = view["items"]
    assert entry["name"] == "docs" and entry["id"] is None
    with pytest.raises(Conflict):
        workspace.apply(entry["id"])


def test_read_only_file_is_not_replaced(project):
    workspace, root, config = project
    config.chmod(stat.S_IREAD)
    try:
        view = workspace.inspect("project", str(root))
        for item in view["items"]:
            with pytest.raises(Conflict):
                workspace.apply(item["id"])
        assert config.read_bytes() == ORIGINAL and not config.stat().st_mode & stat.S_IWUSR
    finally:
        config.chmod(stat.S_IREAD | stat.S_IWRITE)


def test_sync_failure_keeps_original_and_removes_temporary_file(project, monkeypatch):
    workspace, root, config = project
    key = workspace.inspect("project", str(root))["items"][0]["id"]

    def failed_sync(fd):
        raise OSError("private-value")

    monkeypatch.setattr(os, "fsync", failed_sync)
    with pytest.raises(Conflict) as error:
        workspace.apply(key)
    assert "private-value" not in str(error.value)
    assert list(config.parent.iterdir()) == [config] and config.read_bytes() == ORIGINAL
