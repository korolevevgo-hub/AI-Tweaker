import glob
import os
import shutil
from pathlib import Path
from typing import Iterable, List, Sequence, Set

from .models import Agent, Finding


PRUNE_NAMES = {".git", "node_modules", "target", "build", ".Trash"}


def path_size(path: Path) -> int:
    try:
        if path.is_symlink() or path.is_file():
            return path.lstat().st_size
        total = 0
        for root, dirs, files in os.walk(str(path), followlinks=False):
            dirs[:] = [name for name in dirs if name not in PRUNE_NAMES]
            for name in files:
                candidate = Path(root) / name
                try:
                    total += candidate.lstat().st_size
                except OSError:
                    pass
        return total
    except OSError:
        return 0


def _expand(raw: str, home: Path) -> Path:
    if raw == "~":
        return home
    if raw.startswith("~/"):
        return home / raw[2:]
    return Path(raw)


def _add(findings: List[Finding], seen: Set[Path], agent: Agent, path: Path, category: str):
    absolute = Path(os.path.abspath(str(path)))
    if absolute in seen or not (absolute.exists() or absolute.is_symlink()):
        return
    seen.add(absolute)
    findings.append(Finding(agent.id, agent.name, absolute, category, path_size(absolute)))


def scan_agent(agent: Agent, home: Path, project_roots: Sequence[Path], include_projects: bool) -> List[Finding]:
    findings = []
    seen = set()
    for raw in agent.paths:
        _add(findings, seen, agent, _expand(raw, home), "data")
    for raw in agent.globs:
        pattern = str(_expand(raw, home))
        for match in glob.glob(pattern):
            _add(findings, seen, agent, Path(match), "data")
    for command in agent.commands:
        resolved = shutil.which(command)
        if resolved:
            _add(findings, seen, agent, Path(resolved), "executable")
    if include_projects:
        for root in project_roots:
            if not root.is_dir():
                continue
            for current, dirs, files in os.walk(str(root), followlinks=False):
                dirs[:] = [name for name in dirs if name not in PRUNE_NAMES]
                base = Path(current)
                names = set(dirs) | set(files)
                for marker in agent.project_markers:
                    parts = Path(marker).parts
                    if len(parts) == 1 and parts[0] in names:
                        _add(findings, seen, agent, base / parts[0], "project")
                    elif len(parts) > 1:
                        _add(findings, seen, agent, base.joinpath(*parts), "project")
    return _remove_children(findings)


def _remove_children(findings: Iterable[Finding]) -> List[Finding]:
    items = sorted(findings, key=lambda item: (len(item.path.parts), str(item.path)))
    result = []
    for item in items:
        if any(parent.path == item.path or parent.path in item.path.parents for parent in result):
            continue
        result.append(item)
    return result


def scan(agents: Iterable[Agent], home: Path, project_roots: Sequence[Path], include_projects: bool) -> List[Finding]:
    findings = []
    for agent in agents:
        findings.extend(scan_agent(agent, home, project_roots, include_projects))
    return sorted(findings, key=lambda item: (item.agent_id, item.category, str(item.path)))

