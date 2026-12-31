"""Narrow personal Antigravity CLI settings. The Antigravity App has separate rules."""

import codecs
import json
from decimal import Decimal

from .claude_permissions import _append as _append_deny
from .config_formats import _boolean, _invalid_constant, _json_edit, _object, _table


# https://antigravity.google/schemas/v1/settings.json
# https://antigravity.google/docs/permissions/?tab=cli
SOURCE = ".gemini/antigravity-cli/settings.json"
_POLICIES = ("request-review", "proceed-in-sandbox", "always-proceed", "strict")
_SETTINGS = {
    "strict": ("toolPermission", "strict", "Tool approval",
               "Require approval for every tool call, even when an allow rule matches. Denied actions stay blocked."),
    "workspace": ("allowNonWorkspaceAccess", False, "Access outside the workspace",
                  "Turn off Non-Workspace Access. Auto mode and explicit rules can still allow some access."),
}
_DENIALS = {
    "command": ("command(*)", "Terminal commands", "Deny all command tool calls in Antigravity CLI."),
    "mcp": ("mcp(*)", "MCP tools", "Deny calls to every MCP tool, including AI Tweaker. Servers can still start."),
}


def _read(data):
    try:
        text = data.decode("utf-8-sig")
        config = json.loads(text, object_pairs_hook=_object, parse_constant=_invalid_constant, parse_float=Decimal)
        if not isinstance(config, dict) or config.get("toolPermission", "request-review") not in _POLICIES:
            raise ValueError
        _boolean(config.get("allowNonWorkspaceAccess", False))
        permissions = _table(config, "permissions")
        for field in ("deny", "ask", "allow"):
            rules = permissions.get(field, [])
            if not isinstance(rules, list) or not all(isinstance(s, str) and s.strip() for s in rules):
                raise ValueError
        return text, config
    except (ValueError, RecursionError, ArithmeticError):
        raise ValueError("Check the JSON and permissions in Antigravity CLI settings.") from None


def controls(data):
    _, config = _read(data)
    rows = []
    for key, (field, value, title, description) in _SETTINGS.items():
        blocked = config.get(field) == value
        unset = key == "workspace" and field not in config
        rows.append(dict(id=key, title=title, description=description, blocked=blocked,
                         editable=not blocked and not unset, change=json.dumps({field: value}),
                         hint="Off by default when unset." if unset else ""))
    denied = config.get("permissions", {}).get("deny", [])
    for key, (rule, title, description) in _DENIALS.items():
        rows.append(dict(id=key, title=title, description=description, blocked=rule in denied,
                         editable=rule not in denied, change="permissions.deny + " + json.dumps(rule)))
    return rows


def restrict(data, control_id):
    if not any(row["id"] == control_id and row["editable"] for row in controls(data)):
        raise ValueError("This restriction is not available.")
    text, expected = _read(data)
    if control_id in _SETTINGS:
        field, value, *_ = _SETTINGS[control_id]
        updated = _json_edit(text, (field,), value)
        expected[field] = value
    else:
        rule = _DENIALS[control_id][0]
        permissions = expected.setdefault("permissions", {})
        if "deny" in permissions:
            updated = _append_deny(text, rule)
        else:
            updated = _json_edit(text, ("permissions", "deny"), [rule])
        permissions.setdefault("deny", []).append(rule)
    result = updated.encode("utf-8-sig" if data.startswith(codecs.BOM_UTF8) else "utf-8")
    if _read(result)[1] != expected:
        raise ValueError("Unexpected change to Antigravity CLI settings.")
    return result
