import json
from importlib import resources
from pathlib import Path
from typing import Dict

from .models import Agent


def load_catalog(path: Path = None) -> Dict[str, Agent]:
    if path is None:
        text = resources.read_text("ai_agent_cleaner", "agents.json")
    else:
        text = path.read_text(encoding="utf-8")
    raw = json.loads(text)
    result = {}
    for item in raw["agents"]:
        agent = Agent(
            id=item["id"],
            name=item["name"],
            paths=tuple(item.get("paths", [])),
            globs=tuple(item.get("globs", [])),
            commands=tuple(item.get("commands", [])),
            project_markers=tuple(item.get("project_markers", [])),
        )
        if agent.id in result:
            raise ValueError("duplicate agent id: {}".format(agent.id))
        result[agent.id] = agent
    return result

