"""Accounting and pricing contract, isolated from the real home directory."""

import os
from datetime import datetime, timedelta, timezone

import pytest

from ai_agent_cleaner import usage


NOW = datetime(2026, 8, 24, 12, 30, tzinfo=timezone.utc)
MODEL = ("Codex", "gpt-5.3-codex")


def event(**changes):
    record = dict(agent="Codex", model=MODEL[1], time=NOW, project="demo", input=100, cached=40,
                  write=0, output=30, reasoning=17)
    record.update(changes)
    return record


def rate(**changes):
    row = dict(agent=MODEL[0], model=MODEL[1], input=2, cached=0.25, write=None, output=10)
    row.update(changes)
    return row


def test_pricing_and_grouping(tmp_path, monkeypatch):
    earlier = NOW - timedelta(days=2)
    events = [event(), event(project="new", agent="Claude Code", model="claude-sonnet-4-6",
                             time=earlier, write=20, reasoning=0), event(model="unknown-variant")]
    monkeypatch.setattr(usage, "read_usage", lambda *args: (events, True))
    data = usage.report(tmp_path, 7, NOW)
    assert data["incomplete"] is True
    assert data["totals"]["total"] == 530
    assert data["totals"]["reasoning"] == 34
    assert data["totals"]["unpriced"] == 170
    assert data["totals"]["last"] == NOW.isoformat()
    assert data["totals"]["cost"] == pytest.approx((175 + 7 + 420 + 300 + 12 + 75 + 450) / 1e6)
    for group in ("agents", "models", "projects", "daily"):
        assert sum(item["total"] for item in data[group]) == 530
        assert sum(item["cost"] for item in data[group]) == pytest.approx(data["totals"]["cost"])
    assert len(data["daily"]) == 7
    assert data["daily"][-3]["total"] == 190
    assert data["daily"][-1]["total"] == 340
    assert len(data["rates"]) == 3
    assert usage.report(tmp_path, 1, NOW)["totals"]["total"] == 340
    assert not list(tmp_path.iterdir())


def test_calendar_window_empty_and_outside(tmp_path, monkeypatch):
    def read(home, start, end):
        assert start.astimezone().hour == start.astimezone().minute == 0
        assert end > NOW
        return [event(time=start - timedelta(seconds=1)), event(time=end)], False
    monkeypatch.setattr(usage, "read_usage", read)
    data = usage.report(tmp_path, 30, NOW)
    assert len(data["daily"]) == 30
    assert not data["agents"] and not data["projects"] and not data["models"]
    assert data["totals"]["last"] is None and data["totals"]["total"] == 0


@pytest.mark.parametrize("days", [True, 0, "7", None, 2, 365])
def test_bad_period(tmp_path, days):
    with pytest.raises(ValueError):
        usage.report(tmp_path, days)


def test_custom_overrides_free_missing_and_reset(tmp_path, monkeypatch):
    monkeypatch.setattr(usage, "read_usage", lambda *args: ([event()], False))
    home = tmp_path.resolve()
    price = rate(cached=None, input=0)
    usage.save_rate(home, price, {MODEL})
    data = usage.report(home, 1, NOW)
    assert data["rates"] == [dict(price, source="custom")]
    assert data["totals"]["unpriced"] == 40
    assert data["totals"]["cost"] == pytest.approx(0.0003)
    path = home / ".ai-tweaker/rates.json"
    assert "demo" not in path.read_text()
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600
    usage.save_rate(home, rate(cached=None, input=None, output=None), {MODEL})
    assert usage.report(home, 1, NOW)["rates"][0]["source"] == "standard"


@pytest.mark.parametrize("change", [{"model": "../file"}, {"model": "Unknown"}, {"agent": "Other"},
                                   {"input": True}, {"write": -2}, {"cached": 1.0000001}, {"input": "1"},
                                   {"input": float("nan")}, {"input": 1e30}, {"other": 5}, {"output": []}])
def test_reject_bad_rates(tmp_path, change):
    with pytest.raises(ValueError):
        usage.save_rate(tmp_path, rate(**change), {MODEL})
    assert not list(tmp_path.iterdir())


def test_unseen_models_and_bad_storage(tmp_path):
    with pytest.raises(ValueError):
        usage.save_rate(tmp_path, rate(), set())
    path = tmp_path / ".ai-tweaker/rates.json"
    path.parent.mkdir(mode=0o700)
    path.write_text("unrelated")
    path.chmod(0o600)
    with pytest.raises(ValueError):
        usage.save_rate(tmp_path, rate(), {MODEL})
    assert path.read_text() == "unrelated"


def test_reject_rate_file_links(tmp_path):
    target = tmp_path / "secret"
    target.write_text("unchanged")
    path = tmp_path / ".ai-tweaker/rates.json"
    path.parent.mkdir(mode=0o700)
    try:
        path.symlink_to(target)
    except OSError as exc:
        pytest.skip(str(exc))
    with pytest.raises(ValueError):
        usage.save_rate(tmp_path, rate(), {MODEL})
    assert target.read_text() == "unchanged"
