---
name: ai-tweaker-cleanup
description: Estimate local AI agent storage and preview a cleanup with AI Tweaker. Use for leftover profiles, cache sizes or log selection, including «что осталось от Claude» and «сколько места можно освободить».
---

# Cleanup Inspector

Use only the AI Tweaker MCP tools for this read-only preview. If unavailable, explain how to check the AI Tweaker connection in the client’s MCP server list and stop. Do not inspect files through the shell, ask for a config dump or delete anything.

1. Use `get_capabilities` to check `storage_agents`. If the requested profile is missing from this list, explain the limit and stop. If the agent is unclear, call `list_agents` and clarify which profile to inspect. Finding data does not prove that the agent is installed or running.
2. Call `scan_storage` for one supported agent at a time. Use `antigravity` for Google Antigravity (agy). Its CLI cache contains session history and stays protected. Separate protected bytes from eligible cache and logs. A missing cleanup rule leaves the data protected. Mention partial scans and avoid extrapolating to the whole machine.
3. If the user wants a preview, select only matching candidate IDs. Exclude items marked `debug` when asked to keep debug logs. Call `preview_cleanup` before scanning another agent. Never expose IDs as filenames. If the selection expired or files changed, explain the exclusion and rescan before quoting a fresh estimate.
4. Report logical sizes in MiB (1 MiB = 1,048,576 bytes). Actual free space can differ. Answer in the user's language and make clear that nothing changed.

Example — «Из 496 МиБ оставляем 19 МиБ журналов debug. В предварительный список вошли три папки на 477 МиБ. Файлы остались на месте.»
