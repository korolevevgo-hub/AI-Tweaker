"""Opt-in product metrics. Only fixed events and local aggregates cross this boundary."""

import http.client
import json
import os
import platform
import queue
import re
import secrets
import sqlite3
import ssl
import stat
import sys
import threading
import time
from contextlib import closing, contextmanager
from datetime import datetime, timezone

from . import __version__, metrics_config
from .diagnostics import failure
from .metrics_counts import inventory_counts
from .scanner import has_link


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _platform():
    os_name = {"darwin": "macos", "linux": "linux", "win32": "windows"}.get(sys.platform, "other")
    arch = {"amd64": "x86_64", "x86_64": "x86_64", "arm64": "arm64", "aarch64": "arm64"}
    return dict(app_version=__version__, os=os_name, arch=arch.get(platform.machine().lower(), "other"))


def _client_id():
    # Two independent random components. Neither is a device identifier or a birth time.
    return ".".join(str(1_000_000_000 + secrets.randbelow(9_000_000_000)) for _ in range(2))


def _deliver(host, event):
    # No SDK, browser tracking, external scripts, redirects or user-provided hosts.
    context = ssl.create_default_context()
    if getattr(sys, "frozen", False):
        # A standalone Mac may have no Python/OpenSSL certificate bundle.
        import certifi
        context.load_verify_locations(cafile=certifi.where())
    with closing(http.client.HTTPSConnection(host, timeout=4, context=context)) as connection:
        data = json.dumps(event).encode("utf-8")
        connection.request("POST", "/v1/events", data, {"Content-Type": "application/json"})
        return connection.getresponse().status == 204


