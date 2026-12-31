"""Profile data is untrusted metadata. Local, fresh Workspace actions own all edits."""

import json
import os
import stat

import pytest

from ai_agent_cleaner import private_store, profiles, rules
from ai_agent_cleaner.profiles import Profiles
from ai_agent_cleaner.workspace import Conflict, Workspace


CONFIG = ".codex/config.toml"
ORIGINAL = (b'[mcp_servers.docs]\ncommand="private-runner"\nenabled=true\n'
            b'[mcp_servers.docs.env]\nTOKEN="private-secret"\n'
            b'[plugins."hooks@tools"]\nenabled=true\n')
ENTRY = dict(kind="mcp", source=CONFIG, agent="Codex", name="docs", enabled=False)


def _write(root, source, data):
    file = root / source
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(data)
    return file


@pytest.fixture
def home(tmp_path):
    home = tmp_path.resolve() / "home"
    home.mkdir(mode=0o700)
    _write(home, CONFIG, ORIGINAL)
    return home


def _open(home, project=None):
    workspace = Workspace(home)
    if project:
        workspace.inspect("project", str(project))
    else:
        workspace.inspect("personal")
    return Profiles(home, workspace)


def _call(api, state, action, **args):
    return api.dispatch(dict(action=action, context=state["context"], **args))


def _doc(*entries, scope="personal"):
    return json.dumps(dict(format="ai-tweaker/profile-v1", scope=scope, entries=entries))


def test_requires_valid_current_scope_and_strict_action_schema(home):
    with pytest.raises(ValueError):
        Profiles(home, Workspace(home)).dispatch({})
    api = _open(home)
    state = api.dispatch({})
    assert state["root"] == str(home) and state["scope"] == "personal"
    assert not (home / ".ai-tweaker").exists()
    for payload in (None, [], {"action": []}, {"action": "save", "name": "x"},
                    {"action": "save", "name": "x", "context": state["context"], "root": str(home)},
                    {"action": "apply", "context": state["context"], "key": False},
                    {"action": "apply", "context": state["context"], "keys": []}):
        with pytest.raises(ValueError):
            api.dispatch(payload)
    assert (home / CONFIG).read_bytes() == ORIGINAL and not (home / ".ai-tweaker").exists()


def test_only_editable_states_persist_without_identifiers_paths_secrets_or_commands(home):
    _write(home, ".cursor/mcp.json", b'{"mcpServers":{"private-server":{"command":"private-runner"}}}')
    _write(home, ".claude/settings.json", b'{"enabledPlugins":{"lint@tools":false},"env":{"API_KEY":"secret"}}')
    _write(home, ".gemini/settings.json", b'{"mcpServers":{"ok":{"command":"private"},"sk-testkey":{"url":"private"}}}')
    api = _open(home)
    state = _call(api, api.dispatch({}), "save", name="Личный профиль")
    profile, = state["profiles"]
    assert state["count"] == profile["count"] == 4 and state["skipped"] == 1
    assert state["review"] == dict(id=profile["id"], changes=[], missing=[], same=4)
    output = _call(api, state, "export", id=profile["id"])
    assert set(output) == {"text"}
    doc = json.loads(output["text"])
    assert set(doc) == {"format", "scope", "entries"}
    assert all(set(entry) == set(ENTRY) for entry in doc["entries"])
    assert {entry["name"] for entry in doc["entries"]} == {"lint@tools", "hooks@tools", "docs", "ok"}
    file = home / ".ai-tweaker/profiles.json"
    if os.name == "posix":
        assert stat.S_IMODE(file.stat().st_mode) == 0o600
    for private in (str(home), "command", "secret", "private", "sk-testkey", state["context"]):
        assert private not in file.read_text() and private not in output["text"]
    assert profile["id"] not in output["text"] and profile["name"] not in output["text"]
    assert _open(home).dispatch({})["profiles"] == [profile]


def test_safe_preset_is_review_only_one_at_a_time_replay_safe_and_preserves_undo(home):
    api = _open(home)
    view = _call(api, api.dispatch({}), "review", id="safe")
    assert len(view["review"]["changes"]) == 2
    assert (home / CONFIG).read_bytes() == ORIGINAL
    assert not (home / ".ai-tweaker").exists()
    change = next(row for row in view["review"]["changes"] if row["name"] == "docs")
    assert change["current"] is True and change["enabled"] is False
    assert change["key"] not in api.workspace.actions
    result = _call(api, view, "apply", key=change["key"])
    assert len(result["review"]["changes"]) == 1 and result["review"]["same"] == 1
    assert (home / CONFIG).read_bytes() == ORIGINAL.replace(b"enabled=true", b"enabled=false", 1)
    for old in (view, result):
        with pytest.raises(Conflict):
            _call(api, old, "apply", key=change["key"])
    api.workspace.apply(result["undo"]["id"], undo=True)
    assert (home / CONFIG).read_bytes() == ORIGINAL
    assert not api.dispatch({})["undo"]


