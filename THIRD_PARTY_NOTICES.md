# Third-party notices

## Runtime dependencies (installed by uv/pip, not vendored)

| Package | License | Use |
|---|---|---|
| [mcp](https://github.com/modelcontextprotocol/python-sdk) (Model Context Protocol Python SDK) | MIT | MCP server and client |
| pydantic, anyio, starlette, uvicorn, httpx (transitive) | MIT / BSD | Validation, async, optional HTTP transport |

## Autodesk Revit API

The Revit bridge compiles against `RevitAPI.dll`, `RevitAPIUI.dll` and `RevitAPIIFC.dll` from the user's
own Revit installation. These files are **not** redistributed (`Private=false`). Autodesk, Revit,
AutoCAD, Civil 3D, 3ds Max, Navisworks and related names are trademarks of Autodesk, Inc.

## Prior art reviewed

[OmniBridge MCP](https://github.com/ayoubmep/omnibridge-mcp) — MIT License, Copyright (c) 2026
OmniBridge contributors — was reviewed during design (application catalogue idea, per-app localhost
bridges with a token, list of AI-client configuration paths). **No source code was copied.** AE Bridge
differs in its Revit integration (a native C# add-in using `ExternalEvent` and transactions instead of
pyRevit Routes) and in its security model. If future versions reuse OmniBridge code, its MIT notice
above must be kept with that code.
