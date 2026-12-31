"""Recovery never takes an arbitrary pathname, token, command or file image from the renderer."""

import json
import os
import stat

import pytest
import tomlkit

from ai_agent_cleaner import additions, private_store, recovery, rules
from ai_agent_cleaner.permissions import Permissions
from ai_agent_cleaner.workspace import Conflict, Workspace


SOURCE = ".codex/config.toml"
ORIGINAL = b'# private-credential\r\n[mcp_servers.demo]\r\nenabled = false\r\n'
ON = {"action": "configure", "enabled": True}


def _app(home, project=None):
    workspace = Workspace(home)
    permissions = Permissions(home)
    app = recovery.Recovery(home, workspace, permissions)
    workspace.inspect("personal") if project is None else workspace.inspect("project", str(project))
    return app


def _toggle(app):
    scope, root = app.workspace.current
    view = app.workspace.inspect(scope, str(root) if scope == "project" else None)
    return app.workspace.apply(view["items"][0]["id"])


def _entries(app):
    return app.dispatch({"action": "list"})["entries"]


def _restore(app):
    key = _entries(app)[0]["key"]
    assert key
    return app.dispatch({"action": "restore", "key": key})


def _add(app, kind, source, **fields):
    plan = additions.dispatch(app.workspace, dict(action="preview", context=app.workspace.add_context,
                                                source=source, kind=kind, **fields))
    return additions.dispatch(app.workspace, dict(action="apply", key=plan["key"]))


@pytest.fixture
def home(tmp_path):
    home = tmp_path.resolve() / "home"
    home.mkdir(mode=0o700)
    (home / SOURCE).parent.mkdir()
    (home / SOURCE).write_bytes(ORIGINAL)
    return home


def test_opt_in_only_and_restart_preserves_exact_bytes_without_exposing_settings(home):
    app = _app(home)
    assert not app.dispatch({"action": "list"})["enabled"]
    _toggle(app)
    assert not (home / ".ai-tweaker").exists()
    before = (home / SOURCE).read_bytes()
    assert app.dispatch(ON)["enabled"]
    _toggle(app)
    assert (home / SOURCE).read_bytes() == ORIGINAL
    restarted = _app(home)
    assert restarted.workspace.undo is None
    entry, = _entries(restarted)
    assert set(entry) == {"source", "kind", "action", "time", "created", "key"}
    assert entry["source"] == SOURCE and entry["action"] == "disable" and entry["kind"] == "mcp"
    assert "private-credential" not in repr(entry) and "demo" not in repr(entry)
    folder = home / ".ai-tweaker"
    assert sorted(p.name for p in folder.iterdir()) == ["recovery-key.json", "recovery.json"]
    for path in folder.iterdir():
        text = path.read_text()
        assert all(value not in text for value in ("private-credential", SOURCE, str(home), entry["key"]))
        if os.name == "posix":
            assert stat.S_IMODE(path.stat().st_mode) == 0o600
            assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert private_store.load(home, "recovery-key.json") not in private_store.load(home, "recovery.json")
    request = dict(action="restore", key=entry["key"])
    assert restarted.dispatch(request)["changed"]
    assert (home / SOURCE).read_bytes() == before
    assert not _entries(_app(home))
    with pytest.raises(Conflict):
        restarted.dispatch(request)


@pytest.mark.parametrize("newer", ["edit", "same_bytes", "hardlink", "symlink"])
def test_fresh_check_before_restore_blocks_file_changes_and_links(home, newer):
    app = _app(home)
    app.dispatch(ON)
    _toggle(app)
    path = home / SOURCE
    key = _entries(app)[0]["key"]
    other = home / "other"
    if newer == "edit":
        path.write_bytes(b"newer")
    elif newer == "same_bytes":
        path.rename(other)
        path.write_bytes(other.read_bytes())
    elif newer == "hardlink":
        os.link(path, other)
    else:
        path.rename(other)
        try:
            path.symlink_to(other)
        except OSError as error:
            pytest.skip(f"Symlinks unavailable: {error}")
    latest = path.read_bytes()
    with pytest.raises(Conflict):
        app.dispatch(dict(action="restore", key=key))
    assert path.read_bytes() == latest
    assert _entries(app)[0]["key"] is None


