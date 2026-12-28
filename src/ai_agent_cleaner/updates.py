"""User-initiated release checks. Never download, extract or run an update."""

import http.client
import json
import re
import ssl
import sys
import threading
import time
import webbrowser
from contextlib import closing

from . import __version__

_REPO = "korolevevgo-hub/AI-Tweaker"
_SITE = "https://github.com/" + _REPO
_DESTINATIONS = {
    "releases": _SITE + "/releases",
    "download": _SITE + "/releases/latest",
    "license": _SITE + "/blob/main/LICENSE",
    "support": _SITE + "/issues",
}
_NUMBER = r"(0|[1-9][0-9]{0,8})"
_VERSION = r"\.".join([_NUMBER] * 3)
_LIMIT = 256 * 1024


def _compare(release, installed):
    if (not isinstance(release, dict) or release.get("draft") is not False
            or release.get("prerelease") is not False or not isinstance(release.get("tag_name"), str)):
        raise ValueError("Invalid release.")
    tag = release["tag_name"]
    latest = re.fullmatch("v" + _VERSION, tag)
    current = re.fullmatch(_VERSION + r"(rc[1-9][0-9]*)?", installed)
    if (not latest or not current or release.get("html_url") != _SITE + "/releases/tag/" + tag):
        raise ValueError("Invalid release version.")
    target = tuple(map(int, latest.groups()))
    local = tuple(map(int, current.groups()[:3]))
    newer = target > local or (target == local and current[4] is not None)
    return {"latest": tag, "available": newer}


def _latest():
    context = ssl.create_default_context()
    if getattr(sys, "frozen", False):
        import certifi
        context.load_verify_locations(cafile=certifi.where())
    # No ambient cookies, API credentials, redirect handling or machine identifiers.
    with closing(http.client.HTTPSConnection("api.github.com", context=context, timeout=5)) as connection:
        connection.request("GET", f"/repos/{_REPO}/releases/latest", headers={
            "Accept": "application/vnd.github+json", "User-Agent": "AI-Tweaker-update-check",
        })
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Release service unavailable.")
        raw = response.read(_LIMIT + 1)
        if len(raw) > _LIMIT:
            raise ValueError("Excessive response size.")
        return _compare(json.loads(raw), __version__)


class Updates:
    def __init__(self):
        self._lock = threading.Lock()
        self._cached = None
        self._expires = 0

    def dispatch(self, payload):
        if payload == {"action": "check"}:
            # Keep the filesystem lock free during network I/O. Concurrent clicks
            # share a successful result briefly, never cache a failed check.
            with self._lock:
                if self._cached is not None and self._expires > time.monotonic():
                    return self._cached
                try:
                    self._cached = _latest()
                except (OSError, http.client.HTTPException, ValueError, RecursionError):
                    return {"unavailable": True}
                self._expires = time.monotonic() + 60
                return self._cached
        if (payload.keys() == {"action", "target"} and payload["action"] == "open"
                and isinstance(payload["target"], str) and payload["target"] in _DESTINATIONS):
            try:
                return {"opened": bool(webbrowser.open(_DESTINATIONS[payload["target"]], new=2))}
            except (OSError, webbrowser.Error):
                return {"opened": False}
        raise ValueError("Unsupported update action.")
