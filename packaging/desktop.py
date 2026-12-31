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
from smoke_result import Check, first_error


def check_window(window, result, test_home):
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

    def fill(selector, text):
        window.run_js("(() => {const node = document.querySelector(" + json.dumps(selector) + ");"
                      "node.value = " + json.dumps(text) + "; node.dispatchEvent(new Event('input'));})()")

    folder = test_home / ".Tweaker"
    try:
        ssl.create_default_context(cafile=certifi.where())
        # Trash backends are otherwise loaded only after user confirmation.
        if sys.platform == "win32":
            import_module("send2trash.win.IFileOperationProgressSink")
            import_module("win32com.server.exception")
        elif sys.platform == "linux":
            import_module("send2trash")
        if not window.events.loaded.wait(30):
            raise TimeoutError("The window did not load")
        wait("document.querySelector('#scan:enabled') && document.querySelector('#overview .mcp') && "
             "!document.getElementById('settings').inert")
        result["exit"] = Check.LANGUAGE
        for language, title in (("ru", "Обзор"), ("zh", "概览"), ("es", "Resumen"), ("pt", "Visão geral"),
                                ("fr", "Vue d’ensemble"), ("de", "Übersicht"), ("en", "Overview")):
            window.run_js(f"document.getElementById('language').value = '{language}';"
                          "document.getElementById('language').dispatchEvent(new Event('change'))")
            wait("document.querySelector('#language:enabled') && document.getElementById('languageError').hidden && "
                 "document.getElementById('pageTitle').textContent === " + json.dumps(title))
            if (test_home / ".ai-tweaker/language").read_text(encoding="ascii") != language:
                raise RuntimeError("The chosen language was not saved")
        result["exit"] = Check.ABOUT
        click('nav [data-view="about"]')
        wait("document.querySelector('#about:not([hidden]) #checkUpdates:enabled') && "
             "document.querySelector('#startupChecks:enabled:not(:checked)') && "
             "document.getElementById('updateResult').hidden")
        for expected in (True, False):
            click("#startupChecks")
            wait("document.querySelector('#startupChecks:enabled') && "
                 "document.getElementById('startupChecks').checked === " + json.dumps(expected))
            data = json.loads((test_home / ".ai-tweaker/updates.json").read_bytes())
            if data["value"] is not expected:
                raise RuntimeError("Update preference did not persist")
        # Do not contact GitHub or access the system clipboard during a build.
        result["exit"] = Check.FEEDBACK
        click("#aboutFeedback")
        wait("document.querySelector('#feedbackDialog[open]')")
        fill("#feedbackDialog textarea", "Synthetic launch report")
        click("#feedbackDialog .feedback-actions .primary")
        wait("document.querySelector('#feedbackDialog textarea[readonly]').value.includes('Synthetic launch report')")
        report = test_home / "feedback.md"
        if report.exists():
            raise RuntimeError("The preview wrote a file")
        click("#feedbackDialog .feedback-body:not([hidden]) .feedback-actions button:nth-child(2)")
        wait("document.querySelector('#feedbackDialog .feedback-status').textContent === 'Saved on this device.'")
        text = report.read_text(encoding="utf-8")
        if "Synthetic launch report" not in text or str(test_home) in text:
            raise RuntimeError("Incorrect feedback output")
        click(".feedback-close")
        wait("!document.querySelector('#feedbackDialog')")
        result["exit"] = Check.HISTORY
        click('nav [data-view="recovery"]')
        wait("document.querySelector('#recoveryToggle.primary')")
        click("#recoveryToggle")
        click("#confirmRecovery")
        wait("document.querySelector('#recovery .recovery-empty') && !document.getElementById('recovery').inert")
        result["exit"] = Check.USAGE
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
        result["exit"] = Check.PROJECT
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
            result["exit"] = Check.ADD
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
            result["exit"] = Check.PROFILE
            click('nav [data-view="profiles"]')
            wait("document.querySelector('#profiles .profile-summary button.primary:enabled')")
            click("#profiles .profile-summary button.primary")
            fill(".profile-sheet[open] input", "Local profile")
            click(".profile-sheet[open] button.primary")
            wait("document.querySelector('#profiles .profile-status') && !document.querySelector('.profile-sheet')")
            result["exit"] = Check.TRANSFER
            click('nav [data-view="sync"]')
            wait("document.querySelector('#sync .sync-folder button.primary')")
            click("#sync .sync-folder button.primary")
            wait("document.querySelector('#sync .sync-row button')")
            click("#sync .sync-row button")
            wait("document.querySelector('#sync .sync-preview')")
            transfer = test_home / "transfer"
            if any(transfer.iterdir()):
                raise RuntimeError("Publishing wrote a snapshot before confirmation")
            click("#sync .sync-actions button.primary")
            wait("document.querySelectorAll('#sync .sync-row button').length === 2")
            files = list(transfer.glob("*/profile-*.json"))
            if len(files) != 1 or str(project) in files[0].read_text(encoding="utf-8"):
                raise RuntimeError("Unexpected snapshot output")
            click("#sync .list:last-child .sync-row button")
            wait("document.querySelector('#sync .sync-actions input')")
            fill("#sync .sync-actions input", "Imported profile")
            click("#sync .sync-actions button.primary")
            wait("document.querySelector('#sync .sync-status button') && "
                 "document.querySelectorAll('#sync .sync-row button').length === 3")
            if config.read_bytes() != original or rule.read_bytes() != b"Example":
                raise RuntimeError("Profile transfer changed agent settings")
            result["exit"] = Check.DOCTOR
            click('nav [data-view="doctor"]')
            # The fixture omits an MCP transport. A score would be misleading.
            wait("document.querySelector('#doctor .doctor-score strong')?.textContent === '—' && "
                 "document.querySelector('#doctor .doctor-level.incomplete')")
            result["exit"] = Check.PRIVACY
            click('nav [data-view="privacy"]')
            wait("document.querySelector('#sharingState').textContent === 'Off' && "
                 "document.querySelector('#changeSharing').disabled && "
                 "JSON.parse(document.querySelector('#previewFields').textContent || '{}').mcp_total === 1")
            result["exit"] = Check.SWITCHES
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
            result["exit"] = Check.RESTORE
            click('nav [data-view="mcp"]')
            wait("document.querySelector('#entries .switch') && !document.getElementById('settings').inert")
            click("#entries .switch")
            click("#confirmChange")
            wait("!document.getElementById('undo').hidden && !document.getElementById('settings').inert")
            if config.read_bytes() == original:
                raise RuntimeError("Missing history fixture")
            click('nav [data-view="recovery"]')
            wait("document.querySelectorAll('#recovery [data-recovery-key]').length === 1")
            click("#recovery [data-recovery-key]")
            click("#confirmRecovery")
            wait("document.querySelector('#recovery .recovery-empty') && !document.getElementById('recovery').inert")
            if config.read_bytes() != original:
                raise RuntimeError("Recovery did not restore the original file")
            result["exit"] = Check.AUDIT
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
            wait("!document.querySelector('#permissionDialog[open], #permissionDialog .sandbox-heading')")
            if codex.read_bytes() != b'sandbox_mode = "danger-full-access"\n':
                raise RuntimeError("Cancel changed the personal configuration")
            result["exit"] = Check.PERMISSIONS
            antigravity = test_home / ".gemini/antigravity-cli/settings.json"
            antigravity.parent.mkdir(parents=True, exist_ok=True)
            antigravity.write_bytes(b'{"toolPermission":"request-review"}')
            click('nav [data-view="permissions"]')
            wait("document.querySelector('#permissionTabs [data-agent=antigravity]') && "
                 "!document.getElementById('permissions').inert")
            for tab, path, restriction in (("codex", codex, b'read-only'), ("claude", claude, b'Bash'),
                                           ("antigravity", antigravity, b'"strict"')):
                before = path.read_bytes()
                click(f"#permissionTabs [data-agent={tab}]")
                click(".permission-row button")
                wait("document.querySelector('#permissionDialog[open]')")
                click("#confirmPermission")
                wait("document.querySelector('.permissions-heading button') && !document.getElementById('permissions').inert")
                if restriction not in path.read_bytes():
                    raise RuntimeError("Restriction was not saved")
                click(".permissions-heading button")
                wait("document.querySelector('#permissionDialog[open]')")
                click("#confirmPermission")
                wait("!document.querySelector('.permissions-heading button') && !document.getElementById('permissions').inert")
                if path.read_bytes() != before:
                    raise RuntimeError("Could not undo restriction")
            result["exit"] = Check.ACTIVITY
            click('nav [data-view="activity"]')
            wait("document.querySelector('#openLogs:enabled')")
            for channel, event in (("activity", "app.started"), ("security", "permission.restored"),
                                   ("security", "audit.finding"), ("security", "recovery.restored"),
                                   ("security", "sync.confirmed")):
                entries = (folder / f"{channel}.log").read_text(encoding="utf-8").splitlines()
                if not any(json.loads(line)["event"] == event for line in entries):
                    raise RuntimeError("Missing local diagnostic event")
            result["exit"] = first_error(folder / "errors.log") or 0
    except Exception as error:
        # A failed stage is already recorded. The diagnostic file can further
        # identify a failed API or renderer, including on a windowed Windows EXE.
        step = result["exit"]
        if (folder / "errors.log").is_file():
            result["exit"] = first_error(folder / "errors.log") or step
        raise RuntimeError(f"Launch check failed in {step.name}, line {error.__traceback__.tb_lineno}") from None
    finally:
        window.destroy()


def main():
    if sys.platform == "darwin":
        # Finder starts apps with a shorter PATH than a login shell.
        tools = [str(Path.home() / ".local/bin"), "/opt/homebrew/bin", "/usr/local/bin"]
        os.environ["PATH"] = os.pathsep.join([os.environ.get("PATH", os.defpath), *tools])

    smoke_test = "--smoke-test" in sys.argv
    result = {"exit": Check.STARTUP}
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

        if smoke_test:
            # An isolated launch test must never query the public release API.
            server.updates.dispatch({"action": "configure", "enabled": False})
            (test_home / "transfer").mkdir(mode=0o700)
            server.choose_folder = lambda: str(test_home / "transfer")
            server.choose_report = lambda: str(test_home / "feedback.md")
        else:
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
                options.update(func=check_window, args=(window, result, test_home))
            webview.start(**options)
        finally:
            server.shutdown()
            worker.join()
    return int(result["exit"]) if smoke_test else 0


if __name__ == "__main__":
    sys.exit(main())
