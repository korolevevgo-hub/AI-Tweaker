"""Read-only checks of explicit settings. Never return file data or resolve MCP hosts."""

import ipaddress
import os
import stat
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from . import antigravity_permissions, claude_permissions, codex_permissions, config_formats
from .config_formats import CLAUDE, CODEX, _boolean, _named
from .workspace import _read, _root


_SHARED_MCP = ".mcp.json"
_SOURCES = {
    CODEX: ("codex", "Codex", "Codex settings"),
    CLAUDE[0]: ("claude", "Claude Code", "Claude Code settings"),
    CLAUDE[1]: ("claude_local", "Claude Code", "Local Claude Code overrides"),
    _SHARED_MCP: ("shared_mcp", "Claude Code / Copilot", "Shared MCP settings"),
    antigravity_permissions.SOURCE: ("antigravity", "Antigravity CLI", "Antigravity CLI settings"),
    **{source: ("agymcp", config_formats.ANTIGRAVITY_NAME, "Antigravity MCP settings")
       for source in config_formats.ANTIGRAVITY_CONFIGS},
}
PERSONAL_SOURCES = (CODEX, CLAUDE[0], antigravity_permissions.SOURCE, config_formats.ANTIGRAVITY)
_PROJECT_SOURCES = (CODEX, *CLAUDE, _SHARED_MCP, config_formats.ANTIGRAVITY_PROJECT)
_ORDER = {"high": 0, "warning": 1, "info": 2}


def _remote_http(url):
    if not isinstance(url, str) or not url.strip():
        raise ValueError
    address = urlsplit(url.strip())
    if address.scheme != "http":
        return False
    if not address.hostname:
        raise ValueError
    host = address.hostname.rstrip(".")
    if host == "localhost":
        return False
    try:
        return not ipaddress.ip_address(host).is_loopback
    except ValueError:
        return True


def _check_servers(config, key, report, *, antigravity=False):
    for _, server in _named(config, key):
        if key == "mcp_servers" and not _boolean(server.get("enabled", True)):
            continue
        if antigravity and not config_formats.antigravity_enabled(server):
            continue
        url_key = "serverUrl" if antigravity and "serverUrl" in server else "url"
        if url_key in server and _remote_http(server[url_key]):
            report("http", "warning", "Unencrypted MCP connection",
                   "A non-loopback MCP URL uses HTTP. Requests and responses may be visible on the network.",
                   "Use an HTTPS endpoint or disable the server until you can verify its transport.", "mcp")


def _check_codex(config, report):
    mode = config.get("sandbox_mode")
    profile = config.get("default_permissions")
    if (mode is not None and not isinstance(mode, str)) or (profile is not None and not isinstance(profile, str)):
        raise ValueError
    if mode == "danger-full-access" or profile == ":danger-full-access":
        _, _, custom = codex_permissions.sandbox_profile(config)
        report("full_access", "high", "Full access requested",
               "The selected mode removes filesystem and network sandbox limits for commands.",
               "Choose a read-only or workspace sandbox unless you have separate isolation.",
               "manual" if custom else "codex")
    if mode in (None, "workspace-write") and config.get("sandbox_workspace_write", {}).get("network_access"):
        report("network", "warning", "Shell network access enabled",
               "In workspace-write mode, commands can send project data over the network.",
               "Disable shell network access if your workflow does not require it.", "codex")
    if "profile" in config or profile not in (None, ":read-only", ":workspace", ":danger-full-access"):
        report("profile", "info", "Review the selected profile",
               "This audit does not resolve custom permission profiles or profile overrides.",
               "Review the active profile in Codex before relying on its restrictions.")
    _check_servers(config, "mcp_servers", report)


def _check_claude(config, personal, report):
    permissions = config.get("permissions", {})
    mode = permissions.get("defaultMode")
    if mode is not None and not isinstance(mode, str):
        raise ValueError
    if mode == "bypassPermissions" and permissions.get("disableBypassPermissionsMode") != "disable":
        if personal:
            report("bypass", "high", "Permission prompts bypassed by default",
                   "The default mode requests permission to skip most prompts, including protected file changes.",
                   "Restore the default permission mode unless Claude Code runs in an isolated environment.")
        else:
            report("bypass", "info", "Project requests permission bypass",
                   "Current Claude Code versions ignore this project default. Older versions can honor it.",
                   "Remove the bypass setting and review the mode shown in Claude Code.")
    if _boolean(config.get("enableAllProjectMcpServers", False)):
        report("auto_mcp", "high", "Automatic approval of project MCP servers",
               "This setting approves project MCP entries by default. Local servers can execute commands.",
               "Turn off enableAllProjectMcpServers and approve trusted servers individually.")
    allowed = permissions.get("allow", [])
    for tool in ("Bash", "PowerShell"):
        if tool not in allowed and f"{tool}(*)" not in allowed:
            continue
        if any(claude_permissions._blocked(tool, permissions.get(key, [])) for key in ("deny", "ask")):
            continue
        report(tool.lower(), "warning", f"Broad {tool} permission",
               f"An allow rule covers every {tool} command. Other rules may still limit access.",
               "Narrow the allow rule to trusted commands or deny this tool.", "claude")


