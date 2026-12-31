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
    home.mkdir(mode=0o700)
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

        call.server = httpd
        call.metrics = httpd.metrics
        call.token = httpd.token
        try:
            yield call
        finally:
            httpd.shutdown()
            worker.join()


def _protected_response(api, method, path, status, headers=None, body=None):
    conn = HTTPConnection(*api.server.server_address, timeout=5)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        content = response.read()
        assert response.status == status
        assert response.getheader("Cache-Control") == "no-store"
        assert response.getheader("X-Content-Type-Options") == "nosniff"
        assert response.getheader("Referrer-Policy") == "no-referrer"
        assert response.getheader("Access-Control-Allow-Origin") is None
        policy = response.getheader("Content-Security-Policy")
        assert {rule.strip() for rule in policy.split(";")} == {
            "default-src 'self'", "frame-ancestors 'none'", "base-uri 'none'",
            "object-src 'none'", "form-action 'none'",
        }
        return content
    finally:
        conn.close()


def test_privacy_headers_cover_assets_api_and_http_errors(api):
    page = _protected_response(api, "GET", "/", 200)
    assert api.token.encode() in page
    for path in ("/app.js", "/styles.css", "/api/agents"):
        assert api.token.encode() not in _protected_response(api, "GET", path, 200)
    headers = {"Content-Type": "application/json", "X-CSRF-Token": api.token}
    _protected_response(api, "POST", "/api/metrics", 200, headers, b"{}")
    _protected_response(api, "POST", "/api/language", 400, headers, b"{}")
    _protected_response(api, "GET", "/missing", 404)
    _protected_response(api, "POST", "/api/missing", 404)


def test_denials_protect_the_page_and_keep_private_input_out_of_logs(api, tmp_path):
    opened = []
    api.server.choose_report = lambda: opened.append(True)
    denied = [
        _protected_response(api, "GET", "/", 403, {"Host": "private-host.invalid"}),
        _protected_response(api, "GET", "/api/scan?root=/private-directory", 403),
        _protected_response(api, "POST", "/api/feedback/save", 403,
                            {"Content-Type": "application/json", "X-CSRF-Token": "private-token"},
                            json.dumps({"markdown": "# AI Tweaker · Bug report\nprivate-text"})),
    ]
    assert not opened
    assert all(set(json.loads(body)) == {"error"} for body in denied)
    records = {channel: _records(tmp_path, channel) for channel in ("activity", "security", "errors")}
    assert [row["reason"] for row in records["security"] if row["event"] == "request.denied"] == [
        "host", "csrf", "csrf",
    ]
    for value in (api.token, "private-host", "private-directory", "private-token", "private-text"):
        assert value not in json.dumps(records)
        assert all(value.encode() not in body for body in denied)


def test_language_setting_is_local_validated_and_independent_of_actions(api, tmp_path):
    profile = tmp_path / "home/.ai-tweaker"
    endpoint = "/api/language"
    assert api(endpoint, {"language": "ru"}, token=False)[0] == 403
    for payload in ({}, {"language": None}, {"language": ["es"]}, {"language": "../de"},
                    {"language": "ru", "target": "other"}):
        assert api(endpoint, payload)[0] == 400
    assert not profile.exists()
    config = tmp_path / "home/.codex/config.toml"
    config.write_bytes(b"[mcp_servers.docs]\nenabled = false\n")
    item, = api("/api/workspace", {"scope": "personal"})[1]["items"]
    for code in ("ru", "zh", "es", "pt", "fr", "de", "en", "system"):
        assert api(endpoint, {"language": code}) == (200, {"language": code})
        assert (profile / "language").read_text(encoding="ascii") == code
    assert [entry.name for entry in profile.iterdir()] == ["language"]
    assert api("/api/toggle", {"id": item["id"]}) == (200, {"changed": True})


def test_cache_preview_is_read_only_and_preserves_a_cleanup_selection(api, tmp_path):
    rows = api("/api/scan?agent=codex")[1]["findings"]
    cache_id = next(item["id"] for item in rows if item["category"] == "cache")
    assert api("/api/cache-preview", {}, token=False)[0] == 403
    assert api("/api/cache-preview", {"root": str(tmp_path)})[0] == 400
    assert api("/api/cache-preview", {}) == (200, {"bytes": 4})
    assert (tmp_path / "home/.codex/cache/file").read_bytes() == b"data"
    assert api("/api/clean", {"ids": [cache_id]})[0] == 200
    assert api("/api/cache-preview", {}) == (200, {"bytes": 0})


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


