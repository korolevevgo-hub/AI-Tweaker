# How many MCP entries does a typical installation have?

Start with the [GA4, Tag Manager and relay setup](setup.md). The published 0.3.0
builds do not collect these events.

## Quick view in Google Analytics 4

1. In **Admin → Data display → Custom definitions**, register `surface` and `scope` as [event-scoped dimensions](https://support.google.com/analytics/answer/14239696?hl=en). Create a [custom metric](https://support.google.com/analytics/answer/14239619?hl=en) for `mcp_total` with the Standard unit. Allow 24–48 hours for reporting.
2. In **Explore → Free form**, add **Date** as rows and **Event count** and your MCP metric as values. Filter **Event name** to `inventory_snapshot`, **surface** to `desktop` and **scope** to `personal`. Save this [exploration](https://support.google.com/analytics/answer/9327972?hl=en) to monitor coverage and totals.
3. Dividing the MCP sum by event count gives the average per snapshot. Installations that report more often carry more weight. Use the query below to give each installation one vote.

## Installation-level dashboard in BigQuery

1. Enable [BigQuery Export](https://support.google.com/analytics/answer/9823238?hl=en) before the measurement period. In **Admin → Product links → BigQuery Links → Link**, choose the Cloud project and dataset location. Include the web stream receiving desktop events, keep `inventory_snapshot` included and choose **Daily**. Review storage and query costs before enabling. The GA4 custom definitions above are optional for raw export.
2. Wait for the first daily table, normally within 24 hours of linking. In BigQuery, paste [the GoogleSQL query](mcp-per-installation.sql), replace `YOUR_PROJECT.analytics_123456789` with your project and GA4 dataset, and replace both `UTC` values with the property's reporting time zone. Leave `events_*` intact.
3. Run and save the query. Display the four output columns together in a table. The rolling window covers the previous 30 calendar days through yesterday. Only [daily tables](https://support.google.com/analytics/answer/7029846?hl=en) count. The query excludes streaming tables to avoid duplicates. Yesterday's table may arrive late and the last three days can change. Early results only cover available export days.

Each consenting installation contributes its latest valid personal snapshot by `event_timestamp`. The app sends a random client ID through the relay. The query groups by [`user_pseudo_id`](https://developers.google.com/analytics/bigquery/basic-queries) because the app does not set `user_id`. Zero counts qualify. Missing, negative, duplicate or non-integer count parameters are skipped. With no valid snapshots the sample size is zero and the other fields are null.

The sample covers installations that inspected personal settings successfully. One person can have multiple installations or receive a new ID after opting out and back in. Entries in different clients count separately even when their names match. They describe configuration, and a server may never have run.

## Other views

- For projects, duplicate the query and change `'personal'` to `'project'`. Label it **Latest sampled project per installation**. No project identifier is sent, so a per-project average across every folder is unavailable. Keep this sample separate from personal settings.
- For a client breakdown, duplicate the query and replace `'mcp_total'` with `'mcp_codex'`, `'mcp_gemini'` or `'mcp_cursor'`. The project scope also includes `mcp_vscode` and `mcp_shared`. Retain zeroes to measure the whole sample.
- Personal snapshots include `mcp_claude` only when Claude Code has at least one top-level MCP entry. These read-only entries also count toward `mcp_total` and `mcp_unknown`. Nested project settings are excluded. For a Claude average, filter to versions supporting this field and treat its absence as zero on valid personal snapshots. Filtering to events with the field would exclude installations with zero entries. The app sends only counts after opt-in. Server names, commands, URLs and paths stay local.

## Check the numbers

For four installations with personal counts **A** 3 then 12, **B** 0, **C** 10 and **D** 4, the sample is `[0, 4, 10, 12]`. A later project snapshot or a missing count for A leaves the result unchanged.

| sample_n | mean_mcp | median_mcp | pct_above_10 |
| ---: | ---: | ---: | ---: |
| 4 | 6.5 | 7 | 25 |
