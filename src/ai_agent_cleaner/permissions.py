"""Local permission review. Only opaque, version-bound actions can edit agent settings."""

import secrets

from . import antigravity_permissions, claude_permissions, codex_permissions, system_permissions
from .workspace import Conflict, _read, _replace


AGENTS = {
    "codex": ("Codex", ".codex/config.toml", codex_permissions),
    "claude": ("Claude Code", ".claude/settings.json", claude_permissions),
    "antigravity": ("Antigravity CLI", antigravity_permissions.SOURCE, antigravity_permissions),
}


class Permissions:
    def __init__(self, home, *, logs=None):
        self.home = home
        self.logs = logs
        self.actions = {}
        self.last_change = None
        self.recovery = None
        # Keep a bounded stack of original bytes for each agent in memory only.
        self.history = {}

    def inspect(self):
        self.actions.clear()
        agents = []
        for agent, (name, source, adapter) in AGENTS.items():
            info = dict(id=agent, name=name, source="~/" + source, controls=[], undo=None, notice="")
            agents.append(info)
            try:
                data, stamp = _read(self.home / source)
                rows = adapter.controls(data)
            except FileNotFoundError:
                info["notice"] = "No personal settings file found here. Set up the agent first, then refresh."
                self.history.pop(agent, None)
                continue
            except (OSError, ValueError, RecursionError, OverflowError):
                if self.logs is not None:
                    self.logs.record("errors", "permissions.unreadable", agent=agent)
                info["notice"] = "Cannot safely read this file. Check its format, permissions, size and links."
                self.history.pop(agent, None)
                continue
            if agent in self.history:
                version, stack = self.history[agent]
                if version == stamp:
                    key = secrets.token_hex(16)
                    self.actions[key] = (agent, stamp, None, stack[-1][0])
                    info["undo"] = dict(key=key, title=stack[-1][0])
                else:
                    self.history.pop(agent)
                    if self.logs is not None:
                        self.logs.record("security", "permission.history_invalidated", agent=agent)
                    info["notice"] = "The file changed outside this panel. Earlier restrictions can no longer be undone here."
            for row in rows:
                if row["editable"] and not row["blocked"]:
                    key = secrets.token_hex(16)
                    self.actions[key] = (agent, stamp, row["id"], row["title"])
                    row["key"] = key
            info["controls"] = rows
        return dict(agents=agents, system=system_permissions.panels())

    def apply(self, key):
        action = self.actions.get(key) if isinstance(key, str) else None
        if not action:
            raise Conflict("Refresh permissions and review the change again.")
        agent, version, control, title = action
        self.actions.clear()
        _, source, adapter = AGENTS[agent]
        path = self.home / source
        try:
            data, stamp = _read(path)
            if stamp != version:
                raise ValueError
            _, stack = self.history.get(agent, (stamp, []))
            if control is None:
                updated = stack[-1][1]
            else:
                updated = adapter.restrict(data, control)
            new_stamp = _replace(path, version, updated)
        except (ValueError, OSError, RecursionError, OverflowError, IndexError, KeyError, TypeError):
            raise Conflict("Cannot safely update these settings. Refresh and check for edits, links or permissions.") from None
        if control is None:
            _, _, restored = stack.pop()
            self.last_change = (agent, restored, True)
        else:
            stack.append((title, data, control))
            self.last_change = (agent, control, False)
        if stack:
            self.history[agent] = (new_stamp, stack)
        else:
            self.history.pop(agent, None)
        if self.recovery:
            self.recovery.record(("personal", self.home), source, "permissions",
                                 "restore" if control is None else "restrict", version, new_stamp, data)
            if self.recovery.warning:
                return {"changed": True, "recoveryWarning": True}
        return {"changed": True}
