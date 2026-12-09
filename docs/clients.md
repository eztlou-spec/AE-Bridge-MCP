# Supported AI clients

`ae-bridge configure <key>` (or `setup`) edits only the `ae-bridge` entry and backs up the file first.

| Client | Key | Transport | Config file written | Status |
|---|---|---|---|---|
| Claude Desktop | `claude` | stdio | `%APPDATA%\Claude\claude_desktop_config.json` | Config written & verified on disk; app not restarted in test |
| Claude Code | `claude-code` | stdio | `%USERPROFILE%\.claude.json` (`mcpServers`, user scope) | Config written & verified on disk |
| OpenAI Codex (CLI / IDE / app) | `codex` | stdio | `%USERPROFILE%\.codex\config.toml` (`[mcp_servers.ae-bridge]`) | Config written & TOML re-parsed |
| Google Antigravity | `antigravity` | stdio | `%USERPROFILE%\.gemini\config\mcp_config.json` | Config written & verified on disk |
| Gemini CLI | `gemini` | stdio | `%USERPROFILE%\.gemini\settings.json` | Unit-tested writer; not installed on test PC |
| Cursor | `cursor` | stdio | `%USERPROFILE%\.cursor\mcp.json` | Unit-tested writer |
| Windsurf | `windsurf` | stdio | `%USERPROFILE%\.codeium\windsurf\mcp_config.json` | Unit-tested writer |
| VS Code / GitHub Copilot | `vscode` | stdio | `%APPDATA%\Code\User\mcp.json` (`servers`) | Unit-tested writer |
| ChatGPT | `chatgpt` | Streamable HTTP | manual | Requires a public HTTPS URL (see below) |
| Local agent frameworks (LangChain, OpenAI Agents SDK, LM Studio, …) | – | stdio or HTTP | manual | Any standard MCP client works |

The end-to-end Revit test used the official MCP Python client over stdio — the same protocol every
client above speaks.

## HTTP mode (remote clients)

```powershell
ae-bridge serve --http --port 8765
```

* Listens on `127.0.0.1` only. Every request needs `Authorization: Bearer <token>`; the token is in
  `%USERPROFILE%\.ae-bridge\http_token` (readable only by you).
* ChatGPT and other cloud assistants cannot reach `127.0.0.1`. To use them you must expose the port
  through an HTTPS tunnel **you** control and trust (e.g. Cloudflare Tunnel) and pass
  `--allow-remote` if binding another interface. This sends model data through that tunnel — do it
  only if you accept that. AE Bridge never does this automatically.
