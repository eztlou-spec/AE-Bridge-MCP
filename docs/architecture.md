# Architecture

```
src/ae_bridge/
  core/        paths, settings, bridge wire protocol + discovery of running bridges
  security/    token, permission & approval policy, output-path restriction, audit log
  discovery/   installed-application detection (Windows registry, read-only)
  clients/     AI client config writers (JSON mcpServers / VS Code servers / Codex TOML)
  adapters/    catalog.py (all apps + honest status), revit.py (runtime calls + installer)
  server/      app.py (MCP tools), http.py (Streamable HTTP + bearer auth)
  cli/         ae-bridge command
bridges/revit/
  src/         C# add-in (net8.0-windows): App, BridgeServer, Dispatcher, Ctx, Commands*
  dist/<ver>/  prebuilt AEBridge.Revit.dll shipped inside the wheel
```

## Request path

1. The AI client starts `ae-bridge serve` (stdio) and calls e.g. `revit_create_walls`.
2. The server validates arguments (pydantic JSON schema), checks permission mode, picks the newest
   live Revit bridge from `~/.ae-bridge/bridges/revit-<pid>.json` (stale files of dead processes are removed).
3. It sends one JSON line `{"id","token","method":"wall.create","params"}` to `127.0.0.1:<port>`.
4. The add-in's socket thread checks the token, queues the job and raises an **ExternalEvent**.
5. Revit calls `Dispatcher.Execute` on its main thread (valid API context); the command runs inside a
   `Transaction` with a failure preprocessor (warnings collected, errors → rollback).
6. Result JSON returns the same way; the server writes the audit entry and returns structured content.

`bridge.ping` is answered on the socket thread (no API access) so health checks work while Revit is busy.

## Adding an application

1. Add/adjust its `AppSpec` in `adapters/catalog.py` (detection regex, status).
2. Write the in-app bridge speaking the same protocol (any language) and announcing itself in
   `~/.ae-bridge/bridges/<app>-<pid>.json`.
3. Add `adapters/<app>.py` (install/uninstall + `call`) and register tools in a new
   `server/tools_<app>.py` module. The core, CLI, security and client code do not change.
