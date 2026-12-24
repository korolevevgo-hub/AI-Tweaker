"""Local diagnostics. Never forward a message, traceback, request or file name."""

import logging
import os
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

from .local_logs import LocalLogs


def failure(logs, operation, exc, *, event="request.failed", **details):
    """Provide a useful source location without dumping frame locals or exception text."""
    if logs is None:
        return
    error = type(exc)
    if error.__module__ in {"builtins", "json.decoder", "sqlite3", "ai_agent_cleaner.workspace",
                            "ai_agent_cleaner.cleaner", "subprocess", "ssl", "http.client"}:
        details["error"] = error.__name__
    else:
        details["error"] = "Exception"
    if isinstance(exc, OSError) and isinstance(exc.errno, int):
        details["errno"] = exc.errno
    trace = exc.__traceback__
    while trace:
        module = trace.tb_frame.f_globals.get("__name__", "")
        if module.startswith("ai_agent_cleaner.") or module == "__main__":
            details.update(component=module.rsplit(".", 1)[-1], line=trace.tb_lineno)
        trace = trace.tb_next
    logs.record("errors", event, operation=operation, **details)


@contextmanager
def logged_run(home, *, portable=True):
    """Capture startup, window and worker failures only for the lifetime of the app."""
    executable = Path(sys.executable) if portable and getattr(sys, "frozen", False) else None
    logs = LocalLogs(home, executable=executable)
    previous = threading.excepthook

    def worker_error(args):
        if isinstance(args.exc_value, Exception):
            failure(logs, "worker", args.exc_value, event="app.failed")
        previous(args)

    class WindowErrors(logging.Handler):
        def emit(self, record):
            if record.exc_info and isinstance(record.exc_info[1], Exception):
                failure(logs, "webview", record.exc_info[1], event="app.failed")
            else:
                logs.record("errors", "app.failed", operation="webview", code=record.levelno)

    handler = WindowErrors(level=logging.ERROR)
    logger = logging.getLogger("pywebview")
    logger.addHandler(handler)
    threading.excepthook = worker_error
    try:
        yield logs
    except Exception as exc:
        failure(logs, "application", exc, event="app.failed")
        raise
    finally:
        threading.excepthook = previous
        logger.removeHandler(handler)


def reveal_logs(logs):
    """Open only the validated log directory, never a path from the browser."""
    folder = logs.validated_directory()
    if folder is None:
        raise ValueError("The log directory is unavailable.")
    try:
        if sys.platform == "win32":
            os.startfile(str(folder))
        elif sys.platform == "darwin":
            subprocess.run(["/usr/bin/open", str(folder)], check=True, timeout=5,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif sys.platform.startswith("linux"):
            from .system_permissions import open_linux
            open_linux(("/usr/bin/xdg-open", str(folder)))
        else:
            raise OSError
    except (OSError, subprocess.SubprocessError, NotImplementedError):
        raise ValueError("Could not open the folder. Use the path shown in Activity.") from None
    return {"opened": True}