@pytest.mark.parametrize("scope,source,other", [
    ("personal", ".gemini/config/mcp_config.json", ".agents/mcp_config.json"),
    ("project", ".agents/mcp_config.json", ".gemini/config/mcp_config.json"),
])
def test_antigravity_switches_are_bound_to_their_own_scope(home, scope, source, other):
    root = home / "repo" if scope == "project" else home
    original = b'{"mcpServers":{"docs":{"serverUrl":"https://private.invalid","headers":{"Authorization":"secret"}}}}'
    config = _write(root, source, original)
    unrelated = _write(root, other, original)
    api = _open(home, root if scope == "project" else None)
    view = api.dispatch({})
    expected = dict(ENTRY, source=source, agent="Google Antigravity")
    with pytest.raises(ValueError):
        _call(api, view, "import", name="Wrong scope", text=_doc(dict(expected, source=other), scope=scope))
    plan = _call(api, view, "import", name="Test", text=_doc(expected, scope=scope))
    change, = plan["review"]["changes"]
    assert change["source"] == source and "secret" not in repr(plan)
    done = _call(api, plan, "apply", key=change["key"])
    assert json.loads(config.read_bytes())["mcpServers"]["docs"]["disabled"] is True
    assert unrelated.read_bytes() == original
    api.workspace.apply(done["undo"]["id"], undo=True)
    assert config.read_bytes() == original


def test_import_matches_known_local_entries_but_never_creates_or_overwrites_settings(home):
    api = _open(home)
    data = _doc(ENTRY, dict(ENTRY, name="missing"))
    view = _call(api, api.dispatch({}), "import", name="共享 1", text=data)
    profile, = view["profiles"]
    assert len(view["review"]["changes"]) == 1
    assert view["review"]["missing"] == [dict(ENTRY, name="missing")]
    assert (home / CONFIG).read_bytes() == ORIGINAL
    result = _call(api, view, "delete", id=profile["id"])
    assert not result["profiles"] and not result["review"]
    assert (home / CONFIG).read_bytes() == ORIGINAL
    with pytest.raises(Conflict):
        _call(api, result, "review", id=profile["id"])
    assert _call(api, result, "save", name="New")["profiles"]


def test_project_binding_snapshot_visibility_renamed_rule_and_portable_import(home):
    first, second = home / "private-project", home / "other-project"
    instruction = _write(first, "AGENTS.md", b"do not export private rule contents")
    _write(second, "AGENTS.md", b"different contents")
    api = _open(home, first)
    view = _call(api, api.dispatch({}), "save", name="Rules")
    profile, = view["profiles"]
    output = _call(api, view, "export", id=profile["id"])["text"]
    assert not any(word in output for word in ("private", str(home), profile["id"], "contents"))
    stored = (home / ".ai-tweaker/profiles.json").read_text()
    assert "private-project" not in stored and "contents" not in stored
    api.workspace.inspect("project", str(second))
    with pytest.raises(Conflict):
        _call(api, view, "review", id=profile["id"])
    other = api.dispatch({})
    assert not other["profiles"]
    with pytest.raises(Conflict):
        _call(api, other, "review", id=profile["id"])
    imported = _call(api, other, "import", name="Rules", text=output)
    assert imported["review"]["same"] == 1
    assert not _open(home).dispatch({})["profiles"]
    paused = instruction.with_name(instruction.name + rules.SUFFIX)
    instruction.rename(paused)
    api.workspace.inspect("project", str(first))
    safe = _call(api, api.dispatch({}), "review", id="safe")
    assert not safe["review"]["changes"] and not safe["review"]["same"]
    view = _call(api, safe, "review", id=profile["id"])
    change, = view["review"]["changes"]
    assert change["source"] == paused.name and not change["current"] and change["enabled"]
    result = _call(api, view, "apply", key=change["key"])
    assert instruction.exists() and not paused.exists() and result["review"]["same"] == 1
    api.workspace.apply(result["undo"]["id"], undo=True)
    assert paused.read_bytes() == b"do not export private rule contents"


@pytest.mark.parametrize("attack", ["workspace", "root", "file", "storage", "preview", "action"])
def test_stale_preview_cannot_change_files(home, attack):
    project = home / "project"
    config = _write(project, CONFIG, ORIGINAL)
    api = _open(home, project)
    view = _call(api, api.dispatch({}), "review", id="safe")
    key = view["review"]["changes"][0]["key"]
    if attack == "workspace":
        api.workspace.inspect("personal")
    elif attack == "root":
        project.rename(home / "old")
        _write(project, CONFIG, ORIGINAL)
    elif attack == "file":
        config.write_bytes(ORIGINAL + b"# external change\n")
    elif attack == "storage":
        other = _open(home, project)
        _call(other, other.dispatch({}), "save", name="Other")
    elif attack == "preview":
        api.dispatch({})
    elif attack == "action":
        key = next(iter(api.workspace.actions))
    before = config.read_bytes()
    with pytest.raises(Conflict):
        _call(api, view, "apply", key=key)
    assert config.read_bytes() == before and (home / CONFIG).read_bytes() == ORIGINAL


