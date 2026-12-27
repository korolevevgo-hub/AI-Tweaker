"""Shared fixtures simulate two independent installations, never a cloud account."""

import json
import os
import stat
from datetime import datetime
from pathlib import Path

import pytest

from ai_agent_cleaner import profile_sync
from ai_agent_cleaner.profile_sync import ProfileSync
from ai_agent_cleaner.profiles import Profiles
from ai_agent_cleaner.workspace import Conflict, Workspace


CONFIG = ".codex/config.toml"
ORIGINAL = (b'[mcp_servers.docs]\ncommand="private-command"\nenabled=true\n'
            b'[mcp_servers.docs.env]\nCREDENTIAL="private-secret"\n')


def _client(home, project=None, name=None, content=ORIGINAL):
    home.mkdir(mode=0o700, exist_ok=True)
    config = (project or home) / CONFIG
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_bytes(content)
    workspace = Workspace(home)
    if project:
        workspace.inspect("project", str(project))
    else:
        workspace.inspect("personal")
    profiles = Profiles(home, workspace)
    if name:
        context = profiles.dispatch({})["context"]
        profiles.dispatch(dict(action="save", context=context, name=name))
    return ProfileSync(profiles)


@pytest.fixture
def shared(tmp_path):
    folder = tmp_path.resolve() / "Shared"
    folder.mkdir()
    return folder


def _preview(sync, state, direction="publish"):
    items = state["profiles" if direction == "publish" else "snapshots"]
    return sync.dispatch(dict(action="preview", context=state["context"], direction=direction, id=items[0]["id"]))


def _confirm(sync, state, **kwargs):
    return sync.dispatch(dict(action="confirm", context=state["context"], key=state["review"]["key"], **kwargs))


def _published(shared):
    sender = _client(shared.parent / "Sender", name="Работа")
    result = _confirm(sender, _preview(sender, sender.select(str(shared))))
    assert not result["review"]
    return next((shared / "AI-Tweaker").glob("*.json"))


def _link(path, target):
    try:
        path.symlink_to(target, target_is_directory=target.is_dir())
    except OSError as exc:
        pytest.skip(str(exc))


def test_explicit_folder_and_confirmed_immutable_versions_only(shared):
    home = shared.parent / "Sender"
    sender = _client(home, name="Работа")
    state = sender.dispatch({})
    assert state["folder"] is None and not state["snapshots"]
    with pytest.raises(ValueError, match="Choose a shared folder"):
        _preview(sender, state)
    view = sender.select(str(shared))
    assert view["folder"] == str(shared / "AI-Tweaker") and view["root"] == str(home)
    assert not list(shared.iterdir())
    preview = _preview(sender, view)
    review = preview["review"]
    assert review["name"] == "Работа" and review["count"] == 1
    assert review["entries"][0]["name"] == "docs" and review["direction"] == "publish"
    assert not list(shared.iterdir())
    state = _confirm(sender, preview)
    folder = shared / "AI-Tweaker"
    first, = list(folder.iterdir())
    data = first.read_bytes()
    snapshot, = state["snapshots"]
    assert snapshot["created"] == review["created"] and snapshot["created"].endswith("Z")
    assert datetime.fromisoformat(review["created"].replace("Z", "+00:00")).utcoffset().total_seconds() == 0
    assert snapshot["name"] == "Работа" and snapshot["count"] == 1
    assert first.name != snapshot["id"] and "Работа" not in first.name
    assert "Работа" in data.decode()
    if os.name == "posix":
        assert stat.S_IMODE(first.stat().st_mode) == 0o600
    assert review["key"] not in data.decode()
    for secret in ("private-", "CREDENTIAL", state["context"], str(home), str(shared),
                   "owner", state["profiles"][0]["id"]):
        assert secret not in data.decode() and secret not in json.dumps(review)
    with pytest.raises(Conflict):
        _confirm(sender, preview)
    state = _confirm(sender, _preview(sender, state))
    assert len(state["snapshots"]) == len(list(folder.iterdir())) == 2
    assert first.read_bytes() == data and (home / CONFIG).read_bytes() == ORIGINAL
    assert str(shared) not in (home / ".ai-tweaker/profiles.json").read_text()
    assert ProfileSync(sender.profiles).dispatch({})["folder"] is None
    canceled = sender.select(None)
    assert canceled["canceled"] and canceled["folder"] == state["folder"]
    disconnected = sender.dispatch(dict(action="disconnect", context=canceled["context"]))
    assert disconnected["folder"] is None and not disconnected["snapshots"]
    assert first.read_bytes() == data


