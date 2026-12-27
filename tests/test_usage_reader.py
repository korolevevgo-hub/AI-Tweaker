"""Accounting tests run only on fabricated local histories."""

import json
import os
from datetime import datetime, timedelta, timezone

import pytest

from ai_agent_cleaner import usage_reader as reader


START = datetime(2026, 1, 1, tzinfo=timezone.utc)
END = START + timedelta(days=1)
CODEX = ".codex/sessions/2026/01/01/rollout-one.jsonl"
CLAUDE = ".claude/projects/-Users-test-work/sample.jsonl"


@pytest.fixture
def home(tmp_path):
    return tmp_path.resolve()


def _write(home, name, *rows):
    target = home / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"".join((row if isinstance(row, bytes) else json.dumps(row).encode()) + b"\n"
                                for row in rows))
    return target


def _read(home):
    return reader.read_usage(home, START, END)


def _time(offset):
    return (START + timedelta(seconds=offset)).isoformat().replace("+00:00", "Z")


def _context(model="gpt-5.3-codex", project="/Users/secret-user/work", turn="turn-1"):
    return {"type": "turn_context", "payload": {"model": model, "cwd": project, "turn_id": turn}}


def _counts(incoming, cached=0, output=0, reasoning=0, write=0):
    return dict(input_tokens=incoming, cached_input_tokens=cached, output_tokens=output,
                reasoning_output_tokens=reasoning, cache_write_input_tokens=write)


def _counter(offset, total=None, last=None):
    info = {"total_token_usage": total, "last_token_usage": last}
    return {"type": "event_msg", "timestamp": _time(offset),
            "payload": {"type": "token_count", "info": info}}


def _assistant(offset=1, key="message-1", count=3):
    return {"type": "assistant", "timestamp": _time(offset), "cwd": "C:\\Users\\Test\\客户 A",
            "message": {"model": "claude-sonnet-4-5", "id": key, "content": "never return my text",
                        "usage": {"input_tokens": 15, "output_tokens": count, "cache_read_input_tokens": 5,
                                  "cache_creation_input_tokens": 9}}}


def test_missing_history_does_not_create_storage(home):
    assert _read(home) == ([], False)
    assert not list(home.iterdir())


def test_rollout_deltas_precede_window_filter_and_do_not_repeat_input_or_reasoning(home):
    first = _counts(100, 25, 20, 2)
    second = _counts(160, 40, 35, 7, 5)
    _write(home, CODEX, _context(), _counter(-1, first), _counter(0, second),
           _counter(2, second, _counts(60, 15, 15, 5, 5)),
           {"type": "event_msg", "payload": {"type": "token_count", "info": None}},
           _context("gpt-5", turn="turn-2"), _counter(3, _counts(165, 41, 49, 8, 5)),
           _counter(24 * 3600, _counts(170, 45, 54, 9, 5)))
    rows, incomplete = _read(home)
    assert not incomplete
    assert rows == [
        dict(agent="Codex", time=START, model="gpt-5.3-codex", project="work", input=40,
             cached=15, write=5, output=15, reasoning=5),
        dict(agent="Codex", time=START + timedelta(seconds=3), model="gpt-5", project="work",
             input=4, cached=1, write=0, output=14, reasoning=1),
    ]


def test_one_turn_counter_and_offset_timestamp_without_context(home):
    item = _counter(0, last=_counts(12, 4))
    item["timestamp"] = "2026-01-01T04:30:01.003+04:30"
    _write(home, CODEX, {"type": "session_meta", "payload": {"cwd": "/Users/eve/repo"}},
           item, item, _counter(3, last=_counts(12, 4)))
    events, partial = _read(home)
    assert not partial and len(events) == 2
    assert events[0]["time"] == START + timedelta(seconds=1, milliseconds=3)
    assert all(row["model"] == "Unknown" and row["project"] == "repo" and row["input"] == 8 for row in events)


def test_rollout_prefix_reset_and_fork_avoid_charging_inherited_usage(home):
    _write(home, CODEX, {"type": "session_meta", "payload": {"id": "parent"}}, _context(),
           _counter(1, _counts(200), _counts(25)))
    _write(home, ".codex/sessions/rollout-copy.jsonl",
           {"type": "session_meta", "payload": {"id": "child", "forked_from_id": "parent"}},
           _context(), _counter(5, _counts(200), _counts(25)), _context(turn="turn-2"),
           _counter(6, _counts(20), _counts(15)), _counter(7, _counts(30)))
    rows, partial = _read(home)
    assert partial
    assert [row["input"] for row in rows] == [25, 15, 10]
    assert rows[0]["time"] == START + timedelta(seconds=1)


