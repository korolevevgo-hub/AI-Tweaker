# Token and cost estimates

**Usage** reads the local counters recorded by Codex and Claude Code when you open
or refresh the view or change the reporting period. Switch between today, seven
days and thirty days. Days start at local midnight. The last activity time is the
latest token record in the selected period, not the last time the application ran.

## Coverage and privacy

The reader looks under `~/.codex/sessions` and `~/.claude/projects` (including
Claude subagents). It parses local JSONL files in memory. The UI receives counts,
model identifiers, project folder names and timestamps. It never receives prompts,
responses or full session paths. Identical project basenames are grouped together.
A project or model that cannot be identified is shown as unknown. These reports
are excluded from optional analytics, diagnostic logs and feedback attachments.
Closing the app discards the report. Custom rate overrides are stored locally in
`~/.ai-tweaker/rates.json`.

A scan is limited to 24,000 directory entries, 2,000 files, 256 MiB read, 2 MiB
per line, 50,000 records and about three seconds. Recent files are read first.
The app flags incomplete scans, malformed records and unsafe files it skips.
Missing or deleted sessions, custom storage paths, cloud-only runs, archived
sessions, unsupported formats and unrecorded calls may be absent without warning.

## Counting rules

Codex input includes cached tokens. The reader separates those categories and
counts reasoning as part of output. It computes differences between cumulative
snapshots and falls back to the last usage record after a reset when available.
Claude Code reports cache reads and creation separately from uncached input.
Repeated streaming snapshots of the same message contribute once. The total is
uncached input + cache reads + cache writes + output.

## Interpreting cost

This is a local estimate of the equivalent text API cost in USD. Multiply each
token category by its rate per million and divide by one million. Only matching
model IDs get defaults. Unpriced tokens are counted separately and excluded
from the subtotal. An entirely unpriced period shows a dash.

Select **Model rates** to set your own prices for a particular model and agent.
Zero marks a category as free. A blank category in an override is unpriced.
Clear all four fields to remove the override. Prices recalculate the entire
displayed history, including past days. No billing credentials are needed.

The bundled reference prices were checked on 2026-12-27. They assume standard
short-context requests, a 30-minute cache write for supported GPT-6 models and
a five-minute write for Claude. They omit subscription allowances, long-context
surcharges, discounts, service tiers, regional pricing, taxes, tools and other
fees. Check your provider's invoice for actual charges.

- [OpenAI standard text pricing](https://developers.openai.com/api/docs/pricing/)
- [GPT-5 Codex](https://developers.openai.com/api/docs/models/compare?model=gpt-5-codex), [5.2 Codex](https://developers.openai.com/api/docs/models/gpt-5.2-codex), [5.3 Codex](https://developers.openai.com/api/docs/models/gpt-5.3-codex), [5.4](https://developers.openai.com/api/docs/models/gpt-5.4), [5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini) and [5.5](https://developers.openai.com/api/docs/models/gpt-5.5)
- [Claude API and prompt caching prices](https://platform.claude.com/docs/en/about-claude/pricing)
