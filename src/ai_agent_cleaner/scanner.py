import glob
import hashlib
import ntpath
import os
import shutil
import stat
import string
import time
from pathlib import Path, PureWindowsPath
from typing import Iterable, List, Optional, Sequence, Tuple

from .catalog import load_catalog
from .models import Agent, Finding


PRUNE_NAMES = {".git", "node_modules", "target", "build", ".Trash"}
SHARED_PROJECT_MARKERS = {"AGENTS.md", "GEMINI.md", ".agents", ".agent", "_agents", "_agent"}
PROTECTED_NAMES = {
    ".git", ".hg", ".svn", ".env", ".ssh", ".codex", ".claude", ".cursor",
    "claude.md", "auth.json", "credentials.json", ".credentials.json",
    "config.toml", "settings.json", "history.jsonl", "sessions", "archived_sessions",
    "worktrees", "projects", "skills", "session-state", "file-history", "plugins",
    ".gemini", ".vscode", ".github", ".mcp.json", "mcp.json", "settings.local.json",
    "agents.override.md", "claude.local.md", "qwen.md", ".cursorrules",
    "copilot-instructions.md", "mcp_config.json", "hooks.json", "config.json",
    "last_conversations.json", "conversations", "brain", "cookies", "login data", "web data",
} | {name.casefold() for name in SHARED_PROJECT_MARKERS}
SYSTEM_FOLDERS = {
    "$APPDATA": "AppData/Roaming",
    "$LOCALAPPDATA": "AppData/Local",
    "$XDG_CACHE_HOME": ".cache",
    "$XDG_CONFIG_HOME": ".config",
}
SHARED = Agent("shared", "Shared project instructions", (), (), (), ())
_INVALID_PROJECT = "Choose an existing project folder using its full path."


def _expand(raw: str, home: Path) -> Path:
    prefix, _, suffix = raw.partition("/")
    if prefix == "~":
        return home / suffix
    if prefix in SYSTEM_FOLDERS:
        root = home / SYSTEM_FOLDERS[prefix]
        if home == Path.home():
            configured = Path(os.environ.get(prefix[1:], ""))
            if configured.is_absolute():
                root = configured
        return root / suffix
    return Path(raw)


def _is_link(info: os.stat_result) -> bool:
    # Windows junctions and other reparse points are not necessarily symlinks.
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _inspect_components(path: Path, home: Path) -> Tuple[bool, Optional[os.stat_result]]:
    """Return whether the path is unsafe and the last no-follow metadata, if present."""
    if not path.is_relative_to(home) or ".." in path.parts:
        return True, None
    current = home
    try:
        info = current.lstat()
        if _is_link(info):
            return True, None
        for part in path.relative_to(home).parts:
            current = current / part
            info = current.lstat()
            if _is_link(info):
                return True, None
    except FileNotFoundError:
        return False, None
    except OSError:
        return True, None
    return False, info


def has_link(path: Path, home: Path) -> bool:
    """Check each component without resolving or following the link target."""
    return _inspect_components(path, home)[0]


def _drive_type(root: str) -> int:
    import ctypes

    return ctypes.windll.kernel32.GetDriveTypeW(root)


def windows_reserved(value: str) -> bool:
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(value)
    return PureWindowsPath(value).is_reserved()  # Python 3.9–3.12


def _windows_volume(path: PureWindowsPath) -> str:
    # Only query an OS drive letter. Never probe a supplied share or device.
    if not path.is_absolute() or len(path.parts) < 2:
        raise ValueError(_INVALID_PROJECT)
    for part in path.parts[1:]:
        if (part.endswith((" ", ".")) or any(c in part for c in ':*?"<>|')
                or windows_reserved(part)):
            raise ValueError(_INVALID_PROJECT)
    for letter in string.ascii_uppercase:
        if path.drive.upper() == letter + ":":
            root = letter + ":\\"
            if _drive_type(root) in (2, 3):  # DRIVE_REMOVABLE, DRIVE_FIXED
                return root
            break
    raise ValueError(_INVALID_PROJECT)


