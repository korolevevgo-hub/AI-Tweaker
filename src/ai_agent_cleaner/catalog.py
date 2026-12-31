import json
import sys
from importlib import resources
from pathlib import Path
from typing import Dict, Optional

from .models import Agent


def load_catalog(path: Optional[Path] = None, platform: Optional[str] = None) -> Dict[str, Agent]:
    if path is None:
        text = resources.files("ai_agent_cleaner").joinpath("agents.json").read_text(encoding="utf-8")
    else:
        text = path.read_text(encoding="utf-8")
    raw = json.loads(text)
    result = {}
    for item in raw["agents"]:
        system = item.get(platform or sys.platform, {})

        def values(key):
            return tuple(item.get(key, ())) + tuple(system.get(key, ()))

        profiles = values("electron_profiles")
        caches = tuple(
            f"{profile}/{folder}"
            for profile in profiles
            for folder in ("Cache", "Code Cache", "GPUCache")
        )
        agent = Agent(
            id=item["id"],
            name=item["name"],
            paths=values("paths") + profiles,
            globs=values("globs"),
            commands=values("commands"),
            project_markers=values("project_markers"),
            cache_paths=values("cache_paths") + caches,
            log_paths=values("log_paths") + tuple(f"{profile}/logs" for profile in profiles),
            excluded_paths=values("excluded_paths"),
        )
        if agent.id in result:
            raise ValueError("duplicate agent id: {}".format(agent.id))
        result[agent.id] = agent
    return result

