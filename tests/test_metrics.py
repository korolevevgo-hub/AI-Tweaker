import json
import re
import sqlite3
import threading
from contextlib import closing
from types import SimpleNamespace

import pytest

from ai_agent_cleaner import __version__, metrics, metrics_config
from ai_agent_cleaner.metrics import Metrics


HOST = "ai-tweaker-metrics.example.org"
PERSONAL = {"scope": "personal", "warnings": [], "items": []}
PROJECT = dict(PERSONAL, scope="project", root="/home/private/project")


@pytest.fixture
def delivery(monkeypatch):
    reports = []
    monkeypatch.setenv("AI_TWEAKER_METRICS_HOST", HOST)
    monkeypatch.setattr(metrics, "_deliver", lambda host, event: reports.append((host, event)) or True)
    return reports


def flush(client):
    client._pending.join()


def test_no_host_or_smoke_mode_is_always_local(tmp_path, monkeypatch, delivery):
    monkeypatch.delenv("AI_TWEAKER_METRICS_HOST")
    assert not Metrics(tmp_path).settings()["available"]
    monkeypatch.setenv("AI_TWEAKER_METRICS_HOST", HOST)
    client = Metrics(tmp_path, disabled=True)
    client.inspected(PERSONAL)
    assert client.settings()["preview"]["mcp_total"] == 0
    assert client.settings()["destination"] is None
    with pytest.raises(ValueError):
        client.settings(True)
    assert not delivery and not list(tmp_path.iterdir())


@pytest.mark.parametrize("host", [
    "http://example.org", "localhost", "127.0.0.1", "secret@endpoint.org",
    "example.org/path", "example.org:8080", "endpoint.org?token=private", "invalid\n.example.org",
])
def test_bad_destination_fails_closed(host, monkeypatch):
    monkeypatch.setenv("AI_TWEAKER_METRICS_HOST", host)
    assert metrics_config.destination() is None
    with pytest.raises(ValueError):
        metrics_config.validate(host)


def test_frozen_configuration_never_uses_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_TWEAKER_METRICS_HOST", "override.example.org")
    monkeypatch.setattr(metrics_config.sys, "frozen", True, raising=False)
    monkeypatch.setattr(metrics_config, "__file__", str(tmp_path / "module.py"))
    assert metrics_config.destination() is None
    config = tmp_path / "public-metrics.json"
    config.write_text(json.dumps(HOST))
    assert metrics_config.destination() == HOST
    config.write_text("invalid")
    assert metrics_config.destination() is None


def test_preview_is_local_denial_is_persistent_and_new_relay_needs_consent(tmp_path, delivery, monkeypatch):
    with closing(Metrics(tmp_path)) as client:
        client.inspected(PROJECT)
        client.changed("personal", "mcp", False)
        status = client.settings()
        assert status["available"] and not status["decided"] and not status["enabled"]
        assert status["destination"] == HOST and status["preview"]["scope"] == "project"
        assert not list(tmp_path.iterdir())
        assert not client.settings(False)["enabled"]
        client.inspected(PERSONAL)
        assert not delivery
    with closing(Metrics(tmp_path)) as client:
        assert client.settings()["decided"] and not client.settings()["enabled"]
        client.settings(True)
        flush(client)
        assert len(delivery) == 1
    monkeypatch.setenv("AI_TWEAKER_METRICS_HOST", "other.example.org")
    with closing(Metrics(tmp_path)) as client:
        assert not client.settings()["decided"]
        client.inspected(PERSONAL)
        assert len(delivery) == 1


def test_daily_samples_survive_relaunch_include_zeroes_and_omit_private_data(tmp_path, delivery, monkeypatch):
    now = ["2026-03-10T23:59:59+00:00"]
    monkeypatch.setattr(metrics, "_now", lambda: now[0])
    entry = dict(kind="mcp", agent="Codex", enabled=True, name="private", source="private")
    with closing(Metrics(tmp_path)) as client:
        client.inspected(dict(PERSONAL, items=[entry]))
        client.settings(True)
        client.inspected(PERSONAL)
        client.inspected(dict(PROJECT, warnings=["private"]))
        assert client.settings()["preview"] is None
        client.inspected(PROJECT)
        client.inspected(dict(PROJECT, items=[entry]))
        flush(client)
        assert client.settings()["last_sent"] == now[0]
    with closing(Metrics(tmp_path)) as client:
        assert client.settings()["enabled"]
        client.inspected(PERSONAL)
        client.inspected(PROJECT)
        flush(client)
        assert len(delivery) == 3
        now[0] = "2026-03-11T00:00:00+00:00"
        client.inspected(PERSONAL)
        flush(client)
        samples = [e["params"] for _, e in delivery if e["event"] == "inventory_snapshot"]
        assert [(p["scope"], p["mcp_total"]) for p in samples] == [
            ("personal", 1), ("project", 0), ("personal", 0)]
        assert "private" not in json.dumps(delivery)
        assert all(host == HOST and e["params"]["app_version"] == __version__ for host, e in delivery)
        ids = {e["client_id"] for _, e in delivery}
        assert len(ids) == 1 and re.fullmatch(r"[1-9]\d{9}\.[1-9]\d{9}", next(iter(ids)))
        assert all(set(e) == {"event", "session_id", "client_id", "params"} for _, e in delivery)
        assert "client_id" not in json.dumps(client.settings())
        client.settings(False)
        client.settings(True)
        flush(client)
        assert delivery[-1][1]["client_id"] not in ids