@pytest.mark.parametrize("payload", [
    {}, {"action": "configure", "enabled": 1}, {"action": "restore", "key": []},
    {"action": "list", "source": "arbitrary"}, {"action": "list", "root": "/other"},
    {"action": "restore", "key": "guess", "value": "payload"},
    {"action": "clear", "scope": "elsewhere"}, {"action": []},
])
def test_invalid_requests_cannot_choose_paths_or_change_storage(home, payload):
    app = _app(home)
    app.dispatch(ON)
    _toggle(app)
    before = private_store.load(home, "recovery.json")
    with pytest.raises(ValueError):
        app.dispatch(payload)
    assert private_store.load(home, "recovery.json") == before


def test_root_and_document_revisions_are_bound_to_single_use_review(home):
    project = home / "Team"
    project.mkdir()
    path = project / "AGENTS.md"
    path.write_text("Do not store this rule")
    app = _app(home, project)
    app.dispatch(ON)
    _toggle(app)
    entry, = _entries(app)
    assert entry["source"] == path.name + rules.SUFFIX
    with pytest.raises(Conflict):
        app.dispatch(dict(action="list", scope="project", expectedRoot=str(project.parent)))
    app.workspace.inspect("personal")
    assert not _entries(app)
    with pytest.raises(Conflict):
        app.dispatch(dict(action="restore", key=entry["key"]))
    assert not path.exists()
    app = _app(home, project)
    key = _entries(app)[0]["key"]
    _toggle(_app(home))
    with pytest.raises(Conflict):
        app.dispatch(dict(action="restore", key=key))
    assert _restore(app)["changed"]
    assert path.read_text() == "Do not store this rule"
    assert not _entries(app)
    assert _entries(_app(home))


def test_same_path_different_directory_does_not_reuse_history(home):
    project = home / "project"
    project.mkdir()
    (project / "AGENTS.md").write_text("demo")
    app = _app(home, project)
    app.dispatch(ON)
    _toggle(app)
    key = _entries(app)[0]["key"]
    old = project.rename(home / "old")
    project.mkdir()
    (old / ("AGENTS.md" + rules.SUFFIX)).rename(project / ("AGENTS.md" + rules.SUFFIX))
    with pytest.raises(Conflict):
        app.dispatch(dict(action="restore", key=key))
    assert not _entries(_app(home, project))


def test_antigravity_permission_restore_is_personal_and_clears_session_undo(home):
    source = ".gemini/antigravity-cli/settings.json"
    original = b'{"toolPermission":"always-proceed","custom":"private-value"}'
    config = home / source
    config.parent.mkdir(parents=True)
    config.write_bytes(original)
    app = _app(home)
    app.dispatch(ON)
    agent = next(a for a in app.permissions.inspect()["agents"] if a["id"] == "antigravity")
    app.permissions.apply(next(row["key"] for row in agent["controls"] if row["id"] == "strict"))
    assert "antigravity" in app.permissions.history
    entry, = _entries(_app(home))
    assert entry["source"] == source and "private-value" not in repr(entry)
    assert _restore(app)["changed"] and config.read_bytes() == original
    assert "antigravity" not in app.permissions.history
    assert not _entries(app)


def test_permission_restore_rebinds_only_the_exact_predecessor(home):
    app = _app(home)
    app.dispatch(ON)
    _toggle(app)
    config = home / SOURCE
    previous = config.read_bytes()
    codex = app.permissions.inspect()["agents"][0]
    key = next(row["key"] for row in codex["controls"] if row["id"] == "readonly")
    app.permissions.apply(key)
    assert b"read-only" in config.read_bytes()
    app = _app(home)
    newest, older = _entries(app)
    assert newest["kind"] == "permissions" and newest["action"] == "restrict"
    assert newest["key"] and older["key"] is None
    _restore(app)
    assert config.read_bytes() == previous
    _restore(_app(home))
    assert config.read_bytes() == ORIGINAL


def test_normal_undo_consumes_point_and_preserves_earlier_history(home):
    app = _app(home)
    app.dispatch(ON)
    _toggle(app)
    _toggle(app)
    undo = app.workspace.inspect("personal")["undo"]
    app.workspace.apply(undo["id"], undo=True)
    assert len(_entries(app)) == 1
    _restore(_app(home))
    assert (home / SOURCE).read_bytes() == ORIGINAL


