import json
import threading
from http.client import HTTPConnection
from urllib.parse import urlencode

import pytest

from ai_agent_cleaner import server
from ai_agent_cleaner.catalog import load_catalog
from ai_agent_cleaner.cleaner import CleanupError, move_to_trash


@pytest.fixture
def api(tmp_path, monkeypatch, request):
    home = tmp_path / "home"
    profile = home / ".codex"
    for folder in ("cache", "log", "worktrees"):
        (profile / folder).mkdir(parents=True)
        (profile / folder / "file").write_text("data")
    monkeypatch.setattr("ai_agent_cleaner.scanner.shutil.which", lambda _: None)
    monkeypatch.setattr(server, "move_to_trash", lambda items, root: move_to_trash(items, root, tmp_path / "bin"))
    if getattr(request, "param", False):
        monkeypatch.setenv("AI_TWEAKER_METRICS_HOST", "test.example.org")
    else:
        monkeypatch.delenv("AI_TWEAKER_METRICS_HOST", raising=False)
    with server.create_server(home=home) as httpd:
        httpd.catalog = load_catalog(platform="linux")
        worker = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02})
        worker.start()

        def call(path, payload=None, token=True):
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

        call.metrics = httpd.metrics
        try:
            yield call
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
    assert api("/api/scan?projects=1")[0] == 400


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


def test_workspace_requires_token_and_rejects_client_supplied_targets(api, tmp_path):
    personal = {"scope": "personal"}
    assert api("/api/workspace", personal, token=False)[0] == 403
    assert api("/api/browse", {}, token=False)[0] == 403
    for bad in (
        [], {}, {"scope": "all"}, {"scope": "personal", "root": str(tmp_path)},
        {"scope": "project", "root": str(tmp_path / "home")},
        {"scope": "project", "root": "relative"}, {"scope": "project", "root": []},
        {"scope": "project", "root": str(tmp_path / "home" / "..")},
    ):
        assert api("/api/workspace", bad)[0] == 400
    for endpoint in ("/api/toggle", "/api/undo"):
        assert api(endpoint, {"id": "unknown"}, token=False)[0] == 403
        assert api(endpoint, {"id": "unknown", "path": str(tmp_path)})[0] == 400
        assert api(endpoint, {})[0] == 400
        for key in ("unknown", "", None, [], 1):
            assert api(endpoint, {"id": key})[0] == 409


def test_workspace_mcp_toggle_and_exact_undo_are_single_use(api, tmp_path):
    config = tmp_path / "home/.codex/config.toml"
    original = (
        b"[mcp_servers.docs]\r\ncommand = 'hidden-command'\r\nenabled = true # keep\r\n"
        b"[mcp_servers.docs.env]\r\nTOKEN = 'hidden-token'\r\n"
        b'[plugins."tools@local"]\r\nenabled = true\r\n'
    )
    config.write_bytes(original)
    personal = {"scope": "personal"}
    status, view = api("/api/workspace", personal)
    assert status == 200 and view["undo"] is None
    actions = {item["kind"]: {"id": item["id"]} for item in view["items"]}
    selected = actions["mcp"]
    assert api("/api/toggle", selected, token=False)[0] == 403
    assert api("/api/undo", selected)[0] == 409
    assert config.read_bytes() == original
    assert api("/api/toggle", selected) == (200, {"changed": True})
    assert api("/api/toggle", selected)[0] == 409
    assert api("/api/toggle", actions["extensions"])[0] == 409
    updated = api("/api/workspace", personal)[1]
    assert "hidden-" not in json.dumps([view, updated])
    assert not next(item for item in updated["items"] if item["name"] == "docs")["enabled"]
    undo = {"id": updated["undo"]["id"]}
    assert api("/api/undo", undo, token=False)[0] == 403
    assert api("/api/toggle", undo)[0] == 409
    assert config.read_bytes() == original.replace(b"true # keep", b"false # keep")
    assert api("/api/undo", undo) == (200, {"changed": True})
    assert api("/api/undo", undo)[0] == 409
    assert config.read_bytes() == original
    assert api("/api/workspace", personal)[1]["undo"] is None