def test_sender_and_queue_share_one_local_transaction_at_a_time(tmp_path, delivery, monkeypatch):
    with closing(Metrics(tmp_path)) as client:
        client.settings(False)
        connect = sqlite3.connect
        attempts = []

        def observe(*args, **kwargs):
            attempts.append(kwargs["timeout"])
            return connect(*args, **kwargs)

        monkeypatch.setattr(sqlite3, "connect", observe)
        with client._storage():
            with pytest.raises(sqlite3.OperationalError):
                with client._storage(timeout=0):
                    pytest.fail("Concurrent transaction opened")
            assert len(attempts) == 1
        client.inspected(PERSONAL)
        client.settings(True)
        flush(client)
        assert [event["event"] for _, event in delivery] == ["app_active", "inventory_snapshot"]
        assert all(0 <= wait <= 0.2 for wait in attempts)


def test_opt_out_drops_pending_requests_in_other_running_instances(tmp_path, delivery, monkeypatch):
    started, release = threading.Event(), threading.Event()

    def blocked(host, event):
        started.set()
        release.wait(5)
        delivery.append(event["event"])
        return True

    monkeypatch.setattr(metrics, "_deliver", blocked)
    with closing(Metrics(tmp_path)) as first, closing(Metrics(tmp_path)) as second:
        first.settings(True)
        assert started.wait(3)
        first.inspected(PROJECT)
        first.changed("project", "rules", True)
        assert not second.settings(False)["enabled"]
        release.set()
        flush(first)
        first.inspected(PERSONAL)
        assert delivery == ["app_active"]
        assert first.settings()["last_sent"] is None


def test_failed_opt_out_stays_blocked_and_retries_before_showing_off(tmp_path, delivery):
    with closing(Metrics(tmp_path)) as client:
        client.settings(True)
        flush(client)
        with closing(sqlite3.connect(client.path)) as db:
            db.execute("BEGIN IMMEDIATE")
            with pytest.raises(ValueError):
                client.settings(False)
        client.inspected(PROJECT)
        assert not client.settings()["enabled"]
        assert not Metrics(tmp_path).settings()["enabled"]
        assert len(delivery) == 1


def test_damaged_preferences_cannot_be_sent(tmp_path, delivery):
    with closing(Metrics(tmp_path)) as client:
        client.settings(True)
        flush(client)
        with closing(sqlite3.connect(client.path)) as db, db:
            db.execute("UPDATE consent SET installation='private-value'")
        assert not client.settings()["enabled"]
        client.inspected(PERSONAL)
        assert len(delivery) == 1
        client.settings(False)
        client.path.write_bytes(b"bad database")
        client.changed("personal", "mcp", False)
        with pytest.raises(ValueError):
            client.settings()
        assert len(delivery) == 1


def test_no_linked_storage(tmp_path, delivery):
    other = tmp_path / "other"
    other.mkdir()
    try:
        (tmp_path / ".ai-tweaker").symlink_to(other, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation unavailable")
    with pytest.raises(ValueError):
        Metrics(tmp_path).settings(True)
    assert not delivery and not list(other.iterdir())


def test_network_failure_is_not_replayed_or_reported_as_success(tmp_path, delivery, monkeypatch):
    def offline(host, event):
        delivery.append(event["event"])
        raise OSError("no network")

    monkeypatch.setattr(metrics, "_deliver", offline)
    with closing(Metrics(tmp_path)) as client:
        client.settings(True)
        client.inspected(PERSONAL)
        flush(client)
        client.inspected(PERSONAL)
        assert client.settings()["last_sent"] is None
        assert delivery == ["app_active", "inventory_snapshot"]


@pytest.mark.parametrize("status", [204, 301, 400, 503])
def test_https_request_uses_exact_relay_path_and_never_redirects(monkeypatch, status):
    calls = []

    class FakeConnection:
        def __init__(self, host, timeout, context):
            assert host == HOST and timeout <= 5 and context.check_hostname

        def request(self, method, path, body, headers):
            calls.append((method, path, json.loads(body), headers))

        def getresponse(self):
            return SimpleNamespace(status=status)

        def close(self):
            pass

    monkeypatch.setattr(metrics.http.client, "HTTPSConnection", FakeConnection)
    assert metrics._deliver(HOST, {"event": "app_active"}) is (status == 204)
    assert calls == [("POST", "/v1/events", {"event": "app_active"}, {"Content-Type": "application/json"})]


def test_app_to_relay_contract(tmp_path, delivery):
    import shutil
    import subprocess
    from pathlib import Path

    if not shutil.which("node"):
        pytest.skip("Node is needed for the Worker integration test")
    with closing(Metrics(tmp_path)) as client:
        # This checks all seven payloads. Let the worker release the storage
        # lock between calls so a busy runner cannot trigger the drop policy.
        client.settings(True)
        flush(client)
        client.inspected(PERSONAL)
        flush(client)
        client.inspected(dict(PROJECT, items=[
            dict(kind="mcp", agent="Gemini CLI", enabled=False),
            dict(kind="mcp", agent="Cursor", enabled=None),
            dict(kind="mcp", agent="Codex", enabled=True),
            dict(kind="rules", agent="Shared", enabled=True),
        ]))
        flush(client)
        client.changed("project", "rules", False)
        flush(client)
        client.changed("project", "rules", True)
        flush(client)
        client.cleaned(3, 5 * 1024 * 1024)
        flush(client)
        client.failed("inspection")
        flush(client)
    reports = [e for host, e in delivery]
    assert len(reports) == 7
    assert reports[1]["params"]["mcp_total"] == 0
    assert reports[2]["params"]["mcp_total"] == 3
    contract = Path(__file__).resolve().parents[1] / "relay" / "contract.mjs"
    subprocess.run(["node", str(contract)], input=json.dumps(reports), text=True, timeout=15, check=True)