def test_add_existing_and_new_files_restore_in_reverse_order(home):
    app = _app(home)
    app.dispatch(ON)
    _add(app, "mcp", SOURCE, name="test", url="https://example.com")
    assert tomlkit.parse((home / SOURCE).read_bytes())["mcp_servers"]["test"]["url"] == "https://example.com"
    assert not _entries(app)[0]["created"]
    _restore(_app(home))
    assert (home / SOURCE).read_bytes() == ORIGINAL
    app = _app(home)
    _add(app, "extensions", ".claude/settings.json", name="sample@local", enabled=True)
    file = home / ".claude/settings.json"
    assert file.exists() and _entries(app)[0]["created"]
    _restore(_app(home))
    assert not file.exists() and file.parent.is_dir()


def test_added_rule_after_toggle_can_be_restored_then_removed(home):
    project = home / "test"
    project.mkdir()
    app = _app(home, project)
    app.dispatch(ON)
    _add(app, "rules", ".claude/rules/{name}.md", name="example", text="Demo")
    path = project / ".claude/rules/example.md"
    _toggle(app)
    assert not path.exists()
    _restore(_app(home, project))
    assert path.read_text() == "Demo"
    _restore(_app(home, project))
    assert not path.exists() and path.parent.is_dir()


def test_rule_conflict_blocks_restore(home):
    project = home / "test"
    project.mkdir()
    app = _app(home, project)
    app.dispatch(ON)
    _add(app, "rules", "AGENTS.md", text="Demo")
    key = _entries(app)[0]["key"]
    (project / ("AGENTS.md" + rules.SUFFIX)).write_text("External")
    with pytest.raises(Conflict):
        app.dispatch(dict(action="restore", key=key))
    assert (project / "AGENTS.md").read_text() == "Demo"


def test_clear_disable_and_prune_history_across_scopes(home):
    app = _app(home)
    app.dispatch(ON)
    for _ in range(22):
        _toggle(app)
    assert len(_entries(app)) == 20
    assert not app.dispatch(dict(action="clear"))["entries"]
    assert _app(home).dispatch(dict(action="list"))["enabled"]
    _toggle(app)
    state = app.dispatch(dict(action="configure", enabled=False))
    assert not state["enabled"] and not state["entries"]
    _toggle(app)
    assert not _entries(_app(home))
    assert not app.dispatch(ON)["entries"]


@pytest.mark.parametrize("filename", ["recovery-key.json", "recovery.json"])
def test_tampered_private_store_never_changes_target(home, filename):
    app = _app(home)
    app.dispatch(ON)
    _toggle(app)
    key = _entries(app)[0]["key"]
    expected = (home / SOURCE).read_bytes()
    path = home / ".ai-tweaker" / filename
    envelope = json.loads(path.read_bytes())
    token = envelope["value"]
    envelope["value"] = ("A" if token[0] != "A" else "B") + token[1:]
    path.write_text(json.dumps(envelope))
    with pytest.raises(ValueError, match="Cannot access"):
        app.dispatch(dict(action="restore", key=key))
    state = app.dispatch(dict(action="list"))
    assert not state["available"] and state["warning"] and not state["entries"]
    assert (home / SOURCE).read_bytes() == expected


def test_failed_history_persistence_warns_without_retrying_an_applied_change(home, monkeypatch):
    app = _app(home)
    app.dispatch(ON)

    def fail(*args):
        raise OSError("sensitive")

    monkeypatch.setattr(private_store, "save", fail)
    assert _toggle(app) == {"changed": True, "recoveryWarning": True}
    assert (home / SOURCE).read_bytes() != ORIGINAL
    assert app.workspace.inspect("personal")["recoveryWarning"]
    assert app.dispatch(dict(action="list"))["warning"]
    assert not _entries(app)


def test_maximum_size_setting_remains_recoverable_with_bounded_storage(home):
    path = home / SOURCE
    original = ORIGINAL.replace(b"false", b"true")
    original += b"#" + b"x" * (recovery.MAX_BYTES - len(original) - 2)
    path.write_bytes(original)
    app = _app(home)
    app.dispatch(ON)
    for _ in range(4):
        _toggle(app)
    assert len(_entries(app)) == 2
    assert (home / ".ai-tweaker/recovery.json").stat().st_size <= 4 * recovery.MAX_BYTES
    _restore(app)
    _restore(app)
    assert path.read_bytes() == original


