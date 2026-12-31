from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple


@dataclass(frozen=True)
class Agent:
    id: str
    name: str
    paths: Tuple[str, ...]
    globs: Tuple[str, ...]
    commands: Tuple[str, ...]
    project_markers: Tuple[str, ...]
    cache_paths: Tuple[str, ...] = ()
    log_paths: Tuple[str, ...] = ()
    excluded_paths: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Finding:
    agent_id: str
    agent_name: str
    path: Path
    category: str
    size: int
    cleanable: bool = False
    snapshot: Optional[str] = None
    size_complete: bool = True

    def as_dict(self):
        return {
            "agent_id": self.agent_id,
            "agent_name": self.agent_name,
            "path": str(self.path),
            "category": self.category,
            "size": self.size,
            "cleanable": self.cleanable,
            "size_complete": self.size_complete,
        }

