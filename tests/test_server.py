import json
import threading
from http.client import HTTPConnection
from urllib.parse import urlencode

import pytest

from ai_agent_cleaner import server
from ai_agent_cleaner.catalog import load_catalog
from ai_agent_cleaner.cleaner import CleanupError, move_to_trash


@pytest.fixture
def api(tmp_path, monkeypatch):
    home = tmp_path / "home"
    profile = home / ".codex"
    for folder in ("cache", "log", "worktrees"):
        (profile / folder).mkdir(parents=True)
        (profile / folder / "file").write_text("data")
    monkeypatch.setattr("ai_agent_cleaner.scanner.shutil.which", lambda _: None)
    monkeypatch.setattr(server, "move_to_trash", lambda items, root: move_to_trash(items, root, tmp_path / "bin"))
    with server.create_server(home=home) as httpd:
        httpd.catalog = load_catalog(platform="linux")
        worker = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02})
        worker.start()

        def request(path, payload=None, token=True):
            headers = {"Content-Type": "application/json"}
            if token:
                headers["X-CSRF-Token"] = httpd.token
            conn = HTTPConnection(*httpd.server_address, timeout=5)
            try:
                if payload is None:
                    conn.request("GET", path, headers=headers)
                else:
                    conn.request("POST", path, json.dumps(payload), headers)
                result = conn.getresponse()
                return result.status, json.loads(result.read())
            finally:
                conn.close()

        try:
            yield request
        finally:
            httpd.shutdown()
            worker.join()


def test_only_current_eligible_selection_can_move(api, tmp_path):
    assert api("/api/scan", token=False)[0] == 403
    rows = api("/api/scan?agent=codex")[1]["findings"]
    keys = {row["category"]: row["id"] for row in rows}
    assert sorted(keys) == ["cache", "data", "logs"]
    selected = {"ids": [keys["cache"]]}
    assert api("/api/clean", selected, token=False)[0] == 403
    assert api("/api/clean", {"ids": [keys["cache"], keys["data"]]})[0] == 400
    assert api("/api/clean", {"ids": [keys["cache"]] * 2})[0] == 400
    status, data = api("/api/clean", selected)
    assert status == 200 and data["moved"] == 1
    assert api("/api/clean", {"ids": [keys["logs"]]})[0] == 400
    profile = tmp_path / "home" / ".codex"
    assert not (profile / "cache").exists()
    assert (profile / "worktrees" / "file").exists()
    assert (profile / "log" / "file").exists()


def test_project_root_and_rescan_invalidate_previous_selection(api, tmp_path):
    project = tmp_path / "Other Projects"
    project.mkdir()
    (project / "AGENTS.md").write_text("Review only")
    original = api("/api/scan")[1]["findings"]
    assert all(row["category"] != "project" for row in original)
    params = urlencode({"projects": "1", "root": str(project)})
    current = api("/api/scan?" + params)[1]["findings"]
    marker, = [item for item in current if item["category"] == "project"]
    assert not marker["cleanable"]
    stale = next(row["id"] for row in original if row["cleanable"])
    assert api("/api/clean", {"ids": [stale]})[0] == 400
    assert api("/api/scan?projects=1&root=")[0] == 400


def test_partial_failure_consumes_selection_and_reports_progress(api, monkeypatch):
    def interrupted(items, home):
        raise CleanupError(items[1].path, [items[0].path], None, OSError("busy"))

    monkeypatch.setattr(server, "move_to_trash", interrupted)
    rows = api("/api/scan")[1]["findings"]
    selection = {"ids": [item["id"] for item in rows if item["cleanable"]]}
    status, result = api("/api/clean", selection)
    assert status == 409 and result["moved"] == 1 and "busy" in result["error"]
    assert api("/api/clean", selection)[0] == 400


def test_linked_project_root_requires_a_direct_path(api, tmp_path):
    root = tmp_path / "linked"
    try:
        root.symlink_to(tmp_path / "home", target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Symlinks unavailable: {exc}")
    params = urlencode({"projects": "1", "root": str(root)})
    status, result = api("/api/scan?" + params)
    assert status == 400 and "original project folder" in result["error"]
