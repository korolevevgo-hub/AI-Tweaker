"""Windowed entry point for the packaged app."""

from contextlib import ExitStack
from importlib import import_module
import json
import os
from pathlib import Path
import ssl
import sys
import tempfile
import threading
import time

from ai_agent_cleaner.diagnostics import logged_run


def check_window(window, ready, test_home):
    """Exercise the packaged client on disposable personal and project files only."""
    import certifi

    def wait(expression):
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            if window.run_js("Boolean(" + expression + ")"):
                return
            time.sleep(0.1)
        raise TimeoutError(expression)

    def click(selector):
        window.run_js(f"document.querySelector({json.dumps(selector)}).click()")

    try:
        ssl.create_default_context(cafile=certifi.where())
        # Trash backends are otherwise loaded only after user confirmation.
        if sys.platform == "win32":
            import_module("send2trash.win.IFileOperationProgressSink")
            import_module("win32com.server.exception")
        elif sys.platform == "linux":
            import_module("send2trash")
        if not window.events.loaded.wait(30):
            return
        wait("document.querySelector('#scan:enabled') && document.querySelector('#overview .mcp') && "
             "!document.getElementById('settings').inert")
        for language, title in (("ru", "Обзор"), ("zh", "概览"), ("es", "Resumen"), ("pt", "Visão geral"),
                                ("fr", "Vue d’ensemble"), ("de", "Übersicht"), ("en", "Overview")):
            window.run_js(f"document.getElementById('language').value = '{language}';"
                          "document.getElementById('language').dispatchEvent(new Event('change'))")
            wait("document.querySelector('#language:enabled') && document.getElementById('languageError').hidden && "
                 "document.getElementById('pageTitle').textContent === " + json.dumps(title))
            if (test_home / ".ai-tweaker/language").read_text(encoding="ascii") != language:
                raise RuntimeError("The chosen language was not saved")
        click("#feedback")
        wait("document.querySelector('#feedbackDialog[open]')")
        click(".feedback-close")
        # Exercise the packaged parser and cost view only on synthetic events.
        from datetime import datetime, timezone
        history = test_home / ".claude/projects/demo/session.jsonl"
        history.parent.mkdir(parents=True)
        history.write_text(json.dumps({
            "type": "assistant", "timestamp": datetime.now(timezone.utc).isoformat(),
            "message": {"id": "test", "model": "claude-sonnet-4-6",
                        "usage": {"input_tokens": 40, "cache_read_input_tokens": 50, "output_tokens": 10}},
        }) + "\n", encoding="utf-8")
        click('nav [data-view="usage"]')
        wait("document.querySelector('#usage .usage-totals strong')?.textContent === '100'")
        click("#usage .usage-name")
        click('nav [data-view="overview"]')
        wait("!document.getElementById('settings').inert")
        click("#project")
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory).resolve()
            config = project / ".codex/config.toml"
            config.parent.mkdir()
            original = b'[mcp_servers.docs]\nenabled = true\n[plugins."sample@local"]\nenabled = false\n'
            config.write_bytes(original)
            rule = project / "AGENTS.md"
            rule.write_bytes(b"Example")
            window.run_js(f"document.getElementById('projectPath').value={json.dumps(str(project))}")
            click("#inspect")
            wait("document.querySelector('#overview .mcp .number')?.textContent === '1' && "
                 "!document.getElementById('settings').inert")
            # A previously absent configuration must appear only after review.
            created = project / ".vscode/mcp.json"
            click("#addEntry")
            click('.add-choices [data-kind="mcp"]')
            wait("document.querySelector('#addDialog[open]')")
            window.run_js("document.getElementById('addAgent').value = 'VS Code';"
                          "document.getElementById('addAgent').dispatchEvent(new Event('change'));"
                          "document.getElementById('addName').value = 'sample';"
                          "document.getElementById('addUrl').value = 'https://example.org/mcp'")
            click("#addPreview")
            wait("document.getElementById('addSnippet')?.textContent.includes('example.org')")
            if created.exists():
                raise RuntimeError("The preview changed a file")
            click("#addConfirm")
            wait("document.querySelector('#overview .mcp .number')?.textContent === '2' && "
                 "!document.getElementById('settings').inert && !document.getElementById('undo').hidden")
            if json.loads(created.read_text(encoding="utf-8"))["servers"]["sample"]["type"] != "http":
                raise RuntimeError("Unexpected server type")
            click("#undo")
            click("#confirmChange")
            wait("document.querySelector('#overview .mcp .number')?.textContent === '1' && "
                 "!document.getElementById('settings').inert && document.getElementById('undo').hidden")
            if created.exists() or config.read_bytes() != original:
                raise RuntimeError("Adding and undoing a server left unexpected changes")
            click('nav [data-view="profiles"]')
            wait("document.querySelector('#profiles .profile-summary')")
            click('nav [data-view="sync"]')
            wait("document.querySelector('#sync .sync-folder')")
            click('nav [data-view="doctor"]')
            wait("document.querySelector('#doctor .doctor-score')")
            click('nav [data-view="privacy"]')
            wait("document.querySelector('#sharingState').textContent === 'Off' && "
                 "document.querySelector('#changeSharing').disabled && "
                 "JSON.parse(document.querySelector('#previewFields').textContent || '{}').mcp_total === 1")
            for kind in ("mcp", "extensions", "rules"):
                click(f'nav [data-view="{kind}"]')
                wait("document.querySelector('#entries .switch') && !document.getElementById('settings').inert")
                click("#entries .switch")
                click("#confirmChange")
                wait("!document.getElementById('undo').hidden && !document.getElementById('settings').inert")
                if kind == "rules" and rule.exists():
                    raise RuntimeError("Rule did not switch")
                if kind != "rules" and config.read_bytes() == original:
                    raise RuntimeError("Config did not switch")
                click("#undo")
                click("#confirmChange")
                wait("document.getElementById('undo').hidden && !document.getElementById('settings').inert")
                if rule.read_bytes() != b"Example" or config.read_bytes() != original:
                    raise RuntimeError("Undo failed")
            # The smoke server has its own temporary home. Never launch an OS panel.
            codex = test_home / ".codex/config.toml"
            claude = test_home / ".claude/settings.json"
            for path, content in ((codex, b'sandbox_mode = "danger-full-access"\n'), (claude, b'{}')):
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(content)
            click('nav [data-view="audit"]')
            wait("document.querySelector('#auditReport .stats')")
            click("#auditPersonal")
            wait("document.querySelector('.audit-finding .risk.high')")
            click('nav [data-view="overview"]')
            wait("!document.getElementById('settings').inert")
            click("#personal")
            wait("document.querySelector('#overview .risk button') && !document.getElementById('settings').inert")
            click("#overview .risk button")
            wait("document.querySelector('#permissionDialog.sandbox-review[open] details')")
            click("#permissionDialog summary")
            click('#permissionDialog button[value="cancel"]')
            wait("!document.querySelector('#permissionDialog[open]')")
            if codex.read_bytes() != b'sandbox_mode = "danger-full-access"\n':
                raise RuntimeError("Cancel changed the personal configuration")
            click('nav [data-view="permissions"]')
            wait("document.querySelectorAll('#permissionTabs button').length === 3")
            for tab, path, restriction in ((2, codex, b'read-only'), (3, claude, b'Bash')):
                before = path.read_bytes()
                click(f"#permissionTabs button:nth-child({tab})")
                click(".permission-row button")
                wait("document.querySelector('#permissionDialog[open]')")
                click("#confirmPermission")
                wait("document.querySelector('.permissions-heading button') && !document.getElementById('permissions').inert")
                if restriction not in path.read_bytes():
                    raise RuntimeError("Restriction was not saved")
                click(".permissions-heading button")
                click("#confirmPermission")
                wait("!document.querySelector('.permissions-heading button') && !document.getElementById('permissions').inert")
                if path.read_bytes() != before:
                    raise RuntimeError("Could not undo restriction")
            click('nav [data-view="activity"]')
            wait("document.querySelector('#openLogs:enabled')")
            folder = test_home / ".Tweaker"
            for channel, event in (("activity", "app.started"), ("security", "permission.restored"),
                                   ("security", "audit.finding")):
                entries = (folder / f"{channel}.log").read_text(encoding="utf-8").splitlines()
                if not any(json.loads(line)["event"] == event for line in entries):
                    raise RuntimeError("Missing local diagnostic event")
            if (folder / "errors.log").read_bytes():
                raise RuntimeError("The test session recorded an unexpected error")
            ready.set()
    finally:
        window.destroy()


