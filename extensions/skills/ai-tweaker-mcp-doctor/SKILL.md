---
name: ai-tweaker-mcp-doctor
description: Check personal MCP configuration with AI Tweaker for duplicate servers, conflicting definitions and unsafe connections. Use for «проверь дубли MCP в Qwen и GigaCode» or similar requests.
---

# MCP Doctor

Check `get_capabilities` for the supported `mcp_agents`, then use the AI Tweaker MCP tool `diagnose_mcp`. If unavailable, ask the user to check the AI Tweaker connection in the client’s MCP server list and stop. Do not run configured commands, read files through the shell, probe endpoints or change settings.

Explain which personal settings were checked. For Google Antigravity (agy), the personal check covers its global MCP file. Project and plugin declarations have separate scopes. Use the fixed source labels and one-based entry numbers to identify a pair. A duplicate means matching commands and arguments or URLs. A conflict means the same name points to different destinations. Neither proves a mistake. Review credential exposure, trust and unencrypted connections before suggesting a comparison of duplicates. Never ask for secrets.

Flag incomplete sources and omitted rows. Distinguish zero entries from a successful clean check. This check covers personal configuration files only. It cannot confirm live connectivity, extension-provided servers or effective access. Reply in the user's language.

Example — «Записи № 1 в Qwen и № 2 в GigaCode ведут к одному серверу. Это может быть намеренно, если он нужен в обоих клиентах. Настройки не изменялись.»
