# Security Policy

AI Agent Cleaner scans local files and can move eligible caches and logs to the
system Trash or Recycle Bin. Security reports are taken seriously, especially when they involve path
validation, unintended deletion, local HTTP access, or CSRF protection.

## Reporting a vulnerability

Please use GitHub's private vulnerability reporting for this repository:

https://github.com/korolevevgo-hub/ai-agent-cleaner/security/advisories/new

If private reporting is unavailable, open a minimal issue without exploit
details or sensitive local data and ask the maintainer for a private contact
channel.

Please include:

- the affected version or commit;
- operating system, processor architecture and Python version (for source installs);
- reproduction steps using disposable test data;
- the expected and actual behavior;
- the potential impact.

Do not include credentials, tokens, private paths, personal documents, or other
users' data in a public report.

## Scope

Examples of in-scope issues:

- moving paths that were not selected;
- escaping the configured scan roots;
- accepting arbitrary deletion paths through the local API;
- bypassing confirmation or CSRF protection;
- exposing scanned paths to non-local clients;
- following symlinks in a way that expands the deletion scope.

The application binds to `127.0.0.1` and moves files to Trash. These safeguards
reduce risk but do not replace careful review of scan results.