@pytest.mark.parametrize("name", ["", " ", "name ", "x" * 49, "bad\nname", "../evil", "sk-testkey", "x@y.com"])
def test_invalid_profile_names_cannot_create_storage(home, name):
    api = _open(home)
    with pytest.raises(ValueError):
        _call(api, api.dispatch({}), "save", name=name)
    assert not (home / ".ai-tweaker").exists()


def test_duplicate_names_and_storage_limits(home, monkeypatch):
    api = _open(home)
    view = _call(api, api.dispatch({}), "save", name="Office")
    with pytest.raises(ValueError, match="unique"):
        _call(api, view, "save", name="OFFICE")
    monkeypatch.setattr(profiles, "_MAX_PROFILES", 1)
    with pytest.raises(ValueError, match="limits"):
        _call(api, view, "save", name="Home")
    assert len(api.dispatch({})["profiles"]) == 1


@pytest.mark.parametrize("text", [
    "{}", "[]", "{", "null", " " * (256 * 1024 + 1), _doc(), _doc(ENTRY, scope="project"),
    _doc(ENTRY, ENTRY), _doc(ENTRY, dict(ENTRY, enabled=True)), _doc(dict(ENTRY, enabled=1)),
    _doc(dict(ENTRY, source="/private/other")), _doc(dict(ENTRY, source="../.codex/config.toml")),
    _doc(dict(ENTRY, agent="Gemini CLI")), _doc(dict(ENTRY, name="sk-real-secret")),
    _doc(dict(ENTRY, name="a\u202eb")), _doc(dict(ENTRY, name=["x"])),
    _doc(dict(ENTRY, command="touch private")), _doc(dict(ENTRY, kind="permissions")),
    _doc(dict(ENTRY, source=".claude/settings.local.json", agent="Claude Code", kind="extensions", name="a@b")),
    _doc(ENTRY).replace('"scope":', '"scope":"project","scope":'), _doc(ENTRY).replace("false", "NaN"),
], ids=lambda text: str(len(text)))
def test_untrusted_portable_data_is_rejected_without_writes(home, text):
    api = _open(home)
    with pytest.raises(ValueError, match="Invalid profile"):
        _call(api, api.dispatch({}), "import", name="Portable", text=text)
    assert (home / CONFIG).read_bytes() == ORIGINAL and not (home / ".ai-tweaker").exists()


def test_invalid_rule_paths_are_not_actions(home):
    root = home / "root"
    _write(root, "AGENTS.md", b"private")
    api = _open(home, root)
    view = api.dispatch({})
    for source in ("../AGENTS.md", "/AGENTS.md", "./AGENTS.md", "AGENTS.md.ai-tweaker-off", ".ssh/AGENTS.md"):
        rule = dict(ENTRY, source=source, name="AGENTS.md", agent="Shared", kind="rules")
        with pytest.raises(ValueError, match="Invalid profile"):
            _call(api, view, "import", name="Rules", text=_doc(rule, scope="project"))
    assert not (home / ".ai-tweaker").exists()


def test_unavailable_linked_config_never_edited_and_profile_storage_refuses_links(home):
    api = _open(home)
    view = _call(api, api.dispatch({}), "save", name="Office")
    config = home / CONFIG
    other = home / "external"
    config.rename(other)
    try:
        config.symlink_to(other)
    except OSError as exc:
        pytest.skip(str(exc))
    view = _call(api, view, "review", id=view["profiles"][0]["id"])
    assert view["skipped"] == 1 and len(view["review"]["missing"]) == 2
    assert not view["review"]["changes"] and other.read_bytes() == ORIGINAL
    stored = home / ".ai-tweaker/profiles.json"
    previous = stored.with_suffix(".old")
    stored.rename(previous)
    stored.symlink_to(previous)
    with pytest.raises(ValueError, match="storage"):
        api.dispatch({})
    assert previous.read_bytes()


def test_corrupt_storage_is_not_rewritten_or_reflected(home):
    private_store.save(home, "profiles.json", [{"name": "private-secret"}], None)
    api = _open(home)
    with pytest.raises(ValueError, match="storage") as error:
        api.dispatch({})
    assert "private" not in str(error.value)
    assert private_store.load(home, "profiles.json") == [{"name": "private-secret"}]
