"""Fixed launch-test exit codes, also usable by windowed builds without stderr."""

import json
from enum import IntEnum


class Check(IntEnum):
    STARTUP = 10
    LANGUAGE = 11
    FEEDBACK = 12
    USAGE = 13
    PROJECT = 14
    ADD = 15
    PROFILE = 16
    TRANSFER = 17
    DOCTOR = 18
    PRIVACY = 19
    SWITCHES = 20
    AUDIT = 21
    PERMISSIONS = 22
    ACTIVITY = 23
    HISTORY = 24
    RESTORE = 25
    ABOUT = 26
    UNKNOWN_EVENT = 40
    CLIENT_ERROR = 41
    CLIENT_REJECTION = 42
    WEBVIEW_ERROR = 43
    WORKER_ERROR = 44
    HTTP_DISCONNECT = 45
    HTTP_ERROR = 46
    REQUEST_ERROR = 47
    WORKSPACE_INCOMPLETE = 48
    AUDIT_INCOMPLETE = 49
    PERMISSIONS_UNREADABLE = 50
    HISTORY_ERROR = 51


def first_error(path):
    """Never print log content, paths, detailed messages or traceback values in CI."""
    with path.open("rb") as stream:
        line = stream.readline(4096)
    if not line:
        return None
    try:
        row = json.loads(line)
    except (ValueError, RecursionError):
        return Check.UNKNOWN_EVENT
    if not isinstance(row, dict):
        return Check.UNKNOWN_EVENT
    event, operation = row.get("event"), row.get("operation")
    if event == "client.error":
        return Check.CLIENT_REJECTION if row.get("kind") == "rejection" else Check.CLIENT_ERROR
    if event == "app.failed":
        return Check.WEBVIEW_ERROR if operation == "webview" else Check.WORKER_ERROR
    if event == "request.failed":
        if operation in ("http", "response"):
            if row.get("error") in ("BrokenPipeError", "ConnectionResetError", "ConnectionAbortedError"):
                return Check.HTTP_DISCONNECT
            return Check.HTTP_ERROR
        return Check.REQUEST_ERROR
    if event == "workspace.incomplete":
        return Check.WORKSPACE_INCOMPLETE
    if event == "audit.incomplete":
        return Check.AUDIT_INCOMPLETE
    if event == "permissions.unreadable":
        return Check.PERMISSIONS_UNREADABLE
    if event in ("recovery.unavailable", "recovery.save_failed"):
        return Check.HISTORY_ERROR
    return Check.UNKNOWN_EVENT
