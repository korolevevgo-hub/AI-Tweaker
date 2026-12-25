"""Package an optional relay hostname. No Analytics credentials enter the build."""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ai_agent_cleaner.metrics_config import validate


if __name__ == "__main__":
    host = validate(os.getenv("AI_TWEAKER_METRICS_HOST"))
    output = ROOT / "build" / "public-metrics.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(host), encoding="utf-8")
    print("Optional metrics relay:", host or "disabled")
