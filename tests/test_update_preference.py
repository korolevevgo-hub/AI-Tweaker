import json
import os
import stat

import pytest

from ai_agent_cleaner.update_preference import preference


def test_missing_preference_is_on_without_creating_files(tmp_path):
    assert preference(tmp_path.resolve()) is True
    assert not list(tmp_path.iterdir())


def test_switches_persist_and_are_private(tmp_path):
    home = tmp_path.resolve()
    path = home / ".ai-tweaker/updates.json"
    for enabled in (True, True, False, False):
        assert preference(home, enabled) is enabled
        assert preference(home) is enabled
        assert json.loads(path.read_bytes()) == {"format": "ai-tweaker/v1/updates.json", "value": enabled}
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700


@pytest.mark.parametrize("invalid", [0, 1, "true", [], {}])
def test_requires_boolean_for_writes(tmp_path, invalid):
    with pytest.raises(ValueError):
        preference(tmp_path.resolve(), invalid)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("content", [
    b'{"format":"ai-tweaker/v1/updates.json","value":null}', b"not-json", b'{"value":true}', b'{"format":"ai-tweaker/v1/updates.json","value":1}',
    b'{"format":"ai-tweaker/v1/updates.json","value":"true"}', b"[" * 3000,
])
def test_corrupt_preference_cannot_enable_checks_or_be_overwritten(tmp_path, content):
    home = tmp_path.resolve()
    path = home / ".ai-tweaker/updates.json"
    preference(home, True)
    path.write_bytes(content)
    assert preference(home) is False
    with pytest.raises(ValueError):
        preference(home, True)
    assert path.read_bytes() == content


@pytest.mark.parametrize("kind", ["directory", "symlink", "hardlink"])
def test_linked_preferences_do_not_opt_in_or_redirect_writes(tmp_path, kind):
    home = tmp_path.resolve()
    folder = home / ".ai-tweaker"
    other = home / "other"
    other.mkdir(mode=0o700)
    preference(other, True)
    target = other / ".ai-tweaker/updates.json"
    try:
        if kind == "directory":
            folder.symlink_to(target.parent, target_is_directory=True)
        else:
            folder.mkdir(mode=0o700)
            if kind == "symlink":
                (folder / target.name).symlink_to(target)
            else:
                os.link(target, folder / target.name)
    except OSError as exc:
        pytest.skip(str(exc))
    data = target.read_bytes()
    assert preference(home) is False
    with pytest.raises(ValueError):
        preference(home, False)
    assert target.read_bytes() == data


def test_failed_opt_in_leaves_previous_setting_and_no_temporary_files(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    preference(home, False)

    def fail(*args, **kwargs):
        raise OSError("private detail")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(ValueError, match="^Could not save the update preference[.]$"):
        preference(home, True)
    assert preference(home) is False
    assert [file.name for file in (home / ".ai-tweaker").iterdir()] == ["updates.json"]