def test_pull_copies_new_profile_only_after_review_and_never_toggles_agent(shared):
    first = _published(shared)
    raw = first.read_bytes()
    home = shared.parent / "Receiver"
    before = ORIGINAL.replace(b"true", b"false")
    receiver = _client(home, name="Работа", content=before)
    state = receiver.select(shared)
    assert len(state["snapshots"]) == 1
    profile_path = home / ".ai-tweaker/profiles.json"
    initial = profile_path.read_bytes()
    preview = _preview(receiver, state, "pull")
    assert preview["review"]["entries"][0]["enabled"] is True
    assert profile_path.read_bytes() == initial
    for name in ("Работа", "../move", "", "sk-secret"):
        with pytest.raises(ValueError, match="unique profile name"):
            _confirm(receiver, preview, name=name)
        assert profile_path.read_bytes() == initial
    result = _confirm(receiver, preview, name="Imported")
    assert [row["name"] for row in result["profiles"]] == ["Работа", "Imported"]
    with pytest.raises(Conflict):
        _confirm(receiver, preview, name="Copied again")
    local = receiver.profiles.dispatch({})
    actual = receiver.profiles.dispatch(dict(action="review", context=local["context"], id=local["profiles"][1]["id"]))
    change, = actual["review"]["changes"]
    assert change["enabled"] and not change["current"]
    assert first.read_bytes() == raw and (home / CONFIG).read_bytes() == before


def test_project_snapshots_only_listed_in_project_and_can_target_another_project(shared):
    project = shared.parent / "private-project"
    sender = _client(shared.parent / "Sender", project, name="Project A")
    _confirm(sender, _preview(sender, sender.select(shared)))
    receiver = _client(shared.parent / "Receiver")
    state = receiver.select(shared)
    assert not state["snapshots"] and state["skipped"] == 0
    second = shared.parent / "Another"
    second.mkdir()
    receiver.profiles.workspace.inspect("project", str(second))
    preview = _preview(receiver, receiver.dispatch({}), "pull")
    state = _confirm(receiver, preview, name="Shared setup")
    assert state["scope"] == "project" and not list(second.iterdir())
    assert state["profiles"][0]["count"] == 1
    for file in (shared / "AI-Tweaker").iterdir():
        assert "private-project" not in file.read_text()


def test_no_renderer_paths_or_filenames_accepted(shared):
    client = _client(shared.parent / "Sender", name="Initial")
    state = client.select(shared)
    valid = dict(action="preview", context=state["context"], direction="publish", id=state["profiles"][0]["id"])
    for bad in (None, [], {"folder": str(shared)}, {"action": True}, dict(valid, path="file.json"),
                dict(valid, id="../data"), dict(valid, direction="delete"), dict(valid, context="fake")):
        with pytest.raises(ValueError):
            client.dispatch(bad)
    preview = client.dispatch(valid)
    for extra in ({"name": "other"}, {"file": "other.json"}, {"profile": "anything"}):
        with pytest.raises(ValueError):
            _confirm(client, preview, **extra)
    with pytest.raises(Conflict):
        client.dispatch(dict(action="confirm", context=preview["context"], key="fake"))
    assert not list(shared.iterdir())


def test_reject_unsafe_selection_and_symlinked_destination(shared):
    client = _client(shared.parent / "Sender")
    other = shared.parent / "other"
    other.mkdir()
    for path in ("relative", shared / "..", Path(shared.anchor), shared / "missing", "\x00"):
        with pytest.raises(ValueError):
            client.select(path)
    _link(shared / "alias", other)
    _link(shared / "AI-Tweaker", other)
    for path in (shared / "alias", shared):
        with pytest.raises(ValueError):
            client.select(path)
    assert not list(other.iterdir())


