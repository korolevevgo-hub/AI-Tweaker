import codecs
import json
import os

import pytest
import tomlkit

from ai_agent_cleaner import codex_permissions as codex
from ai_agent_cleaner.permissions import Permissions
from ai_agent_cleaner.workspace import Conflict, MAX_BYTES


ORIGINAL = codecs.BOM_UTF8 + (
    b'# personal defaults\r\n'
    b'sandbox_mode = "workspace-write" # do not drop\r\n'
    b'approval_policy = "on-request"\r\n'
    b'[sandbox_workspace_write]\r\nnetwork_access = true\r\n'
    b'[mcp_servers.private]\r\ncommand = "private-command"\r\n'
)


def _row(view, control):
    return next(row for row in view["controls"] if row["id"] == control)


def _inspect(permissions, index=0):
    data = permissions.inspect()
    assert "private" not in json.dumps(data["agents"])
    return data["agents"][index]


def _config(home):
    path = home / ".codex/config.toml"
    path.parent.mkdir()
    path.write_bytes(ORIGINAL)
    return path


@pytest.mark.parametrize("key,setting,value", [
    ("readonly", "sandbox_mode", "read-only"), ("search", "web_search", "disabled"),
    ("network", "sandbox_workspace_write", {"network_access": False}),
])
def test_codex_changes_only_the_reviewed_setting(key, setting, value):
    expected = tomlkit.loads(ORIGINAL.decode("utf-8-sig")).unwrap()
    expected[setting] = value
    updated = codex.restrict(ORIGINAL, key)
    assert updated.startswith(codecs.BOM_UTF8)
    assert b"# do not drop" in updated and b"\n" not in updated.replace(b"\r\n", b"")
    assert tomlkit.loads(updated.decode("utf-8-sig")).unwrap() == expected
    assert next(row for row in codex.controls(updated) if row["id"] == key)["blocked"]
    with pytest.raises(ValueError):
        codex.restrict(updated, key)


def test_codex_without_overrides_and_builtin_profiles():
    assert tomlkit.loads(codex.restrict(b"", "network").decode()).unwrap() == {
        "sandbox_workspace_write": {"network_access": False}
    }
    for profile in (":workspace", ":danger-full-access"):
        raw = f'default_permissions = "{profile}"\n'.encode()
        assert codex.restrict(raw, "readonly") == b'default_permissions = ":read-only"\n'
        with pytest.raises(ValueError):
            codex.restrict(raw, "network")
    with pytest.raises(ValueError):
        codex.restrict(b"", "allow-all")


@pytest.mark.parametrize("data,mode", [
    (b"", "default"),
    (ORIGINAL, "workspace-write"),
    (b'default_permissions = ":workspace"', "workspace-write"),
    (b'default_permissions = ":read-only"', "read-only"),
    (b'sandbox_mode = "read-only"', "read-only"),
    (b'sandbox_mode = "danger-full-access"', "danger-full-access"),
    (b'default_permissions = ":danger-full-access"', "danger-full-access"),
])
def test_readonly_preview_uses_only_the_supported_personal_default(tmp_path, data, mode):
    config = _config(tmp_path)
    config.write_bytes(data)
    permissions = Permissions(tmp_path)
    row = _row(_inspect(permissions), "readonly")
    assert row["current"] == mode
    assert config.read_bytes() == data
    if mode == "read-only":
        assert "key" not in row
        return
    permissions.apply(row["key"])
    restricted = _inspect(permissions)
    assert _row(restricted, "readonly")["current"] == "read-only"
    assert row["change"].encode() in config.read_bytes()
    permissions.apply(restricted["undo"]["key"])
    assert config.read_bytes() == data


@pytest.mark.parametrize("data", [
    b'default_permissions = "private-profile"\n', b'[permissions.private]\n',
    b'profile = "private"\n', b'sandbox_mode = "unknown"\n',
    b'default_permissions = ":workspace"\n[sandbox_workspace_write]\nnetwork_access = true\n',
    b'sandbox_mode = "danger-full-access"\nprofile = "private"\n',
    b'default_permissions = ":danger-full-access"\nsandbox_mode = "workspace-write"\n',
])
def test_never_replace_custom_or_conflicting_permission_profiles(data):
    for control in ("readonly", "network"):
        with pytest.raises(ValueError):
            codex.restrict(data, control)
    assert "private" not in repr(codex.controls(data))
    assert codex.controls(data)[0]["current"] is None


def test_independent_undo_by_agent_and_one_shot_edits(tmp_path):
    home = tmp_path.resolve()
    codex_file = _config(home)
    claude = home / ".claude/settings.json"
    claude.parent.mkdir()
    source = b'{"permissions":{"allow":["Bash(private-command)"]}}'
    claude.write_bytes(source)
    p = Permissions(home)
    old = _row(_inspect(p), "readonly")["key"]
    fresh = _inspect(p)
    with pytest.raises(Conflict):
        p.apply(old)
    search = _row(fresh, "search")["key"]
    p.apply(search)
    first = codex_file.read_bytes()
    with pytest.raises(Conflict):
        p.apply(search)
    p.apply(_row(_inspect(p), "readonly")["key"])
    p.apply(_row(_inspect(p, 1), "bash")["key"])
    assert b'"deny"' in claude.read_bytes()
    p.apply(_inspect(p)["undo"]["key"])
    assert codex_file.read_bytes() == first
    p.apply(_inspect(p, 1)["undo"]["key"])
    assert claude.read_bytes() == source
    p.apply(_inspect(p)["undo"]["key"])
    assert codex_file.read_bytes() == ORIGINAL and _inspect(p)["undo"] is None
    assert not p.history


@pytest.mark.parametrize("undo", [False, True])
def test_changed_permission_file_never_overwritten(tmp_path, undo):
    home = tmp_path.resolve()
    config = _config(home)
    p = Permissions(home)
    key = _row(_inspect(p), "readonly")["key"]
    if undo:
        p.apply(key)
        key = _inspect(p)["undo"]["key"]
    changed = config.read_bytes().replace(b"private-command", b"private-CHANGED")
    before = config.stat()
    config.write_bytes(changed)
    os.utime(config, ns=(before.st_atime_ns, before.st_mtime_ns))
    with pytest.raises(Conflict):
        p.apply(key)
    assert config.read_bytes() == changed and _inspect(p)["undo"] is None


@pytest.mark.parametrize("data", [b'[private', b'sandbox_workspace_write = true',
                                  b'[sandbox_workspace_write]\nnetwork_access = "private"', b' ' * (MAX_BYTES + 1)])
def test_bad_files_never_create_actions_or_leak_data(tmp_path, data):
    home = tmp_path.resolve()
    config = _config(home)
    config.write_bytes(data)
    p = Permissions(home)
    entry = _inspect(p)
    assert entry["notice"] and not entry["controls"] and not p.actions
    assert not (home / ".claude").exists()
    assert config.read_bytes() == data


def test_reject_link_on_apply_and_inspection(tmp_path):
    home = tmp_path.resolve()
    config = _config(home)
    p = Permissions(home)
    key = _row(_inspect(p), "network")["key"]
    os.link(config, home / "second-link")
    with pytest.raises(Conflict):
        p.apply(key)
    assert not _inspect(p)["controls"]
    assert config.read_bytes() == ORIGINAL
