import json
import os
from dataclasses import replace
from pathlib import Path, PureWindowsPath
from unittest.mock import patch

import pytest

from ai_agent_cleaner import scanner
from ai_agent_cleaner.catalog import load_catalog
from ai_agent_cleaner.scanner import cache_preview, has_link, path_snapshot, scan


@pytest.fixture(autouse=True)
def isolate_commands(monkeypatch):
    monkeypatch.setattr("ai_agent_cleaner.scanner.shutil.which", lambda _: None)


def write_file(path, size=1):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * size)


def test_cache_preview_skips_sensitive_names_links_and_duplicate_roots(tmp_path):
    home = tmp_path.resolve()
    agent = load_catalog(platform="linux")["codex"]
    folder = home / ".codex/cache"
    write_file(folder / "temp/content", 15)
    write_file(folder / "sessions/content", 100)
    write_file(folder / "Auth.json", 10)
    write_file(home / "other/content", 40)
    assert cache_preview([agent, agent], home) == 15
    try:
        (folder / "shortcut").symlink_to(home / "other", target_is_directory=True)
    except OSError as exc:
        pytest.skip(str(exc))
    assert cache_preview([agent], home) == 15


def test_cache_preview_never_reports_a_partial_total_on_timeout(tmp_path):
    write_file(tmp_path / ".codex/cache/file")
    with patch("ai_agent_cleaner.scanner.time") as clock:
        clock.monotonic.side_effect = [1.0, 1.1, 1.6]
        assert cache_preview([load_catalog(platform="linux")["codex"]], tmp_path) is None


def test_scan_known_and_project_paths(tmp_path):
    home = tmp_path / "home"
    data = home / ".example"
    marker = home / "projects" / "demo" / ".example-project"
    data.mkdir(parents=True)
    marker.mkdir(parents=True)
    (data / "state.json").write_text("{}")
    catalog_path = tmp_path / "agents.json"
    catalog_path.write_text(json.dumps({"agents": [{
        "id": "example", "name": "Example", "paths": ["~/.example"],
        "globs": [], "commands": [], "project_markers": [".example-project"]
    }]}))
    agent = load_catalog(catalog_path)["example"]
    findings = scan([agent], home, [home / "projects"], include_projects=True)
    assert {(item.category, item.path) for item in findings} == {
        ("data", data), ("project", marker)
    }


def test_project_directory_rejects_unsafe_components_before_metadata_checks(tmp_path):
    root = tmp_path.resolve()
    with patch.object(Path, "lstat") as metadata, patch.object(Path, "is_dir") as follows_links:
        for value in (str(root / ".." / root.name), root.anchor, "relative", "~/../other",
                      "//host.invalid/share", r"\\?\C:\project", str(root) + "\0"):
            with pytest.raises(ValueError):
                scanner.project_directory(value, root)
        with patch.object(os.path, "commonpath", return_value="outside"):
            with pytest.raises(ValueError):
                scanner.project_directory(str(root))
        metadata.assert_not_called()
        follows_links.assert_not_called()


def test_project_directory_uses_only_no_follow_metadata(tmp_path):
    root = tmp_path.resolve()
    file = root / "regular.txt"
    file.write_text("test")
    with patch.object(Path, "is_dir", side_effect=AssertionError("unexpected follow")):
        assert scanner.project_directory(str(root)) == root
        for path in (file, root / "missing"):
            with pytest.raises(ValueError, match="existing project folder"):
                scanner.project_directory(str(path))


def test_scan_rechecks_linked_project_parent_before_following_directory(tmp_path):
    home = tmp_path.resolve()
    folder = home / "original" / "project"
    folder.mkdir(parents=True)
    selected = scanner.project_directory(str(folder))
    folder.parent.rename(home / "moved")
    try:
        folder.parent.symlink_to(home / "moved", target_is_directory=True)
    except OSError as exc:
        pytest.skip(str(exc))
    with patch.object(Path, "is_dir") as follows_links, patch.object(os, "walk") as walk:
        with pytest.raises(ValueError, match="original project folder"):
            scanner.project_directory(str(selected))
        assert scan([], home, [selected], include_projects=True) == []
        follows_links.assert_not_called()
        walk.assert_not_called()


