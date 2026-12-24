<p align="center">
  <img src="assets/ai-agent-cleaner-icon.png" width="144" alt="AI Agent Cleaner icon">
</p>

<h1 align="center">AI Agent Cleaner</h1>

Inspect local AI coding tool data on **macOS, Windows and Linux**. Review disk usage
by agent, then move selected caches and logs to your system Trash or Recycle Bin.
Scans run on your computer. Profiles, sessions, worktrees, applications, CLI tools
and project instructions appear as protected items.

[Download the latest release](https://github.com/korolevevgo-hub/ai-agent-cleaner/releases/latest)

## Desktop downloads

Choose the package for your operating system. Each download has a matching SHA-256 checksum.

| Platform | Package | How to launch |
|---|---|---|
| macOS · Apple Silicon | `ai-agent-cleaner-macos-arm64.dmg` | Open the image, drag the app to Applications and double-click it. |
| macOS · Intel | `ai-agent-cleaner-macos-x86_64.dmg` | Open the image, drag the app to Applications and double-click it. |
| Windows · x86-64 | `ai-agent-cleaner-windows-x86_64.exe` | Run the executable with Microsoft Edge WebView2 Runtime installed. |
| Linux · x86-64 | `ai-agent-cleaner-linux-x86_64.tar.gz` | Extract the whole directory and run `./ai-agent-cleaner/ai-agent-cleaner` in a graphical session. |

The desktop builds include Python. The macOS application has a local ad-hoc
signature and has not been notarized by Apple. Gatekeeper may prompt on first
launch. See [Apple's instructions](https://support.apple.com/en-us/102445).
The Windows build is unsigned. The Linux build targets Ubuntu 24.04 x86-64
with Qt's system display libraries. Other distributions may need additional libraries.

## Review and clean

1. Choose one or more agents, or leave all unselected to scan the entire catalog.
2. To inspect project instructions, enable the project option and enter a folder's full path.
3. Click **Scan**. Total size includes protected files. **Eligible for cleanup**
   counts the cache and log folders you can select.
4. Close the affected tools. Review the paths and select individual items or an agent group.
5. Click **Move to Trash**, check the complete list, then confirm. The app scans again after success.

Sizes are logical file sizes. A parent row excludes subfolders listed separately,
including entries under another agent. A ≥ symbol marks an incomplete measurement.
Space becomes available when the system removes the contents of the Trash.

## Supported agents

| Agent | Detected data |
|---|---|
| Claude Desktop / Claude Code | app, `Application Support`, caches, logs, CLI, `~/.claude`, and project instructions |
| OpenAI Codex | user data, extensions, and project-level `.codex`/`AGENTS.md` files |
| Cursor / Grok Build | app, profile data, caches, and project instructions |
| GitHub Copilot | configuration, VS Code/Cursor extensions, and repository instructions |
| Gemini CLI | global configuration and project-level `.gemini`/`GEMINI.md` files |
| Qwen Code | configuration, local packages, and project-level `.qwen` files |
| GigaCode | application data, settings, and project-level `.gigacode` files |
| Kimi | app, configuration, and project instructions |
| Aider | settings and local project history |
| Continue | global configuration and editor extensions |

Detection rules live in [`src/ai_agent_cleaner/agents.json`](src/ai_agent_cleaner/agents.json).
You can add a new agent without changing the scanner code.

## Safety and recovery

- The HTTP service listens on `127.0.0.1`. Scans and cleanup requests require a per-launch token.
- Only individual cache and log directories explicitly listed in the catalog are eligible.
  Protected rows are excluded from group selection and rejected by the server.
- Project scanning is optional and read-only. The scanner checks known paths for the current OS.
  Some agents have only protected locations in the catalog.
- Paths with links, incomplete measurements or recognized sensitive contents are protected.
  The cleaner checks for changes before moving the selection and again before each move.
- After an interrupted operation, check the activity log for the count already moved.
  Review the system Trash and scan again before retrying.

On macOS, recover files from `~/.Trash/AI-Agent-Cleaner/<timestamp>-<suffix>/`
by following their original path inside the operation folder. On Windows and Linux,
use the system Recycle Bin or Trash to restore a selection. Recovery requires the items
to still be in the Trash.

## Run from source

Use Python 3.9 or later in a virtual environment. Install the package to include
the platform-specific Trash dependencies.

```bash
python -m pip install -e .
python app.py
```

The `ai-agent-cleaner` command starts the same browser interface. It uses
`http://127.0.0.1:8765` when available. Stop the server with Ctrl+C.
The macOS command-line archives are also available as `.tar.gz` downloads.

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

Use Python 3.12 for desktop builds. Build on each target operating system from an
activated virtual environment. The build script starts the packaged window and
checks that the catalog loads before completing.

```bash
python -m pip install -e ".[desktop]" pytest
python -m pytest -q -p no:cacheprovider
node --check src/ai_agent_cleaner/static/app.js
python scripts/build-desktop.py
```

The output is in `dist/desktop/`. On macOS, `./scripts/build-binary.sh` also builds
the standalone browser launcher. On a headless Linux builder, install the libraries
listed in [the workflow](.github/workflows/release.yml) and run
`xvfb-run -a python scripts/build-desktop.py`.

The GitHub Actions workflow builds macOS on Intel and Apple Silicon, Windows x86-64
and Linux x86-64. Pull requests touching the app and manual runs produce test
artifacts. Pushing a version tag such as `v0.2.0` publishes a GitHub Release after
every target passes and the checksums are verified.

## Limitations

The path catalog is maintained manually and may lag behind new agent releases. Always
review detected paths before cleanup. A file name matching an agent marker does not
guarantee that the project no longer needs it.

## Roadmap

- Agent catalog editor in the web interface.
- JSON scan report export.
- Last-activity estimates for every agent.
- Separate Keychain and macOS permission audits without automatic changes.
- Developer ID signing and notarization for macOS.

## License

[MIT](LICENSE).
