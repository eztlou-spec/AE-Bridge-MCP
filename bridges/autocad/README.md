# AutoCAD bridge (experimental)

A .NET 8 add-in for AutoCAD 2025/2026 (release series R25). It is packaged as an Autodesk
**ApplicationPlugins bundle** (`%APPDATA%\Autodesk\ApplicationPlugins\AEBridge.AutoCAD.bundle`), so AutoCAD and
the AutoCAD-based products (Architecture, MEP, Electrical, Civil 3D, Plant 3D, Advance Steel) load it at start-up.

- Install: `ae-bridge install autocad`. Then type `AEBRIDGE` in AutoCAD to see the connection status.
- Build: `scripts/build_autocad.ps1` (needs only the .NET 8 SDK; reference assemblies come from NuGet `AutoCAD.NET`).
- Threading: requests are queued and executed on AutoCAD's main thread by a WinForms timer. Writes lock the document and use a Transaction.
- Commands: see `src/Commands.cs` and `docs/applications.md`.

**Status:** compiles with 0 warnings but has **not yet been run inside AutoCAD**.
