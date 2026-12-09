# Installation & quick start

## Requirements

* Windows 10/11 (64-bit)
* Revit 2023, 2024, 2025 or 2026 for the Revit integration (only 2026 is live-tested)
* One MCP-capable AI assistant (Claude Desktop/Code, Codex, Gemini CLI, Antigravity, Cursor, Windsurf, VS Code Copilot)
* Internet access once, to download AE Bridge and Python

You do **not** need Python, .NET or Visual Studio: `uv` downloads a private Python, and the Revit
add-in ships prebuilt.

## 1. Install uv (once)

Open **PowerShell** and run:

```powershell
winget install --id astral-sh.uv -e --scope user
```

Close and reopen PowerShell.

## 2. Install AE Bridge

```powershell
uv tool install git+https://github.com/eztlou-spec/AE-Bridge-MCP.git
uv tool update-shell
```

Close and reopen PowerShell again (so the `ae-bridge` command is found).

## 3. Set everything up

**Close Revit first**, then:

```powershell
ae-bridge setup
```

What it does, in order: detects Windows and Python → finds installed design applications and their
versions → checks which have a working AE Bridge integration → finds AI assistants → creates the
security token → installs the Revit add-in for every supported version → registers AE Bridge in every
detected assistant (only the `ae-bridge` entry is added; the original file is backed up to
`%USERPROFILE%\.ae-bridge\backups`) → checks dependencies → starts the MCP server and talks to it →
tests live application connections → prints what still needs a restart.

Options: `--client claude` (configure one assistant only), `--skip-apps`, `--skip-clients`.

## 4. First run

1. Start Revit. Revit says *"The publisher of this add-in could not be verified"* — click **Always Load**
   (only once per version of the add-in). An **AE Bridge** ribbon tab appears.
2. Restart your AI assistant so it loads the new MCP server.
3. Ask: *"Check the AE Bridge connection to Revit."* — then for example
   *"Create a new test project and draw a 10 × 8 m house with a door, a window and two rooms."*

## Updating, repairing, removing

```powershell
ae-bridge update      # new version + reinstall bridges
ae-bridge repair      # reinstall bridges, rewrite client entries, retest
ae-bridge uninstall   # remove add-ins and client entries (settings folder is kept)
uv tool uninstall ae-bridge-mcp
```

## Manual client configuration (if your client is not detected)

Any MCP client can start the server with the command `ae-bridge` and the argument `serve` (stdio).
Example JSON (`mcpServers` style):

```json
{ "mcpServers": { "ae-bridge": { "command": "C:\\Users\\<you>\\.local\\bin\\ae-bridge.exe", "args": ["serve"] } } }
```

See [clients.md](clients.md) for each client's file location and for HTTP clients (ChatGPT).
