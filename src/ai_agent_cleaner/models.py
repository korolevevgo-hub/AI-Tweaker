from dataclasses import dataclass
from pathlib import Path
from typing import Tuple


@dataclass(frozen=True)
class Agent:
    id: str
    name: str
    paths: Tuple[str, ...]
    globs: Tuple[str, ...]
    commands: Tuple[str, ...]
    project_markers: Tuple[str, ...]


@dataclass(frozen=True)
class Finding:
    agent_id: str
    agent_name: str
    path: Path
    category: str
    size: int

    def as_dict(self):
        return {
            "agent_id": self.agent_id,
            "agent_name": self.agent_name,
            "path": str(self.path),
            "category": self.category,
            "size": self.size,
        }

