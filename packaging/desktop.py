"""Windowed entry point for the packaged app."""

from importlib import import_module
import os
from pathlib import Path
import sys
import threading
import time

import webview

from ai_agent_cleaner.server import create_server


def check_window(window, ready):
    """Wait for the real UI to populate from the API, without running a scan."""
    try:
        # Trash backends are otherwise loaded only after user confirmation.
        if sys.platform == "win32":
            import_module("send2trash.win.IFileOperationProgressSink")
            import_module("win32com.server.exception")
        elif sys.platform == "linux":
            import_module("send2trash")
        if not window.events.loaded.wait(30):
            return
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if window.run_js(
                "Boolean(document.querySelector('#scan:enabled') && document.querySelector('#agents button'))"
            ):
                ready.set()
                return
            time.sleep(0.1)
    finally:
        window.destroy()


def main():
    if sys.platform == "darwin":
        # Finder starts apps with a shorter PATH than a login shell.
        tools = [str(Path.home() / ".local/bin"), "/opt/homebrew/bin", "/usr/local/bin"]
        os.environ["PATH"] = os.pathsep.join([os.environ.get("PATH", os.defpath), *tools])

    smoke_test = "--smoke-test" in sys.argv
    ready = threading.Event()
    webview.settings["ALLOW_FILE_URLS"] = False
    with create_server(port=0) as server:
        host, port = server.server_address
        window = webview.create_window(
            "AI Agent Cleaner",
            f"http://{host}:{port}/",
            width=1080,
            height=790,
            min_size=(720, 500),
            background_color="#0A0D10",
            text_select=True,
        )
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            options = {}
            if sys.platform == "linux":
                options["gui"] = "qt"
                options["icon"] = str(Path(__file__).with_name("icon.png"))
            if smoke_test:
                options.update(func=check_window, args=(window, ready))
            webview.start(**options)
        finally:
            server.shutdown()
            worker.join()
    if smoke_test and not ready.is_set():
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
