# Connect AI Tweaker to Google Analytics 4

The website and the desktop app have independent consent settings. Either can work without the other. The public website uses Google Tag Manager. The desktop app sends a small JSON report to a dedicated HTTPS endpoint. It never loads Google JavaScript.

## 1. Check the Google Analytics destination

AI Tweaker uses the GA4 web stream `G-6LPX85RT52` for `https://korolevevgo-hub.github.io/AI-Tweaker/`. The website loads container `GTM-TXS6G9FB` after consent. The desktop relay uses the same public measurement ID in [wrangler.toml](../../relay/wrangler.toml) with its own server-only API secret. Desktop events carry `surface=desktop`. The two clients share no installation ID or cookie.

Enable daily BigQuery export before the measurement period if you need a [30-day average per installation](README.md). Review costs and retention settings first.

## 2. Check the website container

In [Google Tag Manager](https://tagmanager.google.com/), select `GTM-TXS6G9FB`. Verify that **AI Tweaker · GA4 · Website** is the only Google Analytics tag for `G-6LPX85RT52`. Its trigger is **Initialization – All Pages**. Keep the initial page view. Disable user-provided data and automatic detection of history changes, scrolls, outbound clicks, forms, videos and file downloads. Advertising consent stays denied.

After opt-in, the site loads the container once. It uses [Google tag event commands](https://developers.google.com/tag-platform/gtagjs/routing) with an explicit `send_to` destination and `surface=website`. Avoid duplicate GA4 event tags, a separate Google loader, tracking pixels or a noscript iframe.

| Event name | Source | Meaning |
| --- | --- | --- |
| `page_view` | Google Analytics tag | Initial page view after consent |
| `site_demo` | `kind` | A visitor tried the MCP, extension or rule switch |
| `site_download_click` | `download_platform` | A visitor clicked one of the four verified package links |

Before publishing, check the deployed site in Tag Assistant with the container draft. Verify zero GTM requests before consent, one page view after consent and one matching event for each interaction. Check **Site analytics → Turn off** in the footer and reload. The local offline preview never loads this container. A different container or measurement ID requires fresh website consent.

Register event-scoped dimensions for fields you plan to explore in GA4. A download click measures interest. GitHub has separate asset download counts. Neither establishes that the program ran.

## 3. Connect the desktop app

1. Deploy the [relay](../../relay/README.md) with the server-only Measurement Protocol secret created for `G-6LPX85RT52`. The supplied implementation targets Cloudflare Workers. Enter the secret through the provider's private prompt. Never paste the secret into the app, a GitHub variable, the website or a chat.
2. In GitHub **Settings → Secrets and variables → Actions → Variables**, set `AI_TWEAKER_METRICS_HOST` to the HTTPS hostname only. The client always uses `POST /v1/events`. Local source runs and builds use the environment variable of the same name.
3. Build a new application with the manual workflow. Pull request builds and packaged launch tests disable sending. Existing downloads, including 0.3.0, stay unchanged. A build without a host can still preview counts locally.
4. Use a disposable project and a test property for the first live check. Open **Privacy** to review the counters and choose **Turn on sharing**. Check the relay status and then check GA4 for the event. A successful relay response alone cannot establish that GA4 processed the payload. Turn sharing off again when done.

## What the app sends

Every report includes a random installation ID, a launch session ID, app version, OS family and architecture. The relay uses the connecting IP for rate limiting and omits it from the Analytics payload. Server names, project identities, paths, commands, account details, file contents and exception text stay local.

| Event | When | Additional data |
| --- | --- | --- |
| `app_active` | The UI checks sharing status or sharing is enabled, at most once per UTC day | None |
| `inventory_snapshot` | First complete inspection per UTC day and scope, or the current complete preview at opt-in | Scope, MCP counts by supported client, disabled and unknown-state MCP counts, extension and rule totals and disabled counts, client count |
| `setting_changed`, `setting_undone` | A change succeeds | Scope and category |
| `cleanup_completed` | Items move to the Trash | Item count and estimated logical size in whole MiB |
| `operation_failed` | An inspection fails, a change conflicts or cleanup is interrupted | A fixed category only |

A matching entry in two clients counts twice. Gemini exclusions count as disabled. Other Gemini entries and read-only configurations have unknown effective status. The app never probes a server to infer whether it runs. The client count includes agents with attributable entries and excludes ambiguous shared files.

The app stores consent, the installation ID and delivery timestamps in `~/.ai-tweaker/metrics.sqlite3`. It keeps no event history on disk. A bounded in-memory queue discards reports on shutdown, network failure or overload. Each daily slot is reserved before attempting delivery. A failed daily report can therefore be missing. Disabling sharing clears the local ID and suppresses queued events. A request already in flight can finish. Previously received reports follow the provider's retention policy. The next opt-in creates a new ID.
