import pytest

from ai_agent_cleaner.metrics_counts import inventory_counts
from ai_agent_cleaner.workspace import Workspace


ZERO = dict(mcp_total=0, mcp_disabled=0, mcp_unknown=0, mcp_codex=0, mcp_gemini=0,
            mcp_cursor=0, mcp_vscode=0, mcp_shared=0, extensions_total=0,
            extensions_disabled=0, rules_total=0, rules_disabled=0, agents_count=0)


def test_complete_empty_inspections_contribute_zero(tmp_path):
    home = tmp_path.resolve()
    project = home / "private-project"
    project.mkdir()
    workspace = Workspace(home)
    assert inventory_counts(workspace.inspect("personal")) == dict(ZERO, scope="personal")
    assert inventory_counts(workspace.inspect("project", str(project))) == dict(ZERO, scope="project")


def test_personal_counts_include_configured_entries_across_clients(tmp_path):
    home = tmp_path.resolve()
    configs = {
        ".codex/config.toml": (
            '[mcp_servers.private]\ncommand = "secret"\n'
            '[mcp_servers.paused]\nenabled = false\n'
            '[plugins."private@marketplace"]\nenabled = true\n'
        ),
        ".gemini/settings.json": (
            '{"mcpServers":{"private":{"command":"secret"},"other":{"url":"private"}},'
            '"mcp":{"excluded":["other"],"allowed":[]}}'
        ),
        ".claude/settings.json": '{"enabledPlugins":{"private@marketplace":false}}',
        ".cursor/mcp.json": '{"mcpServers":{"private":{"url":"private"}}}',
    }
    for path, data in configs.items():
        (home / path).parent.mkdir()
        (home / path).write_text(data, encoding="utf-8")
    view = Workspace(home).inspect("personal")
    assert inventory_counts(view) == dict(
        ZERO, scope="personal", mcp_total=5, mcp_codex=2, mcp_gemini=2, mcp_cursor=1,
        mcp_disabled=2, mcp_unknown=2, extensions_total=2, extensions_disabled=1, agents_count=4,
    )
    (home / ".cursor/mcp.json").write_text("{", encoding="utf-8")
    assert inventory_counts(Workspace(home).inspect("personal")) is None


def test_personal_claude_counts_only_top_level_mcp_and_shares_an_agent_with_plugins(tmp_path):
    home = tmp_path.resolve()
    (home / ".claude").mkdir()
    (home / ".claude/settings.json").write_text('{"enabledPlugins":{"private@local":true}}')
    (home / ".claude.json").write_text(
        '{"mcpServers":{"private":{"command":"secret"},"docs":{"url":"private"}},'
        '"projects":{"/private":{"mcpServers":{"nested":{"command":"secret"}}}}}'
    )
    view = Workspace(home).inspect("personal")
    assert inventory_counts(view) == dict(
        ZERO, scope="personal", mcp_total=2, mcp_claude=2, mcp_unknown=2, agents_count=1, extensions_total=1,
    )
    (home / ".claude.json").write_text('{"projects":{"/private":{"mcpServers":{"nested":{}}}}}')
    assert inventory_counts(Workspace(home).inspect("personal")) == dict(
        ZERO, scope="personal", extensions_total=1, agents_count=1,
    )


@pytest.mark.parametrize(("scope", "fields"), [
    ("project", {"source": ".claude.json"}),
    ("project", {"source": ".mcp.json"}),
    ("personal", {}),
    ("personal", {"source": ".mcp.json"}),
    ("personal", {"source": ".claude.json", "enabled": False}),
    ("personal", {"source": ".claude.json", "enabled": True}),
])
def test_claude_mcp_requires_read_only_personal_source(scope, fields):
    item = {"kind": "mcp", "agent": "Claude Code", "enabled": None, **fields}
    assert inventory_counts(dict(scope=scope, items=[item], warnings=[])) is None


def test_shared_entries_count_once_without_assuming_clients(tmp_path):
    root = tmp_path.resolve() / "private-project"
    (root / ".vscode").mkdir(parents=True)
    (root / ".vscode/mcp.json").write_text('{"servers":{"dev":{}}}', encoding="utf-8")
    (root / ".mcp.json").write_text('{"mcpServers":{"dev":{}}}', encoding="utf-8")
    (root / "AGENTS.md").touch()
    (root / "CLAUDE.md.ai-tweaker-off").touch()
    view = Workspace(root.parent).inspect("project", str(root))
    assert inventory_counts(view) == dict(
        ZERO, scope="project", mcp_total=2, mcp_vscode=1, mcp_shared=1, mcp_unknown=2,
        rules_total=2, rules_disabled=1, agents_count=2,
    )


def test_never_copy_untrusted_fields_or_names():
    item = dict(kind="mcp", agent="Codex", enabled=True, name="private", id="secret",
                source="secret", hint="private", mcp_total=42, **{"$set": {"token": "private"}})
    view = dict(scope="personal", items=[item], warnings=[], root="/private", undo=item)
    assert inventory_counts(view) == dict(ZERO, scope="personal", mcp_total=1, mcp_codex=1, agents_count=1)


@pytest.mark.parametrize("item", [
    None, {}, {"kind": "mcp", "agent": "Cursor"},
    {"kind": "mcp", "agent": "Codex", "enabled": 1},
    {"kind": "mcp", "agent": "Cursor", "enabled": True},
    {"kind": "mcp", "agent": "VS Code", "enabled": None},
    {"kind": "mcp", "agent": ["private"], "enabled": None},
    {"kind": "mcp", "agent": "private", "enabled": True},
    {"kind": "private", "agent": "Codex", "enabled": True},
    {"kind": "rules", "agent": "Codex", "enabled": True},
    {"kind": "extensions", "agent": "Claude Code", "enabled": "true"},
])
def test_unrecognized_entries_invalidate_entire_sample(item):
    valid = dict(kind="mcp", agent="Codex", enabled=True)
    assert inventory_counts(dict(scope="personal", warnings=[], items=[valid, item])) is None


@pytest.mark.parametrize("result", [
    None, {}, {"scope": "personal", "items": []}, {"scope": "project", "warnings": []},
    {"scope": "private", "items": [], "warnings": []},
    {"scope": "personal", "items": {}, "warnings": []},
    {"scope": "project", "items": [], "warnings": ["private"]},
])
def test_missing_or_incomplete_inventory_is_not_zero(result):
    assert inventory_counts(result) is None
