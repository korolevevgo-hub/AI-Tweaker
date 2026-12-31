import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from ai_agent_cleaner import cleaner
from ai_agent_cleaner.cleaner import CleanupError, UnsafePathError, move_to_trash, validate_target
from ai_agent_cleaner.models import Finding
from ai_agent_cleaner.scanner import path_snapshot


def _candidate(home, name="cache"):
    source = home / ".codex" / name
    source.mkdir(parents=True)
    (source / "sample").write_text("state")
    category = "logs" if name == "log" else "cache"
    return Finding("codex", "Codex", source, category, 5, cleanable=True, snapshot=path_snapshot(source))


def test_move_preserves_absolute_structure(tmp_path):
    home = tmp_path / "home"
    finding = _candidate(home)
    source = finding.path
    trash = tmp_path / "trash"
    root, moved = move_to_trash([finding], home, trash)
    assert root == trash
    assert moved == [source]
    assert not source.exists()
    assert (trash / source.relative_to(source.anchor) / "sample").read_text() == "state"


def test_rejects_home_directory(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    with pytest.raises(UnsafePathError):
        validate_target(home, home)


def test_antigravity_cli_session_cache_cannot_be_moved_with_archived_logs(tmp_path):
    home = tmp_path / "home"
    root = home / ".gemini" / "antigravity-cli"
    cache, logs = root / "cache", root / "log"
    cache.mkdir(parents=True)
    logs.mkdir()
    (cache / "session.db").write_bytes(b"history")
    (logs / "cli-1.log").write_bytes(b"info")
    archive = Finding("antigravity", "Google Antigravity", logs, "logs", 4,
                      cleanable=True, snapshot=path_snapshot(logs))
    forged = Finding("antigravity", "Google Antigravity", cache, "cache", 7,
                     cleanable=True, snapshot=path_snapshot(cache))
    trash = tmp_path / "trash"
    with pytest.raises(UnsafePathError, match="Protected"):
        move_to_trash([archive, forged], home, trash)
    assert logs.exists()
    assert move_to_trash([archive], home, trash) == (trash, [logs])
    assert (cache / "session.db").read_bytes() == b"history"


def test_revalidate_all_items_before_first_move(tmp_path):
    home = tmp_path / "home"
    first = _candidate(home)
    second = _candidate(home, "log")
    (second.path / "sample").write_text("new log entry")
    with pytest.raises(UnsafePathError):
        move_to_trash([first, second], home, tmp_path / "trash")
    assert first.path.is_dir() and second.path.is_dir()


@pytest.mark.parametrize("relative", [".codex", "projects/cache", ".Trash/cache", "../outside/cache"])
def test_cannot_relabel_arbitrary_paths_as_cache(tmp_path, relative):
    home = tmp_path / "home"
    source = home / relative
    source.mkdir(parents=True)
    finding = Finding("codex", "Codex", source, "cache", 0, cleanable=True, snapshot=path_snapshot(source))
    with pytest.raises(UnsafePathError):
        move_to_trash([finding], home, tmp_path / "trash")
    assert source.is_dir()


def test_block_duplicates_and_cross_agent_overlap_before_moving(tmp_path):
    home = tmp_path / "home"
    first = _candidate(home)
    child = Finding("other", "Other", first.path / "sample", "cache", 5)
    for selection in ([first, first], [first, child], [child, first]):
        with pytest.raises(UnsafePathError, match="overlapping"):
            move_to_trash(selection, home, tmp_path / "trash")
    assert (first.path / "sample").is_file()


def test_refuse_collision_before_first_move(tmp_path):
    home = tmp_path / "home"
    first = _candidate(home)
    second = _candidate(home, "log")
    trash = tmp_path / "trash"
    occupied = trash / second.path.relative_to(second.path.anchor)
    occupied.parent.mkdir(parents=True)
    occupied.write_text("prior backup")
    with pytest.raises(UnsafePathError):
        move_to_trash([first, second], home, trash)
    assert first.path.is_dir() and second.path.is_dir()
    assert occupied.read_text() == "prior backup"


def test_reject_redirected_parent_and_redirected_trash(tmp_path):
    home = tmp_path / "home"
    finding = _candidate(home)
    original = home / ".codex"
    redirected = tmp_path / "redirected"
    original.rename(redirected)
    try:
        original.symlink_to(redirected, target_is_directory=True)
    except OSError:
        pytest.skip("Directory symlinks are unavailable")
    with pytest.raises(UnsafePathError):
        move_to_trash([finding], home, tmp_path / "trash")
    assert (redirected / "cache" / "sample").is_file()
    other_home = tmp_path / "other-home"
    other = _candidate(other_home)
    trash = tmp_path / "trash"
    trash.symlink_to(redirected, target_is_directory=True)
    with pytest.raises(UnsafePathError):
        move_to_trash([other], other_home, trash)
    assert other.path.is_dir()


def test_partial_failure_reports_completed_paths_and_stops(tmp_path, monkeypatch):
    home = tmp_path / "home"
    first = _candidate(home)
    second = _candidate(home, "log")
    trash = tmp_path / "trash"
    original = Path.rename

    def move_and_change_next(path, destination):
        original(path, destination)
        (second.path / "sample").write_text("new data while cleaning")

    monkeypatch.setattr(Path, "rename", move_and_change_next)
    with pytest.raises(CleanupError) as failure:
        move_to_trash([first, second], home, trash)
    assert failure.value.moved == [first.path]
    assert failure.value.failed == second.path
    assert failure.value.trash == trash
    assert not first.path.exists() and second.path.exists()


def test_macos_uses_unique_operation_directories(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setattr(cleaner, "sys", SimpleNamespace(platform="darwin"))
    roots = [move_to_trash([_candidate(home)], home)[0] for _ in range(2)]
    assert roots[0] != roots[1]
    assert all(root.parent == home / ".Trash" / "AI-Agent-Cleaner" for root in roots)


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_system_trash_backend_moves_only_the_selected_folder(tmp_path, monkeypatch, platform):
    home = tmp_path / "home"
    finding = _candidate(home)
    destination = tmp_path / "simulated-bin"
    monkeypatch.setattr(cleaner, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setattr(cleaner, "_windows_trash", lambda path: path.rename(destination))
    fake = SimpleNamespace(send2trash=lambda path: Path(path).rename(destination))
    monkeypatch.setitem(sys.modules, "send2trash", fake)
    assert move_to_trash([finding], home) == (None, [finding.path])
    assert (destination / "sample").read_text() == "state"


def test_missing_trash_backend_never_falls_back_to_deletion(tmp_path, monkeypatch):
    home = tmp_path / "home"
    finding = _candidate(home)
    monkeypatch.setattr(cleaner, "sys", SimpleNamespace(platform="linux"))
    monkeypatch.setitem(sys.modules, "send2trash", None)
    with pytest.raises(CleanupError, match="support is missing") as error:
        move_to_trash([finding], home)
    assert error.value.moved == []
    assert (finding.path / "sample").read_text() == "state"


@pytest.mark.skipif(sys.platform != "win32", reason="Requires the Windows Shell COM bindings")
def test_windows_refuses_permanent_delete_requests(tmp_path, monkeypatch):
    import pythoncom
    from win32com.server.exception import COMException
    from win32com.shell import shell, shellcon

    operation = Mock()
    operation.PerformOperations.side_effect = lambda: operation.DeleteItem.call_args.args[1].PostDeleteItem(
        0, None, 0, object()
    )
    operation.GetAnyOperationsAborted.return_value = False
    monkeypatch.setattr(pythoncom, "CoCreateInstance", lambda *args: operation)
    monkeypatch.setattr(pythoncom, "WrapObject", lambda sink, interface: sink)
    monkeypatch.setattr(shell, "SHCreateItemFromParsingName", lambda *args: None)
    cleaner._windows_trash(tmp_path / "sample")
    assert operation.SetOperationFlags.call_args.args[0] & 0x00080000
    sink = operation.DeleteItem.call_args.args[1]
    assert sink.PreDeleteItem(shellcon.TSF_DELETE_RECYCLE_IF_POSSIBLE, None) == 0
    with pytest.raises(COMException):
        sink.PreDeleteItem(0, None)


HOSTED_RUNNER = (
    os.environ.get("GITHUB_ACTIONS") == "true"
    and os.environ.get("CLEANER_RUNNER_ENVIRONMENT") == "github-hosted"
)


@pytest.mark.skipif(not HOSTED_RUNNER or sys.platform != "win32", reason="Disposable Windows CI runner only")
def test_native_recycle_bin(tmp_path):
    home = tmp_path / "home"
    finding = _candidate(home)
    # The backend requires a real Recycle Bin IShellItem from PostDeleteItem.
    assert move_to_trash([finding], home) == (None, [finding.path])
    assert not finding.path.exists()


@pytest.mark.skipif(not HOSTED_RUNNER or sys.platform != "linux", reason="Disposable Linux CI runner only")
def test_native_freedesktop_trash(tmp_path):
    home = tmp_path / "home"
    finding = _candidate(home)
    data = tmp_path / "data"
    data.mkdir()
    # Send2Trash reads XDG_DATA_HOME at import time. Start a fresh interpreter
    # so a prior test or pytest plugin cannot redirect the temporary files.
    subprocess.run(
        [sys.executable, "-c", """
from pathlib import Path
import sys
from ai_agent_cleaner.cleaner import move_to_trash
from ai_agent_cleaner.models import Finding
from ai_agent_cleaner.scanner import path_snapshot
home = Path(sys.argv[1])
path = home / ".codex" / "cache"
finding = Finding("codex", "Codex", path, "cache", 5, cleanable=True, snapshot=path_snapshot(path))
move_to_trash([finding], home)
""", str(home)],
        env=dict(os.environ, XDG_DATA_HOME=str(data)),
        check=True,
        timeout=30,
    )
    assert not finding.path.exists()
    assert (data / "Trash/files/cache/sample").read_text() == "state"
    assert (data / "Trash/info/cache.trashinfo").is_file()