@pytest.mark.parametrize("value", [
    "C:\\", r"C:relative", r"\project", r"\\host.invalid\share\project", r"\\?\C:\project",
    r"\\.\C:\project", r"C:\NUL\project", r"C:\project:stream", r"C:\project.\sub", r"C:\..\project",
])
def test_windows_rejects_nonlocal_syntax_and_device_names_without_probing(value):
    with patch.object(scanner, "_drive_type") as drive_type:
        with pytest.raises(ValueError):
            scanner._windows_volume(PureWindowsPath(value))
        drive_type.assert_not_called()


@pytest.mark.parametrize("kind", [0, 1, 2, 3, 4, 5, 6])
def test_windows_allows_only_local_fixed_or_removable_volumes(kind):
    with patch.object(scanner, "_drive_type", return_value=kind) as drive_type:
        path = PureWindowsPath(r"d:\Work projects\example")
        if kind in (2, 3):
            assert scanner._windows_volume(path) == "D:\\"
        else:
            with pytest.raises(ValueError):
                scanner._windows_volume(path)
        drive_type.assert_called_once_with("D:\\")


def test_project_scan_is_opt_in(tmp_path):
    home = tmp_path / "home"
    marker = home / "projects" / "demo" / ".example"
    marker.mkdir(parents=True)
    catalog_path = tmp_path / "agents.json"
    catalog_path.write_text(json.dumps({"agents": [{
        "id": "example", "name": "Example", "paths": [], "globs": [],
        "commands": [], "project_markers": [".example"]
    }]}))
    agent = load_catalog(catalog_path)["example"]
    assert scan([agent], home, [home / "projects"], include_projects=False) == []


def test_profile_is_protected_and_sizes_include_project_build_output(tmp_path):
    profile = tmp_path / ".codex"
    write_file(profile / "config.toml", 3)
    write_file(profile / "sessions" / "active.jsonl", 4)
    write_file(profile / "worktrees" / "feature" / "node_modules" / "dependency", 5)
    write_file(profile / "worktrees" / "feature" / "build" / "output", 6)
    write_file(profile / "log" / "codex-tui.log", 7)
    write_file(profile / "cache" / "index", 8)

    codex = load_catalog(platform="linux")["codex"]
    rows = {row.path: row for row in scan([codex], tmp_path, [], False)}
    assert rows[profile].size == 18
    assert not rows[profile].cleanable
    assert rows[profile / "log"].cleanable and rows[profile / "log"].size == 7
    assert rows[profile / "cache"].cleanable and rows[profile / "cache"].size == 8
    assert sum(row.size for row in rows.values()) == 33
    assert "snapshot" not in rows[profile / "log"].as_dict()


def test_nested_agent_output_counted_once_regardless_of_agent_order(tmp_path):
    catalog = load_catalog(platform="linux")
    cursor = tmp_path / ".cursor"
    extension = cursor / "extensions" / "openai.chatgpt-1"
    write_file(cursor / "config", 64)
    write_file(extension / "extension.js", 1024)
    agents = [catalog["cursor"], catalog["codex"]]
    rows = scan(agents, tmp_path, [], False)
    assert rows == scan(reversed(agents), tmp_path, [], False)
    assert {row.path: row.size for row in rows} == {cursor: 64, extension: 1024}
    assert all(not row.cleanable for row in rows)


def test_antigravity_does_not_count_as_gemini_cli(tmp_path):
    catalog = load_catalog(platform="linux")
    gemini, agy = catalog["gemini"], catalog["antigravity"]
    root = tmp_path / ".gemini"
    for location in ("antigravity/brain", "antigravity-ide/conversations",
                     "antigravity-cli/cache", "antigravity-browser-profile/Default", "config/plugins"):
        write_file(root / location / "file", 3)
    assert not scanner.has_profile_data(gemini, root, tmp_path, root.lstat())
    assert scan([gemini], tmp_path, [], False) == []
    assert scan([agy, gemini], tmp_path, [], False) == scan([agy], tmp_path, [], False)
    write_file(root / "settings.json", 7)
    write_file(root / "tmp/config/file", 2)
    assert scanner.has_profile_data(gemini, root, tmp_path, root.lstat())
    rows = scan([gemini, agy], tmp_path, [], False)
    assert rows == scan([agy, gemini], tmp_path, [], False)
    assert scan([gemini], tmp_path, [], False) == [row for row in rows if row.agent_id == "gemini"]
    assert sum(row.size for row in rows if row.agent_id == "gemini") == 9
    assert sum(row.size for row in rows) == 24
    assert all(not row.cleanable for row in rows)