def project_directory(value: str, home: Optional[Path] = None) -> Path:
    """Validate a local scan root without resolving a link or changing volume."""
    if not isinstance(value, str) or any(ord(char) < 32 for char in value):
        raise ValueError(_INVALID_PROJECT)
    value = value.strip()
    if value.startswith(("//", "\\\\")):
        raise ValueError(_INVALID_PROJECT)
    if home is not None and (value == "~" or value.startswith("~/") or
                             (os.name == "nt" and value.startswith("~\\"))):
        value = str(home) + value[1:]
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError(_INVALID_PROJECT)
    volume = _windows_volume(path) if os.name == "nt" else "/"
    # Perform lexical normalization only after rejecting parent components.
    # Projects can live outside the user's home, but never at a volume root.
    normalized = os.path.abspath(value)
    if os.path.commonpath([volume, normalized]) != volume or Path(normalized) == Path(volume):
        raise ValueError(_INVALID_PROJECT)
    folder = Path(normalized)
    unsafe, info = _inspect_components(folder, Path(volume))
    if unsafe:
        raise ValueError("Enter the original project folder instead of a link or junction.")
    # Use the same no-follow result that passed the link check. A separate
    # is_dir() could follow a replacement link between the two system calls.
    if info is None or not stat.S_ISDIR(info.st_mode):
        raise ValueError(_INVALID_PROJECT)
    return folder


def is_cleanup_path(finding: Finding, home: Path) -> bool:
    """Only explicit cache and log rules in the bundled catalog grant permission."""
    agent = load_catalog().get(finding.agent_id)
    if not agent or finding.category not in ("cache", "logs"):
        return False
    paths = agent.cache_paths if finding.category == "cache" else agent.log_paths
    return any(finding.path == _expand(raw, home) for raw in paths)


def _identity(path: Path, info: os.stat_result):
    # On a case-insensitive volume a catalog's "logs" may be listed as "Logs".
    return (info.st_dev, info.st_ino) if info.st_ino else path


def _excluded_children(agent: Agent, path: Path, home: Path):
    # A nested profile belongs to its own agent even when only the parent
    # is selected. Never use a recursive name filter below the shared root.
    return {child.name.casefold(): child for raw in agent.excluded_paths
            if (child := _expand(raw, home)).parent == path}


def _belongs_to_other_agent(child: Path, excluded) -> bool:
    expected = excluded.get(child.name.casefold())
    if expected is None:
        return False
    if expected == child:
        return True
    # On a case-sensitive filesystem "Config" can coexist with "config".
    try:
        return os.path.samestat(child.lstat(), expected.lstat())
    except FileNotFoundError:
        return False


def has_profile_data(agent: Agent, path: Path, home: Path, info: os.stat_result) -> bool:
    """Do not infer Gemini CLI usage from Antigravity's parent folder alone."""
    excluded = _excluded_children(agent, path, home)
    if not excluded or not stat.S_ISDIR(info.st_mode) or _is_link(info):
        return True
    try:
        return any(not _belongs_to_other_agent(child, excluded) for child in path.iterdir())
    except OSError:
        # Keep the row so the full measurement can report incomplete access.
        return True


def _measure(path: Path, excluded=(), check_cleanup=False, excluded_children=()) -> Tuple[int, bool, Optional[str]]:
    """Count logical bytes once, optionally fingerprinting names and metadata."""
    total = 0
    complete = True
    digest = hashlib.sha256() if check_cleanup else None
    pending = [path]
    while pending:
        current = pending.pop()
        try:
            if excluded_children and current.parent == path and _belongs_to_other_agent(current, excluded_children):
                continue
            info = current.lstat()
            if current != path and _identity(current, info) in excluded:
                # This subtree has a separate row, possibly under another agent.
                # A parent move would implicitly move it regardless of selection.
                digest = None
                continue
            directory = stat.S_ISDIR(info.st_mode)
            linked = _is_link(info)
            if digest is not None:
                if (linked or (current == path and not directory)
                        or not (directory or stat.S_ISREG(info.st_mode))
                        or current.name.casefold() in PROTECTED_NAMES
                        or current.name.casefold().endswith((".ai-tweaker-off", ".mdc", ".instructions.md"))):
                    digest = None
                else:
                    metadata = (info.st_dev, info.st_ino, info.st_mode, info.st_size,
                                info.st_mtime_ns, info.st_ctime_ns)
                    digest.update(os.fsencode(current.name) + b"\0" + repr(metadata).encode())
            if linked or not directory:
                total += info.st_size
                continue
            children = current.iterdir()
            pending.extend(sorted(children) if digest is not None else children)
        except OSError:
            complete = False
            digest = None
    return total, complete, digest.hexdigest() if digest is not None else None


