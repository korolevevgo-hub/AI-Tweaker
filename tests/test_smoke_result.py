"""Launch diagnostics must fail closed and withhold all free-form data."""

import json
import runpy
from pathlib import Path

import pytest


_MODULE = runpy.run_path(str(Path(__file__).resolve().parents[1] / "packaging/smoke_result.py"))
Check = _MODULE["Check"]
first_error = _MODULE["first_error"]


@pytest.mark.parametrize(("row", "outcome"), [
    ({"event": "client.error", "kind": "rejection"}, Check.CLIENT_REJECTION),
    ({"event": "client.error", "source": "app", "line": 452}, Check.CLIENT_ERROR),
    ({"event": "app.failed", "operation": "webview"}, Check.WEBVIEW_ERROR),
    ({"event": "app.failed", "operation": "worker"}, Check.WORKER_ERROR),
    ({"event": "request.failed", "operation": "http", "error": "ConnectionResetError"}, Check.HTTP_DISCONNECT),
    ({"event": "request.failed", "operation": "response", "error": "BrokenPipeError"}, Check.HTTP_DISCONNECT),
    ({"event": "request.failed", "operation": "http", "error": "ValueError"}, Check.HTTP_ERROR),
    ({"event": "request.failed", "operation": "permissions"}, Check.REQUEST_ERROR),
    ({"event": "workspace.incomplete"}, Check.WORKSPACE_INCOMPLETE),
    ({"event": "audit.incomplete"}, Check.AUDIT_INCOMPLETE),
    ({"event": "permissions.unreadable"}, Check.PERMISSIONS_UNREADABLE),
    ({"event": "recovery.save_failed"}, Check.HISTORY_ERROR),
    ({"event": "recovery.unavailable"}, Check.HISTORY_ERROR),
    ({"event": "other"}, Check.UNKNOWN_EVENT),
])
def test_smoke_exit_category_uses_fixed_codes(tmp_path, row, outcome, capsys):
    log = tmp_path / "errors.log"
    log.write_text(json.dumps(dict(row, details="private path")) + "\n{}\n", encoding="utf-8")
    assert first_error(log) is outcome
    assert 0 < int(outcome) < 126
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("contents", [b" ", b"\xff", b"[1,2]", b'{"event": []}', b'{"event": "' + b"x" * 4096])
def test_only_an_empty_log_passes(tmp_path, contents):
    log = tmp_path / "errors.log"
    with pytest.raises(FileNotFoundError):
        first_error(log)
    log.write_bytes(b"")
    assert first_error(log) is None
    log.write_bytes(contents)
    assert first_error(log) is Check.UNKNOWN_EVENT
