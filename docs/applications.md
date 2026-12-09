# Supported applications matrix

Status definitions:

* **Production-ready** – tested across versions and used in real projects. *(none yet)*
* **Tested** – bridge exercised against the real application in a recorded live test.
* **Partially functional** – some tools verified, others missing.
* **Experimental** – code exists, not yet run in the real application.
* **Planned** – detected by `ae-bridge apps`; no tools. Calls return "no integration".

| Application | Vendor | Status | Official API path |
|---|---|---|---|
| Revit 2026 | Autodesk | **Tested** | Revit .NET API add-in, ExternalEvent, Transactions |
| Revit 2025 | Autodesk | Experimental: net8 build, not run live | same |
| Revit 2023 / 2024 | Autodesk | Experimental: net48 build (ships System.Text.Json beside it), not run live | same |
| Dynamo | Autodesk | Planned | Through Revit bridge / .dyn files |
| AutoCAD 2025/2026 | Autodesk | Experimental: compiled against the official reference assemblies, not yet run | .NET bundle add-in (`ApplicationPlugins`), Transactions, document lock |
| AutoCAD Architecture / MEP / Electrical, Civil 3D, Plant 3D, Advance Steel 2025/2026 | Autodesk | Experimental, generic AutoCAD tools only | The same AutoCAD bundle (`Platform="AutoCAD*"`) |
| 3ds Max 2023+ | Autodesk | Experimental: not yet run | pymxs startup script, Qt main-thread timer, undo records |
| Maya 2023+ | Autodesk | Experimental: not yet run | Maya module + `userSetup.py`, `executeInMainThreadWithResult`, undo chunks |
| Fusion | Autodesk | Experimental: not yet run | Python add-in, custom events for main-thread calls |
| Inventor | Autodesk | Experimental: not yet run | COM automation of the running Inventor (no add-in) |
| Robot Structural Analysis | Autodesk | Experimental: not yet run | COM automation of the running Robot (no add-in) |
| Navisworks | Autodesk | Planned. Autodesk publishes no reference assemblies, so building needs an installed Navisworks | Navisworks .NET API |
| InfraWorks | Autodesk | Planned. Scripting runs only inside InfraWorks' own console | InfraWorks JS API |
| ReCap | Autodesk | Planned. No public desktop automation API | limited SDK |
| Forma, Autodesk Construction Cloud | Autodesk | Planned. Cloud services that need an Autodesk Platform Services app and user OAuth consent | APS REST APIs |
| Rhino / Grasshopper | McNeel | Planned | RhinoCommon |
| SketchUp | Trimble | Planned | Ruby API |
| Blender | Blender Foundation | Planned | bpy |
| Archicad | Graphisoft | Planned | JSON / Python API |
| FreeCAD | – | Planned | Python |
| Tekla Structures | Trimble | Planned | Tekla Open API |
| SolidWorks | Dassault | Planned | COM API |
| Photoshop | Adobe | Planned | UXP / COM scripting |
| Lumion, Twinmotion | Act-3D, Epic | Not automatable – no public automation API (LiveSync/Direct Link only) |

The catalogue lives in `src/ae_bridge/adapters/catalog.py`; `ae-bridge apps` prints the live view.

## Tools for the other applications (experimental)

Each application gets up to five MCP tools. They're generated from `src/ae_bridge/adapters/apps.py`:

| Tool | What it does |
|---|---|
| `<app>_info` | Application, version and the active document/scene |
| `<app>_query` | Read-only methods (list layers/objects/parameters/results…) |
| `<app>_command` | Changes (draw, create, transform, set parameter, calculate…). Blocked in read-only mode |
| `<app>_delete` | Two-step deletion with an approval code (AutoCAD, 3ds Max, Maya, Fusion) |
| `<app>_export` | AutoCAD: DWG/DXF. 3ds Max: FBX/OBJ/MAX/PNG. Maya: FBX/OBJ/MA/MB. Fusion: STEP/STL/F3D/IGES/SMT. Inventor: STEP/IGES/STL/PDF/DWG. Files go to the AE-Bridge output folder only |

Prefixes: `autocad_`, `max_`, `maya_`, `fusion_`, `inventor_`, `robot_`. To keep assistants' tool lists short, these tools appear only for applications installed on the computer. Set `AE_BRIDGE_TOOLS=all` to show every one.

**What has been verified:**
- The AutoCAD add-in compiles with 0 warnings against `AutoCAD.NET` 25.0.1.
- The shared Python bridge runtime passes real localhost protocol tests (token, errors, timeouts, main-thread queue).
- Every method the server can send exists in the matching bridge (automated check).
- Installers write only their own files, inside per-user folders, and never overwrite a file they didn't create.

**Not verified:** none of these applications is installed on the development machine. Each one moves to *Tested* only after a recorded live run, as Revit did.

## Revit tool coverage vs. requested features

| Feature | Tool(s) | State |
|---|---|---|
| Walls, compound layers, curtain walls | `revit_create_walls`, `revit_create_wall_type` | Tested (curtain = pass a curtain type; not in live test) |
| Floors, roofs, ceilings | `revit_create_floor/roof/ceiling` | Floor tested; roof fixed & retested; ceiling not in live test |
| Doors, windows | `revit_place_family` (auto host) | Tested |
| Columns, beams, foundations | `revit_place_family`, `revit_create_beam`, `revit_create_wall_foundation` | Implemented, not in live test |
| Rooms | `revit_create_room`, `revit_list_rooms` | Tested |
| Levels, grids | `revit_create_level`, `revit_create_grid`, batch | Tested |
| Families/types, furniture | `revit_list_types`, `revit_place_family` | Tested (doors/windows) |
| Materials | `revit_create_material`, `revit_list_materials` | Tested |
| Views, sections, 3D | `revit_create_view` | Tested |
| Sheets, schedules | `revit_create_sheet`, `revit_place_view_on_sheet`, `revit_create_schedule` | Tested |
| Parameters | `revit_set_parameter`, `revit_get_elements` | Tested |
| Quantity takeoff, audit | `revit_quantity_takeoff`, `revit_audit_model` | Tested |
| DWG / IFC / image export | `revit_export` | Tested |
| Stairs & railings | – | Planned (needs StairsEditScope) |
| MEP elements | `revit_place_family` for fixtures/equipment | Pipes/ducts not implemented |
| Shared parameters | – | Planned |