class Metrics:
    def __init__(self, home, *, disabled=False, logs=None):
        self.logs = logs
        self.host = None if disabled else metrics_config.destination()
        self.path = home / ".ai-tweaker" / "metrics.sqlite3"
        self.preview = None
        self._platform = _platform()
        self._pending = queue.Queue(maxsize=32)
        self._worker = None
        self._storage_lock = threading.Lock()
        self._closed = threading.Event()
        self._blocked = False
        self._session = int(time.time())
        # Changing the relay or the scope of consent requires a fresh decision.
        self._recipient = "ga4-v1:" + (self.host or "")

    @contextmanager
    def _storage(self, *, create=False, timeout=0.2):
        # Queueing a snapshot and checking consent on the sender thread can
        # race immediately after opt-in. Serialize local transactions without
        # holding the lock during delivery or extending the SQLite wait budget.
        deadline = time.monotonic() + timeout
        if not self._storage_lock.acquire(timeout=timeout):
            raise sqlite3.OperationalError("Sharing preference busy.")
        try:
            with self._database(create=create, timeout=max(0, deadline - time.monotonic())) as db:
                yield db
        finally:
            self._storage_lock.release()

    @contextmanager
    def _database(self, *, create, timeout):
        # SQLite serializes daily reservations and consent across concurrent launches.
        # No directory, ID or database is created before a user makes a choice.
        folder = self.path.parent
        if has_link(self.path, self.path.parents[1]):
            raise ValueError("Unsafe metrics storage.")
        if create:
            folder.mkdir(mode=0o700, exist_ok=True)
        if not self.path.exists() and not create:
            yield None
            return
        if self.path.exists():
            info = self.path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("Unsafe metrics storage.")
        if os.name == "posix" and (folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o022):
            raise ValueError("Unsafe metrics folder.")
        with closing(sqlite3.connect(self.path, timeout=timeout)) as db, db:
            db.execute("PRAGMA trusted_schema = OFF")
            db.execute("BEGIN IMMEDIATE")
            if create:
                db.execute("CREATE TABLE IF NOT EXISTS consent (recipient TEXT PRIMARY KEY, installation TEXT, last_sent TEXT)")
                db.execute("CREATE TABLE IF NOT EXISTS daily (slot TEXT PRIMARY KEY, day TEXT)")
            yield db

    def _choice(self, db):
        if db is not None and not self._blocked:
            row = db.execute("SELECT installation, last_sent FROM consent WHERE recipient=?",
                             (self._recipient,)).fetchone()
            if row and row[0] is not None and (not isinstance(row[0], str)
                    or not re.fullmatch(r"[1-9][0-9]{9}\.[1-9][0-9]{9}", row[0])):
                return None
            if row and row[1] is not None and (not isinstance(row[1], str)
                    or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\+00:00", row[1])):
                return None
            return row
        return None

    def settings(self, enabled=None):
        """Return the preference and current preview without exposing IDs to the webview."""
        status = dict(available=bool(self.host), enabled=False, decided=False,
                      destination=self.host, preview=self.preview, last_sent=None)
        if not self.host:
            if enabled:
                raise ValueError("No metrics destination is configured.")
            return status
        if self._blocked and enabled is None:
            enabled = False  # Retry a failed opt-out before reporting that sharing is off.
        if enabled is False:
            self._blocked = True  # Stop this session even if saving the preference fails.
        try:
            with self._storage(create=enabled is not None) as db:
                row = self._choice(db)
                if enabled is not None and (not row or bool(row[0]) != enabled):
                    db.execute("DELETE FROM consent")
                    db.execute("DELETE FROM daily")
                    installation = _client_id() if enabled else None
                    db.execute("INSERT INTO consent VALUES (?, ?, NULL)", (self._recipient, installation))
                    row = (installation, None)
        except (sqlite3.Error, OSError, ValueError):
            raise ValueError("Could not access the local sharing preference.") from None
        if enabled is not None:
            self._blocked = False
        if row:
            status.update(decided=True, enabled=bool(row[0]), last_sent=row[1])
            if row[0]:
                self._record("app_active", {}, "activity")
                if enabled is True and self.preview:
                    self._snapshot()
        return status

    def inspected(self, result):
        counts = inventory_counts(result)
        self.preview = dict(self._platform, **counts) if counts else None
        if self.preview:
            self._snapshot()

    def _snapshot(self):
        self._record("inventory_snapshot", self.preview, self.preview["scope"])

    def changed(self, scope, kind, undo):
        if scope in ("personal", "project") and kind in ("mcp", "extensions", "rules"):
            self._record("setting_undone" if undo else "setting_changed", dict(scope=scope, kind=kind))

    def cleaned(self, moved, size):
        self._record("cleanup_completed", dict(items_moved=moved, estimated_mib=size // (1024 * 1024)))

    def failed(self, reason):
        if reason in ("inspection", "conflict", "cleanup"):
            self._record("operation_failed", dict(reason=reason))

    def _record(self, name, properties, slot=None):
        if not self.host or self._blocked or self._closed.is_set():
            return
        try:
            with self._storage(timeout=0.04) as db:
                row = self._choice(db)
                if not row or not row[0]:
                    return
                if slot:
                    day = _now()[:10]
                    if db.execute("SELECT 1 FROM daily WHERE slot=? AND day=?", (slot, day)).fetchone():
                        return
                    db.execute("INSERT OR REPLACE INTO daily VALUES (?, ?)", (slot, day))
            event = dict(event=name, params={**self._platform, **properties},
                         session_id=self._session, client_id=row[0])
            if not self._worker or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._send, daemon=True, name="metrics")
                self._worker.start()
            self._pending.put_nowait(event)
        except (sqlite3.Error, OSError, ValueError, queue.Full, RuntimeError) as exc:
            # Metrics never block an edit, queue on disk, or retry a dropped report.
            failure(self.logs, "metrics_queue", exc, event="metrics.failed")
            return

    def _send(self):
        while not self._closed.is_set():
            event = self._pending.get()
            try:
                if event is None or self._closed.is_set():
                    return
                with self._storage() as db:
                    row = self._choice(db)
                if not row or row[0] != event["client_id"] or self._blocked or self._closed.is_set():
                    continue
                if _deliver(self.host, event):
                    with self._storage() as db:
                        if db is not None:
                            db.execute("UPDATE consent SET last_sent=? WHERE installation=?",
                                       (_now(), row[0]))
                elif self.logs is not None:
                    self.logs.record("errors", "metrics.failed", operation="delivery", reason="rejected")
            except (OSError, sqlite3.Error, ValueError, ImportError, http.client.HTTPException) as exc:
                failure(self.logs, "delivery", exc, event="metrics.failed")
            finally:
                self._pending.task_done()

    def close(self):
        self._closed.set()
        try:
            self._pending.put_nowait(None)
        except queue.Full:
            pass
