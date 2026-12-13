from pathlib import Path

import pytest

from ai_agent_cleaner.cleaner import UnsafePathError, move_to_trash, validate_target
from ai_agent_cleaner.models import Finding


def test_move_preserves_absolute_structure(tmp_path):
    home = tmp_path / "home"
    source = home / ".agent" / "state.json"
    source.parent.mkdir(parents=True)
    source.write_text("state")
    finding = Finding("agent", "Agent", source, "data", 5)
    trash = tmp_path / "trash"
    _, moved = move_to_trash([finding], home, trash)
    assert moved == [source]
    assert not source.exists()
    assert (trash / str(source).lstrip("/")).read_text() == "state"


def test_rejects_home_directory(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    with pytest.raises(UnsafePathError):
        validate_target(home, home)
