"""Reversible file-name switches for instruction files in one project."""

import ctypes
import os
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

from .scanner import _is_link, has_link


SUFFIX = ".ai-tweaker-off"
FILES = {
    ".": {
        "AGENTS.md": "Shared",
        "AGENTS.override.md": "Codex",
        "CLAUDE.md": "Claude Code",
        "CLAUDE.local.md": "Claude Code",
        "GEMINI.md": "Gemini CLI",
        "QWEN.md": "Qwen Code",
        ".cursorrules": "Cursor",
    },
    ".claude": {"CLAUDE.md": "Claude Code"},
    ".github": {"copilot-instructions.md": "GitHub Copilot"},
}
RULE_DIRS = {
    ".claude/rules": (".md", "Claude Code"),
    ".cursor/rules": (".mdc", "Cursor"),
    ".github/instructions": (".instructions.md", "GitHub Copilot"),
}


def _agent(folder, name):
    if folder in FILES:
        return FILES[folder].get(name)
    if folder in RULE_DIRS:
        suffix, agent = RULE_DIRS[folder]
        if name.endswith(suffix) and not name.startswith(".") and name.isprintable():
            return agent
    return None


def _snapshot(info):
    if _is_link(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Only regular, unlinked rule files can be changed.")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _rename_exclusive(source, target, snapshot):
    # Windows rename already fails on an occupied destination. POSIX rename
    # overwrites by default, even if a separate existence check just passed.
    if sys.platform == "win32":
        if _snapshot(source.lstat()) != snapshot:
            raise ValueError("Rule changed. Inspect the project again.")
        source.rename(target)
        return

    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin":
        rename, flags = libc.renameatx_np, 4  # RENAME_EXCL
    else:
        rename, flags = getattr(libc, "renameat2", None), 1  # Linux RENAME_NOREPLACE
        if rename is None:
            raise OSError("This system does not support safe rule renames.")

    # Check and rename relative to the same directory, even if it is moved.
    fd = os.open(source.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if _snapshot(os.stat(source.name, dir_fd=fd, follow_symlinks=False)) != snapshot:
            raise ValueError("Rule changed. Inspect the project again.")
        if rename(fd, os.fsencode(source.name), fd, os.fsencode(target.name), flags):
            raise OSError(ctypes.get_errno(), "Cannot rename the rule without overwriting another file.")
    finally:
        os.close(fd)


@dataclass(frozen=True)
class Rule:
    name: str
    source: str
    agent: str
    enabled: bool
    _root: Path
    _snapshot: tuple

    def toggle(self) -> "Rule":
        """Rename this rule and capture the resulting file for an optional undo."""
        relative = Path(self.source)
        expected = self.name if self.enabled else self.name + SUFFIX
        if (relative.is_absolute() or relative.name != expected
                or _agent(relative.parent.as_posix(), self.name) != self.agent):
            raise ValueError("Unrecognized rule. Inspect the project again.")
        source = self._root / relative
        if has_link(source.parent, Path(self._root.anchor)):
            raise ValueError("The rule folder is no longer safe. Inspect the project again.")
        target = source.with_name(self.name + SUFFIX if self.enabled else self.name)
        _rename_exclusive(source, target, self._snapshot)
        snapshot = _snapshot(target.lstat())
        # A rename may change ctime. The underlying file must still be ours.
        if snapshot[:-1] != self._snapshot[:-1]:
            raise ValueError("Rule changed during the rename. Inspect the project again.")
        return Rule(self.name, target.relative_to(self._root).as_posix(), self.agent,
                    not self.enabled, self._root, snapshot)


def discover(root: Path) -> tuple[list[Rule], list[str]]:
    """Return only names and switches. Never open or parse instruction contents."""
    if (not root.is_absolute() or root == Path(root.anchor)
            or has_link(root, Path(root.anchor)) or not root.is_dir()):
        raise ValueError("Choose the original project directory using its full path.")

    rules = []
    warnings = []
    for folder in (*FILES, *RULE_DIRS):
        directory = root / folder
        if has_link(directory, root):
            warnings.append(f"Skipped linked or inaccessible folder {folder}.")
            continue
        try:
            entries = sorted(directory.iterdir())
        except FileNotFoundError:
            continue
        except OSError:
            warnings.append(f"Could not inspect folder {folder}.")
            continue
        for path in entries:
            name = path.name.removesuffix(SUFFIX)
            agent = _agent(folder, name)
            if not agent:
                continue
            enabled = name == path.name
            source = path.relative_to(root).as_posix()
            other = path.with_name(name + SUFFIX if enabled else name)
            if os.path.lexists(other):
                if enabled:
                    warnings.append(f"Both versions of {source} exist. Resolve the name conflict first.")
                continue
            try:
                snapshot = _snapshot(path.lstat())
            except (ValueError, OSError):
                warnings.append(f"Skipped unsafe or inaccessible rule {source}.")
                continue
            rules.append(Rule(name, source, agent, enabled, root, snapshot))
    return rules, warnings
