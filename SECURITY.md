# Security Policy

AI Tweaker creates or edits supported settings and project instruction files
and moves selected caches and logs to the system Trash or Recycle Bin.

## Before applying a change

- Check the scope and file path. Personal settings can affect multiple projects.
  Project changes may show up in Git and affect teammates if committed.
- Review the new entry and its target before confirming. The app writes
  command arguments and rule text to the selected file. Do not paste credentials.
  An agent may download configured plugins even if their enabled flag is off.
  Use the agent's own authentication flow for private MCP endpoints.
- Only enable trusted servers and plugins. An agent can run their commands or
  connect to external services when it starts. Inspect unfamiliar projects before
  loading their rules or using their tools.
- Confirm each setting or rule change separately. The workspace keeps the previous
  configuration bytes in memory for one undo during the current session.
  If the file has changed, inspect it again. Keep independent backups.
- Cleanup protects agent settings and rules. Restore cleaned items from the
  system Trash or Recycle Bin before it is emptied.

## Optional recovery history

Recovery starts off. When enabled it retains previous settings that may contain
secrets. The app encrypts the history locally with AES-256-GCM. The separate
key is stored in the same user profile. Protect both files, including OS backups.
Only the current file in the selected scope is eligible, and the app checks
its identity again before restoring. Review every restore. An earlier setting
may grant a permission or configure an agent to launch a command again.
Clearing or disabling history does not erase copies in external backups.

## Desktop update checks

From 1.2.0 the first opening of the interface in each app process checks
`api.github.com/repos/korolevevgo-hub/AI-Tweaker/releases/latest` over HTTPS by default.
GitHub sees your network address. The check sends no credentials, cookies,
installed version, agent data or analytics identifiers. It runs separately from
optional metrics. The manual check shares successful results for 60 seconds.

Clear **About → Check for updates at startup** to skip automatic checks on later
launches. To disable them before the first launch, create a private regular file
`~/.ai-tweaker/updates.json` in your user profile with the following content.
On macOS and Linux, keep the directory and file accessible only to your user
(modes `0700` and `0600`). Do not overwrite an existing settings file.

```json
{"format":"ai-tweaker/v1/updates.json","value":false}
```

Only an explicit click opens a download in your system browser. The app requires
a stable immutable release, an exact platform filename, a matching SHA-256
sidecar and a package digest. It builds the URLs from fixed GitHub destinations
and the checked version. The browser handles the transfer. AI Tweaker never
opens the downloaded file, extracts it or installs it. Compare the downloaded
file against the displayed SHA-256 and verify the source before installation.

## Permissions

The system tab opens a fixed list of settings panels. Check the affected
application, terminal or editor before changing a switch. The operating system
controls which applications share a permission and how to restore it.

The agent tabs can restrict tools in existing personal Codex and Claude Code
configurations. These settings apply across projects. Review the proposed rule
before confirming. A tool restriction alone cannot isolate a process or prevent
other tools from accessing the same resource.

Each agent has a separate undo history in memory. Undo restores the previous
file and may grant access again. Changes outside this panel invalidate that
file's history. Closing the app or stopping the local server clears both histories.

## Security audit and diagnostic files

The audit reads supported files on demand. A clean report only describes the
checks that ran. Verify skipped files, active profiles and system grants separately.
Opening a system panel records the request to open it. The app cannot observe
changes made in that panel or other agent activity outside AI Tweaker.

The local [diagnostic logs](README.md#local-logs) contain fixed event codes,
counts and technical error details. They omit request bodies, secrets, names
of projects and servers, command lines, exception messages and raw tracebacks.
Log files can still reveal when you used AI Tweaker and which risks it detected.
Keep them private, especially if the application directory is synced or shared.
Review any excerpt before including it in a vulnerability report.

The app checks log locations for links and rejects files with multiple hard
links. On POSIX, the directory requires mode `0700` and files require `0600`.
On Windows, the app restricts storage to the user profile. The logs are local
diagnostic records. Anyone with sufficient access to the account can modify them.

## Reporting a vulnerability

Please [report vulnerabilities privately on GitHub](https://github.com/korolevevgo-hub/AI-Tweaker/security/advisories/new).

If private reporting is unavailable, open a minimal issue without exploit
details or sensitive local data and ask the maintainer for a private contact
channel.

Include the following information in your private report.

- The affected version or commit
- Operating system, processor architecture and Python version for source installs
- Reproduction steps using disposable test data
- Expected behavior, actual behavior and potential impact

Never include real settings files, credentials, tokens, private paths, personal
documents or other users' data in a report.

## Scope

We welcome reports of issues such as the following.

- Changing an unrelated setting or overwriting newer edits during undo
- Moving unselected files or following links outside the inspected folder
- Accepting arbitrary paths for writes, renames or cleanup through the local API
- Bypassing confirmation or CSRF protection
- Exposing credentials, configuration contents or private paths to unauthorized clients
- Running commands from an inspected configuration
- Sending usage statistics without explicit consent or including unapproved fields
- Exposing the relay's Measurement Protocol secret in logs, builds or responses

The application binds to `127.0.0.1`. Treat the local interface as sensitive and
stop the server when you finish using it.

The desktop app has no Google scripts or Analytics secret. An optional HTTPS
relay accepts a fixed set of [usage counters](docs/metrics/setup.md). Treat
reports as untrusted input. Never enable raw request logs on the relay.
