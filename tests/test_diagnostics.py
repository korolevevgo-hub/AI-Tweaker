import json
import logging
import sys
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from ai_agent_cleaner import diagnostics, metrics, system_permissions
from ai_agent_cleaner.diagnostics import logged_run, reveal_logs
from ai_agent_cleaner.local_logs import LocalLogs


def _errors(home):
    return [json.loads(row) for row in (home / ".Tweaker/errors.log").read_text().splitlines()]


def test_frozen_startup_and_smoke_locations(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    folder = home / "portable"
    folder.mkdir(mode=0o700)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(folder / "AI Tweaker.app/Contents/MacOS/AI Tweaker"))
    with logged_run(home) as logs:
        assert logs.directory == folder / ".Tweaker"
    with logged_run(home, portable=False) as logs:
        assert logs.directory == home / ".Tweaker"


def test_unhandled_errors_omit_exception_text_and_restore_hooks(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    previous = Mock()
    monkeypatch.setattr(threading, "excepthook", previous)
    logger = logging.getLogger("pywebview")
    old_handlers = list(logger.handlers)
    with pytest.raises(PermissionError):
        with logged_run(home):
            logger.error("private-window")
            try:
                raise RuntimeError("private-worker")
            except RuntimeError as exc:
                threading.excepthook(SimpleNamespace(exc_value=exc))
                logger.exception("private-details")
            raise PermissionError(13, "private-error", "/private-project")
    assert previous.call_count == 1 and threading.excepthook is previous
    assert logger.handlers == old_handlers
    rows = _errors(home)
    assert [row["operation"] for row in rows] == ["webview", "worker", "webview", "application"]
    assert rows[-1]["error"] == "PermissionError" and rows[-1]["errno"] == 13
    assert "private" not in json.dumps(rows)


@pytest.mark.parametrize("platform", ["win32", "darwin", "linux"])
def test_open_only_the_verified_log_folder(tmp_path, monkeypatch, platform):
    home = tmp_path.resolve()
    logs = LocalLogs(home)
    original = home / ".Tweaker"
    opened = Mock()
    monkeypatch.setattr(diagnostics.os, "startfile", opened, raising=False)
    monkeypatch.setattr(diagnostics.subprocess, "run", opened)
    monkeypatch.setattr(system_permissions, "open_linux", opened)
    monkeypatch.setattr(sys, "platform", platform)
    assert reveal_logs(logs) == {"opened": True}
    command = opened.call_args.args[0]
    assert (command if platform == "win32" else command[-1]) == str(original)
    assert not opened.call_args.kwargs.get("shell")
    original.rename(home / "retired")
    original.mkdir(mode=0o700)
    with pytest.raises(ValueError):
        reveal_logs(logs)
    assert opened.call_count == 1


def test_relay_errors_are_local_and_do_not_create_more_reports(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    monkeypatch.setenv("AI_TWEAKER_METRICS_HOST", "test.example.org")
    deliver = Mock(side_effect=[OSError(13, "private-relay"), False])
    monkeypatch.setattr(metrics, "_deliver", deliver)
    tracker = metrics.Metrics(home, logs=LocalLogs(home))
    try:
        tracker.settings(True)
        tracker.failed("inspection")
        tracker._pending.join()
    finally:
        tracker.close()
    assert deliver.call_count == 2
    rows = _errors(home)
    assert len(rows) == 2 and rows[0]["errno"] == 13 and rows[1]["reason"] == "rejected"
    assert "private" not in json.dumps(rows) and "test.example.org" not in json.dumps(rows)
