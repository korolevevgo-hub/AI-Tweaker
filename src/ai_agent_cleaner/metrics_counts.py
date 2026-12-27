"""Reduce one complete workspace inspection to fixed, non-identifying counters."""

from typing import Optional

from .config_formats import CLAUDE_PERSONAL


_MCP = {
    "Codex": "mcp_codex",
    "Claude Code": "mcp_claude",
    "Gemini CLI": "mcp_gemini",
    "Cursor": "mcp_cursor",
    "VS Code": "mcp_vscode",
    "Claude Code / Copilot": "mcp_shared",
}
_RULES = {"Codex", "Claude Code", "Gemini CLI", "Cursor", "Qwen Code", "GitHub Copilot", "Shared"}
_SHARED = {"Claude Code / Copilot", "Shared"}


def inventory_counts(result: dict) -> Optional[dict]:
    """Count configured entries, including zero, without inferring which servers run.

    An entry in two clients counts twice. Shared files cannot establish which
    clients use them. A skipped file makes the whole sample incomplete.
    """
    if not isinstance(result, dict) or result.get("warnings") != []:
        return None
    scope, items = result.get("scope"), result.get("items")
    if type(scope) is not str or scope not in ("personal", "project") or not isinstance(items, list):
        return None

    counts = dict.fromkeys(_MCP.values(), 0)
    counts.update(scope=scope, mcp_total=0, mcp_disabled=0, mcp_unknown=0,
                  extensions_total=0, extensions_disabled=0, rules_total=0, rules_disabled=0)
    agents = set()
    for item in items:
        if not isinstance(item, dict) or "enabled" not in item:
            return None
        kind, agent, enabled = item.get("kind"), item.get("agent"), item["enabled"]
        if type(agent) is not str or type(kind) is not str:
            return None
        if kind == "mcp" and agent in _MCP:
            if scope == "personal" and agent in ("VS Code", "Claude Code / Copilot"):
                return None
            if agent == "Claude Code" and (scope != "personal" or item.get("source") != CLAUDE_PERSONAL):
                return None
            if agent in ("Codex", "Gemini CLI"):
                if type(enabled) is not bool:
                    return None
            elif enabled is not None:
                return None
            counts[_MCP[agent]] += 1
            counts["mcp_total"] += 1
            if enabled is False:
                counts["mcp_disabled"] += 1
            elif enabled is None or agent == "Gemini CLI":
                # Not excluded in Gemini does not establish that it is allowed.
                counts["mcp_unknown"] += 1
        elif kind == "extensions" and agent in ("Codex", "Claude Code") and type(enabled) is bool:
            counts["extensions_total"] += 1
            counts["extensions_disabled"] += int(not enabled)
        elif kind == "rules" and scope == "project" and agent in _RULES and type(enabled) is bool:
            counts["rules_total"] += 1
            counts["rules_disabled"] += int(not enabled)
        else:
            return None
        if agent not in _SHARED:
            agents.add(agent)
    # Keep prior snapshots byte-compatible when no personal Claude MCP exists.
    if not counts["mcp_claude"]:
        del counts["mcp_claude"]
    counts["agents_count"] = len(agents)
    return counts
