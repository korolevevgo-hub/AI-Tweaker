import errno
import json
import os
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__, language, system_permissions, usage
from . import additions
from .catalog import load_catalog
from .cleaner import CleanupError, move_to_trash
from .diagnostics import failure, logged_run, reveal_logs
from .doctor import diagnose
from .feedback import save_report
from .local_logs import LocalLogs
from .metrics import Metrics
from .permissions import Permissions
from .profile_sync import ProfileSync
from .profiles import Profiles
from .recovery import Recovery
from .updates import Updates
from .scanner import cache_preview, project_directory, scan
from .security_audit import audit
from .workspace import Conflict, Workspace


STATIC = Path(__file__).with_name("static")
ASSETS = {
    "/": ("index.html", "text/html"),
    "/recovery.js": ("recovery.js", "text/javascript"),
    "/recovery.css": ("recovery.css", "text/css"),
    "/add.js": ("add.js", "text/javascript"),
    "/add.css": ("add.css", "text/css"),
    "/doctor.js": ("doctor.js", "text/javascript"),
    "/doctor.css": ("doctor.css", "text/css"),
    "/profiles.js": ("profiles.js", "text/javascript"),
    "/profiles.css": ("profiles.css", "text/css"),
    "/sync.js": ("sync.js", "text/javascript"),
    "/sync.css": ("sync.css", "text/css"),
    "/usage.js": ("usage.js", "text/javascript"),
    "/usage.css": ("usage.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/i18n.js": ("i18n.js", "text/javascript"),
    "/i18n.css": ("i18n.css", "text/css"),
    "/workspace.js": ("workspace.js", "text/javascript"),
    "/overview.js": ("overview.js", "text/javascript"),
    "/overview.css": ("overview.css", "text/css"),
    "/mountains.svg": ("mountains.svg", "image/svg+xml"),
    "/feedback.js": ("feedback.js", "text/javascript"),
    "/feedback.css": ("feedback.css", "text/css"),
    "/permissions.js": ("permissions.js", "text/javascript"),
    "/permissions.css": ("permissions.css", "text/css"),
    "/security.js": ("security.js", "text/javascript"),
    "/security.css": ("security.css", "text/css"),
    "/metrics.js": ("metrics.js", "text/javascript"),
    "/metrics.css": ("metrics.css", "text/css"),
    "/workspace.css": ("workspace.css", "text/css"),
    "/styles.css": ("styles.css", "text/css"),
    "/groups.css": ("groups.css", "text/css"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
    "/favicon.ico": ("favicon.svg", "image/svg+xml"),
}


OPERATIONS = {
    "/api/recovery": "recovery", "/api/updates": "updates",
    "/api/add": "add",
    "/api/clean": "cleanup", "/api/workspace": "workspace", "/api/toggle": "toggle",
    "/api/undo": "undo", "/api/browse": "browse", "/api/metrics": "metrics",
    "/api/permissions": "permissions", "/api/audit": "audit", "/api/logs": "logs",
    "/api/feedback/save": "feedback",
    "/api/cache-preview": "scan",
    "/api/doctor": "doctor",
    "/api/profiles": "profiles",
    "/api/sync": "sync", "/api/sync/select": "sync",
    "/api/usage": "usage", "/api/usage/rates": "usage",
    "/api/language": "language",
}


class CleanerServer(ThreadingHTTPServer):
    def __init__(self, port, home, *, disable_metrics=False, logs=None):
        self.home = home
        self.logs = logs if logs is not None else LocalLogs(home)
        self.catalog = load_catalog()
        self.token = secrets.token_urlsafe(32)
        self.findings = {}
        self.usage_models = set()
        self.workspace = Workspace(home)
        self.profiles = Profiles(home, self.workspace)
        self.profile_sync = ProfileSync(self.profiles)
        self.permissions = Permissions(home, logs=self.logs)
        self.recovery = Recovery(home, self.workspace, self.permissions, logs=self.logs)
        self.updates = Updates(home)
        self.metrics = Metrics(home, disabled=disable_metrics, logs=self.logs)
        self.choose_folder = None
        self.choose_report = None
        self.operation = threading.Lock()
        super().__init__(("127.0.0.1", port), Handler)
        self.logs.record("activity", "app.started")

    def handle_error(self, request, client_address):
        # Avoid dumping paths, tokens and request bodies to stderr on worker errors.
        failure(self.logs, "http", sys.exc_info()[1])

    def server_close(self):
        super().server_close()
        with self.operation:
            if self.workspace is not None and hasattr(self, "server_port"):
                self.logs.record("activity", "app.stopped")
            self.metrics.close()
            self.findings.clear()
            self.profile_sync = None
            self.profiles = None
            self.workspace = None
            self.permissions = None
            self.recovery = None


def create_server(port=0, home=None, *, disable_metrics=False, logs=None):
    return CleanerServer(port, home or Path.home(), disable_metrics=disable_metrics, logs=logs)


def project_roots(home, query):
    if query.get("projects") != ["1"]:
        return []
    if "root" not in query:
        raise ValueError("Choose a project folder first.")
    return [project_directory(value, home) for value in query["root"]]


class Handler(BaseHTTPRequestHandler):
    def handle_one_request(self):
        # A webview can discard a speculative socket before sending a request.
        # Keep disconnects during real requests in the normal diagnostics path.
        self.raw_requestline = b""
        try:
            super().handle_one_request()
        except (ConnectionResetError, ConnectionAbortedError):
            if self.raw_requestline:
                raise
            self.close_connection = True
            self.server.logs.record("activity", "connection.abandoned")

    def log_message(self, fmt, *args):
        # The request line may contain a private project path.
        pass

    def end_headers(self):
        # Cover built-in HTTP errors as well as assets and JSON responses.
        # Forms close native dialogs or use JS with same-origin fetch.
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                         "base-uri 'none'; object-src 'none'; form-action 'none'")
        super().end_headers()

    def send_body(self, body, content_type, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def reply(self, data, status=200):
        self.send_body(json.dumps(data).encode(), "application/json", status)

    def authorized(self, token_required=False):
        port = self.server.server_port
        if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            self.server.logs.record("security", "request.denied", reason="host")
            self.reply({"error": "Invalid local address."}, 403)
            return False
        if token_required and self.headers.get("X-CSRF-Token") != self.server.token:
            self.server.logs.record("security", "request.denied", reason="csrf",
                                    operation=OPERATIONS.get(self.path, "scan"))
            self.reply({"error": "Reload the app and try again."}, 403)
            return False
        return True

    def do_GET(self):
        try:
            self.read_request()
        except (BrokenPipeError, ConnectionResetError) as exc:
            failure(self.server.logs, "response", exc)
        except Exception as exc:
            failure(self.server.logs, "read", exc, status=500)
            self.reply({"error": "Could not load local data. Check Activity for diagnostics."}, 500)

    def read_request(self):
        url = urlparse(self.path)
        if not self.authorized(token_required=url.path == "/api/scan"):
            return
        if url.path in ASSETS:
            name, content_type = ASSETS[url.path]
            data = (STATIC / name).read_bytes()
            if name == "index.html":
                data = data.replace(b"__TOKEN__", self.server.token.encode())
                data = data.replace(b"__VERSION__", __version__.encode())
                data = data.replace(b"__LANGUAGE__", language.preference(self.server.home).encode())
            elif name == "i18n.js":
                data = data.replace(b"__CATALOG__", language.catalog(STATIC))
            return self.send_body(data, content_type)
        if url.path == "/api/agents":
            agents = self.server.catalog.values()
            return self.reply({"agents": [{"id": a.id, "name": a.name} for a in agents],
                               "folderPicker": self.server.choose_folder is not None})
        if url.path != "/api/scan":
            return self.send_error(404)
        try:
            with self.server.operation:
                result = self.scan_files(parse_qs(url.query, keep_blank_values=True))
        except (ValueError, OSError) as exc:
            failure(self.server.logs, "scan", exc, status=400)
            return self.reply({"error": str(exc)}, 400)
        self.server.logs.record("activity", "scan.completed", count=len(result["findings"]))
        self.reply(result)

    def scan_files(self, query):
        self.server.findings.clear()
        wanted = set(query.get("agent", []))
        agents = [a for a in self.server.catalog.values() if not wanted or a.id in wanted]
        roots = project_roots(self.server.home, query)
        rows = scan(agents, self.server.home, roots, bool(roots))
        findings = []
        for row in rows:
            key = secrets.token_hex(16)
            if row.cleanable:
                self.server.findings[key] = row
            findings.append(dict(row.as_dict(), id=key))
        return {"findings": findings, "bytes": sum(row.size for row in rows)}

    def do_POST(self):
        operation = OPERATIONS.get(self.path)
        if not operation:
            return self.send_error(404)
        if not self.authorized(token_required=True):
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 1024 * 1024 or self.headers.get_content_type() != "application/json":
                raise ValueError("Expected a JSON selection.")
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("Expected a JSON object.")
            if self.path == "/api/browse" and self.server.choose_folder and not payload:
                # Do not keep the filesystem lock while the native dialog is open.
                result = {"root": self.server.choose_folder()}
            elif self.path == "/api/sync/select" and self.server.choose_folder and not payload:
                selected = self.server.choose_folder()
                with self.server.operation:
                    result = self.server.profile_sync.select(selected)
            elif self.path == "/api/updates":
                result = self.server.updates.dispatch(payload)
            elif self.path == "/api/feedback/save":
                result = save_report(payload, self.server.choose_report, self.server.home)
            else:
                with self.server.operation:
                    result = self.dispatch(payload)
        except Conflict as exc:
            self.server.logs.record("security", "change.blocked", operation=operation)
            failure(self.server.logs, operation, exc, status=409)
            return self.reply({"error": str(exc)}, 409)
        except CleanupError as exc:
            self.server.logs.record("security", "cleanup.interrupted", moved=len(exc.moved))
            failure(self.server.logs, operation, exc, status=409, moved=len(exc.moved))
            return self.reply({
                "error": str(exc),
                "moved": len(exc.moved),
                "trash": str(exc.trash) if exc.trash else None,
            }, 409)
        except (ValueError, OSError, RecursionError) as exc:
            if operation in ("cleanup", "permissions", "toggle", "undo", "add"):
                self.server.logs.record("security", "request.denied", operation=operation, reason="invalid")
            failure(self.server.logs, operation, exc, status=400)
            return self.reply({"error": str(exc)}, 400)
        except Exception as exc:
            failure(self.server.logs, operation, exc, status=500)
            return self.reply({"error": "Operation failed. Check Activity for local diagnostics."}, 500)
        self.reply(result)

    def dispatch(self, payload):
        metrics = self.server.metrics
        logs = self.server.logs
        if self.path == "/api/recovery":
            result = self.server.recovery.dispatch(payload)
            if payload.get("action") == "restore":
                metrics.preview = None
            return result
        if self.path == "/api/sync":
            result = self.server.profile_sync.dispatch(payload)
            if payload.get("action") == "confirm":
                logs.record("security", "sync.confirmed")
            return result
        if self.path == "/api/profiles":
            result = self.server.profiles.dispatch(payload)
            if payload.get("action") == "apply":
                metrics.preview = None
                workspace = self.server.workspace
                logs.record("security", "profile.applied", scope=result["scope"],
                            kind=workspace.last_change_kind, action=workspace.last_change_action)
            return result
        if self.path == "/api/usage" and payload.keys() == {"days"}:
            result = usage.report(self.server.home, payload["days"])
            self.server.usage_models = {(row["agent"], row["model"]) for row in result["rates"]}
            return result
        if self.path == "/api/usage/rates":
            return usage.save_rate(self.server.home, payload, self.server.usage_models)
        if self.path == "/api/language" and payload.keys() == {"language"} and isinstance(payload["language"], str):
            return {"language": language.preference(self.server.home, payload["language"])}
        if self.path == "/api/cache-preview" and not payload:
            return {"bytes": cache_preview(self.server.catalog.values(), self.server.home)}
        if self.path == "/api/logs":
            if not payload:
                return logs.status()
            if payload.keys() == {"open"} and payload["open"] is True:
                return reveal_logs(logs)
            if payload.keys() == {"client"} and payload["client"] in ("error", "rejection"):
                return {"recorded": logs.record("errors", "client.error", kind=payload["client"])}
            if (payload.keys() == {"client", "source", "line"} and payload["client"] == "error"
                    and payload["source"] in ("app", "i18n", "add", "sync", "profiles", "doctor", "usage", "workspace", "overview", "permissions", "security", "metrics", "feedback", "recovery")
                    and type(payload["line"]) is int and 0 < payload["line"] < 100000):
                return {"recorded": logs.record("errors", "client.error", kind="error",
                                                source=payload["source"], line=payload["line"])}
            raise ValueError("Unsupported log action.")
        if self.path in ("/api/audit", "/api/doctor"):
            if (payload.keys() not in ({"scope"}, {"scope", "expectedRoot"})
                    or payload["scope"] not in ("personal", "project")
                    or ("expectedRoot" in payload and (payload["scope"] != "project"
                        or not isinstance(payload["expectedRoot"], str)))):
                raise ValueError("Choose Personal or the current project.")
            project = None
            if payload["scope"] == "project":
                current = self.server.workspace.current
                if not current or current[0] != "project":
                    raise ValueError("Open a project in Overview first.")
                project = current[1]
                # The hint is only compared. It can never select a path to inspect.
                if "expectedRoot" in payload and payload["expectedRoot"] != str(project):
                    raise Conflict("The selected project changed. Open it again in Overview.")
            if self.path == "/api/doctor":
                result = diagnose(self.server.home, project)
                logs.record("security", "doctor.checked", scope=result["scope"], count=result["entries"],
                            findings=sum(result["counts"].values()))
                return result
            report = audit(self.server.home, project)
            scope = report["scope"]
            logs.record("activity", "audit.completed", scope=scope, checked=report["checked"],
                        missing=report["missing"], findings=len(report["findings"]))
            logs.record("security", "audit.completed", scope=scope, checked=report["checked"],
                        findings=len(report["findings"]))
            for finding in report["findings"]:
                logs.record("security", "audit.finding", scope=scope, rule=finding["id"],
                            severity=finding["severity"])
                if finding["id"].endswith(("_unreadable", "_invalid")):
                    logs.record("errors", "audit.incomplete", scope=scope, rule=finding["id"])
            return report
        if self.path == "/api/permissions":
            if not payload:
                result = self.server.permissions.inspect()
                logs.record("activity", "permissions.reviewed")
                return result
            if payload.keys() == {"panel"}:
                result = system_permissions.open_panel(payload["panel"])
                logs.record("security", "panel.opened", panel=payload["panel"])
                return result
            if payload.keys() == {"id"}:
                result = self.server.permissions.apply(payload["id"])
                agent, control, undo = self.server.permissions.last_change
                logs.record("security", "permission.restored" if undo else "permission.restricted",
                            agent=agent, control=control)
                return result
            raise ValueError("Unsupported permission action.")
        if self.path == "/api/metrics":
            if not payload:
                return metrics.settings()
            if payload.keys() == {"enabled"} and type(payload["enabled"]) is bool:
                result = metrics.settings(payload["enabled"])
                logs.record("security", "sharing.enabled" if payload["enabled"] else "sharing.disabled")
                return result
            raise ValueError("Expected a sharing preference.")
        if self.path == "/api/clean":
            try:
                return self.clean_files(payload)
            except CleanupError:
                metrics.failed("cleanup")
                raise
        if self.path == "/api/add":
            workspace = self.server.workspace
            result = additions.dispatch(workspace, payload)
            if result.get("changed"):
                metrics.preview = None
                logs.record("security", "setting.added", scope=workspace.current[0],
                            kind=workspace.last_change_kind, action="add")
            return result
        if self.path == "/api/workspace" and payload.keys() <= {"scope", "root"}:
            metrics.preview = None
            try:
                result = self.server.workspace.inspect(payload.get("scope"), payload.get("root"))
            except (OSError, ValueError):
                metrics.failed("inspection")
                raise
            metrics.inspected(result)
            result.update(addContext=self.server.workspace.add_context,
                          addTargets=additions.targets(result["scope"]))
            logs.record("activity", "workspace.inspected", scope=result["scope"],
                        count=len(result["items"]), warnings=len(result["warnings"]))
            if result["warnings"]:
                logs.record("errors", "workspace.incomplete", scope=result["scope"], count=len(result["warnings"]))
            return result
        if self.path in ("/api/toggle", "/api/undo") and payload.keys() == {"id"}:
            workspace = self.server.workspace
            undo = self.path == "/api/undo"
            try:
                result = workspace.apply(payload["id"], undo=undo)
            except Conflict:
                metrics.failed("conflict")
                raise
            metrics.preview = None
            metrics.changed(workspace.current[0], workspace.last_change_kind, undo)
            logs.record("security", "setting.restored" if undo else "setting.changed",
                        scope=workspace.current[0], kind=workspace.last_change_kind, action=workspace.last_change_action)
            return result
        raise ValueError("Unsupported operation.")

    def clean_files(self, payload):
        ids = payload.get("ids") if isinstance(payload, dict) else None
        if not isinstance(ids, list) or not ids or not all(isinstance(key, str) for key in ids):
            raise ValueError("Select items from the current scan.")
        available = self.server.findings
        if len(set(ids)) != len(ids) or any(key not in available for key in ids):
            raise ValueError("Protected, repeated or outdated selection. Scan again.")
        selected = [available[key] for key in ids]
        # Consume the entire plan, including on partial failure. The filesystem
        # may already differ from what the user saw when they confirmed.
        available.clear()
        trash, moved = move_to_trash(selected, self.server.home)
        self.server.metrics.cleaned(len(moved), sum(item.size for item in selected))
        self.server.logs.record("activity", "cleanup.completed", moved=len(moved))
        return {"moved": len(moved), "trash": str(trash) if trash else None}


def main():
    with logged_run(Path.home()) as logs:
        serve(logs)


def serve(logs):
    requested_port = int(os.environ.get("AI_AGENT_CLEANER_PORT", "8765"))
    try:
        server = create_server(requested_port, logs=logs)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE or "AI_AGENT_CLEANER_PORT" in os.environ:
            raise
        server = create_server(logs=logs)
        print(f"Port {requested_port} is busy. Using a free port instead.")
    url = f"http://127.0.0.1:{server.server_port}"
    print(url, flush=True)
    if os.environ.get("AI_AGENT_CLEANER_NO_BROWSER") != "1":
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    with server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
