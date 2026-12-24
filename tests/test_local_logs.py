import json
import os
import stat
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest

from ai_agent_cleaner import __version__, local_logs
from ai_agent_cleaner.local_logs import LocalLogs


@pytest.fixture
def home(tmp_path):
    folder = tmp_path.resolve() / "home"
    folder.mkdir(mode=0o700)
    return folder


def _read(file):
    return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]


def _link(path, target):
    try:
        path.symlink_to(target, target_is_directory=target.is_dir())
    except OSError as exc:
        pytest.skip(f"Symlinks unavailable: {exc}")


def test_private_files_persist_across_launches(home):
    folder = home / ".Tweaker"
    logs = LocalLogs(home)
    assert logs.status() == {"available": True, "directory": str(folder), "location": "home"}
    assert logs.validated_directory() == folder
    assert {path.name for path in folder.iterdir()} == {"activity.log", "security.log", "errors.log"}
    if os.name == "posix":
        assert stat.S_IMODE(folder.stat().st_mode) == 0o700
        assert all(stat.S_IMODE(path.stat().st_mode) == 0o600 for path in folder.iterdir())
    elif os.name == "nt":
        assert folder.stat().st_file_attributes & stat.FILE_ATTRIBUTE_HIDDEN
    assert logs.record("activity", "app.started")
    assert logs.record("security", "permission.restricted", agent="codex", control="readonly")
    assert LocalLogs(home).record("activity", "app.started")
    rows = _read(folder / "activity.log")
    assert len(rows) == 2
    assert all(row["app_version"] == __version__ and row["platform"] == sys.platform for row in rows)
    assert all(datetime.fromisoformat(row["timestamp"]).tzinfo == timezone.utc for row in rows)
    assert _read(folder / "security.log")[0]["control"] == "readonly"
    assert not (folder / "errors.log").read_bytes()


@pytest.mark.parametrize("filename", ["AI Tweaker.app/Contents/MacOS/AI Tweaker", "ai-tweaker.exe", "ai-tweaker"])
def test_portable_folder_outside_bundle(home, filename):
    folder = home / "portable"
    folder.mkdir(mode=0o700)
    executable = folder / filename
    executable.parent.mkdir(parents=True, exist_ok=True)
    executable.touch()
    logs = LocalLogs(home, executable=executable)
    assert logs.directory == folder / ".Tweaker"
    assert logs.status()["location"] == "adjacent"
    assert logs.record("errors", "app.failed", error="PermissionError", errno=13)
    assert _read(logs.directory / "errors.log")[0]["errno"] == 13
    assert not (home / ".Tweaker").exists()
    assert list(folder.rglob(".Tweaker")) == [logs.directory]


def test_no_arbitrary_messages_or_paths(home):
    class Private:
        def __str__(self):
            raise AssertionError("Should not inspect objects")

    logs = LocalLogs(home)
    assert not logs.record("../outside", "app.started")
    assert not logs.record("errors", "private\ntext")
    assert logs.record("errors", "request.failed", error=ValueError("private"), operation="scan",
                       reason="private words", code="/private/path", args=Private(), path="private",
                       message="private", token=12345, app_version="private", count=2)
    rows = _read(logs.directory / "errors.log")
    assert rows[0]["operation"] == "scan" and rows[0]["count"] == 2
    assert "private" not in json.dumps(rows) and "token" not in rows[0]


def test_concurrent_append_keeps_valid_lines(home):
    logs = LocalLogs(home)
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert all(pool.map(lambda i: logs.record("activity", "scan.completed", count=i), range(100)))
    assert sorted(row["count"] for row in _read(logs.directory / "activity.log")) == list(range(100))


def test_size_rotation_preserves_only_last_two_backups(home, monkeypatch):
    logs = LocalLogs(home)
    assert logs.record("security", "audit.completed", count=0)
    path = logs.directory / "security.log"
    monkeypatch.setattr(local_logs, "_MAX_BYTES", path.stat().st_size)
    for i in range(1, 7):
        assert logs.record("security", "audit.completed", count=i)
    assert [_read(logs.directory / name)[0]["count"] for name in
            ("security.log", "security.log.1", "security.log.2")] == [6, 5, 4]
    assert len(list(logs.directory.glob("security.log*"))) == 3