@pytest.mark.parametrize("attack", ["parent", "child", "new", "symlink", "workspace", "profiles", "reselect", "cancel"])
def test_publish_rejects_stale_preview_and_replaced_directories(shared, attack):
    home = shared.parent / "Sender"
    client = _client(home, name="Initial")
    destination = shared / "AI-Tweaker"
    if attack == "child":
        destination.mkdir()
    preview = _preview(client, client.select(shared))
    if attack == "parent":
        shared.rename(shared.parent / "original")
        shared.mkdir()
    elif attack == "child":
        destination.rename(shared / "original")
        destination.mkdir()
    elif attack == "new":
        destination.mkdir()
    elif attack == "symlink":
        _link(destination, home)
    elif attack == "workspace":
        client.profiles.workspace.inspect("project", str(shared))
    elif attack == "profiles":
        client.profiles.dispatch({})
    elif attack == "reselect":
        client.select(home)
    else:
        client.select(None)
    with pytest.raises(ValueError):
        _confirm(client, preview)
    assert not list(shared.rglob("*.json")) and not (home / "AI-Tweaker").exists()


@pytest.mark.parametrize("attack", ["overwrite", "replace", "delete", "link", "hardlink", "refresh"])
def test_remote_edits_invalidate_pull(shared, attack):
    first = _published(shared)
    receiver = _client(shared.parent / "Receiver")
    preview = _preview(receiver, receiver.select(shared), "pull")
    raw = first.read_bytes()
    if attack == "overwrite":
        original = first.stat()
        first.write_bytes(raw.replace(b"docs", b"evil"))
        os.utime(first, ns=(original.st_atime_ns, original.st_mtime_ns))
    elif attack == "replace":
        first.rename(first.with_suffix(".old"))
        first.write_bytes(raw)
    elif attack == "delete":
        first.unlink()
    elif attack == "link":
        copy = first.with_suffix(".old")
        first.rename(copy)
        _link(first, copy)
    elif attack == "hardlink":
        os.link(first, first.with_suffix(".other"))
    else:
        receiver.dispatch({})
    with pytest.raises(Conflict):
        _confirm(receiver, preview, name="Unexpected")
    assert not (shared.parent / "Receiver/.ai-tweaker").exists()


@pytest.mark.parametrize("attack", ["command", "owner", "schema", "name", "source", "duplicate", "oversize", "corrupt"])
def test_untrusted_files_never_become_profile_actions(shared, attack):
    first = _published(shared)
    doc = json.loads(first.read_bytes())
    if attack == "command":
        doc["profile"]["entries"][0]["command"] = "run-malicious"
    elif attack == "owner":
        doc["owner"] = "private-path"
    elif attack == "schema":
        doc["format"] = "unknown"
    elif attack == "name":
        doc["name"] = "sk-private-credential"
    elif attack == "source":
        doc["profile"]["entries"][0]["source"] = "../../hidden"
    raw = json.dumps(doc)
    if attack == "duplicate":
        raw = raw.replace('"name":', '"name":"one","name":', 1)
    if attack == "oversize":
        raw = " " * (profile_sync._MAX_FILE + 1)
    if attack == "corrupt":
        raw = "broken"
    first.write_text(raw)
    (first.parent / "notes.json").write_text("unrelated")
    receiver = _client(shared.parent / "Receiver")
    result = receiver.select(shared)
    assert result["skipped"] == 1 and not result["snapshots"] and not result["incomplete"]
    assert "private-credential" not in repr(result)
    assert first.read_text() == raw


@pytest.mark.parametrize("limit", ["_MAX_FILES", "_MAX_ENTRIES", "_MAX_BYTES", "_MAX_SECONDS"])
def test_limited_scan_reports_incomplete_without_mutation(shared, monkeypatch, limit):
    first = _published(shared)
    raw = first.read_bytes()
    monkeypatch.setattr(profile_sync, limit, 0)
    state = _client(shared.parent / "Receiver").select(shared)
    assert state["incomplete"] and not state["snapshots"]
    assert first.read_bytes() == raw


