"""Creation and undo use synthetic workspaces only."""

import os
import stat
from dataclasses import FrozenInstanceError
from pathlib import Path
from types import SimpleNamespace

import pytest

from ai_agent_cleaner import new_file, rules, workspace


SOURCE = ".claude/rules/Дом.md"
CONTENT = "Проверка\n".encode()
REFUSED = (ValueError, OSError)


@pytest.fixture
def root(tmp_path):
    path = tmp_path.resolve() / "Проект"
    path.mkdir()
    return path


def _link(path, target):
    try:
        path.symlink_to(target, target_is_directory=target.is_dir())
    except OSError as exc:
        pytest.skip(str(exc))


@pytest.mark.parametrize("source", ["AGENTS.md", ".codex/config.toml", SOURCE])
def test_review_does_not_write_and_undo_removes_only_the_new_file(root, source):
    guard = new_file.capture(root, source)
    assert guard.path == root / source and not list(root.iterdir())
    with pytest.raises(FrozenInstanceError):
        guard.path = root / "other"
    receipt = new_file.create(guard, CONTENT)
    assert receipt.path == guard.path
    assert workspace._read(receipt.path) == (CONTENT, receipt.version)
    assert list(receipt.path.parent.iterdir()) == [receipt.path]
    if os.name == "posix":
        assert stat.S_IMODE(receipt.path.stat().st_mode) == 0o600
        for parent in receipt.path.parents:
            if parent == root:
                break
            assert stat.S_IMODE(parent.stat().st_mode) == 0o700
    sibling = receipt.path.with_name("keep")
    sibling.write_bytes(b"untouched")
    assert receipt.toggle() is None
    assert list(sibling.parent.iterdir()) == [sibling] and sibling.read_bytes() == b"untouched"
    with pytest.raises(REFUSED):
        receipt.toggle()


@pytest.mark.parametrize("source", [
    "", ".", "..", "a/../x", "../escape", "./file", "x//file", "/file", "x/", "x/.", "a\x00b",
    "C:/file", r"C:\file", r"a\..\x", r"\\host\file", "file:stream", "NUL", "con.txt", "folder. /file",
    "dir./x", "file.", "line\nbreak", None, ["file"],
])
def test_only_canonical_relative_sources(root, source):
    with pytest.raises(ValueError):
        new_file.capture(root, source)
    assert not list(root.iterdir())


@pytest.mark.parametrize("suffix", ["/other", "\\other", ":stream", "\x00", None])
def test_sibling_suffix_cannot_select_another_path(root, suffix):
    with pytest.raises(ValueError):
        new_file.capture(root, "AGENTS.md", sibling_suffix=suffix)
    assert not list(root.iterdir())


def test_root_must_be_an_existing_absolute_nonvolume_directory(root):
    leaf = root / "file"
    leaf.touch()
    for path in (Path("relative"), root / "..", Path(root.anchor), root / "missing", leaf):
        with pytest.raises(REFUSED):
            new_file.capture(path, SOURCE)
    assert list(root.iterdir()) == [leaf]


def test_validate_data_before_creating_directories(root):
    guard = new_file.capture(root, SOURCE)
    for data in (None, "text", 42, b"0" * (workspace.MAX_BYTES + 1)):
        with pytest.raises(ValueError):
            new_file.create(guard, data)
    assert not list(root.iterdir())


