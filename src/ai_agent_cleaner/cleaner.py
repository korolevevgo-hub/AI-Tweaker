import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Iterable, List, Tuple

from .models import Finding


class UnsafePathError(ValueError):
    pass


def validate_target(path: Path, home: Path):
    absolute = Path(os.path.abspath(str(path)))
    forbidden = {Path("/"), home, home.parent, Path("/Applications"), home / "Library"}
    if absolute in forbidden:
        raise UnsafePathError("refusing broad target: {}".format(absolute))
    if home / ".Trash" in absolute.parents:
        raise UnsafePathError("target is already in Trash: {}".format(absolute))


def trash_destination(path: Path, trash_root: Path) -> Path:
    relative = str(path).lstrip(os.sep)
    return trash_root / relative


def move_to_trash(findings: Iterable[Finding], home: Path, trash_root: Path = None) -> Tuple[Path, List[Path]]:
    if trash_root is None:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        trash_root = home / ".Trash" / "AI-Agent-Cleaner" / stamp
    moved = []
    for finding in findings:
        validate_target(finding.path, home)
        if not (finding.path.exists() or finding.path.is_symlink()):
            continue
        destination = trash_destination(finding.path, trash_root)
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            raise FileExistsError(str(destination))
        shutil.move(str(finding.path), str(destination))
        moved.append(finding.path)
    return trash_root, moved

