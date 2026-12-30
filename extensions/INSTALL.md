# Use AI Tweaker in your coding agent

**Plugin preview 0.3.0** · [Homebrew on macOS](#homebrew-on-macos) · [Build locally](#build-locally) · [Русская инструкция](README.md)

Ask your agent “Which tools left data on this computer?” or “Do any of my MCP servers point to the same place?” AI Tweaker runs on the computer that starts the server. It uses stdio, opens no port and needs no separate model key or desktop app. A remote workspace or container sees its own files.

Choose **one** installation method per client. After installing, open a fresh session and ask “Call only AI Tweaker’s `get_capabilities` and list the available tools.” Expect six read-only tools. Your client can send reports to its model and may have separate file and terminal permissions. Only approve the access you intend to give it.

## Quick start

[Choose a client and copy the command](https://korolevevgo-hub.github.io/AI-Tweaker/#plugin-picker). For a fresh Codex install, run this in a trusted directory on your computer.

```sh
npx https://github.com/korolevevgo-hub/AI-Tweaker/releases/download/plugins-v0.3.0/ai-tweaker-setup.tgz codex
```

You need **Node.js 22+, npm with npx, tar** and the target CLI on PATH where applicable. Builds are available for Apple silicon and Intel Macs, Windows x64 and Linux x64 (built on Ubuntu 24.04). The Mac builds lack Apple notarization. Windows builds are unsigned. Stop on a security block or checksum mismatch. Review the [release](https://github.com/korolevevgo-hub/AI-Tweaker/releases/tag/plugins-v0.3.0) and any npm or client trust prompts.

Replace the last word to select the integration. A successful setup prints a local summary. Restart your client and check its plugin list.

| Last word | What happens |
| --- | --- |
| `codex`, `claude`, `droid`, `copilot` | Adds a local marketplace and installs the plugin via the client CLI. |
| `qwen`, `gigacode`, `gemini` | Registers the extension with the CLI and checks the listed version. |
| `antigravity`, `kiro`, `devin`, `command-code` | Uses the client’s plugin or powers command. |
| `cursor`, `vibe`, `openhands` | Copies the plugin into the client’s discovery folder. Reload the client to activate it. |
| `kimi`, `vscode` | Prepares files. Complete installation in the editor using the printed instructions. |
| `mcp`, `zed`, `opencode`, `opencode-v1`, `kilo` | Prints a private entry for [manual setup](#other-mcp-clients). Merge only the new entry. |
| `report` | Runs the local scan without registering a client or keeping an installed plugin. |

### First report

[See an example with synthetic data](https://korolevevgo-hub.github.io/AI-Tweaker/report.html). For your own report, run the following command and open the new file in the current folder.

```sh
npx https://github.com/korolevevgo-hub/AI-Tweaker/releases/download/plugins-v0.3.0/ai-tweaker-setup.tgz report --html ai-tweaker.html
```

The bars compare logical sizes. **To review** includes fully measured caches and logs, including debug logs. It is an estimate, not guaranteed reclaimed space. The rest falls outside the cleanup selection. Installed plugins may contribute to an agent’s total. Partial results are flagged. The report never cleans up, launches configured MCP services or asks a model. Review the summary before sharing it.

- Add `--html NEW.html` to an install or report command to save the same scan. Existing files are preserved. Omit it for terminal output only.
- Set `--lang ru` or `--lang en` to override the report language. Add `--no-report` to skip the scan during setup.
- Use `--dry-run` to inspect the selected build and destination before registering anything. npx itself can still download the launcher.
- The launcher pins SHA-256 digests for the native archives. To supply a pre-downloaded archive from that same release, add `--bundle /path/to/bundle.tar.gz`. Verify downloads against `SHA256SUMS`. npm may cache the launcher.

Keep the generated source folder under `~/.local/share/ai-tweaker/plugins/0.3.0/<target>/` in place. All manual JSON formats share the `mcp` directory. Cursor, Vibe and OpenHands use their own plugin folders listed below. A different existing folder is left intact. If switching from an earlier marketplace, plugin or manual server, review and disconnect that integration first. Use `report` to inspect your computer without switching.

## Homebrew on macOS

The [AI Tweaker tap](https://github.com/korolevevgo-hub/homebrew-tap) installs the standalone server. It leaves client settings unchanged. If you want the three bundled skills, choose a [client package](#client-packages) instead. Register the server only once per client.

```sh
brew install korolevevgo-hub/tap/ai-tweaker-mcp
```

For [Codex](https://developers.openai.com/codex/mcp/), run the following in Terminal.

```sh
codex mcp add ai-tweaker -- "$(brew --prefix)/bin/ai-tweaker-mcp"
codex mcp get ai-tweaker
```

For **other stdio clients**, run `ai-tweaker-mcp --config mcp` to print a JSON example. Choose the [format for your client](#other-mcp-clients) and merge only the `ai-tweaker` entry. If your client asks for a command instead, paste the output of `echo "$(brew --prefix)/bin/ai-tweaker-mcp"` and leave the arguments empty.

Update with `brew upgrade ai-tweaker-mcp` and restart the client. Before uninstalling, disconnect the server in each client (`codex mcp remove ai-tweaker` for the manual Codex setup above), then run `brew uninstall ai-tweaker-mcp`.

## Client packages

| Client | Package to build |
| --- | --- |
| [Codex](#codex), [Claude Code or Factory Droid](#claude-code), [Cursor](#cursor) | `codex`, `claude` or `cursor` |
| [Gemini CLI](#gemini-cli), [Kimi Code](#kimi-code), [Qwen Code](#qwen-code), [GigaCode](#gigacode) | `gemini`, `kimi`, `qwen` or `gigacode` |
| [Copilot CLI, VS Code, Kiro, Antigravity, Vibe, OpenHands, Devin CLI, Command Code](#agent-plugins) | `agent-plugin` |
| [Amp, Cline, Continue, JetBrains, Kilo Code, OpenCode, Windsurf, Zed and other local MCP clients](#other-mcp-clients) | `agent-plugin` or run from source |
| [Aider and text-only clients](#offline-report) | Optional offline report |

## Build locally

Build the plugin packages from source. In the GitHub file view, open **Browse files** at this revision and download the source ZIP from **Code**, or use a checkout containing this guide. Build on your target OS and architecture. In a terminal at the repository root, use Python 3.11+ in a dedicated environment. The following example uses macOS or Linux.

```sh
python3.12 -m venv build/extension-venv
source build/extension-venv/bin/activate
python -m pip install -r extensions/requirements.txt
python extensions/build.py --client agent-plugin
```

Replace `agent-plugin` with the package in the table or omit `--client agent-plugin` to build all eight. In Windows PowerShell, create the environment with `py -3.12 -m venv build/extension-venv` and use `.\build\extension-venv\Scripts\python.exe` for both Python commands.

Find the archive and `SHA256SUMS` under `artifacts/extensions/<platform>-<architecture>/`. The examples below use a Mac with Apple silicon. Adjust the archive name for your machine. Verify the checksum against the build output before installing. Checksums detect file changes. Only install software from a source you trust. These local Mac builds lack Apple notarization. Windows builds are unsigned. Stop on a security block or checksum mismatch.

```sh
cd artifacts/extensions/darwin-arm64
shasum -a 256 -c SHA256SUMS
mkdir -p "$HOME/.local/share/ai-tweaker/agent-plugin"
tar -xzf ai-tweaker-agent-plugin-0.3.0-darwin-arm64.tar.gz -C "$HOME/.local/share/ai-tweaker/agent-plugin"
```

Use a **separate, empty directory for each package**. Several archives contain a folder named `ai-tweaker`. Keep the whole extracted folder, including hidden files and `bin/_internal`, in a stable location. Run the setup commands from its parent directory. For Qwen Code and GigaCode use the archive directly.

## Codex

[Build](#build-locally) and extract `codex`. Register the local marketplace, then install its plugin.

```sh
codex plugin marketplace add "$PWD/ai-tweaker-codex"
codex plugin add ai-tweaker@ai-tweaker-local
codex plugin list --marketplace ai-tweaker-local --json
```

Check that `installed` and `enabled` are true. Restart the client if needed. [Codex plugins](https://developers.openai.com/plugins/build/plugins)

## Claude Code

[Build](#build-locally) and extract `claude`. For one [Claude Code](https://code.claude.com/docs/en/plugins/manifest-reference) session, run the following command.

```sh
claude --plugin-dir "$PWD/ai-tweaker-local/plugins/ai-tweaker"
```

For a persistent installation, use the bundled marketplace instead.

```sh
claude plugin marketplace add "$PWD/ai-tweaker-local"
claude plugin install ai-tweaker@ai-tweaker-local
```

[Factory Droid](https://docs.factory.com/harness/plugins) accepts the same marketplace. Run `droid plugin marketplace add ./ai-tweaker-local`, then `droid plugin install ai-tweaker@ai-tweaker-local --scope user`.

## Cursor

[Build](#build-locally) and extract `cursor`. Put the full `ai-tweaker` folder in `~/.cursor/plugins/local/`. Check that `~/.cursor/plugins/local/ai-tweaker/.cursor-plugin/plugin.json` exists. Run **Developer: Reload Window** and check the installed plugins. If your organization manages plugins, follow its policy. [Plugin format](https://cursor.com/docs/plugins/building)

## Gemini CLI

[Build](#build-locally) and extract `gemini`. [Gemini CLI](https://geminicli.com/docs/extensions/reference/) takes the directory containing `gemini-extension.json`.

```sh
gemini extensions validate "$PWD/ai-tweaker"
gemini extensions install "$PWD/ai-tweaker"
gemini skills list
gemini mcp list
```

## Kimi Code

[Build](#build-locally) and extract `kimi`. In [Kimi Code](https://www.kimi.com/code/docs/en/kimi-code-cli/customization/plugins), run `/plugins install /absolute/path/to/ai-tweaker` and then `/plugins info ai-tweaker`. This requires support for `kimi.plugin.json`. In older Kimi CLI versions use the [local MCP option](#other-mcp-clients).

## Qwen Code

[Build](#build-locally) `qwen`. Run these commands in the directory containing the archive. If a cold start times out under load, let the other programs finish starting, then repeat `qwen mcp list`. Check for **Connected** before using the tools. [Qwen extensions](https://qwenlm.github.io/qwen-code-docs/en/users/extension/introduction/)

```sh
qwen extensions install "$PWD/ai-tweaker-qwen-0.3.0-darwin-arm64.tar.gz"
qwen extensions list
qwen mcp list
```

## GigaCode

[Build](#build-locally) `gigacode`. Run these commands in the directory containing the archive. Check for three [skills](https://gitverse.ru/docs/ai/ai-assistant-gigacode/gigacode-cli/skills) and a connected server.

```sh
gigacode extensions install "$PWD/ai-tweaker-gigacode-0.3.0-darwin-arm64.tar.gz"
gigacode extensions list
gigacode mcp list
```

## Agent Plugins

[Build](#build-locally) and extract `agent-plugin`. The folder contains Agent Plugins 1.0 manifests, three skills and the local executable. Use a client version that supports **both skills and stdio**. [Supported transports by client](https://agent-plugins.org/compatible-clients)

| Client | Install from the extracted directory |
| --- | --- |
| [GitHub Copilot CLI](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-plugin-reference) | Run `copilot plugin marketplace add "$PWD/ai-tweaker"`, then `copilot plugin install ai-tweaker@ai-tweaker-local`. Inspect `copilot plugin list --json` and `copilot mcp get ai-tweaker --json`. |
| [VS Code with Copilot](https://code.visualstudio.com/docs/agent-customization/agent-plugins) | Check for an existing Copilot installation first. Run **Chat: Install Plugin from Source** and select the local `ai-tweaker` folder. |
| [Google Antigravity](https://antigravity.google/docs/plugins/) | Run `agy plugin validate ./ai-tweaker` and `agy plugin install ./ai-tweaker`. |
| [Kiro](https://kiro.dev/docs/powers/installation/) | Import the folder in **Powers** or run `kiro-cli powers install ./ai-tweaker`. |
| [Mistral Vibe](https://docs.mistral.ai/vibe/code/cli/plugins) | Place the folder in `~/.vibe/plugins/` and run `/reload-plugins`. |
| [OpenHands](https://docs.openhands.dev/overview/plugins) | Place the folder in `~/.agents/plugins/` on the machine where the agent runs. Use an SDK with Agent Plugins support. |
| [Devin CLI](https://docs.devin.ai/cli/extensibility/plugins/overview) | Run `devin plugins install --local ./ai-tweaker`. Keep the source directory in place. |
| [Command Code](https://commandcode.ai/docs/plugins) | Run `cmd plugins add ./ai-tweaker`. |

## Other MCP clients

With [Homebrew](#homebrew-on-macos), run `ai-tweaker-mcp --config mcp` from any directory. For a local build, [build](#build-locally) and extract `agent-plugin`, then run the following in the extracted `ai-tweaker` folder. In either case, replace `mcp` with the format for your client. On Windows use `.\bin\ai-tweaker-mcp.exe`.

```sh
./bin/ai-tweaker-mcp --config mcp
```

The command prints JSON with the absolute executable path. **Keep the snippet private.** Merge its server entry into your settings without replacing other entries. Printing it does not edit anything. To run from a source checkout, use the virtual environment from the [build steps](#build-locally) and run `python extensions/ai_tweaker_mcp.py --config mcp` from the repository root. Keep the environment and checkout in place.

| Client | Format | Where to use it |
| --- | --- | --- |
| [Cline](https://docs.cline.bot/mcp/mcp-overview), [Windsurf](https://docs.devin.ai/windsurf/plugins/cascade/mcp), [JetBrains AI Assistant](https://www.jetbrains.com/help/ai-assistant/mcp.html) | `mcp` | Open the client's MCP configuration and merge the `ai-tweaker` entry under `mcpServers`. |
| [Continue](https://docs.continue.dev/customize/deep-dives/mcp) | `mcp` | Use a local `.continue/mcpServers/mcp.json` in Agent mode. Keep machine-specific paths out of shared commits. |
| [OpenCode](https://opencode.ai/docs/mcp-servers) | `opencode` | Add to `mcp.servers` in the OpenCode configuration. [Version 1](https://opencode.ai/v1/docs/mcp-servers/) uses `opencode-v1` under `mcp`. |
| [Kilo Code](https://kilo.ai/docs/automate/mcp/using-in-cli) | `kilo` | Add to `mcp` in the Kilo CLI configuration. |
| [Zed](https://zed.dev/docs/ai/mcp) | `zed` | Merge into `context_servers` in settings. |
| [VS Code](https://code.visualstudio.com/docs/copilot/customization/mcp-servers) | `vscode` | Open the user MCP configuration and merge into `servers`. |
| [Amp](https://ampcode.com/docs/customize/mcp) or [older Kimi CLI](https://moonshotai.github.io/kimi-cli/en/reference/kimi-mcp.html) | `mcp` | Use the printed absolute command in `amp mcp add ai-tweaker -- /absolute/path/to/ai-tweaker-mcp` or `kimi mcp add ai-tweaker -- /absolute/path/to/ai-tweaker-mcp`. |

For other local clients, set the transport to **stdio**, the server name to `ai-tweaker`, and the command and arguments to the printed values. The executable runs without flags for normal MCP operation. A client limited to HTTP or cloud connectors cannot start this local server.

If the client supports standalone Agent Skills, import the three folders under `skills/` into its skill directory. The six MCP tools also work without skills. For example, [Cline](https://docs.cline.bot/customization/skills) uses `~/.cline/skills/` and [Zed](https://zed.dev/docs/ai/skills) supports `~/.agents/skills/`. Avoid installing a skill twice.

## Offline report

For Aider or another client that accepts text, [build](#build-locally) and extract `agent-plugin`. Run **one** command in the extracted `ai-tweaker` folder and review the output locally.

```sh
./bin/ai-tweaker-mcp --report overview
./bin/ai-tweaker-mcp --report overview --lang ru --format html
./bin/ai-tweaker-mcp --report overview --format json
./bin/ai-tweaker-mcp --report agents
./bin/ai-tweaker-mcp --report mcp
./bin/ai-tweaker-mcp --report permissions
./bin/ai-tweaker-mcp --storage claude
```

Share only the information you choose. For example, save a reviewed summary outside the repository and pass it to [Aider](https://aider.chat/docs/config/options.html) with `aider --read /path/to/reviewed-summary.json`. This is a snapshot. It does not provide live tools or cleanup actions.

## Scope, testing and removal

- Storage checks cover known personal paths for Claude, Codex, Cursor, Copilot, Gemini, Qwen, GigaCode, Kimi, Aider and Continue. MCP diagnostics compare personal Codex, Claude Code, Gemini CLI, Cursor, Qwen Code and GigaCode settings. Permission checks cover Codex and Claude Code. The client you use to run these checks can be different.
- We tested the 0.3.0 launcher in disposable Codex, Qwen Code and GigaCode profiles on Apple silicon. We also tested installation and discovery on macOS with Apple silicon in disposable Codex, Copilot CLI, Gemini CLI, Qwen Code and GigaCode profiles. For Copilot we also started the registered executable directly. The remaining integrations are based on their documented formats. Intel Mac, Windows and Linux builds still need client testing.
- To remove an integration, uninstall the plugin or extension through the same client. Remove its local marketplace registration if you added it just for AI Tweaker. For a manual connection, remove only the `ai-tweaker` server entry and any skills you imported. Keep shared folders until every dependent client has disconnected.