def test_shared_profile_respects_filesystem_case_and_incomplete_access(tmp_path):
    root = tmp_path / ".gemini"
    write_file(root / "Config/custom", 13)
    catalog = load_catalog(platform="linux")
    agents = [catalog["gemini"], catalog["antigravity"]]
    owner = "antigravity" if (root / "config").exists() else "gemini"
    rows = scan(agents, tmp_path, [], False)
    assert [(row.agent_id, row.size) for row in rows] == [(owner, 13)]
    with patch.object(Path, "iterdir", side_effect=PermissionError):
        rows = scan([catalog["gemini"]], tmp_path, [], False)
    assert len(rows) == 1 and not rows[0].size_complete and not rows[0].cleanable


@pytest.mark.parametrize(("platform", "profile", "logs"), [
    ("darwin", "Library/Application Support/Antigravity", "Library/Logs/Antigravity"),
    ("win32", "AppData/Roaming/Antigravity", "AppData/Roaming/Antigravity/logs"),
    ("linux", ".config/Antigravity", ".config/Antigravity/logs"),
])
def test_antigravity_eligible_caches_and_logs_are_separate_from_user_data(tmp_path, platform, profile, logs):
    agent = load_catalog(platform=platform)["antigravity"]
    # Do not let a real /Applications installation affect these fixtures.
    agent = replace(agent, paths=tuple(raw for raw in agent.paths if not raw.startswith("/")))
    protected = (
        ".gemini/antigravity-cli/cache/last_conversations.json", ".gemini/antigravity-cli/cache/history.db",
        ".gemini/antigravity-cli/cli.log", ".gemini/antigravity-cli/mcp/server/schema.json",
        ".gemini/antigravity/brain/task.txt", ".gemini/antigravity-browser-profile/Default/Cookies",
        ".gemini/config/mcp_config.json", ".cache/antigravity/staging/update",
        profile + "/app_storage.json", profile + " IDE/User/settings.json",
    )
    caches = (profile + "/Cache", profile + " IDE/Code Cache", ".gemini/antigravity-browser-profile/Default/Cache")
    eligible_logs = (logs, ".gemini/antigravity-cli/log")
    for name in protected:
        write_file(tmp_path / name, 5)
    for name in caches + eligible_logs:
        write_file(tmp_path / name / "file", 3)
    rows = scan([agent], tmp_path, [], False)
    assert sum(row.size for row in rows) == 5 * len(protected) + 3 * (len(caches) + len(eligible_logs))
    assert {row.path for row in rows if row.cleanable and row.category == "cache"} == {
        tmp_path / name for name in caches}
    assert {row.path for row in rows if row.cleanable and row.category == "logs"} == {
        tmp_path / name for name in eligible_logs}
    assert all(not row.cleanable for row in rows if row.category == "data")
    assert cache_preview([agent], tmp_path) == 3 * len(caches)


def test_antigravity_project_markers_are_shared_and_protected(tmp_path):
    project = tmp_path.resolve() / "project"
    write_file(project / ".agents/mcp_config.json", 9)
    write_file(project / ".agent/rules/legacy.md", 8)
    write_file(project / "GEMINI.md", 3)
    write_file(project / "AGENTS.md", 4)
    catalog = load_catalog(platform="linux")
    agents = [catalog["gemini"], catalog["antigravity"]]
    assert not scan(agents, tmp_path, [project], False)
    rows = scan(agents, tmp_path, [project], True)
    assert rows == scan(reversed(agents), tmp_path, [project], True)
    assert {row.path.name for row in rows} == {".agents", ".agent", "AGENTS.md", "GEMINI.md"}
    assert all(row.agent_id == "shared" and row.category == "project" and not row.cleanable for row in rows)


def test_cache_containing_another_agents_data_is_protected(tmp_path):
    catalog = load_catalog(platform="linux")
    cache = tmp_path / ".codex" / "cache"
    write_file(cache / "files", 2)
    write_file(cache / "other" / "important", 4)
    another = replace(catalog["continue"], paths=("~/.codex/cache/other",))
    rows = scan([catalog["codex"], another], tmp_path, [], False)
    assert sum(row.size for row in rows) == 6
    assert all(not row.cleanable for row in rows)