def test_project_scan_checks_token_and_opt_in_before_folder_access(api, tmp_path, monkeypatch):
    probes = []
    monkeypatch.setattr(server, "project_directory", lambda value, home: probes.append(value))
    params = urlencode({"projects": "1", "root": str(tmp_path)})
    assert api("/api/scan?" + params, token=False)[0] == 403
    assert api("/api/scan?" + urlencode({"root": str(tmp_path)}))[0] == 200
    assert not probes


def test_project_roots_accept_explicit_local_projects_inside_and_outside_home(tmp_path):
    home = tmp_path.resolve() / "home"
    inside = home / "First project"
    outside = home.parent / "Other project"
    inside.mkdir(parents=True)
    outside.mkdir()
    query = {"projects": ["1"], "root": ["~/First project", str(outside) + "/./", "~"]}
    assert server.project_roots(home, query) == [inside, outside, home]
    for invalid in ("", "relative", home.anchor, str(inside / ".."), "~/../home", str(inside / "missing"),
                    str(inside) + "\0", str(inside) + "\n", "//host.invalid/share", r"\\host.invalid\share"):
        with pytest.raises(ValueError, match="existing project folder"):
            server.project_roots(home, {"projects": ["1"], "root": [invalid]})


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
    codex, claude, antigravity = response["agents"]
    assert antigravity["id"] == "antigravity" and not antigravity["controls"]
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


def _records(tmp_path, channel):
    log = tmp_path / "home" / ".Tweaker" / (channel + ".log")
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def test_log_history_survives_server_restart_with_metrics_disabled(tmp_path):
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    for _ in range(2):
        with server.create_server(home=home, disable_metrics=True):
            pass
    lifecycle = [row["event"] for row in _records(tmp_path, "activity") if row["event"].startswith("app.")]
    assert lifecycle == ["app.started", "app.stopped"] * 2
    assert not (home / ".ai-tweaker/metrics.sqlite3").exists()


def test_audit_uses_only_the_selected_scope_and_preserves_pending_changes(api, tmp_path):
    personal = {"scope": "personal"}
    project = {"scope": "project"}
    folder = tmp_path / "confidential-project"
    config = folder / ".codex/config.toml"
    config.parent.mkdir(parents=True)
    original = b'sandbox_mode = "danger-full-access"\n[mcp_servers.confidential]\ncommand = "private-command"\n'
    config.write_bytes(original)
    assert api("/api/audit", personal, token=False)[0] == 403
    for bad in ({}, project, {"scope": "other"}, {"scope": []}, {**project, "root": str(folder)}):
        assert api("/api/audit", bad)[0] == 400
    status, workspace = api("/api/workspace", {**project, "root": str(folder)})
    assert status == 200
    toggle = {"id": workspace["items"][0]["id"]}
    assert api("/api/audit", personal)[1]["checked"] == 0
    status, report = api("/api/audit", project)
    assert status == 200 and report["scope"] == "project" and report["checked"] == 1
    assert any(item["severity"] == "high" and item["agent"] == "Codex" for item in report["findings"])
    assert "confidential" not in json.dumps(report) and "private-command" not in json.dumps(report)
    assert config.read_bytes() == original
    assert api("/api/toggle", toggle)[0] == 200
    assert api("/api/workspace", personal)[0] == 200
    assert api("/api/audit", project)[0] == 400


