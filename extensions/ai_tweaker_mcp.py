"""Read-only stdio adapter for the AI Tweaker desktop core. No HTTP service."""

import secrets
from dataclasses import replace
from pathlib import Path
from typing import Literal

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from ai_agent_cleaner import catalog, doctor, scanner, security_audit, workspace
from ai_agent_cleaner.models import Finding


VERSION = "0.1.0"
server = MCPServer("ai-tweaker", version=VERSION, log_level="CRITICAL")
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                            idempotentHint=True, openWorldHint=False)
AgentId = Literal["claude", "codex", "cursor", "copilot", "gemini", "qwen",
                  "gigacode", "kimi", "aider", "continue"]
TOOLS = ("get_capabilities", "list_agents", "diagnose_mcp", "audit_permissions",
         "scan_storage", "preview_cleanup")


def _personal_paths(paths):
    # Do not expand system, environment, executable or project locations.
    return tuple(path for path in paths if path.startswith("~/") and ".." not in Path(path).parts)


def _profiles():
    return {
        key: replace(agent, paths=_personal_paths(agent.paths), commands=(), globs=(),
                     cache_paths=_personal_paths(agent.cache_paths),
                     log_paths=_personal_paths(agent.log_paths), project_markers=())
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
        found |= info is not None
    return found, incomplete


@server.tool(annotations=READ_ONLY)
def get_capabilities() -> dict:
    """Report version, scope and supported checks without scanning the home directory."""
    return dict(version=VERSION, scope="personal", read_only=True, tools=list(TOOLS),
                storage_agents=list(PROFILES), permission_agents=["codex", "claude"],
                mcp_agents=["codex", "claude", "gemini", "cursor", "qwen", "gigacode"])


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
    """Review explicit personal Codex and Claude Code permissions only."""
    result = security_audit.audit(_home())
    issues = [{key: row[key] for key in ("id", "agent", "severity", "title", "advice")}
              for row in result["findings"]]
    return dict(checked=result["checked"], missing=result["missing"], findings=issues,
                incomplete=result["checked"] + result["missing"] < 2)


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
    total = sum(row.size for row in rows)
    eligible = sum(row.size for row in candidates.values())
    return dict(agent=agent, logical_bytes=total, eligible_bytes=eligible,
                protected_bytes=total - eligible, protected_items=len(rows) - len(items),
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


if __name__ == "__main__":
    server.run(transport="stdio")
