"""Read-only stdio adapter for the AI Tweaker desktop core. No HTTP service."""

import argparse
import json
import secrets
import sys
from dataclasses import replace
from pathlib import Path
from typing import Literal

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

if __name__ == "__main__" and not getattr(sys, "frozen", False):
    # A config printed from a checkout must also work outside its working directory.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_agent_cleaner import catalog, doctor, first_report, scanner, security_audit, workspace
from ai_agent_cleaner.models import Finding


VERSION = "0.4.0"
server = MCPServer("ai-tweaker", version=VERSION, log_level="CRITICAL")
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                            idempotentHint=True, openWorldHint=False)
AgentId = Literal["claude", "codex", "cursor", "copilot", "gemini", "qwen",
                  "gigacode", "kimi", "aider", "continue", "antigravity"]
TOOLS = ("get_capabilities", "list_agents", "diagnose_mcp", "audit_permissions",
         "scan_storage", "preview_cleanup")


def _personal_paths(paths, agent):
    # Keep the read-only server inside HOME. In particular, never accept a
    # redirected AppData or XDG folder from the invoking agent's environment.
    result = []
    for path in paths:
        prefix, _, suffix = path.partition("/")
        if agent == "antigravity" and prefix in ("$APPDATA", "$XDG_CONFIG_HOME"):
            path = f"~/{scanner.SYSTEM_FOLDERS[prefix]}/{suffix}"
        if path.startswith("~/") and ".." not in Path(path).parts:
            result.append(path)
    return tuple(result)


def _profiles():
    return {
        key: replace(agent, paths=_personal_paths(agent.paths, key), commands=(), globs=(),
                     cache_paths=_personal_paths(agent.cache_paths, key),
                     log_paths=_personal_paths(agent.log_paths, key), project_markers=())
        for key, agent in catalog.load_catalog().items()
    }


PROFILES = _profiles()
# One short-lived scan per stdio process. Tokens are never filesystem paths.
_last_scan: dict[str, Finding] = {}


def _home():
    return workspace._root(Path.home(), "personal", None)


def _check_roots(profile, home):
    found = incomplete = False
    for path in (*profile.paths, *profile.cache_paths, *profile.log_paths):
        unsafe, info = scanner._inspect_components(home / path[2:], home)
        incomplete |= unsafe
        found |= info is not None and scanner.has_profile_data(profile, home / path[2:], home, info)
    return found, incomplete


@server.tool(annotations=READ_ONLY)
def get_capabilities() -> dict:
    """Report version, scope and supported checks without scanning the home directory."""
    return dict(version=VERSION, scope="personal", read_only=True, tools=list(TOOLS),
                storage_agents=list(PROFILES), permission_agents=["codex", "claude", "antigravity"],
                mcp_agents=["codex", "claude", "gemini", "cursor", "qwen", "gigacode", "antigravity"])


@server.tool(annotations=READ_ONLY)
def list_agents() -> dict:
    """Find known personal data locations. Presence does not imply a running agent."""
    home = _home()
    detected, incomplete = [], []
    for key, profile in PROFILES.items():
        found, skipped = _check_roots(profile, home)
        if found:
            detected.append(key)
        if skipped:
            incomplete.append(key)
    return dict(detected=detected, incomplete=bool(incomplete), skipped_agents=incomplete)


@server.tool(annotations=READ_ONLY)
def diagnose_mcp() -> dict:
    """Compare personal MCP declarations offline, without starting configured servers."""
    result = doctor.diagnose(_home(), include_cli=True)
    # Doctor exposes only fixed relative source labels, indices, codes and counts.
    return dict(result, incomplete=bool(result["counts"]["incomplete"]))


@server.tool(annotations=READ_ONLY)
def audit_permissions() -> dict:
    """Review explicit personal Codex, Claude Code and Antigravity CLI permissions."""
    result = security_audit.audit(_home())
    issues = [{key: row[key] for key in ("id", "agent", "severity", "title", "advice")}
              for row in result["findings"]]
    return dict(checked=result["checked"], missing=result["missing"], findings=issues,
                incomplete=result["checked"] + result["missing"] < len(security_audit.PERSONAL_SOURCES))


