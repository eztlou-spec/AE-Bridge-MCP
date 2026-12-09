# Changelog

All notable changes to this project are documented here. Format: [Keep a Changelog](https://keepachangelog.com/), versions: [SemVer](https://semver.org/).

## [Unreleased] - 0.2.0.dev0

### Added (experimental: not yet run inside the real applications)
- **AutoCAD 2025/2026 bridge**: a .NET bundle add-in that also loads in AutoCAD Architecture, MEP, Electrical, Civil 3D, Plant 3D and Advance Steel. It covers layers, lines, polylines, rectangles, circles, arcs, text, dimensions, block insertion with attributes, moving entities and changing their layer, atomic batches, undo, zoom, and DWG/DXF export of a copy. Compiled against Autodesk's official `AutoCAD.NET` 25.0.1 reference assemblies.
- **3ds Max 2023+** (pymxs startup script), **Maya 2023+** (module + userSetup.py) and **Fusion** (start-up add-in) bridges: scene/document info, object listing, primitives, transforms, materials, parameters (Fusion), deletion with approval, and FBX/OBJ/MAX/MA/STEP/STL/F3D export.
- **Inventor** and **Robot Structural Analysis** through their COM automation interfaces (no add-in). Inventor covers documents, iProperties, parameters, assembly occurrences, mass properties and STEP/IGES/STL/PDF/DWG export. Robot covers nodes, bars, load cases, node results, node/bar creation and running the calculation.
- Shared, stdlib-only Python bridge runtime (`hosts/aebridge_host.py`) using the same protocol and token as the Revit add-in.
- Five generated MCP tools per application (`<app>_info/_query/_command/_delete/_export`). They are registered only for installed applications; `AE_BRIDGE_TOOLS=all` registers all of them.
- `pywin32` dependency on Windows (for COM).

### Tested
- 49 automated tests, including real localhost protocol tests of the Python bridge runtime, MCP tool tests against a fake AutoCAD bridge (permissions, two-step delete, output folders), installer tests in a temporary profile, and an automated check that every server method exists in each bridge.
- None of the new applications is installed on the development machine, so none has been run live. Their status stays *experimental* until a recorded live test exists.

## [0.1.0] - 2026-12-09

First public preview.

### Added
- MCP server (`ae-bridge serve`) on the official MCP Python SDK 2.x: stdio, plus optional Streamable HTTP with bearer-token authentication.
- `ae-bridge` CLI: `setup`, `apps`, `install`, `uninstall`, `clients`, `configure`, `status`, `doctor`, `test`, `update`, `repair`, `serve`, `permissions`, `allow-folder`, `token`.
- Detection of 30 design and engineering applications, each with an honest integration status.
- Automatic configuration of Claude Desktop, Claude Code, OpenAI Codex, Google Antigravity, Gemini CLI, Cursor, Windsurf and VS Code/Copilot. Only the `ae-bridge` entry is added, and the original file is backed up first.
- **Revit 2026 bridge** (native C# add-in, ExternalEvent and Transactions). It exposes 38 Revit tools: inspection, creation (walls, compound wall types, floors, ceilings, roofs, doors/windows, families, beams, foundations, rooms, levels, grids, materials, views, sheets, schedules), parameters, quantity takeoff, model audit, DWG/IFC/PNG export, atomic batches, undo and backup.
- Security: localhost-only bridge with a per-user token, read-only mode, two-step approval before deletion, restricted output folders, audit log, no arbitrary code execution.
- Documentation in English, Arabic and Turkish, and a one-prompt installer for students.

### Tested
- 22 automated tests, and a 41/41-step live scenario on Revit 2026.0.4 (see `docs/test-report.md`).

### Known limitations
- Revit 2025 has not been verified on a real install. Revit 2023/2024 are not built yet.
- All non-Revit applications are detection only ("planned").
- The add-in is unsigned, so Revit asks to confirm loading it ("Always Load").