def test_claude_message_snapshots_and_subagent_across_files(home):
    _write(home, CLAUDE, _assistant(0), _assistant(1, count=7), _assistant(2, count=3),
           {"type": "user", "message": {"usage": {"input_tokens": 200}}})
    other = _assistant(6, "message-2", 12)
    usage = other["message"]["usage"]
    del usage["cache_creation_input_tokens"]
    usage["cache_creation"] = {"ephemeral_5m_input_tokens": 4, "ephemeral_1h_input_tokens": 3}
    _write(home, ".claude/projects/-Users-test-work/sample/subagents/agent-1.jsonl",
           _assistant(3, count=8), other)
    events, partial = _read(home)
    assert not partial
    assert events == [
        dict(agent="Claude Code", time=START, model="claude-sonnet-4-5", project="客户 A",
             input=15, cached=5, write=9, output=8, reasoning=0),
        dict(agent="Claude Code", time=START + timedelta(seconds=6), model="claude-sonnet-4-5",
             project="客户 A", input=15, cached=5, write=7, output=12, reasoning=0),
    ]


def test_does_not_export_paths_commands_text_or_credential_like_fields(home):
    message = _assistant()
    message.update(cwd="/Users/secret-user", requestId="secret-request-id", env={"TOKEN": "secret"})
    message["message"]["model"] = "sk-ant-secret-secret"
    _write(home, CLAUDE, message)
    _write(home, CODEX, _context("<script>secret</script>", "/tmp/secret\nuser"),
           {"type": "response_item", "payload": {"content": "secret assistant text"}}, _counter(0, _counts(2)))
    events, partial = _read(home)
    assert not partial and len(events) == 2
    assert all(row["project"] == row["model"] == "Unknown" for row in events)
    assert "secret" not in repr(events) and "never return" not in repr(events)


def test_claude_output_only_update_keeps_prior_input_and_model(home):
    final = {"type": "assistant", "timestamp": _time(5),
             "message": {"id": "message-1", "usage": {"output_tokens": 18}}}
    _write(home, CLAUDE, _assistant(), final, final)
    rows, partial = _read(home)
    assert not partial and len(rows) == 1
    assert rows[0]["input"] == 15 and rows[0]["output"] == 18 and rows[0]["cached"] == 5
    assert rows[0]["model"] == "claude-sonnet-4-5"


@pytest.mark.parametrize("bad", [True, -1, 1.5, None, "20", 10**30, {"x": 2}])
def test_bad_token_data_does_not_pollute_valid_usage(home, bad):
    _write(home, CODEX, _counter(0, _counts(bad)), _counter(1, _counts(1, 3)),
           _counter(1, _counts(1, 0, 0, 1)), _counter(2, _counts(5)))
    _write(home, CLAUDE, _assistant(count=bad))
    events, partial = _read(home)
    assert partial and [row["input"] for row in events] == [5]


def test_malformed_long_lines_and_irrelevant_directories(home, monkeypatch):
    monkeypatch.setattr(reader, "MAX_LINE", 512)
    _write(home, ".codex/sessions/tool-results/arbitrary.jsonl", _counter(0, _counts(999)))
    _write(home, ".claude/projects/test/one/tool-results/other.jsonl", _assistant())
    _write(home, ".codex/archived_sessions/extra.jsonl", _counter(0, _counts(999)))
    _write(home, CLAUDE, b"broken", b"[]", b"x" * 1538, b"\xff", _assistant())
    rows, partial = _read(home)
    assert partial and len(rows) == 1 and rows[0]["input"] == 15


@pytest.mark.parametrize("kind", ["file", "folder", "hardlink"])
def test_links_are_not_scanned(home, kind):
    target = _write(home, "other/session.jsonl", _assistant())
    alias = home / CLAUDE
    alias.parent.mkdir(parents=True)
    try:
        if kind == "folder":
            (alias.parent / "linked").symlink_to(target.parent, target_is_directory=True)
        elif kind == "file":
            alias.symlink_to(target)
        else:
            os.link(target, alias)
    except OSError as exc:
        pytest.skip(str(exc))
    assert _read(home) == ([], True)


@pytest.mark.parametrize("name", ["MAX_EVENTS", "MAX_ENTRIES", "MAX_FILES", "MAX_BYTES", "MAX_SECONDS"])
def test_budget_never_claims_an_empty_result_is_complete(home, monkeypatch, name):
    _write(home, CLAUDE, _assistant())
    monkeypatch.setattr(reader, name, 0)
    assert _read(home) == ([], True)


def test_bad_intervals_rejected_before_io(home):
    for start, end in [(START, START), (END, START), (START.replace(tzinfo=None), END)]:
        with pytest.raises(ValueError):
            reader.read_usage(home, start, end)
