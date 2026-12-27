"""Restrict specific Codex defaults without changing approval policy or custom profiles."""

import codecs

import tomlkit


_BUILTIN_MODES = {
    ":workspace": "workspace-write",
    ":danger-full-access": "danger-full-access",
    ":read-only": "read-only",
}


def _document(data):
    try:
        document = tomlkit.loads(data.decode("utf-8-sig"))
        config = document.unwrap()
        sandbox = config.get("sandbox_workspace_write", {})
        if not isinstance(sandbox, dict) or type(sandbox.get("network_access", False)) is not bool:
            raise ValueError
        return document, config
    except Exception:
        raise ValueError("Check the format of the Codex settings file.") from None


def sandbox_profile(config):
    """Classify the default sandbox consistently for the audit and editor."""
    profile = config.get("default_permissions")
    mode = config.get("sandbox_mode")
    # The newer permission profiles are mutually exclusive with sandbox_mode.
    builtin = (isinstance(profile, str) and profile in _BUILTIN_MODES
               and "sandbox_mode" not in config and "sandbox_workspace_write" not in config)
    custom = ("permissions" in config or "profile" in config
              or ("default_permissions" in config and not builtin)
              or mode not in (None, "workspace-write", "read-only", "danger-full-access"))
    # Only the supported, explicit personal default is safe to show in a comparison.
    # Custom profile names and configuration values must stay out of the response.
    current = _BUILTIN_MODES[profile] if builtin else mode
    return current, builtin, custom


def controls(data):
    _, config = _document(data)
    current, builtin, custom = sandbox_profile(config)
    network = config.get("sandbox_workspace_write", {}).get("network_access")
    search = config.get("web_search")
    readonly = current == "read-only"
    read_change = 'default_permissions = ":read-only"' if builtin else 'sandbox_mode = "read-only"'
    network_editable = not (custom or builtin) and current in (None, "workspace-write")
    search_known = search in (None, "cached", "live", "indexed", "disabled")
    return [
        dict(id="readonly", title="Read-only sandbox", blocked=readonly, change=read_change,
             description="Set the default command sandbox to read-only. This does not block reading files or approved exceptions.",
             current=None if custom else current or "default", editable=not custom and not readonly,
             hint="Review the selected profile in Codex." if custom and not readonly else ""),
        dict(id="network", title="Shell network access", blocked=network_editable and network is False,
             change="sandbox_workspace_write.network_access = false",
             description="Block outbound connections for sandboxed commands in workspace-write mode. Does not cover MCP or web search.",
             editable=network_editable and network is not False,
             hint="Applies only to the standard workspace-write sandbox." if not network_editable else ""),
        dict(id="search", title="Web search", blocked=search == "disabled", change='web_search = "disabled"',
             description="Disable the built-in search tool, including cached results.",
             editable=search_known and search != "disabled",
             hint="Review the search setting in Codex." if not search_known else ""),
    ]


def restrict(data, control_id):
    if not any(row["id"] == control_id and row["editable"] for row in controls(data)):
        raise ValueError("This restriction is not available.")
    document, expected = _document(data)
    if control_id == "network":
        if "sandbox_workspace_write" not in document:
            document["sandbox_workspace_write"] = tomlkit.table()
        document["sandbox_workspace_write"]["network_access"] = False
        expected.setdefault("sandbox_workspace_write", {})["network_access"] = False
    else:
        key, value = "web_search", "disabled"
        if control_id == "readonly":
            key, value = (("default_permissions", ":read-only") if "default_permissions" in expected
                          else ("sandbox_mode", "read-only"))
        document[key] = value
        expected[key] = value
    updated = tomlkit.dumps(document)
    if b"\r\n" in data and b"\n" not in data.replace(b"\r\n", b""):
        updated = updated.replace("\r\n", "\n").replace("\n", "\r\n")
    result = updated.encode("utf-8-sig" if data.startswith(codecs.BOM_UTF8) else "utf-8")
    if _document(result)[1] != expected:
        raise ValueError("Unexpected change to Codex settings.")
    return result
