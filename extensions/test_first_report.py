"""Verify the shipped overview interface against isolated, synthetic personal data."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("mcp")

from ai_agent_cleaner import first_report


HERE = Path(__file__).resolve().parent
MIB = 1024 * 1024


@pytest.fixture
def home(tmp_path):
    root = tmp_path.resolve() / "Тест private_marker"
    root.mkdir()
    return root


def _write(home, name, data):
    path = home / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, int):
        with path.open("wb") as stream:
            stream.truncate(data)
    else:
        path.write_text(data, encoding="utf-8")
    return path


def _run(home, *args, fail=False, language="en_US.UTF-8"):
    binary = os.environ.get("AI_TWEAKER_TEST_BINARY")
    launch = [str(Path(binary).resolve())] if binary else [sys.executable, str(HERE / "ai_tweaker_mcp.py")]
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "LC_ALL": language,
           "PYTHONDONTWRITEBYTECODE": "1"}
    env.pop("PYTHONPATH", None)
    result = subprocess.run([*launch, *args], env=env, cwd=home, capture_output=True, timeout=30)
    assert result.returncode == (2 if fail else 0), result.stderr
    assert b"private_marker" not in result.stdout + result.stderr
    assert str(home).encode() not in result.stdout + result.stderr
    return result.stdout.decode("utf-8").rstrip()


def _overview(home, *args, **kwargs):
    return _run(home, "--report", "overview", *args, **kwargs)


def test_empty_and_language(home):
    assert "No known personal agent data" in _overview(home)
    assert "Только чтение" in _overview(home, language="ru_RU.UTF-8")
    english = _overview(home, "--lang", "en", language="ru_RU.UTF-8")
    assert "No supported settings" in english and "No entries found" in english
    assert not list(home.iterdir())


def test_ranked_storage_and_redacted_findings(home):
    cache = _write(home, ".claude/cache/private_marker", 36 * MIB)
    _write(home, ".claude/debug/private_marker", 19 * MIB)
    _write(home, ".claude/child-logs/private_marker", 13 * MIB)
    _write(home, ".claude/projects/private_marker", 5 * MIB)
    _write(home, ".codex/cache/auth.json", 7 * MIB)  # protected even under a cache root
    configs = [
        _write(home, ".codex/config.toml", 'sandbox_mode = "danger-full-access"'),
        _write(home, ".claude/settings.json", '{"permissions":{"allow":["Bash"]}}'),
        _write(home, ".qwen/settings.json", json.dumps({"mcpServers": {
            "private_marker": {"command": "private_marker"},
            "private_marker_two": {"httpUrl": "https://example.invalid/?token=private_marker"},
        }})),
        _write(home, ".gigacode/settings.json", json.dumps({"mcpServers": {
            "private_marker": {"command": "other_private_marker"},
            "private_marker_one": {"command": "private_marker"},
        }})),
    ]
    before = {path: path.read_bytes() for path in configs}
    summary = json.loads(_overview(home, "--format", "json"))
    assert summary["read_only"] and not summary["incomplete"]
    assert summary["logical_bytes"] == 80 * MIB + sum(map(len, before.values()))
    assert summary["eligible_bytes"] == 68 * MIB
    assert summary["protected_bytes"] == summary["logical_bytes"] - summary["eligible_bytes"]
    assert summary["cache_bytes"] == 36 * MIB and summary["log_bytes"] == 32 * MIB
    assert len(summary["agents"]) == 4 and summary["agents"][0]["name"].startswith("Claude")
    assert summary["agents"][1]["eligible_bytes"] == 0
    assert summary["mcp"]["entries"] == 4 and summary["mcp"]["high"] == 1
    assert summary["mcp"]["duplicates"] == summary["mcp"]["conflicts"] == 1
    assert any("GigaCode, Qwen Code" in action for action in summary["mcp"]["actions"])
    assert summary["permissions"]["high"] == summary["permissions"]["warnings"] == 1
    assert "danger-full-access" not in json.dumps(summary) and '"id"' not in json.dumps(summary)
    single = json.loads(_run(home, "--storage", "claude"))
    for metric in ("logical_bytes", "eligible_bytes", "protected_bytes"):
        assert summary["agents"][0][metric] == single[metric]

    for language in ("ru", "en"):
        bundle = json.loads(_overview(home, "--format", "bundle", "--lang", language))
        assert set(bundle) == {"text", "html"}
        assert "█" in bundle["text"]
        for output in bundle.values():
            assert "68.0 MiB" in output and "Claude Code" in output and "example.invalid" not in output
            assert ("Конфликтов 1" if language == "ru" else "Conflicts 1") in output
            assert ("Высокий риск 1" if language == "ru" else "High risk 1") in output
        page = bundle["html"]
        assert f'<html lang="{language}">' in page and 'name="viewport"' in page
        assert "default-src 'none'" in page and "<script" not in page and "https://" not in page
    assert bundle["html"] == _overview(home, "--format", "html", "--lang", "en")
    assert bundle["text"] == _overview(home, "--format", "text", "--lang", "en")
    assert all(path.read_bytes() == data for path, data in before.items())
    assert cache.stat().st_size == 36 * MIB


def test_partial_and_truncated_checks(home):
    _write(home, ".claude/settings.json", "{private_marker")
    _write(home, ".qwen/settings.json", json.dumps({"mcpServers": {
        f"private_marker_{i}": {"command": "private_marker"} for i in range(70)
    }}))
    if os.name == "posix":
        (home / ".kimi").symlink_to(home / ".qwen", target_is_directory=True)
    summary = json.loads(_overview(home, "--format", "json"))
    assert summary["incomplete"] and summary["permissions"]["incomplete"]
    assert summary["mcp"]["comparisons"] == 69 and summary["mcp"]["omitted"] > 0
    assert summary["mcp"]["duplicates"] is None and summary["mcp"]["conflicts"] is None
    if os.name == "posix":
        assert summary["storage_incomplete"] and len(summary["agents"]) == 2
    text = _overview(home)
    assert "Duplicates and conflicts 69" in text and "Partial check" in text


@pytest.mark.skipif(os.name != "posix", reason="Uses hard-linked catalog roots")
def test_shared_roots_counted_once(home):
    data = _write(home, ".claude.json", 123)
    os.link(data, home / ".aider.conf.yml")
    assert json.loads(_overview(home, "--format", "json"))["logical_bytes"] == 123


def test_unavailable_checks_are_redacted():
    def unavailable():
        raise ValueError("private_marker")
    report = first_report.collect({}, unavailable, unavailable, unavailable, unavailable, "en")
    assert report["incomplete"] and report["storage_incomplete"]
    assert report["permissions"]["checked"] is None and report["mcp"]["entries"] is None
    bundle = first_report.render(report, "bundle", "en")
    assert "private_marker" not in bundle and "Unavailable" in bundle and "No known" not in bundle


@pytest.mark.parametrize("args", [
    ("--format", "html"),
    ("--report", "agents", "--lang", "en"),
    ("--storage", "claude", "--format", "json"),
    ("--config", "mcp", "--lang", "ru"),
])
def test_overview_options_do_not_change_other_modes(home, args):
    assert _run(home, *args, fail=True) == ""


def test_antigravity_and_gemini_have_separate_totals(home):
    _write(home, ".gemini/antigravity-cli/log/old.log", MIB)
    _write(home, ".gemini/antigravity-cli/cache/last_conversations.json", 2 * MIB)
    _write(home, ".gemini/antigravity-cli/settings.json", '{"toolPermission":"always-proceed"}')
    _write(home, ".gemini/config/mcp_config.json", '{"mcpServers":{"private_marker":{"command":"test"}}}')
    _write(home, ".gemini/settings.json", '{"mcpServers":{"other":{"command":"test"}}}')
    summary = json.loads(_overview(home, "--format", "json"))
    assert [row["name"] for row in summary["agents"]] == ["Google Antigravity", "Gemini CLI"]
    assert summary["eligible_bytes"] == MIB
    assert summary["agents"][1]["logical_bytes"] == (home / ".gemini/settings.json").stat().st_size
    agy = json.loads(_run(home, "--storage", "agy"))
    assert agy["logical_bytes"] == summary["agents"][0]["logical_bytes"]
    assert summary["mcp"]["duplicates"] == 1
    assert any("Google Antigravity" in action for action in summary["mcp"]["actions"])
    assert "Antigravity CLI" in summary["permissions"]["actions"][0]
    assert "Проверено 2 из 4" in _overview(home, "--lang", "ru")