def test_collision_does_not_replace_a_single_byte(shared):
    client = _client(shared.parent / "Sender", name="First")
    destination = shared / "AI-Tweaker"
    destination.mkdir()
    preview = _preview(client, client.select(shared))
    file = destination / client._pending[3]
    file.write_bytes(b"existing")
    with pytest.raises(ValueError, match="No existing snapshot"):
        _confirm(client, preview)
    assert file.read_bytes() == b"existing"
    with pytest.raises(Conflict):
        _confirm(client, preview)


@pytest.mark.parametrize("direction", ["publish", "pull"])
def test_cancel_invalidates_transfer_even_if_mount_is_gone(shared, direction):
    first = _published(shared)
    home = shared.parent / "Receiver"
    client = _client(home, name="Unchanged")
    preview = _preview(client, client.select(shared), direction)
    before = (home / ".ai-tweaker/profiles.json").read_bytes()
    moved = shared.parent / "Moved"
    shared.rename(moved)
    request = dict(action="cancel", context=preview["context"], key=preview["review"]["key"])
    with pytest.raises(Conflict):
        client.dispatch(dict(request, key="unknown"))
    state = client.dispatch(request)
    assert state["context"] != preview["context"] and state["review"] is None
    with pytest.raises(Conflict):
        client.dispatch(request)
    moved.rename(shared)
    for ctx in (preview["context"], state["context"]):
        with pytest.raises(Conflict):
            _confirm(client, dict(preview, context=ctx), **({"name": "Copied"} if direction == "pull" else {}))
    assert list(first.parent.iterdir()) == [first]
    assert (home / ".ai-tweaker/profiles.json").read_bytes() == before


@pytest.mark.parametrize("change", ["absent", "replaced", "child"])
def test_refresh_of_unavailable_folder_allows_disconnect_only(shared, change):
    _published(shared)
    client = _client(shared.parent / "Receiver", name="Here")
    preview = _preview(client, client.select(shared))
    destination = shared / "AI-Tweaker" if change == "child" else shared
    destination.rename(shared.parent / "Moved")
    if change != "absent":
        destination.mkdir()
    failed = client.dispatch({})
    assert failed["context"] != preview["context"]
    assert failed["error"] and failed["folder"] == str(shared / "AI-Tweaker")
    assert not failed["snapshots"] and not failed["profiles"] and not failed["review"]
    with pytest.raises(Conflict):
        _confirm(client, preview)
    with pytest.raises(Conflict):
        client.dispatch(dict(action="preview", context=failed["context"], direction="publish",
                             id=preview["profiles"][0]["id"]))
    recovered = client.dispatch(dict(action="disconnect", context=failed["context"]))
    assert not recovered["folder"] and "error" not in recovered
    assert recovered["profiles"][0]["name"] == "Here"


@pytest.mark.parametrize("direction", ["publish", "pull"])
@pytest.mark.parametrize("failure", ["local", "shared"])
def test_confirm_does_not_report_committed_write_as_failed_if_refresh_breaks(shared, monkeypatch, direction, failure):
    first = _published(shared)
    client = _client(shared.parent / "Receiver", name="Here")
    preview = _preview(client, client.select(shared), direction)
    confirm_args = {"name": "Copy"} if direction == "pull" else {}
    with monkeypatch.context() as patch:
        dispatch = client.profiles.dispatch

        def lose_local(payload):
            if not payload:
                raise ValueError("private storage path")
            return dispatch(payload)

        def lose_shared(folder, scope):
            raise OSError("private mount path")

        if failure == "local":
            patch.setattr(client.profiles, "dispatch", lose_local)
        else:
            patch.setattr(profile_sync, "_list", lose_shared)
        result = _confirm(client, preview, **confirm_args)
    assert result["error"] and "private" not in result["error"] and result["review"] is None
    with pytest.raises(Conflict):
        _confirm(client, preview, **confirm_args)
    state = client.dispatch({})
    assert "error" not in state
    assert len(state["profiles"]) == (2 if direction == "pull" else 1)
    expected = 1 if direction == "pull" else 2
    assert len(state["snapshots"]) == len(list(first.parent.iterdir())) == expected