def _check_antigravity(config, report):
    policy = config.get("toolPermission")
    if policy == "always-proceed":
        report("proceed", "high", "Automatic tool approval",
               "Antigravity CLI can run commands and use web and MCP tools without asking.",
               "Choose strict approval to review each tool call.", "antigravity")
    if config.get("allowNonWorkspaceAccess"):
        report("workspace", "warning", "Access outside the workspace",
               "The CLI explicitly allows access beyond your project, subject to other rules.",
               "Turn off Non-Workspace Access unless you need it.", "antigravity")
    if policy == "strict":
        return
    rules = config.get("permissions", {})
    # Only flag explicit global wildcards that are not superseded by a global ask or deny.
    broad = set(rules.get("allow", [])) - set(rules.get("ask", [])) - set(rules.get("deny", []))
    for action, title in (("command", "All terminal commands allowed"), ("mcp", "All MCP tools allowed")):
        if f"{action}(*)" in broad:
            report(action, "warning", title,
                   "A wildcard approves this whole tool category. More specific rules can still restrict it.",
                   "Narrow the allow rule or require approval for every tool call.", "antigravity")
    if broad.intersection({"read_file(*)", "write_file(*)", "read_url(*)", "execute_url(*)", "unsandboxed(*)"}):
        report("wildcard", "warning", "Broad Antigravity permissions",
               "A wildcard covers all files, sites or commands outside the sandbox.",
               "Narrow the allow rule or require approval for every tool call.", "antigravity")


def audit(home: Path, project: Optional[Path] = None) -> dict:
    """Audit one validated location without changing the workspace or pending edits."""
    personal = project is None
    scope = "personal" if personal else "project"
    root = _root(home, scope, None if personal else str(project))
    findings = {}
    checked = missing = 0
    for source in PERSONAL_SOURCES if personal else _PROJECT_SOURCES:
        prefix, agent, label = _SOURCES[source]

        def report(code, severity, title, description, advice, tab="manual"):
            # Repeated servers produce one finding. All text is from fixed, local choices.
            key = f"{prefix}_{code}"
            if not personal and tab in ("claude", "codex"):
                tab = "manual"
            findings[key] = dict(id=key, severity=severity, agent=agent, title=title,
                                 description=description, advice=advice, tab=tab)
            if source in CLAUDE and not personal:
                context = "Local overrides" if source == CLAUDE[1] else "Shared project settings"
                findings[key]["title"] += f" · {context}"

        try:
            data, (version, _) = _read(root / source)
        except FileNotFoundError:
            missing += 1
            continue
        except (ValueError, OSError):
            report("unreadable", "warning", f"{label} could not be read",
                   "This file could not be checked safely.",
                   "Review file access, size and links, then run the audit again.")
            continue
        if os.name == "posix" and version[-1] & stat.S_IWOTH:
            report("writable", "high", f"{label} allow writes by others",
                   "The file mode permits writes by other users who can reach the file.",
                   "Review ownership and remove write access for other users.")
        try:
            if source == CODEX:
                _check_codex(codex_permissions._document(data)[1], report)
            elif source == antigravity_permissions.SOURCE:
                _check_antigravity(antigravity_permissions._read(data)[1], report)
            elif source in config_formats.ANTIGRAVITY_CONFIGS:
                config = config_formats._decode(source, data.decode("utf-8-sig"))
                _check_servers(config, "mcpServers", report, antigravity=True)
            else:
                config = claude_permissions._read(data)[1]
                if source == _SHARED_MCP:
                    _check_servers(config, "mcpServers", report)
                else:
                    _check_claude(config, personal, report)
        except (ValueError, RecursionError, OverflowError):
            report("invalid", "warning", f"{label} could not be fully checked",
                   "The file format or a setting is invalid or unsupported.",
                   "Check the file in the agent and run the audit again.")
        else:
            checked += 1
    rows = sorted(findings.values(), key=lambda row: _ORDER[row["severity"]])
    return dict(scope=scope, checked=checked, missing=missing, findings=rows)