def path_size(path: Path) -> int:
    return _measure(path)[0]


def path_snapshot(path: Path) -> Optional[str]:
    return _measure(path, check_cleanup=True)[2]


def cache_preview(agents: Iterable[Agent], home: Path) -> Optional[int]:
    """Bound the startup check to cache metadata. Only a full scan grants cleanup IDs."""
    deadline = time.monotonic() + 0.35
    pending = [_expand(raw, home) for agent in agents for raw in agent.cache_paths]
    visited = set()
    total = 0
    remaining = 20_000
    while pending:
        path = pending.pop()
        if time.monotonic() >= deadline:
            return None
        if has_link(path, home):
            continue
        try:
            info = path.lstat()
            identity = _identity(path, info)
            if identity in visited or not stat.S_ISDIR(info.st_mode) or _is_link(info):
                continue
            visited.add(identity)
            with os.scandir(path) as entries:
                for entry in entries:
                    remaining -= 1
                    if remaining < 0 or time.monotonic() >= deadline:
                        return None
                    info = entry.stat(follow_symlinks=False)
                    if _is_link(info) or entry.name.casefold() in PROTECTED_NAMES:
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        pending.append(Path(entry.path))
                    elif stat.S_ISREG(info.st_mode):
                        total += info.st_size
        except FileNotFoundError:
            continue
        except OSError:
            return None
    return total


def _project_matches(agents: Sequence[Agent], roots: Sequence[Path]):
    markers = {}
    for agent in agents:
        for marker in agent.project_markers:
            owner = SHARED if marker in SHARED_PROJECT_MARKERS else agent
            markers[Path(marker)] = owner

    for root in dict.fromkeys(roots):
        # Recheck the whole path just before walking, including for direct callers.
        try:
            root = project_directory(str(root))
        except (ValueError, OSError):
            continue
        for current, dirs, files in os.walk(root, followlinks=False):
            base = Path(current)
            dirs[:] = [name for name in dirs if name not in PRUNE_NAMES
                       and not has_link(base / name, base)]
            names = set(dirs) | set(files)
            for marker, owner in markers.items():
                if marker.parts[0] in names:
                    yield owner, base / marker, "project"


def _known_matches(agent: Agent, home: Path):
    for category, paths in (("data", agent.paths), ("cache", agent.cache_paths), ("logs", agent.log_paths)):
        for raw in paths:
            yield agent, _expand(raw, home), category
    for raw in agent.globs:
        pattern = _expand(raw, home)
        if pattern.is_relative_to(home) and has_link(pattern.parent, home):
            continue
        for path in glob.glob(str(pattern)):
            yield agent, Path(path), "data"
    for command in agent.commands:
        resolved = shutil.which(command)
        if resolved:
            yield agent, Path(resolved), "executable"


def scan_agent(agent: Agent, home: Path, project_roots: Sequence[Path], include_projects: bool) -> List[Finding]:
    return scan([agent], home, project_roots, include_projects)


def scan(agents: Iterable[Agent], home: Path, project_roots: Sequence[Path], include_projects: bool) -> List[Finding]:
    agents = list(agents)
    targets = {}

    def add(agent: Agent, path: Path, category: str):
        path = Path(os.path.abspath(path))
        if path.is_relative_to(home) and path != home and has_link(path.parent, home):
            return
        try:
            info = path.lstat()
            if category == "data" and not has_profile_data(agent, path, home, info):
                return
            identity = _identity(path, info)
        except OSError:
            return
        if identity not in targets or category not in ("cache", "logs"):
            targets[identity] = path, agent, category

    for agent in agents:
        for match in _known_matches(agent, home):
            add(*match)
    if include_projects:
        for match in _project_matches(agents, project_roots):
            add(*match)

    findings = []
    for path, agent, category in targets.values():
        eligible = category in ("cache", "logs") and not has_link(path, home)
        children = _excluded_children(agent, path, home) if category == "data" else ()
        size, complete, snapshot = _measure(path, excluded=targets, check_cleanup=eligible,
                                           excluded_children=children)
        findings.append(Finding(agent.id, agent.name, path, category, size,
                                cleanable=snapshot is not None, snapshot=snapshot, size_complete=complete))
    return sorted(findings, key=lambda item: (item.agent_id, item.category, str(item.path)))