def main():
    if sys.platform == "darwin":
        # Finder starts apps with a shorter PATH than a login shell.
        tools = [str(Path.home() / ".local/bin"), "/opt/homebrew/bin", "/usr/local/bin"]
        os.environ["PATH"] = os.pathsep.join([os.environ.get("PATH", os.defpath), *tools])

    smoke_test = "--smoke-test" in sys.argv
    ready = threading.Event()
    with ExitStack() as stack:
        test_home = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve() if smoke_test else None
        logs = stack.enter_context(logged_run(test_home or Path.home(), portable=not smoke_test))
        import webview
        from ai_agent_cleaner.server import create_server

        webview.settings["ALLOW_FILE_URLS"] = False
        server = stack.enter_context(create_server(port=0, home=test_home, disable_metrics=smoke_test, logs=logs))
        host, port = server.server_address
        window = webview.create_window(
            "AI Tweaker",
            f"http://{host}:{port}/",
            width=1080,
            height=790,
            min_size=(720, 500),
            background_color="#FBFBFD",
            text_select=True,
        )
        def choose_folder():
            selected = window.create_file_dialog(webview.FileDialog.FOLDER)
            return selected[0] if selected else None

        def choose_report():
            selected = window.create_file_dialog(
                webview.FileDialog.SAVE,
                save_filename="AI-Tweaker-feedback.md",
                file_types=("Markdown (*.md)",),
            )
            # Cocoa returns a string for Save, Qt and Windows return a tuple.
            if isinstance(selected, str):
                return selected
            return selected[0] if selected else None

        server.choose_folder = choose_folder
        server.choose_report = choose_report
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            options = {}
            if sys.platform == "linux":
                options["gui"] = "qt"
                options["icon"] = str(Path(__file__).with_name("icon.png"))
            if smoke_test:
                options.update(func=check_window, args=(window, ready, test_home))
            webview.start(**options)
        finally:
            server.shutdown()
            worker.join()
    if smoke_test and not ready.is_set():
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
