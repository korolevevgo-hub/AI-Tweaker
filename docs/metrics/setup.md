# Connect AI Tweaker to Google Analytics 4

The website and the desktop app have independent consent settings. Either can work without the other. The public website uses Google Tag Manager. The desktop app sends a small JSON report to a dedicated HTTPS endpoint. It never loads Google JavaScript.

## 1. Prepare Google Analytics

Create a [GA4 property and web data stream](https://support.google.com/analytics/answer/9304153) for `https://korolevevgo-hub.github.io/AI-Tweaker/`. Copy the web measurement ID starting with `G-`. The existing `GTM-TXS6G9FB` is a container ID and cannot receive Measurement Protocol events by itself.

For separate access controls or cleaner source reports, create a second web stream in the same property for the desktop relay. A single stream also works. The relay adds `surface=desktop` to each event. No ID connects a browser to an installation.

Enable daily BigQuery export before the measurement period if you need a [30-day average per installation](README.md). Review costs and retention settings first.

## 2. Configure the website container

Open [Google Tag Manager](https://tagmanager.google.com/) and select `GTM-TXS6G9FB`. The site loads the container only after a visitor allows analytics. Leave ad storage, ad personalization and ad user data denied. Do not install a second Google script, a tracking pixel or a noscript iframe.

1. Add a **Google tag** with the website's `G-` ID. Use the **Initialization – All Pages** trigger. Keep the automatic page view for this one-page site. Disable unneeded enhanced measurement, including automated file downloads and outbound clicks if you count downloads below.
2. Create Data Layer Variables named `kind` and `platform`. Use the same names for their data layer keys.
3. For each of the following interactions, use a **Custom Event** trigger matching the event name exactly. Add a [Google Analytics GA4 Event tag](https://support.google.com/tagmanager/answer/13034206) for the website stream. Include only the listed parameter on its matching tag. Set `surface` to the constant `website` on these two tags.

| Event name | Parameter | Data layer value | Meaning |
| --- | --- | --- | --- |
| `site_demo` | `kind` | `{{kind}}` | A visitor tried the MCP, extension or rule switch |
| `site_download_click` | `download_platform` | `{{platform}}` | A visitor clicked one of the four verified package links |

4. Preview in Tag Assistant. Confirm zero GTM requests before consent, one page view after consent and one matching event for each interaction. The local `site_view` event marks opt-in initialization. Leave it unmapped when automatic page views are enabled. Verify **Site analytics → Turn off** in the footer and reload. Publish the container when the event checks pass.

Register event-scoped dimensions for fields you plan to explore in GA4. A download click measures interest. GitHub has separate asset download counts. Neither establishes that the program ran.

## 3. Connect the desktop app

1. Deploy the [relay](../../relay/README.md) with its server-only Measurement Protocol secret. The supplied implementation targets Cloudflare Workers. Enter the secret through the provider's private prompt. Never paste the secret into the app, a GitHub variable, the website or a chat.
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