def test_project_actions_and_undo_stay_in_their_own_scope(api, tmp_path):
    home = tmp_path / "home"
    project = home / "My project"
    original = b'{"enabledPlugins":{"tools@local":true}}'
    for root in (home, project):
        (root / ".claude").mkdir(parents=True)
        (root / ".claude/settings.json").write_bytes(original)
        (root / "AGENTS.md").write_text("private instructions")
    personal = {"scope": "personal"}
    local = {"scope": "project", "root": "~/My project"}
    user_plugin, = api("/api/workspace", personal)[1]["items"]
    view = api("/api/workspace", local)[1]
    assert "private instructions" not in json.dumps(view)
    plugin, rule = sorted(view["items"], key=lambda item: item["kind"])
    assert plugin["kind"] == "extensions" and rule["kind"] == "rules"
    assert api("/api/toggle", {"id": user_plugin["id"]})[0] == 409
    assert api("/api/toggle", {"id": rule["id"]})[0] == 200
    assert not (project / "AGENTS.md").exists()
    assert (project / rule["target"]).read_text() == "private instructions"
    assert (home / "AGENTS.md").is_file()
    undo = {"id": api("/api/workspace", local)[1]["undo"]["id"]}
    assert api("/api/workspace", personal)[1]["undo"] is None
    assert api("/api/undo", undo)[0] == 409
    assert api("/api/workspace", local)[1]["undo"]["id"] == undo["id"]
    assert api("/api/undo", undo)[0] == 200
    assert (project / "AGENTS.md").read_text() == "private instructions"
    current = api("/api/workspace", local)[1]["items"]
    selected = next(item for item in current if item["kind"] == "extensions")
    assert api("/api/toggle", {"id": selected["id"]})[0] == 200
    assert (project / ".claude/settings.json").read_bytes() == original.replace(b"true", b"false")
    assert (home / ".claude/settings.json").read_bytes() == original


def test_workspace_refuses_stale_view_external_edits_and_stale_undo(api, tmp_path):
    config = tmp_path / "home/.codex/config.toml"
    config.write_bytes(b"[mcp_servers.docs]\nenabled = false\n")

    def inspect():
        return api("/api/workspace", {"scope": "personal"})[1]

    old = inspect()["items"][0]
    fresh = inspect()["items"][0]
    assert api("/api/toggle", {"id": old["id"]})[0] == 409
    edited = config.read_bytes() + b"# external change\n"
    config.write_bytes(edited)
    assert api("/api/toggle", {"id": fresh["id"]})[0] == 409
    assert config.read_bytes() == edited
    assert api("/api/toggle", {"id": inspect()["items"][0]["id"]})[0] == 200
    undo = inspect()["undo"]
    edited = config.read_bytes() + b"# keep this too\n"
    config.write_bytes(edited)
    assert api("/api/undo", {"id": undo["id"]})[0] == 409
    assert config.read_bytes() == edited


def test_read_only_mcp_and_malformed_settings_never_expose_secrets(api, tmp_path):
    project = tmp_path / "project"
    (project / ".claude").mkdir(parents=True)
    (project / ".claude/settings.json").write_text('{"token":"private-value",')
    config = project / ".mcp.json"
    original = b'{"mcpServers":{"docs":{"url":"https://private-host","headers":{"Authorization":"private-key"}}}}'
    config.write_bytes(original)
    status, view = api("/api/workspace", {"scope": "project", "root": str(project)})
    assert status == 200 and view["warnings"] and "private-" not in json.dumps(view)
    item, = view["items"]
    assert item["name"] == "docs" and item["enabled"] is None and item["id"] is None
    for key in (item["id"], item["name"], item["source"]):
        assert api("/api/toggle", {"id": key})[0] == 409
    assert config.read_bytes() == original


def test_read_only_file_and_cleanup_tokens_are_protected(api, tmp_path):
    config = tmp_path / "home/.codex/config.toml"
    original = b"[mcp_servers.docs]\nenabled = true\n"
    config.write_bytes(original)
    config.chmod(0o400)
    try:
        rows = api("/api/scan?agent=codex")[1]["findings"]
        cache = next(row for row in rows if row["category"] == "cache")
        view = api("/api/workspace", {"scope": "personal"})[1]
        item, = view["items"]
        assert api("/api/toggle", {"id": cache["id"]})[0] == 409
        assert api("/api/clean", {"ids": [item["id"]]})[0] == 400
        assert api("/api/toggle", {"id": item["id"]})[0] == 409
        assert config.read_bytes() == original and (config.parent / "cache/file").is_file()
    finally:
        config.chmod(0o600)


def test_unconfigured_metrics_never_allow_enabling(api):
    assert api("/api/metrics", {})[1]["available"] is False
    assert api("/api/metrics", {"enabled": True})[0] == 400
    assert api("/api/workspace", {"scope": "personal"})[0] == 200
    assert api("/api/metrics", {})[1]["preview"]["mcp_total"] == 0


