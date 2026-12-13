<p align="center">
  <img src="assets/ai-agent-cleaner-icon.png" width="144" alt="AI Agent Cleaner icon">
</p>

<h1 align="center">AI Agent Cleaner</h1>

Safe, local cleanup for data left behind by AI coding tools on macOS.

**Website:** [korolevevgo-hub.github.io/ai-agent-cleaner](https://korolevevgo-hub.github.io/ai-agent-cleaner/)

Claude Code, Codex, Cursor, and other coding agents leave behind settings, caches,
logs, executables, and project instructions. AI Agent Cleaner brings known locations
together in one interface, shows how much space they use, and lets you choose exactly
what to move to the Trash.

The app runs locally, never sends your file list to external servers, and does not
permanently delete data.

## Features

- Detects installations, user data, caches, and CLI files created by AI agents.
- Filters scans by specific products.
- Provides a separate opt-in for project-level `.claude`, `.gigacode`, `AGENTS.md`, and similar files.
- Groups results by agent.
- Selects individual items, entire agent groups, or all results.
- Shows the size of every item and the total recoverable space.
- Moves selected data into a dedicated folder in the Trash.
- Keeps an operation log.
- Uses a declarative agent catalog that is easy to extend.

## Supported agents

| Agent | Detected data |
|---|---|
| Claude Desktop / Claude Code | app, `Application Support`, caches, logs, CLI, `~/.claude`, and project instructions |
| OpenAI Codex | user data, extensions, and project-level `.codex`/`AGENTS.md` files |
| Cursor | app, profile data, caches, and `.cursor` files |
| GitHub Copilot | configuration, VS Code/Cursor extensions, and repository instructions |
| Gemini CLI | global configuration and project-level `.gemini`/`GEMINI.md` files |
| Qwen Code | configuration, local packages, and project-level `.qwen` files |
| GigaCode | application data, settings, and project-level `.gigacode` files |
| Kimi | app, configuration, and project instructions |
| Aider | settings and local project history |
| Continue | global configuration and editor extensions |

Detection rules live in [`src/ai_agent_cleaner/agents.json`](src/ai_agent_cleaner/agents.json).
You can add a new agent without changing the scanner code.

## Quick start

### Standalone executable

No Python installation is required:

1. Open the repository's [Releases](https://github.com/korolevevgo-hub/ai-agent-cleaner/releases) page.
2. Download `ai-agent-cleaner-macos-arm64.tar.gz` for an Apple Silicon Mac, or
   `ai-agent-cleaner-macos-x86_64.tar.gz` for an Intel Mac.
3. Extract the archive and run the executable from Terminal:

```bash
cd ~/Downloads
tar -xzf ai-agent-cleaner-macos-arm64.tar.gz
./ai-agent-cleaner
```

The executable starts the local server and opens the interface in your browser. Press
`Ctrl+C` in Terminal to stop it.

Release binaries are not yet signed or notarized with an Apple Developer certificate.
If macOS blocks the first launch, right-click the executable in Finder, choose **Open**,
and confirm that you want to open it. Never bypass the warning for a file downloaded
from an untrusted source.

### Run from source

Requirements: macOS and Python 3.9 or later. No third-party Python dependencies are required.

```bash
git clone https://github.com/korolevevgo-hub/ai-agent-cleaner.git
cd ai-agent-cleaner
python3 app.py
```

The app opens your browser at `http://127.0.0.1:8765`.

1. Select specific agents if needed.
2. Enable project scanning only if you want to inspect instructions inside repositories.
3. Click **Scan**.
4. Review the detected paths and select individual items or groups.
5. Click **Move to Trash** and confirm the operation.

Press `Ctrl+C` in the terminal to stop the server.

## Command-line installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
ai-agent-cleaner
```

## Safety

AI Agent Cleaner is designed to keep cleanup controlled and reversible:

- The server listens on `127.0.0.1` only.
- State-changing HTTP requests are protected by a random CSRF token.
- Scanning never changes anything on disk.
- Project files are excluded by default.
- Cleanup requires confirmation.
- `/`, the home directory, `~/Library`, and `/Applications` cannot be selected as whole targets.
- Files are moved to the Trash while preserving their original path structure.

Recoverable data is stored at:

```text
~/.Trash/AI-Agent-Cleaner/<YYYYMMDD-HHMMSS>/
```

## What the app does not remove

The current version does not modify:

- Keychain entries.
- macOS TCC permissions under Privacy & Security.
- Time Machine or local APFS snapshots.
- The system unified log or Spotlight index.
- Browser or shell history.
- Cloud accounts, chats, or provider-side data.

These sources use separate storage mechanisms and must be reviewed independently.

## Project structure

```text
ai-agent-cleaner/
├── app.py                         # entry point
├── src/ai_agent_cleaner/
│   ├── agents.json                # known agent catalog
│   ├── scanner.py                 # discovery and size calculation
│   ├── cleaner.py                 # safe move to Trash
│   ├── server.py                  # local HTTP API
│   └── static/                    # index.html, JavaScript, and CSS
└── tests/                         # scanner and cleaner tests
```

## Development and tests

```bash
PYTHONPATH=src python3 -m pytest -q -p no:cacheprovider
node --check src/ai_agent_cleaner/static/app.js
```

### Build a standalone executable

PyInstaller is required only for development builds:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install . pyinstaller
./scripts/build-binary.sh
./dist/ai-agent-cleaner
```

Pushing a tag such as `v0.1.0` runs the release workflow, builds native Apple Silicon
and Intel executables, smoke-tests them, and attaches both archives and SHA-256 files
to a GitHub Release. Running the workflow manually builds downloadable Actions artifacts
without publishing a release.

## Limitations

The path catalog is maintained manually and may lag behind new agent releases. Always
review detected paths before cleanup. A file name matching an agent marker does not
guarantee that the project no longer needs it.

## Roadmap

- Agent catalog editor in the web interface.
- JSON scan report export.
- Last-activity estimates for every agent.
- Separate Keychain and macOS permission audits without automatic changes.
- Apple Developer signing, notarization, and packaging as a standalone `.app`.

## License

[MIT](LICENSE).
