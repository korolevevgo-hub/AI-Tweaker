import os
from dataclasses import replace
from pathlib import Path

import pytest

from ai_agent_cleaner.rules import SUFFIX, discover


def _write(root, relative):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"private instructions\r\n")
    return path


def _link(path, target):
    try:
        path.symlink_to(target, target_is_directory=target.is_dir())
    except OSError as exc:
        pytest.skip(f"Symlinks unavailable: {exc}")


def test_only_project_rules_switch_and_restore_after_restart(tmp_path):
    expected = {
        "AGENTS.md", "CLAUDE.md", "GEMINI.md", ".claude/CLAUDE.md",
        ".cursor/rules/local.mdc", ".github/copilot-instructions.md",
        ".github/instructions/python.instructions.md", ".claude/rules/style guide.md",
    }
    for relative in expected | {
        "README.md", "other/AGENTS.md", ".claude/settings.json", ".cursor/rules/notes.md",
        ".github/instructions/spec.md", ".cursor/rules/subfolder/nested.mdc",
    }:
        _write(tmp_path, relative)
    rules, warnings = discover(tmp_path)
    assert not warnings
    assert {rule.source for rule in rules} == expected
    for rule in rules:
        assert rule.enabled and rule.name == Path(rule.source).name
        assert "private instructions" not in repr(rule)
        rule.toggle()
        assert not (tmp_path / rule.source).exists()
    paused, warnings = discover(tmp_path)
    assert not warnings
    assert {rule.source for rule in paused} == {path + SUFFIX for path in expected}
    for rule in paused:
        assert not rule.enabled and rule.name == Path(rule.source).name.removesuffix(SUFFIX)
        rule.toggle()
        assert (tmp_path / rule.source.removesuffix(SUFFIX)).read_bytes() == b"private instructions\r\n"


@pytest.mark.parametrize("enabled", [False, True])
def test_never_overwrite_another_version(tmp_path, enabled):
    source = _write(tmp_path, "CLAUDE.md" if enabled else "CLAUDE.md" + SUFFIX)
    rule, = discover(tmp_path)[0]
    target = tmp_path / ("CLAUDE.md" + SUFFIX if enabled else "CLAUDE.md")
    target.write_text("keep this")
    with pytest.raises(OSError):
        rule.toggle()
    assert target.read_text() == "keep this" and source.is_file()
    rules, warnings = discover(tmp_path)
    assert not rules and len(warnings) == 1


def test_reject_stale_file_and_out_of_scope_paths(tmp_path):
    root = tmp_path / "project"
    path = _write(root, "AGENTS.md")
    rule, = discover(root)[0]
    for source in ("../project/AGENTS.md", str(path), "AGENTS.md" + SUFFIX):
        with pytest.raises(ValueError):
            replace(rule, source=source).toggle()
    path.write_text("changed")
    with pytest.raises(ValueError):
        rule.toggle()
    rule, = discover(root)[0]
    _write(root, "replacement").replace(path)
    with pytest.raises(ValueError):
        rule.toggle()
    assert path.is_file()
    for bad_root in (Path("."), Path(root.anchor), root / ".." / "project"):
        with pytest.raises(ValueError):
            discover(bad_root)


def test_undo_uses_the_new_snapshot_and_refuses_subsequent_edits(tmp_path):
    source = _write(tmp_path, "CLAUDE.md")
    rule, = discover(tmp_path)[0]
    undo = rule.toggle()
    assert undo == discover(tmp_path)[0][0]
    restored = undo.toggle()
    assert restored.enabled and restored.source == source.name and source.is_file()
    undo = restored.toggle()
    (tmp_path / undo.source).write_text("new instructions")
    with pytest.raises(ValueError):
        undo.toggle()
    assert not source.exists()


def test_reject_hard_links_and_special_files(tmp_path):
    path = _write(tmp_path, "AGENTS.md")
    rule, = discover(tmp_path)[0]
    os.link(path, tmp_path / "alias")
    (tmp_path / "CLAUDE.md").mkdir()
    with pytest.raises(ValueError):
        rule.toggle()
    rules, warnings = discover(tmp_path)
    assert not rules and len(warnings) == 2 and path.is_file()


def test_reject_linked_parents_and_symlinks(tmp_path):
    root = tmp_path / "project"
    path = _write(root, ".cursor/rules/style.mdc")
    rule, = discover(root)[0]
    external = tmp_path / "external"
    (root / ".cursor").rename(external)
    _link(root / ".cursor", external)
    _link(root / "AGENTS.md", path)
    with pytest.raises(ValueError):
        rule.toggle()
    rules, warnings = discover(root)
    assert not rules and warnings
    assert (external / "rules/style.mdc").is_file()
    with pytest.raises(ValueError):
        discover(root / ".cursor" / "rules")


def test_broken_symlink_is_still_an_occupied_destination(tmp_path):
    source = _write(tmp_path, "GEMINI.md")
    rule, = discover(tmp_path)[0]
    target = tmp_path / ("GEMINI.md" + SUFFIX)
    _link(target, tmp_path / "missing")
    with pytest.raises(OSError):
        rule.toggle()
    assert target.is_symlink() and source.is_file()