def test_non_symlink_windows_reparse_directory_is_never_an_identity():
    info = SimpleNamespace(st_mode=stat.S_IFDIR, st_dev=1, st_ino=2,
                           st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
    with pytest.raises(ValueError):
        new_file._identity(info)


def test_staging_name_collision_never_truncates_or_deletes_another_file(root, monkeypatch):
    guard = new_file.capture(root, "AGENTS.md")
    existing = root / ".ai-tweaker-staging"
    existing.write_bytes(b"untouched")
    monkeypatch.setattr(new_file, "_temporary", lambda path: existing)
    with pytest.raises(REFUSED):
        new_file.create(guard, CONTENT)
    assert list(root.iterdir()) == [existing] and existing.read_bytes() == b"untouched"


@pytest.mark.parametrize("leaf", ["file", "directory", "dangling", "sibling", "sibling-link"])
def test_collision_before_and_after_capture(root, leaf):
    guard = new_file.capture(root, "AGENTS.md", sibling_suffix=rules.SUFFIX)
    path = root / ("AGENTS.md" + (rules.SUFFIX if leaf.startswith("sibling") else ""))
    if leaf == "directory":
        path.mkdir()
    elif leaf in ("dangling", "sibling-link"):
        _link(path, root / "missing")
    else:
        path.write_bytes(b"original")
    with pytest.raises(REFUSED):
        new_file.capture(root, "AGENTS.md", sibling_suffix=rules.SUFFIX)
    with pytest.raises(REFUSED):
        new_file.create(guard, CONTENT)
    assert list(root.iterdir()) == [path]
    if path.is_file():
        assert path.read_bytes() == b"original"


@pytest.mark.parametrize("part", ["root", "parent", "nested", "missing", "not-dir"])
def test_appearing_or_replaced_directories_are_not_reused(root, part):
    parent = root / ".claude/rules"
    if part not in ("missing", "not-dir"):
        parent.mkdir(parents=True)
    guard = new_file.capture(root, SOURCE)
    if part in ("root", "parent", "nested"):
        changed = {"root": root, "parent": parent.parent, "nested": parent}[part]
        changed.rename(root.parent / "old")
        parent.mkdir(parents=True)
    elif part == "not-dir":
        parent.parent.write_bytes(b"keep")
    else:
        parent.mkdir(parents=True)
    with pytest.raises(REFUSED):
        new_file.create(guard, CONTENT)
    assert not list(root.parent.rglob("*.md"))
    if part == "not-dir":
        assert parent.parent.read_bytes() == b"keep"


@pytest.mark.parametrize("level", ["root", "parent"])
def test_linked_parents_rejected_even_when_target_is_the_original_folder(root, level):
    directory = root / ".claude"
    directory.mkdir()
    guard = new_file.capture(root, SOURCE)
    replaced = root if level == "root" else directory
    saved = root.parent / "saved"
    replaced.rename(saved)
    _link(replaced, saved)
    with pytest.raises(REFUSED):
        new_file.capture(root, SOURCE)
    with pytest.raises(REFUSED):
        new_file.create(guard, CONTENT)
    assert not list(saved.rglob("rules"))


@pytest.mark.parametrize("change", ["bytes", "metadata", "replace", "hardlink", "symlink", "folder", "root", "missing"])
def test_undo_rejects_changes_to_file_or_containing_directories(root, change):
    receipt = new_file.create(new_file.capture(root, SOURCE), CONTENT)
    path = receipt.path
    old = root.parent / "saved"
    if change == "bytes":
        before = path.stat()
        path.write_bytes(b"z" * len(CONTENT))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    elif change == "metadata":
        os.utime(path, (1_500_000_000, 1_500_000_000))
    elif change == "replace":
        path.rename(old)
        path.write_bytes(CONTENT)
    elif change == "hardlink":
        os.link(path, old)
    elif change == "symlink":
        path.rename(old)
        _link(path, old)
    elif change in ("folder", "root"):
        parent = path.parent if change == "folder" else root
        parent.rename(old)
        parent.mkdir()
        # Restore the original child to the same spelling under a new parent.
        child = parent / (path.name if change == "folder" else ".claude")
        (old / child.name).rename(child)
    else:
        path.unlink()
    before = path.read_bytes() if path.exists() else None
    with pytest.raises(REFUSED):
        receipt.toggle()
    if before is None:
        assert not path.exists()
    else:
        assert path.read_bytes() == before
    if change == "symlink":
        assert path.is_symlink() and old.read_bytes() == CONTENT


def test_fsync_failure_leaves_no_partial_file(root, monkeypatch):
    def fail(_):
        raise OSError("no space")

    monkeypatch.setattr(os, "fsync", fail)
    with pytest.raises(OSError):
        new_file.create(new_file.capture(root, "AGENTS.md"), CONTENT)
    assert not list(root.iterdir())


@pytest.mark.parametrize("sibling", [False, True])
def test_concurrent_publication_never_replaces_an_existing_entry(root, monkeypatch, sibling):
    guard = new_file.capture(root, "AGENTS.md", sibling_suffix=rules.SUFFIX)
    competitor = root / ("AGENTS.md" + (rules.SUFFIX if sibling else ""))
    move = new_file._move

    def insert_other(source, target, directory):
        if target == guard.path:
            assert source.read_bytes() == CONTENT and not target.exists()
            competitor.write_bytes(b"other")
        move(source, target, directory)

    monkeypatch.setattr(new_file, "_move", insert_other)
    with pytest.raises(REFUSED):
        new_file.create(guard, CONTENT)
    assert list(root.iterdir()) == [competitor] and competitor.read_bytes() == b"other"


def test_replacement_at_last_undo_step_is_restored_not_unlinked(root, monkeypatch):
    receipt = new_file.create(new_file.capture(root, "AGENTS.md"), CONTENT)
    move = new_file._move
    previous = root / "saved"

    def move_other(source, target, directory):
        if source == receipt.path:
            source.rename(previous)
            source.write_bytes(b"other")
        move(source, target, directory)

    monkeypatch.setattr(new_file, "_move", move_other)
    with pytest.raises(REFUSED):
        receipt.toggle()
    assert receipt.path.read_bytes() == b"other" and previous.read_bytes() == CONTENT
    assert set(root.iterdir()) == {previous, receipt.path}


@pytest.mark.skipif(os.name != "posix", reason="POSIX descriptor pinning")
def test_parent_swap_during_staging_does_not_redirect_a_write(root, monkeypatch):
    path = root / SOURCE
    path.parent.mkdir(parents=True)
    guard = new_file.capture(root, SOURCE)
    moved = root.parent / "moved"
    external = root.parent / "external"
    external.mkdir()
    sync = os.fsync

    def swap(fd):
        sync(fd)
        path.parent.rename(moved)
        _link(path.parent, external)

    monkeypatch.setattr(os, "fsync", swap)
    with pytest.raises(REFUSED):
        new_file.create(guard, CONTENT)
    assert not list(external.iterdir()) and not list(moved.iterdir())