@pytest.mark.parametrize("protected", ["key", "history", "folder"])
def test_linked_history_files_and_folders_are_never_used(home, protected):
    app = _app(home)
    app.dispatch(ON)
    _toggle(app)
    root = home / ".ai-tweaker"
    selected = {"key": root / "recovery-key.json", "history": root / "recovery.json", "folder": root}[protected]
    archived = selected.rename(home / "external")
    try:
        selected.symlink_to(archived, target_is_directory=archived.is_dir())
    except OSError as error:
        pytest.skip(f"Symlinks unavailable: {error}")
    target = archived / "recovery.json" if protected == "folder" else archived
    expected = target.read_bytes()
    assert not app.dispatch({"action": "list"})["available"]
    with pytest.raises(ValueError):
        app.dispatch(dict(action="clear"))
    assert _toggle(app)["recoveryWarning"]
    assert target.read_bytes() == expected


@pytest.mark.skipif(os.name == "nt", reason="POSIX private file permissions")
@pytest.mark.parametrize("which", ["recovery.json", "recovery-key.json"])
def test_untrusted_file_permissions_prevent_reading_history(home, which):
    app = _app(home)
    app.dispatch(ON)
    _toggle(app)
    (home / ".ai-tweaker" / which).chmod(0o644)
    state = app.dispatch(dict(action="list"))
    assert not state["available"] and not state["entries"]


def test_loss_of_key_requires_explicit_disable_before_new_key_can_be_used(home):
    app = _app(home)
    app.dispatch(ON)
    _toggle(app)
    path = home / ".ai-tweaker/recovery-key.json"
    path.unlink()
    state = app.dispatch(dict(action="list"))
    assert state["enabled"] and not state["available"] and not path.exists()
    with pytest.raises(ValueError):
        app.dispatch(ON)
    assert not path.exists()
    app.dispatch(dict(action="configure", enabled=False))
    assert app.dispatch(ON)["enabled"] and path.exists()
    assert not _entries(app)
    _toggle(app)
    assert _restore(app)["changed"]


def test_restore_succeeded_even_if_finishing_history_write_fails(home, monkeypatch):
    app = _app(home)
    app.dispatch(ON)
    _toggle(app)
    def fail(*args):
        raise OSError("sensitive")
    monkeypatch.setattr(private_store, "save", fail)
    result = _restore(app)
    assert result["changed"] and result["warning"] and not result["entries"][0]["key"]
    assert (home / SOURCE).read_bytes() == ORIGINAL


def test_manual_project_undo_consumes_rule_rename_and_creation(home):
    project = home / "Project"
    project.mkdir()
    app = _app(home, project)
    app.dispatch(ON)
    for _ in range(2):
        _add(app, "rules", "AGENTS.md", text="Demo")
        undo = app.workspace.inspect("project", str(project))["undo"]
        app.workspace.apply(undo["id"], undo=True)
        assert not _entries(app)
        app.workspace.inspect("project", str(project))
    _add(app, "rules", "AGENTS.md", text="Demo")
    _toggle(app)
    undo = app.workspace.inspect("project", str(project))["undo"]
    app.workspace.apply(undo["id"], undo=True)
    assert len(_entries(app)) == 1
    assert _restore(_app(home, project))["changed"]
    assert not (project / "AGENTS.md").exists()


def test_invalid_decrypted_record_cannot_surface_credentials_or_choose_a_path(home):
    app = _app(home)
    app.dispatch(ON)
    _toggle(app)
    previous = private_store.load(home, "recovery.json")
    key, rows = recovery._load(home, previous)
    rows[0]["source"] = "../secret-do-not-display"
    recovery._save(home, previous, key, rows)
    result = app.dispatch({"action": "list"})
    assert not result["available"] and "secret-do-not-display" not in repr(result)
    assert not result["entries"]


def test_private_settings_change_does_not_corrupt_personal_history_from_project(home):
    project = home / "Project"
    project.mkdir()
    app = _app(home, project)
    app.dispatch(ON)
    codex = app.permissions.inspect()["agents"][0]
    key = next(row["key"] for row in codex["controls"] if row["id"] == "readonly")
    app.permissions.apply(key)
    assert not _entries(app)
    assert _entries(_app(home))[0]["kind"] == "permissions"
    undo = app.permissions.inspect()["agents"][0]["undo"]
    app.permissions.apply(undo["key"])
    assert not _entries(_app(home))
    assert (home / SOURCE).read_bytes() == ORIGINAL
