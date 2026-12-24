"""Only the relay's public hostname belongs in the application."""

import json
import os
import re
import sys
from pathlib import Path


def validate(host):
    if not host:
        return None
    if (not isinstance(host, str) or len(host) > 253
            or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host)):
        raise ValueError("AI_TWEAKER_METRICS_HOST must be a DNS hostname without scheme, credentials or path.")
    return host


def destination():
    try:
        if not getattr(sys, "frozen", False):
            return validate(os.getenv("AI_TWEAKER_METRICS_HOST"))
        # A distributed app only uses the destination selected at build time.
        return validate(json.loads(Path(__file__).with_name("public-metrics.json").read_text(encoding="utf-8")))
    except (OSError, ValueError, RecursionError):
        return None
