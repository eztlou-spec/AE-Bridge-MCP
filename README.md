# AE Bridge MCP

**Connect. Design. Automate.**
A universal [Model Context Protocol](https://modelcontextprotocol.io) server that lets AI assistants
(Claude, Codex, Gemini/Antigravity, Cursor, Windsurf, Copilot, ...) work directly inside design and
engineering applications — starting with **Autodesk Revit**.

Founder: Architect **Ahmed Eztlou** · <https://ahmedeztlou.com>
Documentation: **English** (this page) · [العربية](docs/ar/README.md) · [Türkçe](docs/tr/README.md)

---

## Install (two commands)

```powershell
uv tool install git+https://github.com/eztlou-spec/AE-Bridge-MCP.git
ae-bridge setup
```

`ae-bridge setup` detects your applications and AI assistants, installs the Revit add-in, registers
AE Bridge with every detected assistant (keeping your existing settings, with backups), and tests the
connections. Then open Revit, click **Always Load** once, and ask your assistant:
*"Check the AE Bridge connection to Revit."*

No uv yet? See [docs/installation.md](docs/installation.md). Students can simply paste the
[one-prompt installer](prompts/install-prompt.md) into their AI assistant.

## What works today (honest status)

| Integration | Status | Verified on |
|---|---|---|
| **Revit 2026** | **Tested** – 41-step live scenario through a real MCP session (see [test report](docs/test-report.md)) | Revit 2026.0.4 (build 26.0.4.409), Windows 11 |
| Revit 2025 | Experimental – .NET 8 build compiled against the official API reference assemblies, not run live | – |
| Revit 2023/2024 | Experimental – .NET Framework 4.8 build compiled against the official API reference assemblies, not run live | – |
| AutoCAD 2025/2026 (+ Architecture, MEP, Electrical, Civil 3D, Plant 3D, Advance Steel) | **Experimental** (v0.2.0.dev0). The add-in compiles against Autodesk's official AutoCAD .NET reference assemblies, but it has **not yet been run inside AutoCAD**. Generic drawing tools only | – |
| 3ds Max 2023+, Maya 2023+, Fusion | **Experimental**. Written against the official Python APIs and **not yet run** in those applications. The shared bridge runtime is covered by real protocol tests | – |
| Inventor, Robot Structural Analysis | **Experimental**. Uses the official COM automation (no add-in) and has **not yet been run** against those applications | – |
| Navisworks, Forma, ACC, InfraWorks, ReCap, Dynamo | Planned. See [applications](docs/applications.md) for why each one isn't built yet | – |

Full matrices: [applications](docs/applications.md) · [AI clients](docs/clients.md).
AE Bridge never claims a connection it does not have: `apps_list` and `app_status` report the real state.

## What the AI can do in Revit

* **Inspect** – documents, selection, elements by category/level/name, all parameters, types, levels,
  views, rooms, materials.
* **Create** – levels, grids, walls (polyline/closed, curtain types), **wall types with compound layers**,
  floors, ceilings, footprint roofs (flat/hipped), doors & windows (auto-hosted), furniture/columns/any
  family, beams, wall foundations, rooms, materials, plan/section/3D views, sheets, viewports, schedules.
* **Modify** – parameters (instance/type, unit-aware), move/copy.
* **Analyse** – BIM quantity takeoff (count/length/area/volume per type), model audit (warnings, room
  problems, in-place families, CAD imports, views off sheets, purgeable items).
* **Document & export** – DWG (views/sheets), IFC2x3/IFC4, PNG images of any view.
* **Safety** – `revit_batch` (all-or-nothing, one Undo step), `revit_undo`, file backup, two-step
  approval for deletion, read-only mode, restricted export folders, audit log.

Units: every tool takes `units` = m / cm / mm / ft / in (default metres). Prompts can be in Arabic,
English or Turkish. Examples: [examples/prompts.md](examples/prompts.md).

## How it works

```
AI assistant ──MCP (stdio / Streamable HTTP)──► ae-bridge serve (Python)
                                                    │  JSON lines over 127.0.0.1 + per-user token
                                                    ▼
                                    AE Bridge add-in inside Revit (C# / .NET 8)
                                    ExternalEvent → Transaction → Revit API
```

Details: [docs/architecture.md](docs/architecture.md) · Security: [docs/security.md](docs/security.md) ·
Problems: [docs/troubleshooting.md](docs/troubleshooting.md) · Contributing: [docs/developer.md](docs/developer.md)

## CLI

`ae-bridge setup | apps | install revit | install --all | clients | configure <client> | configure --all |
status | doctor | test | update | repair | uninstall | serve [--http] | permissions read|write |
allow-folder <path> | token --rotate`

## License

MIT — see [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
Autodesk, Revit and AutoCAD are trademarks of Autodesk, Inc. This project is not affiliated with Autodesk.
