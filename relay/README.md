# AI Tweaker desktop metrics relay

This Cloudflare Worker accepts opt-in desktop reports at `POST /v1/events` and sends one validated event per request to the [GA4 web stream Measurement Protocol](https://developers.google.com/analytics/devguides/collection/protocol/ga4/sending-events). It has no package dependencies.

A Google Tag Manager container ID (`GTM-…`) configures the website only. The Worker needs a GA4 web stream measurement ID (`G-…`) and a Measurement Protocol API secret for that stream. Keep both in the Worker. Only the public relay hostname goes in the app build. Leave the hostname unset to keep reporting unavailable.

## Test offline

Run with Node.js 22 or later from the repository root.

```sh
node --test relay/*.test.mjs
```

The tests mock the edge rate limiter and all upstream network calls. They require no account or credentials and send no analytics.

## Deploy when ready

1. In Google Analytics, select the intended GA4 property. Under **Admin → Data streams**, choose a web stream and find its measurement ID. Under **Measurement Protocol API secrets**, create a dedicated secret. A separate web stream for desktop reports makes it easier to isolate test data and rotate credentials.
2. Review the Worker name and [rate limit namespace](https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/) in `wrangler.toml`. Select a unique namespace number in your Cloudflare account. The default allows approximately 60 requests per minute per source IP at each edge location. Shared networks can share the allowance.
3. From the repository root, sign in to the intended Cloudflare account and deploy the Worker. It returns HTTP 503 for valid submissions until both settings and the rate limiter are available.

   ```sh
   cd relay
   npx wrangler login
   npx wrangler deploy
   npx wrangler secret put GA4_MEASUREMENT_ID
   npx wrangler secret put GA4_API_SECRET
   ```

   Enter each value at its private prompt. [Each secret update deploys a new Worker version](https://developers.cloudflare.com/workers/configuration/secrets/). Keep the values out of shell arguments, local files, GitHub variables, desktop bundles and website scripts. Rotate the API secret by adding its replacement in GA4, updating the Worker and revoking the old secret.
4. Save the deployed DNS name, for example `ai-tweaker-metrics.example.workers.dev`, as the GitHub Actions repository variable `AI_TWEAKER_METRICS_HOST`. Use the same environment variable for local builds. Omit the scheme, port and path. Build a new application and verify the consent prompt before enabling sharing on a test installation. Changing the hostname requires a fresh opt-in.
5. Check the test stream for events with the event parameter `surface` equal to `desktop`. Register the event-scoped custom metrics and dimensions needed for reporting before relying on standard GA4 reports.

## Data boundary

Only HTTPS requests with an application/json body of at most 4 KiB are accepted. Browsers with an Origin header are rejected and the Worker exposes no CORS access. Each report supplies a random installation `client_id` in two groups of ten digits, an integer Unix `session_id` in seconds, one event and a closed parameter set. Every report has a numeric X.Y.Z app version, OS and CPU architecture.

| Event | Additional parameters |
| --- | --- |
| `app_active` | None |
| `inventory_snapshot` | Personal or project scope and the numeric [inventory counters](../src/ai_agent_cleaner/metrics_counts.py), including zero |
| `setting_changed`, `setting_undone` | Scope and setting category |
| `cleanup_completed` | `items_moved` and `estimated_mib` |
| `operation_failed` | Predefined inspection, conflict or cleanup category |

The Worker creates a new HTTPS request to a fixed Google endpoint. It forwards no incoming headers, IP address, user agent, raw error text or arbitrary fields. Both advertising consent fields are denied. The app ID is independent of website cookies. Google receives a pseudonymous installation ID and session timestamp. Cloudflare sees the incoming IP for transport and edge rate limiting. The Worker keeps no database and emits no request logs. Leave tracing and raw request logging disabled. The upstream URL contains the API secret.

This is a public endpoint. Validation and edge limits reduce abuse, but cannot prove a report came from an authentic installation. Treat counts as estimates for participating installations. Use one latest Personal snapshot per installation and include zero counts when estimating average configured MCP entries. Project snapshots measure a separate population. The relay never invents engagement duration, so session and engagement reports may be incomplete.

HTTP 204 means Google returned a 2xx response. It does not confirm that GA4 processed the event. For schema checks, submit synthetic reports from a trusted server to Google's [validation endpoint](https://developers.google.com/analytics/devguides/collection/protocol/ga4/validating-events) using `/debug/mp/collect` and `ENFORCE_RECOMMENDATIONS`. Keep that endpoint separate from the public Worker. The validation service does not check the API secret or add reports to Analytics.
