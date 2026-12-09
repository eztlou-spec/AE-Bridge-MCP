# Changelog

All notable changes to this project are documented here. Format: [Keep a Changelog](https://keepachangelog.com/), versions: [SemVer](https://semver.org/).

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