def test_local_log_api_accepts_only_fixed_actions(api, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(server, "reveal_logs", lambda logs: opened.append(logs.directory) or {"opened": True})
    for payload in ({}, {"open": True}, {"client": "error"}):
        assert api("/api/logs", payload, token=False)[0] == 403
    for payload in ({"open": 1}, {"open": False}, {"open": True, "path": str(tmp_path)},
                    {"client": "confidential"}, {"client": []}, {"client": "error", "message": "confidential"}):
        assert api("/api/logs", payload)[0] == 400
    assert not opened
    folder = tmp_path / "home/.Tweaker"
    status, result = api("/api/logs", {})
    assert status == 200 and result["available"] and result["location"] == "home"
    assert result["directory"] == str(folder)
    assert api("/api/logs", {"open": True}) == (200, {"opened": True})
    assert opened == [folder]
    for kind in ("error", "rejection"):
        assert api("/api/logs", {"client": kind})[0] == 200
    errors = _records(tmp_path, "errors")
    assert sum(row["event"] == "client.error" for row in errors) == 2
    script = {"client": "error", "source": "security", "line": 23}
    for invalid in ({"source": "confidential"}, {"source": "/tmp/foo"}, {"line": True}, {"line": -1}):
        assert api("/api/logs", {**script, **invalid})[0] == 400
    assert api("/api/logs", script) == (200, {"recorded": True})
    errors = _records(tmp_path, "errors")
    assert errors[-1]["source"] == "security" and errors[-1]["line"] == 23
    assert "confidential" not in json.dumps(errors)


def test_local_records_cover_edits_cleanup_and_failures_without_raw_data(api, tmp_path):
    config = tmp_path / "home/.codex/config.toml"
    config.write_text('sandbox_mode = "danger-full-access"\n[mcp_servers.private_name]\n'
                      'command = "private-command"\n[mcp_servers.private_name.env]\nTOKEN = "private-token"\n')
    personal = {"scope": "personal"}
    assert api("/api/audit", personal)[0] == 200
    key = api("/api/workspace", personal)[1]["items"][0]["id"]
    assert api("/api/toggle", {"id": key})[0] == 200
    assert api("/api/toggle", {"id": key})[0] == 409
    codex = api("/api/permissions", {})[1]["agents"][0]
    restrict = next(item["key"] for item in codex["controls"] if item["id"] == "readonly")
    assert api("/api/permissions", {"id": restrict})[0] == 200
    undo = api("/api/permissions", {})[1]["agents"][0]["undo"]["key"]
    assert api("/api/permissions", {"id": undo})[0] == 200
    assert api("/api/scan?root=private-query", token=False)[0] == 403
    findings = api("/api/scan?agent=codex")[1]["findings"]
    cache = next(row["id"] for row in findings if row["category"] == "cache")
    assert api("/api/clean", {"ids": [cache]})[0] == 200
    records = {channel: _records(tmp_path, channel) for channel in ("activity", "security", "errors")}
    events = {channel: {row["event"] for row in rows} for channel, rows in records.items()}
    assert {"app.started", "workspace.inspected", "cleanup.completed"} <= events["activity"]
    assert {"audit.completed", "audit.finding", "permission.restricted", "permission.restored",
            "setting.changed", "change.blocked", "request.denied"} <= events["security"]
    changes = [row for row in records["security"] if row["event"].startswith("permission.")]
    assert [(row["agent"], row["control"]) for row in changes] == [("codex", "readonly")] * 2
    assert "request.failed" in events["errors"]
    for secret in (tmp_path.name, "private_name", "private-command", "private-token", "private-query",
                   api.token, key, restrict, undo, cache):
        assert secret not in json.dumps(records)


@pytest.mark.parametrize("api", [True], indirect=True)
def test_audit_and_local_errors_stay_local_even_with_metrics_enabled(api, tmp_path, monkeypatch):
    delivered = []
    monkeypatch.setattr("ai_agent_cleaner.metrics._deliver", lambda host, event: delivered.append(event) or True)
    assert api("/api/metrics", {"enabled": True})[1]["enabled"]
    (tmp_path / "home/.codex/config.toml").write_text('sandbox_mode = "danger-full-access"\n')
    assert api("/api/audit", {"scope": "personal"})[0] == 200
    assert api("/api/logs", {"client": "error"})[0] == 200

    def broken_audit(*args, **kwargs):
        raise RuntimeError("private-error-detail")

    monkeypatch.setattr(server, "audit", broken_audit)
    status, result = api("/api/audit", {"scope": "personal"})
    assert status == 500 and result["error"]
    assert api("/api/logs", {})[0] == 200
    errors = _records(tmp_path, "errors")
    assert any(row["event"] == "request.failed" and row["operation"] == "audit"
               and row["status"] == 500 and row["error"] == "RuntimeError" for row in errors)
    assert "private-error-detail" not in json.dumps([result, errors])
    api.metrics._pending.join()
    assert [event["event"] for event in delivered] == ["app_active"]


def test_unreadable_configs_are_diagnosed_without_logging_contents(api, tmp_path):
    (tmp_path / "home/.codex/config.toml").write_text("[confidential")
    assert api("/api/audit", {"scope": "personal"})[0] == 200
    assert api("/api/permissions", {})[0] == 200
    errors = _records(tmp_path, "errors")
    assert [row["event"] for row in errors] == ["audit.incomplete", "permissions.unreadable"]
    assert errors[0]["rule"] == "codex_invalid" and errors[1]["agent"] == "codex"
    assert "confidential" not in json.dumps(errors)


def test_usage_is_on_demand_local_and_read_only(api, tmp_path):
    from datetime import datetime, timezone

    history = tmp_path / "home/.claude/projects/example/demo.jsonl"
    history.parent.mkdir(parents=True)
    original = json.dumps({
        "type": "assistant", "timestamp": datetime.now(timezone.utc).isoformat(),
        "cwd": "/tmp/private-location/demo", "message": {"content": "private-prompt", "id": "private-id",
        "model": "claude-sonnet-4-6", "usage": {"input_tokens": 20, "output_tokens": 40}}}) + "\n"
    history.write_text(original)
    assert api("/api/usage", {"days": 7}, token=False)[0] == 403
    assert api("/api/usage", {"days": 7, "path": str(history)})[0] == 400
    assert api("/api/usage", {"days": True})[0] == 400
    rates = dict(agent="Claude Code", model="claude-sonnet-4-6", input=2, cached=0, write=0, output=9)
    assert api("/api/usage/rates", rates)[0] == 400
    status, data = api("/api/usage", {"days": 7})
    assert status == 200 and data["totals"]["total"] == 60
    assert "private-" not in json.dumps(data)
    assert api("/api/usage/rates", rates, token=False)[0] == 403
    assert api("/api/usage/rates", rates) == (200, {"saved": True})
    assert api("/api/usage", {"days": 7})[1]["totals"]["cost"] == pytest.approx(0.0004)
    assert history.read_text() == original
    assert api.metrics.preview is None
    for log in (tmp_path / "home/.Tweaker").glob("*.log"):
        assert not any(word in log.read_text() for word in ("private-", "demo", "claude-sonnet-4-6"))


def test_mcp_doctor_uses_scope_and_preserves_pending_edits(api, tmp_path):
    file = tmp_path / "home/.codex/config.toml"
    original = b'[mcp_servers.docs]\nurl = "http://example.org/mcp?token=private-value"\n'
    file.write_bytes(original)
    personal = {"scope": "personal"}
    project = tmp_path / "demo"
    project.mkdir()
    (project / ".mcp.json").write_text('{"mcpServers":{"test":{"command":"private-value"}}}')
    endpoint = "/api/doctor"
    assert api(endpoint, personal, token=False)[0] == 403
    assert api(endpoint, {"scope": "project"})[0] == 400
    assert api(endpoint, {**personal, "root": str(project)})[0] == 400
    item, = api("/api/workspace", personal)[1]["items"]
    status, data = api(endpoint, personal)
    assert status == 200 and data["score"] < 100 and data["entries"] == 1
    assert all(value not in json.dumps(data) for value in ("example.org", "private-value", "docs"))
    assert file.read_bytes() == original
    assert api("/api/toggle", {"id": item["id"]})[0] == 200
    assert api("/api/workspace", {"scope": "project", "root": str(project)})[0] == 200
    status, data = api(endpoint, {"scope": "project"})
    assert status == 200 and data["score"] == 100
    assert "private-value" not in json.dumps(data)


def test_profiles_require_review_and_preserve_undo(api, tmp_path):
    file = tmp_path / "home/.codex/config.toml"
    original = b'[mcp_servers.docs]\ncommand = "private-cmd"\n'
    file.write_bytes(original)
    endpoint = "/api/profiles"
    assert api(endpoint, {}, token=False)[0] == 403
    assert api("/api/workspace", {"scope": "personal"})[0] == 200
    status, initial = api(endpoint, {})
    assert status == 200 and initial["count"] == 1
    save = {"action": "save", "name": "Work", "context": initial["context"]}
    status, saved = api(endpoint, save)
    assert status == 200 and len(saved["profiles"]) == 1
    assert api(endpoint, save)[0] == 409
    status, preview = api(endpoint, {"context": saved["context"], "action": "review", "id": "safe"})
    assert status == 200 and "private-cmd" not in json.dumps(preview)
    assert file.read_bytes() == original
    change, = preview["review"]["changes"]
    apply = {"action": "apply", "context": preview["context"], "key": change["key"]}
    # Going back to the list invalidates the previously issued action.
    status, reset = api(endpoint, {})
    assert status == 200 and reset["review"] is None
    assert api(endpoint, apply)[0] == 409
    assert file.read_bytes() == original
    status, preview = api(endpoint, {"context": reset["context"], "action": "review", "id": "safe"})
    apply = {"action": "apply", "context": preview["context"], "key": preview["review"]["changes"][0]["key"]}
    status, changed = api(endpoint, apply)
    assert status == 200 and file.read_bytes() != original
    assert api(endpoint, apply)[0] == 409
    assert api("/api/undo", {"id": changed["undo"]["id"]})[0] == 200
    assert file.read_bytes() == original
    assert "private-cmd" not in (tmp_path / "home/.ai-tweaker/profiles.json").read_text()


def test_sync_picker_rejects_paths_and_uses_a_native_selection(api, tmp_path):
    endpoint = "/api/sync/select"
    folder = tmp_path / "chosen"
    folder.mkdir()
    assert api("/api/workspace", {"scope": "personal"})[0] == 200
    assert api(endpoint, {})[0] == 400
    assert api("/api/sync", {}, token=False)[0] == 403
    assert api("/api/sync", {})[1]["folder"] is None
    opened = []

    def picker():
        assert not api.server.operation.locked()
        opened.append(True)
        return str(folder)

    api.server.choose_folder = picker
    assert api(endpoint, {}, token=False)[0] == 403
    assert api(endpoint, {"folder": str(tmp_path)})[0] == 400
    assert not opened
    status, selection = api(endpoint, {})
    assert status == 200 and selection["folder"] == str(folder / "AI-Tweaker") and len(opened) == 1
    api.server.choose_folder = lambda: None
    status, canceled = api(endpoint, {})
    assert status == 200 and canceled["canceled"] and canceled["folder"] == str(folder / "AI-Tweaker")
    assert not list(folder.iterdir())
    assert api("/api/sync", {"action": "disconnect", "context": selection["context"]})[0] == 409
    status, closed = api("/api/sync", {"action": "disconnect", "context": canceled["context"]})
    assert status == 200 and closed["folder"] is None
    assert not list(folder.iterdir())


@pytest.mark.parametrize("endpoint", ["/api/audit", "/api/doctor"])
def test_project_checks_reject_stale_views_without_changing_workspace(api, tmp_path, endpoint):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    request = {"scope": "project", "expectedRoot": str(first)}
    assert api("/api/workspace", {"scope": "project", "root": str(first)})[0] == 200
    assert api(endpoint, request)[0] == 200
    assert api("/api/workspace", {"scope": "project", "root": str(second)})[0] == 200
    status, mismatch = api(endpoint, request)
    assert status == 409 and str(tmp_path) not in json.dumps(mismatch)
    assert api(endpoint, {**request, "expectedRoot": str(second)})[0] == 200
    assert api(endpoint, {**request, "scope": "personal"})[0] == 400
    assert api(endpoint, {**request, "expectedRoot": []})[0] == 400


def test_add_api_never_runs_servers_and_keeps_context_local(api, tmp_path):
    home = tmp_path / "home"
    file = home / ".codex/config.toml"
    before = b'# preserved\nmodel = "private-model"\n'
    file.write_bytes(before)
    endpoint = "/api/add"
    status, inventory = api("/api/workspace", {"scope": "personal"})
    assert status == 200 and inventory["addContext"]
    assert all(t["kind"] != "rules" for t in inventory["addTargets"])
    entry = dict(action="preview", context=inventory["addContext"], kind="mcp",
                 source=".codex/config.toml", name="private-server", command="demo-executable",
                 args=["private-argument"])
    assert api(endpoint, entry, token=False)[0] == 403
    assert api(endpoint, {**entry, "root": str(home)})[0] == 400
    assert api(endpoint, {**entry, "context": "stale"})[0] == 409
    status, plan = api(endpoint, entry)
    assert status == 200 and not plan["created"] and "private-model" not in json.dumps(plan)
    assert file.read_bytes() == before and api.metrics.preview is not None
    confirm = {"action": "apply", "key": plan["key"]}
    assert api(endpoint, confirm, token=False)[0] == 403
    assert api(endpoint, confirm) == (200, {"changed": True})
    assert api.metrics.preview is None and b"private-argument" in file.read_bytes()
    assert api(endpoint, confirm)[0] == 409
    updated = api("/api/workspace", {"scope": "personal"})[1]
    assert "private-argument" not in json.dumps(updated)
    assert api("/api/undo", {"id": updated["undo"]["id"]})[0] == 200
    assert file.read_bytes() == before
    for log in (home / ".Tweaker").glob("*.log"):
        assert not any(v in log.read_text() for v in ("demo-executable", "private-", plan["key"]))


def test_release_check_is_user_initiated_and_does_not_lock_settings(api, monkeypatch):
    seen = []

    def check():
        assert not api.server.operation.locked()
        seen.append(True)
        return {"latest": "v1.0.0", "available": True}

    monkeypatch.setattr("ai_agent_cleaner.updates._latest", check)
    for path in ("/", "/recovery.js", "/recovery.css"):
        assert _protected_response(api, "GET", path, 200)
    assert api("/api/updates", {"action": "check"}, token=False)[0] == 403
    assert api("/api/updates", {"action": "open", "target": "file:///invalid"})[0] == 400
    assert api("/api/updates", {"action": "check", "extra": True})[0] == 400
    assert not seen
    assert api("/api/updates", {"action": "check"}) == (200, {"latest": "v1.0.0", "available": True})
    assert seen == [True]


def test_recovery_history_is_opt_in_private_and_survives_restart(api, tmp_path):
    home = tmp_path / "home"
    config = home / ".codex/config.toml"
    original = b'[mcp_servers.demo]\nenabled = false\ncommand = "local-only-command"\n'
    config.write_bytes(original)
    endpoint = "/api/recovery"
    location = {"scope": "personal"}
    enable = dict(location, action="configure", enabled=True)
    listing = dict(location, action="list")
    assert api(endpoint, enable, token=False)[0] == 403
    assert api(endpoint, listing)[1]["enabled"] is False
    assert api(endpoint, dict(enable, path=str(config)))[0] == 400
    assert api(endpoint, enable)[1]["enabled"] is True
    item, = api("/api/workspace", location)[1]["items"]
    assert api("/api/toggle", {"id": item["id"]}) == (200, {"changed": True})
    assert config.read_bytes() != original
    first = api(endpoint, listing)[1]
    assert len(first["entries"]) == 1 and "local-only-command" not in json.dumps(first)
    assert api(endpoint, {"action": "restore", "key": first["entries"][0]["key"]}, token=False)[0] == 403
    with server.create_server(home=home, disable_metrics=True) as restarted:
        # The first process's handles and cleartext are never persisted.
        assert restarted.recovery.dispatch(listing)["entries"][0]["key"] != first["entries"][0]["key"]
        restored = restarted.recovery.dispatch(dict(location, action="restore",
            key=restarted.recovery.dispatch(listing)["entries"][0]["key"]))
        assert restored["changed"] and restored["entries"] == []
    assert config.read_bytes() == original
    assert api(endpoint, {"action": "restore", "key": first["entries"][0]["key"]})[0] == 409
    assert api(endpoint, dict(enable, enabled=False))[1]["enabled"] is False
    assert "local-only-command" not in json.dumps(_records(tmp_path, "security"))


def test_startup_update_preference_and_download_require_token(api, monkeypatch):
    def offline():
        assert not api.server.operation.locked()
        raise TimeoutError()

    monkeypatch.setattr("ai_agent_cleaner.updates._latest", offline)
    path = "/api/updates"
    startup = dict(action="startup")
    settings = dict(action="settings")
    disable = dict(action="configure", enabled=False)
    for request in (startup, settings, disable, dict(action="open", target="download", version="v1.2.0")):
        assert api(path, request, token=False)[0] == 403
    for invalid in (dict(startup, url="https://example.org"), dict(disable, path="bad"),
                    dict(disable, enabled=None), dict(disable, enabled=0)):
        assert api(path, invalid)[0] == 400
    assert api(path, settings) == (200, {"enabled": True})
    assert api(path, startup) == (200, {"unavailable": True})
    assert api(path, disable) == (200, {"enabled": False})
    assert api(path, settings) == (200, {"enabled": False})
    assert api(path, startup) == (200, {})