@pytest.mark.parametrize("api", [True], indirect=True)
def test_metrics_api_requires_consent_and_does_not_accept_tracking_data(api, tmp_path, monkeypatch):
    delivered = []
    monkeypatch.setattr("ai_agent_cleaner.metrics._deliver", lambda host, event: delivered.append(event) or True)
    assert api("/api/metrics", {}, token=False)[0] == 403
    assert api("/api/metrics", {"enabled": True}, token=False)[0] == 403
    for invalid in [{"enabled": 1}, {"enabled": "true"}, {"enabled": None}, {"event": "arbitrary"},
                    {"enabled": True, "host": "other.example.org"}]:
        assert api("/api/metrics", invalid)[0] == 400
    config = tmp_path / "home/.codex/config.toml"
    config.write_text('[mcp_servers.private]\ncommand="secret"\nenabled=true\n')
    personal = {"scope": "personal"}
    view = api("/api/workspace", personal)[1]
    preview = api("/api/metrics", {})[1]
    assert preview["preview"]["mcp_total"] == 1
    assert "private" not in json.dumps(preview) and not delivered
    assert api("/api/metrics", {"enabled": True})[1]["enabled"]
    api.metrics._pending.join()
    assert [event["event"] for event in delivered] == ["app_active", "inventory_snapshot"]
    assert delivered[-1]["params"] == preview["preview"]
    selected = {"id": view["items"][0]["id"]}
    assert api("/api/toggle", selected)[0] == 200
    assert api("/api/toggle", selected)[0] == 409
    updated = api("/api/workspace", personal)[1]
    assert api("/api/undo", {"id": updated["undo"]["id"]})[0] == 200
    rows = api("/api/scan?agent=codex")[1]["findings"]
    cache = next(row for row in rows if row["category"] == "cache")
    assert api("/api/clean", {"ids": [cache["id"]]})[0] == 200
    api.metrics._pending.join()
    assert [e["event"] for e in delivered[2:]] == [
        "setting_changed", "operation_failed", "setting_undone", "cleanup_completed"]
    assert delivered[2]["params"]["kind"] == "mcp" and delivered[3]["params"]["reason"] == "conflict"
    assert delivered[4]["params"]["kind"] == "mcp" and delivered[5]["params"]["items_moved"] == 1
    for value in ("private", "secret", ".codex", str(tmp_path), selected["id"], cache["id"]):
        assert value not in json.dumps(delivered)
    assert api("/api/metrics", {"enabled": False})[1]["enabled"] is False
    assert api("/api/workspace", {"scope": "project", "root": str(tmp_path)})[0] == 200
    api.metrics._pending.join()
    assert len(delivered) == 6


def test_permission_api_accepts_only_reviewed_actions_and_fixed_panels(api, tmp_path, monkeypatch):
    endpoint = "/api/permissions"
    config = tmp_path / "home/.codex/config.toml"
    original = b'[mcp_servers.private]\ncommand = "hidden-value"\n'
    config.write_bytes(original)
    assert api(endpoint, {}, token=False)[0] == 403
    for bad in ({"panel": "https://example.org"}, {"panel": []}, {"id": "readonly", "path": str(config)},
                {"settings": "allow"}, {"panel": "disk", "id": "anything"}):
        assert api(endpoint, bad)[0] == 400
    for key in ("readonly", "unknown", [], 1, None):
        assert api(endpoint, {"id": key})[0] == 409
    status, response = api(endpoint, {})
    assert status == 200 and "hidden-value" not in json.dumps(response)
    codex, claude = response["agents"]
    assert not claude["controls"] and claude["notice"]
    action = {"id": next(row["key"] for row in codex["controls"] if row["id"] == "readonly")}
    assert api(endpoint, action, token=False)[0] == 403
    assert api("/api/toggle", action)[0] == 409
    assert config.read_bytes() == original
    assert api(endpoint, action) == (200, {"changed": True})
    assert b'sandbox_mode = "read-only"' in config.read_bytes()
    assert api(endpoint, action)[0] == 409
    undo = {"id": api(endpoint, {})[1]["agents"][0]["undo"]["key"]}
    assert api(endpoint, undo) == (200, {"changed": True})
    assert config.read_bytes() == original
    calls = []
    monkeypatch.setattr(server.system_permissions, "open_panel", lambda key: calls.append(key) or {"opened": True})
    assert api(endpoint, {"panel": "files"}, token=False)[0] == 403
    assert not calls
    assert api(endpoint, {"panel": "files"}) == (200, {"opened": True})
    assert calls == ["files"]


@pytest.mark.parametrize("api", [True], indirect=True)
def test_permissions_stay_local_even_with_metrics_enabled(api, tmp_path, monkeypatch):
    delivered = []
    monkeypatch.setattr("ai_agent_cleaner.metrics._deliver", lambda host, event: delivered.append(event) or True)
    api("/api/metrics", {"enabled": True})
    config = tmp_path / "home/.codex/config.toml"
    config.write_bytes(b"")
    codex = api("/api/permissions", {})[1]["agents"][0]
    assert api("/api/permissions", {"id": codex["controls"][0]["key"]})[0] == 200
    api.metrics._pending.join()
    assert [event["event"] for event in delivered] == ["app_active"]
