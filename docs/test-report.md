# Test report — v0.1.0 (2026-12-09)

Environment: Windows 11 Pro 10.0.26300 · Revit 2026.0.4 (build 26.0.4.409, English, US default template) ·
Python 3.12.16 via uv 0.13.13 · MCP Python SDK 2.3.0 · .NET SDK 8.0.428.

## 1. Automated tests (`pytest`) — 22 passed

Unit + integration tests with an isolated home/profile. They cover the token, bridge round trip and token
rejection, localhost-only client, stale bridge cleanup, application detection, catalogue validity,
output-folder restriction (incl. `..` traversal), single-use approval codes, settings, and every client
writer (JSON preserve/backup/idempotent/remove, invalid JSON untouched, VS Code `servers`, Codex TOML
append/replace/remove). The MCP tests start the real `ae-bridge serve` over stdio against a fake bridge.
They check tool listing, tool calls, the delete approval gate (including a wrong code), read-only mode,
refused export folders, unique export names, the not-connected message and the batch allow-list.

## 2. Installation on the real machine

`uv tool install -e .` then `ae-bridge setup`. It detected Revit 2026 and Photoshop (planned), plus
Claude Desktop, Claude Code, Codex and Antigravity. It installed the Revit add-in and configured all
four clients. Backups were written, and the resulting JSON and TOML files were re-parsed correctly. The
MCP self-test reported 42 tools.

## 3. Live Revit end-to-end (`scripts/e2e_revit.py`)

The test drives the real MCP server over stdio, the same way an AI client does. It uses a **new
disposable project** (`Documents\AE-Bridge\projects\AE-Bridge-E2E-2.rvt`). The name was auto-suffixed
because `AE-Bridge-E2E.rvt` already existed from the first run, so nothing was overwritten.

| Run | Result | Notes |
|---|---|---|
| 1 | 40 / 41 | `revit_create_roof` failed: `ArgumentNullException` in `NewFootPrintRoof`. The out-array must be pre-initialised. Fixed. |
| 2 (after fix + Revit restart) | **41 / 41** | Total tool time ≈ 38 s (`revit_new_project` ≈ 20 s) |

Steps covered: status → new project → document info → levels → new level → material → wall type with
4 compound layers (width 0.29 m) → closed 10×8 m walls with that type → partition wall → floor → hipped
roof 25° → list door/window types → place door (auto-hosted) → place window with sill height → 2 rooms
(43.78 m² + 28.36 m², both enclosed) → set parameter → get element → query walls → **batch with an
invalid 2nd step: rolled back, grid count unchanged (0 → 0)** → valid batch (2 grids) → section, 3D
view, sheet, viewport, wall schedule → rooms list → quantity takeoff → audit → PNG, DWG and IFC4 export
→ refused export to `C:\Windows\Temp` → delete preview (approval required) → delete with the code (also
removed the hosted door, and Revit warned that a room became unenclosed) → file backup → undo.

Quantity cross-check: exterior walls 4 pcs / 36.0 m, which matches the perimeter 2×(10+8). Floor 80.0 m²
matches 10×8. Roof 109.23 m² matches the footprint 11×9 = 99 m² ÷ cos 25° (109.23).

Artifacts: `Documents\AE-Bridge\images\e2e-3d - 3D View - E2E 3D.png`, `dwg\e2e-sheet.dwg`, `ifc\e2e-model.ifc`.

A follow-up live check confirmed that exporting with an existing file name now gets a timestamp suffix
instead of overwriting.

## Detailing tools (Revit 2026, 2026-12-09)

`scripts/e2e_revit_detail.py`, new disposable project: **26 of 27 steps as expected.**

| Tool | Result |
|---|---|
| `revit_create_opening` wall / floor / shaft | created; an opening that does not fit was refused (`invalid_argument`) |
| `revit_create_railing` | created (Guardrail - Pipe) |
| `revit_tag` rooms / door | Room Tag and Door Tag created |
| `revit_create_dimension` | grids A-B-C: segments 6 m + 6 m; walls: 11.85 m |
| `revit_create_pipe`, `revit_create_duct` | created with the default types of the architectural template |
| `revit_create_stairs` | **failed**: "already has associated railings" - Revit adds railings automatically. Fixed (reuses them), not re-tested |

## Not verified

* Curtain walls, ceilings, beams, wall foundations, columns and furniture placement: implemented, not in
  the live script.
* Revit 2025 / 2023 / 2024 (builds compile; never run live).
* The stairs fix (reusing the railings Revit adds automatically) - built, not re-run live.
* Restarting Claude Desktop, Codex or Antigravity and calling tools from their UIs. Their config files
  were verified on disk only. The protocol path was verified with the official MCP client.
* HTTP transport against a real remote client.
