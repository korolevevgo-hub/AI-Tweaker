"""Check stable releases at startup or on demand. Delegate downloads to the system browser."""

import http.client
import json
import re
import ssl
import sys
import threading
import time
import webbrowser
from contextlib import closing

from . import __version__, update_preference
from .release_assets import REPO as _REPO, SITE as _SITE, select_package

_DESTINATIONS = {
    "releases": _SITE + "/releases",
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
        release = json.loads(raw)
        result = _compare(release, __version__)
        # Offer the current build for reinstallation, never a silent downgrade.
        if result["available"] or result["latest"] == "v" + __version__:
            package = select_package(release)
            if package:
                result["package"] = package
        return result


def _public(result):
    if not result or "package" not in result:
        return result
    package = result["package"]
    return dict(result, package={k: package[k] for k in ("name", "size", "platform", "sha256")})


def _open(url):
    try:
        return {"opened": bool(webbrowser.open(url, new=2))}
    except (OSError, webbrowser.Error):
        return {"opened": False}


class Updates:
    def __init__(self, home=None):
        self._home = home
        self._lock = threading.Lock()
        self._settings_lock = threading.Lock()
        self._started = False
        self._cached = None
        self._expires = 0

    def _check(self):
        # Caller holds only the update lock, never the workspace lock.
        if self._cached is None or self._expires <= time.monotonic():
            try:
                self._cached = _latest()
            except (OSError, http.client.HTTPException, ValueError, RecursionError):
                self._cached = None
                return {"unavailable": True}
            self._expires = time.monotonic() + 60
        return _public(self._cached)

    def dispatch(self, payload):
        if payload == {"action": "check"}:
            with self._lock:
                return self._check()
        if payload == {"action": "settings"} and self._home is not None:
            with self._settings_lock:
                return {"enabled": update_preference.preference(self._home)}
        if payload == {"action": "startup"} and self._home is not None:
            # One automatic attempt per app launch, even with multiple browser tabs.
            # Keep the preference writable while the network request is in flight.
            with self._lock:
                with self._settings_lock:
                    if not update_preference.preference(self._home):
                        return {}
                if self._started:
                    return _public(self._cached) or {"unavailable": True}
                self._started = True
                return self._check()
        if (payload.keys() == {"action", "enabled"} and payload["action"] == "configure"
                and type(payload["enabled"]) is bool and self._home is not None):
            with self._settings_lock:
                enabled = update_preference.preference(self._home, payload["enabled"])
                return {"enabled": enabled}
        if payload.get("action") == "open" and isinstance(payload.get("target"), str):
            target = payload["target"]
            if payload.keys() == {"action", "target"} and target in _DESTINATIONS:
                return _open(_DESTINATIONS[target])
            if (payload.keys() == {"action", "target", "version"} and target in ("download", "checksum")
                    and isinstance(payload["version"], str)):
                # Bind the click to the exact immutable release shown in the UI.
                # A different tab may have checked again since the card was drawn.
                with self._lock:
                    snapshot = self._cached
                    if not snapshot or "package" not in snapshot or snapshot["latest"] != payload["version"]:
                        return {"opened": False, "stale": True}
                    url = snapshot["package"]["url" if target == "download" else "checksum_url"]
                return _open(url)
        raise ValueError("Unsupported update action.")