def _measure(agent):
    home = _home()
    profile = PROFILES[agent]
    _, skipped = _check_roots(profile, home)
    rows = scanner.scan_agent(profile, home, (), False)
    return rows, skipped or any(not row.size_complete for row in rows)


@server.tool(annotations=READ_ONLY)
def scan_storage(agent: AgentId) -> dict:
    """Measure one agent's home data in logical bytes. Replaces prior preview IDs."""
    global _last_scan
    _last_scan = {}
    rows, incomplete = _measure(agent)
    candidates = {secrets.token_hex(8): row for row in rows if row.cleanable and row.size_complete}
    items = [
        dict(id=token, category=row.category, logical_bytes=row.size,
             debug=row.path.name == "debug" and row.category == "logs")
        for token, row in candidates.items()
    ]
    _last_scan = candidates
    return dict(agent=agent, **first_report.storage_totals(rows, candidates.values()),
                protected_items=len(rows) - len(items),
                candidates=items, incomplete=incomplete)


@server.tool(annotations=READ_ONLY)
def preview_cleanup(item_ids: list[str]) -> dict:
    """Recheck a selection from the latest scan. No files are moved or deleted."""
    previous = _last_scan
    if len(item_ids) > 64 or len(set(item_ids)) != len(item_ids):
        return dict(error="invalid_selection", incomplete=True)
    if any(token not in previous for token in item_ids):
        return dict(error="unknown_or_expired_id", incomplete=True)
    if not item_ids:
        return dict(selected=0, logical_bytes=0, excluded_changed=0, incomplete=False)
    rows, incomplete = _measure(previous[item_ids[0]].agent_id)
    current = {row.path: row for row in rows}
    selected = [previous[token] for token in item_ids
                if current.get(previous[token].path) == previous[token]]
    excluded = len(item_ids) - len(selected)
    return dict(selected=len(selected), logical_bytes=sum(row.size for row in selected),
                excluded_changed=excluded, incomplete=incomplete or bool(excluded))


def client_config(format_name):
    """Print a local snippet on demand. Never read or edit a client's settings."""
    command = sys.executable
    args = [] if getattr(sys, "frozen", False) else [str(Path(__file__).resolve())]
    entry = {"command": command, "args": args}
    if format_name in ("opencode", "opencode-v1", "kilo"):
        servers = {"ai-tweaker": {"type": "local", "command": [command, *args]}}
        return {"mcp": {"servers": servers} if format_name == "opencode" else servers}
    if format_name == "vscode":
        return {"servers": {"ai-tweaker": {"type": "stdio", **entry}}}
    if format_name == "zed":
        return {"context_servers": {"ai-tweaker": entry}}
    return {"mcpServers": {"ai-tweaker": entry}}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--config", choices=("mcp", "antigravity", "vscode", "zed", "opencode", "opencode-v1", "kilo"),
                       help="Print local client JSON including the absolute launch path, then exit")
    reports = {"agents": list_agents, "mcp": diagnose_mcp, "permissions": audit_permissions}
    modes.add_argument("--report", choices=(*reports, "overview"),
                       help="Print the local overview or one read-only JSON report, then exit")
    modes.add_argument("--storage", choices=(*PROFILES, "agy"), help="Print a read-only storage summary, then exit")
    parser.add_argument("--format", choices=("text", "json", "html", "bundle"),
                        help="Overview output (default: text, bundle: text and HTML in JSON)")
    parser.add_argument("--lang", choices=("en", "ru"), help="Overview language (default: system locale)")
    options = parser.parse_args()
    if options.report == "overview":
        language = options.lang or first_report.default_language()
        report = first_report.collect(PROFILES, _home, list_agents, diagnose_mcp, audit_permissions, language)
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        print(first_report.render(report, options.format or "text", language))
        return
    if options.format or options.lang:
        parser.error("--format and --lang require --report overview")
    if options.config:
        result = client_config(options.config)
    elif options.report:
        result = reports[options.report]()
    elif options.storage:
        result = scan_storage("antigravity" if options.storage == "agy" else options.storage)
        # Candidate IDs expire when this process exits.
        result["candidate_count"] = len(result.pop("candidates"))
    else:
        server.run(transport="stdio")
        return
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
