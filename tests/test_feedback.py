import json
import os
import threading
from http.client import HTTPConnection

import pytest

from ai_agent_cleaner.feedback import save_report
from ai_agent_cleaner.server import create_server


REPORT = "# AI Tweaker · Bug report\n\nGeneral\n\n## What happened\n\n    Пример\n"
PAYLOAD = {"markdown": REPORT}


def test_only_new_private_markdown_can_be_saved(tmp_path):
    destination = tmp_path / "feedback.md"
    choose = lambda: str(destination)
    assert save_report(PAYLOAD, choose, tmp_path) == {"saved": True}
    assert destination.read_bytes() == REPORT.encode("utf-8")
    if os.name == "posix":
        assert destination.stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError, match="already exists"):
        save_report({"markdown": REPORT + "replacement"}, choose, tmp_path)
    assert destination.read_text(encoding="utf-8") == REPORT


def test_invalid_reports_do_not_open_native_dialog(tmp_path):
    def unexpected():
        pytest.fail("Dialog opened for an invalid payload")

    for payload in ({}, {"markdown": None}, {"markdown": "hello"},
                    {"markdown": REPORT + "\0"}, {"markdown": REPORT + "x" * 65536},
                    {**PAYLOAD, "path": str(tmp_path / "hidden.md")}):
        with pytest.raises(ValueError):
            save_report(payload, unexpected, tmp_path)
    with pytest.raises(ValueError):
        save_report(PAYLOAD, None, tmp_path)
    assert save_report(PAYLOAD, lambda: None, tmp_path) == {"saved": False}


def test_invalid_destinations_do_not_create_files(tmp_path):
    for target in ("report.md", tmp_path / "report", tmp_path / ".env",
                   tmp_path / "name:stream.md", tmp_path / "folder" / ".." / "report.md"):
        with pytest.raises(ValueError):
            save_report(PAYLOAD, lambda: str(target), tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(os.name == "nt", reason="Creating links may need elevated Windows privileges")
def test_linked_or_other_writable_destinations_are_rejected(tmp_path):
    other = tmp_path / "real"
    other.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(other, target_is_directory=True)
    file = tmp_path / "link.md"
    file.symlink_to(other / "target.md")
    for path in (file, alias / "new.md"):
        with pytest.raises(ValueError):
            save_report(PAYLOAD, lambda: str(path), tmp_path)
    other.chmod(0o777)
    with pytest.raises(ValueError):
        save_report(PAYLOAD, lambda: str(other / "shared.md"), tmp_path)
    assert not list(other.iterdir())


def test_feedback_api_requires_token_and_returns_no_path(tmp_path):
    destination = tmp_path / "private-name.md"
    with create_server(home=tmp_path, disable_metrics=True) as server:
        server.choose_report = lambda: str(destination)
        worker = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        worker.start()
        try:
            def post(payload, token=True):
                connection = HTTPConnection(*server.server_address, timeout=5)
                try:
                    headers = {"Content-Type": "application/json"}
                    if token:
                        headers["X-CSRF-Token"] = server.token
                    connection.request("POST", "/api/feedback/save", json.dumps(payload), headers)
                    response = connection.getresponse()
                    return response.status, json.loads(response.read())
                finally:
                    connection.close()

            assert post(PAYLOAD, token=False)[0] == 403
            assert post({**PAYLOAD, "target": "other.md"})[0] == 400
            assert not destination.exists()
            assert post(PAYLOAD) == (200, {"saved": True})
            assert post(PAYLOAD)[0] == 400
        finally:
            server.shutdown()
            worker.join()
    assert destination.read_text(encoding="utf-8") == REPORT
    for log in (tmp_path / ".Tweaker").glob("*.log"):
        text = log.read_text(encoding="utf-8")
        assert "Пример" not in text and "private-name" not in text
