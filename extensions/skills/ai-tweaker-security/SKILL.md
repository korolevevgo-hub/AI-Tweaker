---
name: ai-tweaker-security
description: Review explicit personal Codex and Claude Code permissions using AI Tweaker. Use for sandbox, broad command permissions or «проверь разрешения Codex и Claude Code».
---

# Security Review

Run `audit_permissions` from AI Tweaker for a read-only review. If the tool is unavailable, suggest checking the AI Tweaker connection in the client’s MCP server list and stop. Do not fall back to shell access, request raw configuration or apply edits.

Report the number of files checked and missing. Lead with high severity findings, explain the practical consequence and suggest one manual check based on the returned advice. Flag invalid and inaccessible files as gaps. A missing file does not establish a safe default.

The audit covers personal Codex and Claude Code settings only. When asked about any other client’s permissions, state this limitation and offer a separate MCP configuration check. Do not infer the effective sandbox, project overrides or current process permissions. Reply in the user's language.

Example — «В Codex запрошен полный доступ. Проверь, нужен ли он для этой задачи. Настройки Claude Code прочитать не удалось, поэтому проверка неполная.»
