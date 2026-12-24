import errno
import json
import os
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import __version__, system_permissions
from .catalog import load_catalog
from .cleaner import CleanupError, move_to_trash
from .metrics import Metrics
from .permissions import Permissions
from .scanner import has_link, scan
from .workspace import Conflict, Workspace


STATIC = Path(__file__).with_name("static")
ASSETS = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/workspace.js": ("workspace.js", "text/javascript"),
    "/permissions.js": ("permissions.js", "text/javascript"),
    "/permissions.css": ("permissions.css", "text/css"),
    "/metrics.js": ("metrics.js", "text/javascript"),
    "/metrics.css": ("metrics.css", "text/css"),
    "/workspace.css": ("workspace.css", "text/css"),
    "/styles.css": ("styles.css", "text/css"),
    "/groups.css": ("groups.css", "text/css"),
    "/favicon.svg": ("favicon.svg", "image/svg+xml"),
    "/favicon.ico": ("favicon.svg", "image/svg+xml"),
}


class CleanerServer(ThreadingHTTPServer):
    def __init__(self, port, home, *, disable_metrics=False):
        self.home = home
        self.catalog = load_catalog()
        self.token = secrets.token_urlsafe(32)
        self.findings = {}
        self.workspace = Workspace(home)
        self.permissions = Permissions(home)
        self.metrics = Metrics(home, disabled=disable_metrics)
        self.choose_folder = None
        self.operation = threading.Lock()
        super().__init__(("127.0.0.1", port), Handler)

    def server_close(self):
        super().server_close()
        with self.operation:
            self.metrics.close()
            self.findings.clear()
            self.workspace = None
            self.permissions = None


def create_server(port=0, home=None, *, disable_metrics=False):
    return CleanerServer(port, home or Path.home(), disable_metrics=disable_metrics)


def project_roots(home, query):
    if query.get("projects") != ["1"]:
        return []
    if "root" not in query:
        raise ValueError("Choose a project folder first.")
    roots = []
    for value in query["root"]:
        path = Path(value.strip())
        if path.parts and path.parts[0] == "~":
            path = home.joinpath(*path.parts[1:])
        if (not path.is_absolute() or path == Path(path.anchor) or ".." in path.parts
                or path.drive.startswith("\\") or not path.is_dir()):
            raise ValueError("Choose an existing project folder using its full path.")
        if has_link(path, Path(path.anchor)):
            raise ValueError("Enter the original project folder instead of a link or junction.")
        roots.append(path)
    return roots


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # The request line may contain a private project path.
        pass

    def send_body(self, body, content_type, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def reply(self, data, status=200):
        self.send_body(json.dumps(data).encode(), "application/json", status)

    def authorized(self, token_required=False):
        port = self.server.server_port
        if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            self.reply({"error": "Invalid local address."}, 403)
            return False
        if token_required and self.headers.get("X-CSRF-Token") != self.server.token:
            self.reply({"error": "Reload the app and try again."}, 403)
            return False
        return True

    def do_GET(self):
        url = urlparse(self.path)
        if not self.authorized(token_required=url.path == "/api/scan"):
            return
        if url.path in ASSETS:
            name, content_type = ASSETS[url.path]
            data = (STATIC / name).read_bytes()
            if name == "index.html":
                data = data.replace(b"__TOKEN__", self.server.token.encode())
                data = data.replace(b"__VERSION__", __version__.encode())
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
            return self.reply({"error": str(exc)}, 400)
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
        if self.path not in ("/api/clean", "/api/workspace", "/api/toggle", "/api/undo", "/api/browse",
                             "/api/metrics", "/api/permissions"):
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
            else:
                with self.server.operation:
                    result = self.dispatch(payload)
        except Conflict as exc:
            return self.reply({"error": str(exc)}, 409)
        except CleanupError as exc:
            return self.reply({
                "error": str(exc),
                "moved": len(exc.moved),
                "trash": str(exc.trash) if exc.trash else None,
            }, 409)
        except (ValueError, OSError, RecursionError) as exc:
            return self.reply({"error": str(exc)}, 400)
        self.reply(result)

    def dispatch(self, payload):
        metrics = self.server.metrics
        if self.path == "/api/permissions":
            if not payload:
                return self.server.permissions.inspect()
            if payload.keys() == {"panel"}:
                return system_permissions.open_panel(payload["panel"])
            if payload.keys() == {"id"}:
                return self.server.permissions.apply(payload["id"])
            raise ValueError("Unsupported permission action.")
        if self.path == "/api/metrics":
            if not payload:
                return metrics.settings()
            if payload.keys() == {"enabled"} and type(payload["enabled"]) is bool:
                return metrics.settings(payload["enabled"])
            raise ValueError("Expected a sharing preference.")
        if self.path == "/api/clean":
            try:
                return self.clean_files(payload)
            except CleanupError:
                metrics.failed("cleanup")
                raise
        if self.path == "/api/workspace" and payload.keys() <= {"scope", "root"}:
            metrics.preview = None
            try:
                result = self.server.workspace.inspect(payload.get("scope"), payload.get("root"))
            except (OSError, ValueError):
                metrics.failed("inspection")
                raise
            metrics.inspected(result)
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
        return {"moved": len(moved), "trash": str(trash) if trash else None}


def main():
    requested_port = int(os.environ.get("AI_AGENT_CLEANER_PORT", "8765"))
    try:
        server = create_server(requested_port)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE or "AI_AGENT_CLEANER_PORT" in os.environ:
            raise
        server = create_server()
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