def test_catalog_path_with_different_case_does_not_inflate_total(tmp_path):
    write_file(tmp_path / ".codex" / "Log" / "events.log", 12)
    rows = scan([load_catalog(platform="linux")["codex"]], tmp_path, [], False)
    assert sum(row.size for row in rows) == 12


def test_shared_instructions_and_project_markers_use_one_walk(tmp_path, monkeypatch):
    root = tmp_path / "source"
    repo = root / "repo"
    write_file(repo / "AGENTS.md")
    write_file(repo / ".github" / "copilot-instructions.md")
    write_file(repo / ".claude" / "settings.json")
    write_file(repo / "node_modules" / "AGENTS.md")
    visits = []
    walk = os.walk

    def counting_walk(path, **kwargs):
        visits.append(path)
        yield from walk(path, **kwargs)

    monkeypatch.setattr(os, "walk", counting_walk)
    rows = scan(load_catalog(platform="linux").values(), tmp_path, [root, root], True)
    assert visits == [root]
    assert {(row.agent_id, row.path) for row in rows} == {
        ("shared", repo / "AGENTS.md"),
        ("copilot", repo / ".github" / "copilot-instructions.md"),
        ("claude", repo / ".claude"),
    }
    assert all(row.category == "project" and not row.cleanable for row in rows)


@pytest.mark.parametrize(("platform", "relative"), [
    ("darwin", "Library/Caches/copilot"),
    ("win32", "AppData/Local/copilot"),
    ("linux", ".cache/copilot"),
])
def test_only_current_platform_cache_is_detected(tmp_path, platform, relative):
    for folder in ("Library/Caches", "AppData/Local", ".cache"):
        write_file(tmp_path / folder / "copilot" / "item")
    copilot = load_catalog(platform=platform)["copilot"]
    rows = scan([copilot], tmp_path, [], False)
    assert [(row.path, row.cleanable) for row in rows] == [(tmp_path / relative, True)]


@pytest.mark.parametrize(("platform", "variable"), [("linux", "XDG_CONFIG_HOME"), ("win32", "APPDATA")])
def test_electron_cache_in_configured_profile(tmp_path, monkeypatch, platform, variable):
    config = tmp_path / "Custom Profile"
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setenv(variable, str(config))
    write_file(config / "Cursor" / "settings.json", 10)
    write_file(config / "Cursor" / "Code Cache" / "chunk", 20)
    rows = scan([load_catalog(platform=platform)["cursor"]], tmp_path, [], False)
    assert {(row.category, row.size, row.cleanable) for row in rows} == {
        ("data", 10, False), ("cache", 20, True)
    }


@pytest.mark.parametrize("sensitive", [
    "auth.json", ".git/HEAD", "worktrees/demo/main.py", "sessions/a.jsonl",
    "AGENTS.md.ai-tweaker-off", ".mcp.json", "GEMINI.md", ".cursor/rules/test.mdc", "style.instructions.md",
    "mcp_config.json", "last_conversations.json", "brain/task.md", "conversations/history.db", "Cookies",
])
def test_mixed_cache_with_protected_content_is_read_only(tmp_path, sensitive):
    cache = tmp_path / ".codex" / "cache"
    write_file(cache / "nested" / sensitive)
    rows = scan([load_catalog(platform="linux")["codex"]], tmp_path, [], False)
    assert all(not row.cleanable for row in rows)
    assert path_snapshot(cache) is None


def test_symlinked_profile_is_not_traversed(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    target = tmp_path / "external"
    write_file(target / "cache" / "file", 123)
    profile = home / ".codex"
    try:
        profile.symlink_to(target, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Symlinks unavailable: {exc}")
    assert has_link(profile / "cache", home)
    rows = scan([load_catalog(platform="linux")["codex"]], home, [], False)
    assert [(row.path, row.cleanable) for row in rows] == [(profile, False)]


def test_incomplete_measurement_cannot_be_cleaned(tmp_path, monkeypatch):
    cache = tmp_path / ".codex" / "cache"
    write_file(cache / "hidden" / "entry")
    iterdir = Path.iterdir

    def deny_hidden(path):
        if path == cache / "hidden":
            raise PermissionError
        yield from iterdir(path)

    monkeypatch.setattr(Path, "iterdir", deny_hidden)
    rows = scan([load_catalog(platform="linux")["codex"]], tmp_path, [], False)
    row = next(item for item in rows if item.path == cache)
    assert not row.size_complete
    assert not row.cleanable

