<p align="center">
  <img src="assets/ai-tweaker-icon.png" width="144" alt="AI Tweaker icon">
</p>

<h1 align="center">AI Tweaker</h1>

Manage permissions, MCP servers, plugins and instruction files for AI coding agents on
**macOS, Windows and Linux**. Choose a project or your personal settings,
review one change at a time and undo the last change during the session.
The original AI Agent Cleaner is now the **Cleanup** section.

> [!IMPORTANT]
> **Testing AI Tweaker?** Apple has not notarized the Mac app, and the Windows
> app is unsigned. Your system may warn you or block the first launch.
> [Install with Homebrew](#homebrew-on-macos), [download and verify the app](#desktop-downloads),
> [build it on your Mac](#build-on-macos) or [run from source](#run-from-source).

**Overview** adapts shortcuts to the current inventory. It offers MCP diagnostics
for configured or unreadable connections, profiles for editable switches, and
usage for supported personal agents. Reading session logs requires opening
**Usage**. No account or cloud connection is required.

## Install a plugin and get your first report

[Choose your agent](https://korolevevgo-hub.github.io/AI-Tweaker/#plugin-picker) or use the **Codex** commands below.
AI Tweaker includes its runtime. You can install the plugin and run the first report
without installing Node.js or Python. Have the chosen agent’s CLI available if required.

These commands download and run a script in your user account.
Review the [shell](site/install.sh) or [PowerShell](site/install.ps1) installer first.
Each checks the native archive’s SHA-256 before extraction. Approve only prompts you trust.

**macOS (Apple silicon or Intel) and Linux x64 · Terminal**

```sh
curl -fsSL https://korolevevgo-hub.github.io/AI-Tweaker/install.sh | sh -s -- codex
```

**Windows x64 · PowerShell**

```powershell
& ([scriptblock]::Create((irm https://korolevevgo-hub.github.io/AI-Tweaker/install.ps1))) codex
```

Replace `codex` with `agy` (Google Antigravity), `qwen`, `gigacode`, `claude`, `cursor`, `gemini` or
[another target](extensions/INSTALL.md#quick-start). Kimi Code, VS Code and
manual MCP connections need a final step in the client. The Mac builds lack
notarization and Windows builds are unsigned. Stop if your OS blocks execution.

**Try it without installing a plugin.** Replace `codex` with
`report --html ai-tweaker.html` to print the local summary and save an offline
report in the current folder. It shows storage by agent, MCP duplicates and
permission findings. It never deletes data or calls a model.
[View sample](https://korolevevgo-hub.github.io/AI-Tweaker/report.html) ·
[Copy a report command](https://korolevevgo-hub.github.io/AI-Tweaker/#first-report)

**Alternatives.** Use [Homebrew](#homebrew-on-macos) for the standalone MCP
server or desktop app on macOS. To install the plugin with Node.js 22+ and npm,
use the optional npx command.

```sh
npx https://github.com/korolevevgo-hub/AI-Tweaker/releases/download/plugins-v0.4.0/ai-tweaker-setup.tgz codex
```

## Homebrew on macOS

The [AI Tweaker tap](https://github.com/korolevevgo-hub/homebrew-tap) offers two
independent packages. Install either or both.

**Desktop app** for Apple silicon and Intel Macs

```sh
brew install --cask korolevevgo-hub/tap/ai-tweaker
```

Open **AI Tweaker** from **Applications**. Homebrew checks the download, but
macOS may still warn on [first launch](#first-launch-on-macos). Update with
`brew upgrade --cask ai-tweaker` or remove with `brew uninstall --cask ai-tweaker`.

**Local MCP server** with six read-only tools

```sh
brew install korolevevgo-hub/tap/ai-tweaker-mcp
```

[Connect your client over stdio](extensions/INSTALL.md#homebrew-on-macos).
The server works without the desktop app. Skip manual registration if your
client already uses the plugin, which includes its own server and three skills.
Update with `brew upgrade ai-tweaker-mcp`. To remove it, disconnect the server in
each client, then run `brew uninstall ai-tweaker-mcp`.

## Use AI Tweaker from your agent

[AI Tweaker plugins 0.4.0](https://github.com/korolevevgo-hub/AI-Tweaker/releases/tag/plugins-v0.4.0) include three skills and six
read-only local MCP tools. [Choose a client package](extensions/INSTALL.md) for Codex, Claude Code,
Cursor, Gemini CLI, [Google Antigravity](extensions/INSTALL.md#google-antigravity), Kimi Code, Qwen Code or GigaCode. Copilot CLI, VS Code,
Kiro and other compatible clients can use the shared Agent Plugins package.
[Connect another stdio client](extensions/INSTALL.md#other-mcp-clients) or
[review an offline report](extensions/INSTALL.md#offline-report) before sharing it.
Plugin releases are independent of the desktop downloads.

### Switching from Codex to Antigravity?

In **Cleanup**, select Codex and Google Antigravity. Scan to compare disk use before choosing any files. The Antigravity CLI cache contains conversation history and stays protected. Close the clients before moving selected logs or caches to the Trash.

With the [native plugin](extensions/INSTALL.md#google-antigravity) installed, ask agy “How much space do Codex and Antigravity use? Show what I could clean up and leave my files in place.” The plugin can preview a selection. Only the desktop app can move it to the Trash after confirmation.

## Interface language

Use the globe at the bottom of the sidebar to choose English, Русский,
简体中文, Español, Português (Brasil), Français or Deutsch. **System language**
follows the system or browser language preferences and falls back to English.
Switching languages keeps your current project, filters and cleanup selection.
AI Tweaker loads translations locally and saves your choice in
`~/.ai-tweaker/language`. If it cannot save the preference, it shows a warning
and uses your choice for the current session.

Names, paths, code and your feedback text stay as written. The exported
Markdown report uses English section headings.

## Overview

AI Tweaker opens **Personal** and reads supported settings on this device.
The overview counts configured MCP servers and extensions, including disabled
entries. Detected agents are identified from valid configuration files and
project rules. These counts do not indicate which processes are running.
Choose **Project** to see counts for one folder, including its project rules.

The overview runs a read-only security audit and highlights the first finding.
For a supported Codex full-access setting, **Review access** shows the proposed
line before you can confirm a change. Restart Codex to pick up the new default.
Use **Permissions → Codex** to undo it while the file remains unchanged.
Custom profiles and project overrides require manual review.

The personal overview also estimates cache sizes from local file metadata.
If the quick check reaches its time or entry limit, use **Review files** for
a full scan. Moving anything to the Trash requires a selection and confirmation.

## Token usage and estimated cost

Open **Usage** for local Codex and Claude Code token counts, daily trends and
last activity by agent, model or project. Select today, seven days or thirty
days. Expand a row to compare uncached input, cache reads, cache writes and output.

The USD figure estimates standard API costs. Your subscription and actual bill
may differ. Use **Model rates** to override prices. Missing rates and incomplete
data are marked separately. [See the counting rules, coverage and price sources](docs/usage.md).

## Manage agent settings

Choose **Project** and enter the full path to one project folder, or choose
**Personal** for settings in your home directory. The table shows paths relative
to that location. Use **+ Add** in Overview or the **+** next to a detected
agent. The MCP servers, Extensions and Project rules pages also have their own
Add button, even for an empty list.

1. Select the agent and, if offered, the target file. Project rules require
   an open project. Use a short file name without the extension for named rules.
2. Enter a server name and HTTPS URL, or choose **Local command (stdio)** and
   supply the executable and one argument per line. Loopback HTTP is allowed.
   Keep credentials out of URLs, commands and arguments. Query strings and
   fragments are rejected. Configure authentication directly in the client.
3. For a plugin, enter `plugin@marketplace` and choose the enabled state.
   AI Tweaker writes configuration only. It never installs or launches code.
   A client may fetch configured plugins even when disabled. Ensure that
   the source is trusted and the marketplace is configured in the client.
4. Review the destination and new content, then confirm. The preview omits
   existing content. Entries cannot replace a namesake in the same section,
   and project rules cannot overwrite a file or its paused counterpart.
   **Undo addition** restores the original bytes or removes the newly created
   file if unchanged. Newly created directories are retained.

| Tool | Configuration | Controls |
|---|---|---|
| Codex | `.codex/config.toml` | Add and toggle individual `mcp_servers` and `plugins` entries. |
| Claude Code | `.claude/settings.json` and, for projects, `.claude/settings.local.json` | Add and toggle individual `enabledPlugins` entries. |
| [Google Antigravity](https://antigravity.google/docs/mcp/?tab=cli) | Personal `~/.gemini/config/mcp_config.json` or project `.agents/mcp_config.json` | Add or toggle MCP servers. The client manages overrides for plugin-provided servers. |
| Gemini CLI | `.gemini/settings.json` | Add MCP servers and change exclusions. Existing allow and exclusion lists are respected. |
| Claude Code | Personal `.claude.json` | Add or list top-level MCP entries. Per-project metadata in this file stays untouched. |
| Cursor | `.cursor/mcp.json` | Add or list MCP servers. |
| VS Code and shared project configurations | `.vscode/mcp.json` and `.mcp.json` in the project | Add or list MCP servers. |

For Claude Code, Cursor, VS Code and shared MCP entries, manage ongoing
enablement inside the agent. New entries can be undone during the session.
See the [Codex MCP reference](https://developers.openai.com/codex/mcp/),
[plugin settings](https://developers.openai.com/plugins/build/plugins),
[Claude Code scopes](https://code.claude.com/docs/en/mcp) and
[Gemini CLI transports](https://geminicli.com/docs/tools/mcp-server/).

Turning a project rule off renames the file in place. For example, `AGENTS.md`
becomes `AGENTS.md.ai-tweaker-off`. Turn it back on to restore its original name.
This also works for supported Claude Code, Gemini CLI, Cursor and Copilot rules.
Review `git status` before committing. A renamed file can appear as a deletion
and an untracked file, and project settings may be shared with your team.

Review the file and proposed change before confirming. Only enable plugins and
servers you trust. Your agent may execute their code the next time it starts.
Restart the affected agent to pick up changes. The app shows file settings.
Other configuration layers and organization policies can affect what actually runs.

The toolbar **Undo** action restores the exact previous file contents or rule filename.
The workspace keeps one undo step in memory for the current session. A later change
replaces it, and stopping the app or local server ends the session. If a file changed since
inspection, inspect it again before editing. Use Git or your own backups for
longer-term recovery. Turn on **Recovery** before making changes to keep a local history.

## Recovery

1. Open **Recovery** and choose **Turn on history**. Review what will be kept.
2. Make changes as usual. After restarting, select **Personal** or reopen the
   same project in **Overview**, then return to **Recovery**.
3. Review the time, file and type of change. Choose **Restore** and confirm.
   Restart the affected agent. Restoring earlier settings can enable tools or
   grant access again.

History is off by default. It keeps up to 20 recent changes shared across all
locations, subject to a 4 MiB storage limit. Older entries expire first.
It covers supported MCP and plugin configuration changes, project rule renames,
new entries and agent restrictions. Only a matching file can be restored.
Undoing a new file removes it if unchanged. Created directories stay in place.
History cannot reconstruct edits made before enabling it, system permission
changes, files moved to Trash or edits made by another program.

Previous settings can contain credentials. History is encrypted with AES-256-GCM
in `~/.ai-tweaker/recovery.json` and the local key lives separately in
`~/.ai-tweaker/recovery-key.json`. Anyone who can read both can recover the data.
Keep the profile out of shared folders. History is excluded from profile exports,
reports and telemetry. **Clear all history** and **Turn off and clear** remove
saved recovery points across all locations. Existing settings stay in place.
If the app warns that a recovery point was not saved, check the resulting file
and keep an independent backup.

## About and updates

Starting with 1.2.0, AI Tweaker checks GitHub for a stable desktop release
once when the interface starts. You can keep working while it checks.
A newer release appears in **Overview** and next to **About**.

- Turn off **About → Check for updates at startup** to skip future automatic checks.
  The setting persists on this computer. **Check for updates** still works manually.
- Choose **Download** to open the matching DMG, Windows EXE or Linux archive
  in your browser. **Download again** is available for the latest installed build.
  Compare the SHA-256 shown in the app with your file before following the
  [installation instructions](#desktop-downloads). Nothing is installed automatically.
- If a matching package is unavailable, see **Release history** for other builds
  and release candidates. If you installed with [Homebrew](#homebrew-on-macos),
  use `brew upgrade --cask ai-tweaker` to keep Homebrew in sync.

The check sends a fixed request to the GitHub API. GitHub receives your network
address. Version comparison and package selection happen locally. The check sends
no installed version, usage identifier, configuration or local file data.
[Disable checks before the first launch](SECURITY.md#desktop-update-checks).

## Permissions

Open **Permissions** and choose your operating system, **Codex**, **Claude Code** or **Antigravity CLI**.
The agent tabs always use personal settings, even when a project is selected.

| Tab | What you can do |
|---|---|
| macOS | Open Privacy & Security panels for files and folders, full disk access, automation, accessibility, screen recording, camera and microphone. |
| Windows | Open privacy settings for files, documents, downloads, screen capture, camera and microphone. Some desktop apps share a switch. |
| Linux | Open GNOME or KDE settings when available. Other desktops show manual instructions. Available controls depend on how the app was installed. |
| [Codex](https://developers.openai.com/codex/config-reference/) | Set the default sandbox to read-only, restrict shell network access in workspace-write mode, or disable built-in web search in `~/.codex/config.toml`. |
| [Claude Code](https://code.claude.com/docs/en/permissions) | Add individual deny rules for Bash, PowerShell, Edit, WebFetch, WebSearch or MCP tools in `~/.claude/settings.json`. |
| [Antigravity CLI](https://antigravity.google/docs/permissions/?tab=cli) | Require strict approval, turn off explicit access outside the workspace or deny commands or MCP calls in `~/.gemini/antigravity-cli/settings.json`. Denying all MCP calls also blocks AI Tweaker. The Antigravity app has separate controls. |

Review and change system permissions in the panel that opens. For command-line
agents, check the terminal or editor that started the agent. AI Tweaker cannot
verify system switches or undo changes made in system settings.

For an existing, readable agent configuration, select **Restrict**, review the
exact change and confirm. Restart the agent to apply it. **Undo last restriction**
restores the previous file. You can undo changes in reverse order for each agent
during the current session, provided the file has not changed elsewhere.
Permissions actions and settings are excluded from usage statistics.

The agent tabs show explicit restrictions in those files. Launch options,
project settings and managed policies can affect effective access. Restricting
a single tool leaves other tools available. For example, a Claude Code shell
command can still write files when Edit is denied, and the Codex shell network
setting does not cover MCP servers or web search.

## Profiles

Save the current editable switches in **Profiles**. Personal and project profiles
are stored separately in `~/.ai-tweaker/profiles.json`. The built-in preset
proposes turning off editable MCP servers and extensions while keeping rules.
Review differences, apply one change at a time and use Undo to restore the last
edit. The app checks for stale files before writing. Missing items are skipped.

A portable profile contains names, relative configuration locations and enabled
states. It omits server commands, URLs, credentials, rule contents and absolute
project paths. Names and relative file names can still be sensitive. Inspect the
JSON before sharing it. Import creates a new local profile without changing
agent settings. Only import snapshots from people you trust.

## Transfer profiles between devices

1. Save a profile, open **Sync** in the desktop app and choose a folder that
   your own file sync service keeps on both devices. Keep it outside shared
   repositories. AI Tweaker remembers the choice only until you quit.
2. Select a profile and review its contents before confirming publication.
   The app creates a new JSON file in an **AI-Tweaker** subfolder. Anyone with
   access can read the profile name, scope, timestamp, names, relative locations
   and states. These snapshots are not encrypted by AI Tweaker.
3. On the other device, select the matching Personal or Project location, then
   open the synced folder and review the snapshot. Import under a new name.
   Review the differences in **Profiles** and approve each edit separately.

Use a locally available folder without symlinks, junctions or Windows reparse
points. Some cloud providers use these for placeholders, which are rejected.
Transfer is manual. There is no account, background upload, automatic merge or
deletion. Disconnect forgets the folder and leaves its files in place. The
browser interface supports portable profile JSON without a native folder picker.

## MCP Doctor

Open **MCP Doctor** to inspect the personal or project location selected in
Overview. Diagnostics check MCP configuration syntax, repeated destinations,
conflicting names, invalid transports, possible URL credentials, unencrypted
remote connections, unsafe file permissions and broad approvals. Findings use
relative file names and entry positions. The check never launches a server,
contacts an endpoint or reads operating system permission switches.

The score starts at 100 and subtracts 25 for each high risk and 10 for each
warning, with a minimum of zero. Informational comparisons do not affect it.
Incomplete checks and locations without MCP entries receive no score. A high
score only describes these checks and cannot establish that a server is safe.

## Security audit

Open **Security audit** to run a read-only check. Choose **Personal** to inspect
Codex, Claude Code, Antigravity CLI and global Antigravity MCP settings, or **Project** for the folder open
in Overview. The project check includes shared and local Claude Code settings,
Codex configuration, Antigravity’s `.agents/mcp_config.json` and the shared `.mcp.json` file. **Run again** reads the
files again without changing them, executing commands or connecting to servers.

The report flags full access in Codex, shell network access, permission bypass,
broad shell approvals, automatic approval of project MCP servers, and remote
MCP URLs using plain HTTP. It also reports skipped files, custom profiles that
need review and, on POSIX systems, files writable by other users. Follow the
advice on each finding or use **Review permissions** to inspect a personal setting.

The report covers explicit settings in the chosen location. It cannot determine
effective OS permissions or combine every profile, launch argument and policy.
See the [Codex configuration guide](https://learn.chatgpt.com/docs/config-file/config-basic)
and [Claude Code settings reference](https://code.claude.com/docs/en/settings-reference).

## Local logs

On first launch, AI Tweaker creates a hidden `.Tweaker` folder next to the
executable or alongside the macOS app bundle when the location is private and
writable. For shared or read-only installations such as Applications or a mounted
DMG, the app uses `~/.Tweaker` in your home folder. Windows uses adjacent storage
only inside your user profile. Running from source uses the home folder.

Choose **Activity → Open folder** to see the actual location. If neither location
works, Activity shows a warning and the app continues without persistent logs.

| File | Recorded events |
|---|---|
| `errors.log` | Failed requests, incomplete checks, application and webview errors, error classes and source locations when available |
| `security.log` | Audit rule codes and severity, changed or restored settings, rejected requests and sharing preference changes |
| `activity.log` | Startup, shutdown, inspections, scans and cleanup counts |

Each line is JSON with a UTC timestamp, application version and platform.
Each log rotates at 1 MiB and retains two previous files. Local logs persist
across launches independently of optional statistics. AI Tweaker never uploads
these files. The **This session** list may display names and paths in the window.
Those details are omitted from persistent logs.

## Feedback

Choose **Feedback** to draft a bug report or feature request. Review the
Markdown before copying it or saving it to a new file. You can omit the app
version and operating system. The app attaches no logs or configuration files.
The draft is discarded when you close the dialog.

The local check can flag some credentials, links and paths. Review the text
yourself before sharing. **Open GitHub** opens a blank public issue form.
Paste and submit only the information you want to make public. Follow
[the security policy](SECURITY.md) for suspected vulnerabilities.

## Desktop downloads

Choose [AI Tweaker 1.2.0](https://github.com/korolevevgo-hub/AI-Tweaker/releases/tag/v1.2.0)
for your system. If you're already running 1.2.0 or later, **About → Check for
updates** can select a build for you. [Manage startup checks](#about-and-updates).

| System | Desktop app | Verify |
| --- | --- | --- |
| macOS · Apple silicon | [Download DMG](https://github.com/korolevevgo-hub/AI-Tweaker/releases/download/v1.2.0/ai-tweaker-macos-arm64.dmg) | [SHA-256](https://github.com/korolevevgo-hub/AI-Tweaker/releases/download/v1.2.0/ai-tweaker-macos-arm64.dmg.sha256) |
| macOS · Intel | [Download DMG](https://github.com/korolevevgo-hub/AI-Tweaker/releases/download/v1.2.0/ai-tweaker-macos-x86_64.dmg) | [SHA-256](https://github.com/korolevevgo-hub/AI-Tweaker/releases/download/v1.2.0/ai-tweaker-macos-x86_64.dmg.sha256) |
| Windows · x64 | [Download EXE](https://github.com/korolevevgo-hub/AI-Tweaker/releases/download/v1.2.0/ai-tweaker-windows-x86_64.exe) | [SHA-256](https://github.com/korolevevgo-hub/AI-Tweaker/releases/download/v1.2.0/ai-tweaker-windows-x86_64.exe.sha256) |
| Linux · x64 | [Download TAR.GZ](https://github.com/korolevevgo-hub/AI-Tweaker/releases/download/v1.2.0/ai-tweaker-linux-x86_64.tar.gz) | [SHA-256](https://github.com/korolevevgo-hub/AI-Tweaker/releases/download/v1.2.0/ai-tweaker-linux-x86_64.tar.gz.sha256) |

Save the package and its `.sha256` file in the same folder and run the commands
below from that folder. Each package includes Python. Close any older version
before replacing it.

**Only open a build you trust.** Stop if verification fails, your system reports
malware or damage, or a device policy blocks the app. Keep security protections on.

### First launch on macOS

If you installed the app with Homebrew, open it from **Applications** and skip
to step 4 if macOS warns you. For a manual download, start at step 1.

1. Check **Apple menu → About This Mac**. For an Apple chip, choose the
   `arm64` DMG. For an Intel processor, choose the `x86_64` DMG.
2. In Terminal, run the command for your Mac and check that it reports `OK`.

   **Apple silicon**

   ```sh
   shasum -a 256 -c ai-tweaker-macos-arm64.dmg.sha256
   ```

   **Intel**

   ```sh
   shasum -a 256 -c ai-tweaker-macos-x86_64.dmg.sha256
   ```

3. Open the DMG, drag **AI Tweaker** to **Applications**, eject the disk image
   and open the app from **Applications**.
4. The app has an ad hoc signature and no Apple notarization. If macOS only
   warns that it cannot verify the app, go to **System Settings → Privacy &
   Security**. Find AI Tweaker, select **Open Anyway** if available and confirm
   with **Open**. [Apple's guide to first launch](https://support.apple.com/en-us/102445)

### First launch on Windows

1. Download the x64 EXE and its checksum. If Microsoft Edge WebView2 Runtime
   is missing, install the [Evergreen Runtime from Microsoft](https://developer.microsoft.com/en-us/microsoft-edge/webview2/#download).
2. Open `ai-tweaker-windows-x86_64.exe.sha256` in Notepad. Run this command
   in PowerShell and compare the result with the hash before the file name
   in Notepad. Ignore letter case.

   ```powershell
   (Get-FileHash .\ai-tweaker-windows-x86_64.exe -Algorithm SHA256).Hash
   ```

3. If the hashes match, double-click `ai-tweaker-windows-x86_64.exe`.
4. The EXE is unsigned. If SmartScreen only reports an unrecognized app and
   you trust the download, select **More info → Run anyway** if available.
   If [Smart App Control](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation)
   or your organization blocks the app, stop and leave the protection enabled.

### First launch on Linux

1. Use a graphical desktop on Ubuntu 24.04 x86-64. Other distributions may
   need additional Qt display libraries. Save the archive and checksum in a
   folder without an existing `ai-tweaker` directory.
2. In a terminal, verify the archive. Continue only if the result is `OK`.

   ```sh
   sha256sum -c ai-tweaker-linux-x86_64.tar.gz.sha256
   ```

3. Extract the entire folder and start the app as your regular user.
   Keep the executable and its supporting files together.

   ```sh
   tar -xzf ai-tweaker-linux-x86_64.tar.gz
   ./ai-tweaker/ai-tweaker
   ```

### Your first test

The desktop app reads your real agent settings. For a read-only check, open
**Security audit** in the sidebar. Use [Feedback](#feedback) to report problems.
Leave out settings files, credentials and private paths.

## Optional usage statistics

Sharing is off by default. In **Privacy**, preview counts for the last complete
Personal or Project inspection. You can use every feature without sharing.
Builds with a configured relay offer an opt-in to help measure MCP configuration
counts, feature use and cleanup. The relay forwards fixed events to Google
Analytics 4. The app keeps names, paths, commands, credentials and file contents
on your computer. Turning sharing off deletes the installation ID locally.

Website analytics have a separate opt-in. If you allow analytics, the site
reports page views and clicks, including clicks on text and images. It uses
fixed section and item names and excludes the analytics controls. The local
app never loads Google Tag Manager. See the [website clicks report](docs/metrics/setup.md#build-the-clicks-report)
and [MCP reporting guide](docs/metrics/README.md) for details.

## Cleanup

Open **Cleanup** to inspect disk usage. Profiles, sessions, worktrees, applications,
CLI tools and project instructions are protected from cleanup.

1. Choose one or more agents, or leave all unselected to scan the entire catalog.
2. To inspect project instructions, enable the project option and enter a folder's full path.
3. Click **Scan**. Total size includes protected files. **Eligible for cleanup**
   counts the cache and log folders you can select.
4. Close the affected tools. Review the paths and select individual items or an agent group.
5. Click **Move to Trash**, check the complete list, then confirm. The app scans again after success.

Sizes are logical file sizes. A parent row excludes subfolders listed separately,
including entries under another agent. A ≥ symbol marks an incomplete measurement.
Space becomes available when the system removes the contents of the Trash.

## Cleanup catalog

| Agent | Detected data |
|---|---|
| Claude Desktop / Claude Code | app, `Application Support`, caches, logs, CLI, `~/.claude`, and project instructions |
| OpenAI Codex | user data, extensions, and project-level `.codex`/`AGENTS.md` files |
| Cursor / Grok Build | app, profile data, caches, and project instructions |
| GitHub Copilot | configuration, VS Code/Cursor extensions, and repository instructions |
| Google Antigravity | CLI, app and IDE profiles, caches, logs, project markers and global plugins. Dedicated Antigravity data under `~/.gemini` is counted separately from Gemini CLI. |
| Gemini CLI | global configuration and project-level `.gemini`/`GEMINI.md` files |
| Qwen Code | configuration, local packages, and project-level `.qwen` files |
| GigaCode | application data, settings, and project-level `.gigacode` files |
| Kimi | app, configuration, and project instructions |
| Aider | settings and local project history |
| Continue | global configuration and editor extensions |

Detection rules live in [`src/ai_agent_cleaner/agents.json`](src/ai_agent_cleaner/agents.json).
You can add a new agent without changing the scanner code.

## Cleanup safety and recovery

- The HTTP service listens on `127.0.0.1`. Scans and cleanup requests require a per-launch token.
- Only individual cache and log directories explicitly listed in the catalog are eligible.
  Protected rows are excluded from group selection and rejected by the server.
- Project scanning in Cleanup is optional and read-only. The scanner checks known paths for the current OS.
  Some agents have only protected locations in the catalog.
- Paths with links, incomplete measurements or recognized sensitive contents are protected.
  The cleaner checks for changes before moving the selection and again before each move.
- After an interrupted operation, check the activity log for the count already moved.
  Review the system Trash and scan again before retrying.

Use the system Trash to recover cleaned items. **Undo last change** only covers
settings and rules. On macOS, recover files from `~/.Trash/AI-Agent-Cleaner/<timestamp>-<suffix>/`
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

Both `ai-tweaker` and the original `ai-agent-cleaner` command start the browser interface. It uses
`http://127.0.0.1:8765` when available. Stop the server with Ctrl+C.
The macOS command-line archives retain the `ai-agent-cleaner-macos-*.tar.gz` names.

## What the app does not remove

The following data remains outside the scope of Cleanup.

- Keychain entries.
- macOS TCC permissions under Privacy & Security.
- Time Machine or local APFS snapshots.
- The system unified log or Spotlight index.
- Browser or shell history.
- Cloud accounts, chats, or provider-side data.

These sources use separate storage mechanisms and must be reviewed independently.

## Project structure

```text
AI-Tweaker/
├── app.py                         # entry point
├── src/ai_agent_cleaner/
│   ├── agents.json                # known agent catalog
│   ├── config_formats.py          # MCP and plugin settings
│   ├── permissions.py             # personal restrictions and session undo
│   ├── system_permissions.py      # operating system settings shortcuts
│   ├── security_audit.py          # read-only checks of agent settings
│   ├── local_logs.py              # private local files and rotation
│   ├── rules.py                   # project rule switches
│   ├── scanner.py                 # discovery and size calculation
│   ├── cleaner.py                 # safe move to Trash
│   ├── server.py                  # local HTTP API
│   └── static/                    # index.html, JavaScript, and CSS
└── tests/                         # application and safety tests
```

## Build on macOS

On Apple silicon or Intel, follow the [Mac build guide](https://korolevevgo-hub.github.io/AI-Tweaker/#build-macos)
to download and extract the source ZIP. If you already have a trusted checkout,
open Terminal in the project folder. Use a graphical login session with the
Xcode Command Line Tools installed.

```sh
sh ./scripts/build-macos.sh
```

The first run downloads the pinned uv archive, Python and dependencies. The script
checks the archive and package hashes, caches tools under `build/` and uses a
fresh virtual environment for each build. It leaves your system Python and
`.venv` alone. Local builds have the optional metrics relay disabled.

The script replaces the generated app and disk image in `dist/desktop/`. It
checks the image, copies the app from it to a temporary folder, then opens a
test window using disposable data. Let the window close on its own. After a
successful build, open `dist/desktop/AI Tweaker.app` or use the DMG and its
matching `.sha256` file. The script does not install the app in Applications.

The app has a local ad hoc signature. Distributing it to other Macs still
requires Developer ID signing and notarization to avoid Gatekeeper warnings.

## Development and tests

Use uv 0.14.0 with its managed CPython 3.14.11. Build on the target operating system.
Choose the matching lock directory in the commands below. On Windows, use Git Bash
and activate `.venv/Scripts/activate`. The build script opens the packaged window, checks
the catalog, then toggles and undoes an MCP, plugin and rule change in a temporary project.
It also applies and undoes a restriction for each agent in a temporary home directory.
The packaged test checks that a risky fixture is reported and the local logs
contain the expected events.

```bash
target=macos-arm64  # or macos-x86_64, windows-x86_64, linux-x86_64
uv venv --managed-python --python 3.14.11
source .venv/bin/activate
uv pip install --require-hashes --only-binary=:all: -r requirements/bootstrap/requirements.txt
uv pip install --require-hashes --no-build-isolation --only-binary=:all: --no-binary=proxy-tools -r "requirements/$target/requirements.txt"
uv pip check
export PYTHONPATH=src
python -I scripts/check-runtime.py
python -m pytest -q -p no:cacheprovider
node --check src/ai_agent_cleaner/static/app.js
node --check src/ai_agent_cleaner/static/doctor.js
node --check src/ai_agent_cleaner/static/profiles.js
node --check src/ai_agent_cleaner/static/sync.js
node --check src/ai_agent_cleaner/static/usage.js
node --check src/ai_agent_cleaner/static/i18n.js
node --check src/ai_agent_cleaner/static/workspace.js
node --check src/ai_agent_cleaner/static/add.js
node --check src/ai_agent_cleaner/static/recovery.js
node --check src/ai_agent_cleaner/static/overview.js
node --check src/ai_agent_cleaner/static/feedback.js
node --check src/ai_agent_cleaner/static/metrics.js
node --check src/ai_agent_cleaner/static/permissions.js
node --check src/ai_agent_cleaner/static/security.js
node --check site/app.js
python scripts/check-site.py
python scripts/test-site-release.py
node scripts/test-site-metrics.cjs
node --test relay/worker.test.mjs
python scripts/build-desktop.py
```

Regenerate all lock files with `python scripts/lock-desktop.py` when updating
dependencies. Review the resolved versions and hashes in the pull request.
The only permitted source distribution is proxy-tools. Its builder uses the
hash-checked bootstrap packages. A tag must match the package version and the
current main commit from a merged pull request. Checks run on every pull request,
weekly, and again before publication.

The output is in `dist/desktop/`. On macOS, `./scripts/build-binary.sh` also builds
the standalone browser launcher. On a headless Linux builder, install the libraries
listed in [the workflow](.github/workflows/release.yml) and run
`xvfb-run -a python scripts/build-desktop.py`.

The GitHub Actions workflow builds macOS on Intel and Apple Silicon, Windows x86-64
and Linux x86-64. Pull requests touching the app and manual runs produce test
artifacts. A tag such as `v1.0.0` publishes a stable GitHub Release after every
target passes and the checksums are verified. A tag such as `v1.0.0-rc.5`
publishes a prerelease and keeps the stable version marked as Latest.

The [Homebrew sync workflow](https://github.com/korolevevgo-hub/homebrew-tap/actions/workflows/update.yml)
checks for a new immutable stable release every four hours. Run it manually
after a release for an earlier update. It verifies both Mac downloads and
pins the MCP source to the same release commit. Prereleases leave the tap
unchanged.

The website links directly to the four published packages. When updating the
website for a release, change the version badge, all four URLs in the download
picker, the source ZIP and the release notes URL in [the page](site/index.html).
For release candidates, include the “Release candidate” label and a link to the current
stable version. Remove that fallback when featuring a stable version. Run
`python scripts/check-site.py --check-release` with an authenticated GitHub
CLI to verify both release channels, assets and checksum files before publishing. The default
check runs offline. Visitors can download packages without analytics or JavaScript.

## Limitations

JSON configurations must use strict JSON. Comments, trailing commas and duplicate
keys are unsupported. AI Tweaker uses a fixed list of configuration and rule locations.
Custom configuration directories and live connection status are outside its scope.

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