def test_new_record_survives_partial_line_left_by_crash(home):
    logs = LocalLogs(home)
    assert logs.record("errors", "app.failed")
    path = logs.directory / "errors.log"
    partial = path.read_bytes()[:-2]
    path.write_bytes(partial)
    assert LocalLogs(home).record("errors", "request.failed")
    assert _read(path)[0]["event"] == "request.failed"
    assert (logs.directory / "errors.log.1").read_bytes() == partial


def test_fail_closed_on_unrelated_files_and_unsafe_backups(home, monkeypatch):
    folder = home / ".Tweaker"
    folder.mkdir(mode=0o700)
    file = folder / "activity.log"
    file.touch(mode=0o600)
    file.write_bytes(b"belongs to someone else")
    assert not LocalLogs(home).record("activity", "app.started")
    assert file.read_bytes() == b"belongs to someone else"
    file.rename(folder / "activity.log.2")
    logs = LocalLogs(home)
    assert logs.record("activity", "app.started")
    monkeypatch.setattr(local_logs, "_MAX_BYTES", file.stat().st_size)
    assert not logs.record("activity", "app.stopped")
    assert (folder / "activity.log.2").read_bytes() == b"belongs to someone else"
    assert _read(file)[0]["event"] == "app.started"


def test_unsafe_portable_folder_falls_back_to_home(home):
    folder = home / "app"
    folder.mkdir(mode=0o700)
    outside = home.parent / "elsewhere"
    outside.mkdir(mode=0o700)
    _link(folder / ".Tweaker", outside)
    logs = LocalLogs(home, executable=folder / "app")
    assert logs.status()["location"] == "home"
    assert logs.record("activity", "app.started")
    assert not list(outside.iterdir())


def test_changed_folder_cannot_be_opened_or_written(home):
    logs = LocalLogs(home)
    folder = logs.directory
    folder.rename(home / "retired")
    folder.mkdir(mode=0o700)
    assert logs.validated_directory() is None
    assert logs.status() == {"available": False, "location": "unavailable", "directory": None}
    assert not logs.record("activity", "app.started")
    assert not list(folder.iterdir())


@pytest.mark.parametrize("hardlink", [True, False])
def test_reject_file_links_even_after_startup(home, hardlink):
    logs = LocalLogs(home)
    path = logs.directory / "errors.log"
    target = home / "other"
    path.rename(target)
    if hardlink:
        os.link(target, path)
    else:
        _link(path, target)
    assert not logs.record("errors", "app.failed")
    assert not target.read_bytes()
    assert not logs.status()["available"]


@pytest.mark.skipif(os.name != "posix", reason="POSIX mode tests")
def test_no_shared_directories_or_loose_files(home):
    folder = home.parent / "shared"
    folder.mkdir()
    folder.chmod(0o777)
    logs = LocalLogs(home, executable=folder / "exe")
    assert logs.directory == home / ".Tweaker" and not (folder / ".Tweaker").exists()
    path = logs.directory / "security.log"
    path.chmod(0o644)
    assert not logs.record("security", "request.denied")
    assert not path.read_bytes()


@pytest.mark.skipif(os.name != "nt", reason="Windows user profile protection")
def test_windows_does_not_inherit_public_install_location(home):
    shared = home.parent / "Public"
    shared.mkdir()
    logs = LocalLogs(home, executable=shared / "ai-tweaker.exe")
    assert logs.directory == home / ".Tweaker"
    assert not (shared / ".Tweaker").exists()


def test_refuse_linked_home_target_even_when_directory_already_exists(home):
    target = home.parent / "other"
    target.mkdir(mode=0o700)
    _link(home / ".Tweaker", target)
    logs = LocalLogs(home)
    assert logs.validated_directory() is None
    assert not logs.record("activity", "app.started")
    assert not list(target.iterdir())


def test_disk_failure_falls_back_or_becomes_unavailable(home, monkeypatch):
    portable = home / "portable"
    portable.mkdir(mode=0o700)
    logs = LocalLogs(home, executable=portable / "binary")
    original = local_logs.os.write
    failures = [True]

    def write(fd, data):
        if failures:
            failures.pop()
            raise OSError("no space")
        return original(fd, data)

    monkeypatch.setattr(local_logs.os, "write", write)
    assert logs.record("activity", "scan.completed")
    assert logs.directory == home / ".Tweaker"
    assert _read(logs.directory / "activity.log")[0]["event"] == "scan.completed"
    failures.append(True)
    assert not logs.record("activity", "scan.completed")
    assert not logs.status()["available"]
