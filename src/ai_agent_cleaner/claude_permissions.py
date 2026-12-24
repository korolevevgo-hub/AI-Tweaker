"""Add explicit Claude Code tool denials without exposing the user's rules."""

import codecs
import json
from decimal import Decimal

from .config_formats import _invalid_constant, _json_edit, _object, _table


# https://code.claude.com/docs/en/permissions
_TOOLS = {
    "bash": ("Bash", "Bash commands", "Deny the Bash tool. PowerShell has a separate rule."),
    "powershell": ("PowerShell", "PowerShell commands", "Deny the built-in PowerShell tool when available."),
    "edit": ("Edit", "File edits", "Deny built-in file edits. Shell commands and external tools can still write files."),
    "web_fetch": ("WebFetch", "Web requests", "Deny WebFetch. Other tools can still access the network."),
    "web_search": ("WebSearch", "Web searches", "Deny the built-in WebSearch tool."),
    "mcp": ("mcp__*", "MCP tools", "Deny calls to MCP tools across all servers. Servers can still start."),
}


def _read(data):
    try:
        text = data.decode("utf-8-sig")
        settings = json.loads(text, object_pairs_hook=_object, parse_constant=_invalid_constant, parse_float=Decimal)
        if not isinstance(settings, dict):
            raise ValueError
        permissions = _table(settings, "permissions")
        for field in ("deny", "allow", "ask"):
            rules = permissions.get(field, [])
            if not isinstance(rules, list) or not all(isinstance(s, str) and s.strip() for s in rules):
                raise ValueError
        return text, settings
    except (ValueError, RecursionError, ArithmeticError):
        raise ValueError("Check the JSON and permissions lists in Claude Code settings.") from None


def _blocked(rule, denied):
    return rule in denied or "*" in denied or (rule in ("Bash", "PowerShell") and f"{rule}(*)" in denied)


def controls(data: bytes) -> list[dict]:
    _, settings = _read(data)
    denied = settings.get("permissions", {}).get("deny", [])
    result = []
    for key, (rule, title, description) in _TOOLS.items():
        blocked = _blocked(rule, denied)
        result.append(dict(id=key, title=title, description=description, blocked=blocked, editable=not blocked,
                           change="permissions.deny + " + json.dumps(rule)))
    return result


def _append(text, rule):
    """Find the deny array in validated JSON, keeping the original rules byte-for-byte."""
    decode = json.JSONDecoder().raw_decode

    def skip(pos):
        while text[pos] in " \t\r\n":
            pos += 1
        return pos

    start = skip(0)
    for field in ("permissions", "deny"):
        pos = skip(start + 1)
        while True:
            name, after = decode(text, pos)
            start = skip(skip(after) + 1)
            if name == field:
                break
            _, after = decode(text, start)
            pos = skip(skip(after) + 1)
    first = skip(start + 1)
    if text[first] == "]":
        return text[:first] + json.dumps(rule) + text[first:]
    _, end = decode(text, start)
    indent = text[start + 1:first]
    pos = len(text[:end - 1].rstrip(" \t\r\n"))
    return text[:pos] + "," + indent + json.dumps(rule) + text[pos:]


def restrict(data: bytes, control_id: str) -> bytes:
    if not isinstance(control_id, str) or control_id not in _TOOLS:
        raise ValueError("Unknown Claude Code restriction.")
    text, settings = _read(data)
    rule = _TOOLS[control_id][0]
    permissions = settings.setdefault("permissions", {})
    denied = permissions.get("deny", [])
    if _blocked(rule, denied):
        raise ValueError("This tool already has a deny rule.")
    try:
        if "deny" in permissions:
            updated = _append(text, rule)
        else:
            updated = _json_edit(text, ("permissions", "deny"), [rule])
        result = updated.encode("utf-8-sig" if data.startswith(codecs.BOM_UTF8) else "utf-8")
        permissions["deny"] = [*denied, rule]
        if _read(result)[1] != settings:
            raise ValueError
        return result
    except (ValueError, IndexError, RecursionError, ArithmeticError):
        raise ValueError("Could not safely update Claude Code permissions.") from None
