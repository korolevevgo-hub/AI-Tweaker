# Security Policy

AI Tweaker changes supported agent settings, renames project instruction files
and moves selected caches and logs to the system Trash or Recycle Bin.

## Before applying a change

- Check the scope and file path. Personal settings can affect multiple projects.
  Project changes may show up in Git and affect teammates if committed.
- Only enable trusted servers and plugins. An agent can run their commands or
  connect to external services when it starts. Inspect unfamiliar projects before
  loading their rules or using their tools.
- Confirm each setting or rule change separately. The app keeps the previous
  configuration bytes in memory for one undo during the current session.
  If the file has changed, inspect it again. Keep independent backups.
- Cleanup protects agent settings and rules. Restore cleaned items from the
  system Trash or Recycle Bin before it is emptied.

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
