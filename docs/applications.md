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
| Revit 2025 | Autodesk | Experimental (same net8 code) | same |
| Revit 2023 / 2024 | Autodesk | Planned (needs net48 build) | same |
| Dynamo | Autodesk | Planned | Through Revit bridge / .dyn files |
| AutoCAD (+ Architecture, MEP, Electrical) | Autodesk | Planned – Phase 2 | AutoCAD .NET API add-in / ActiveX |
| Civil 3D | Autodesk | Planned – Phase 2 | Civil 3D .NET API |
| 3ds Max | Autodesk | Planned – Phase 2 | pymxs (Python inside Max) |
| Navisworks | Autodesk | Planned – Phase 3 | Navisworks .NET API |
| Inventor | Autodesk | Planned – Phase 3 | Inventor COM API |
| Fusion | Autodesk | Planned – Phase 3 | Fusion Python add-in |
| Robot Structural Analysis | Autodesk | Planned – Phase 3 | Robot COM API |
| Advance Steel | Autodesk | Planned – Phase 3 | Advance Steel .NET API |
| Plant 3D | Autodesk | Planned – Phase 3 | Plant 3D .NET API |
| Maya | Autodesk | Planned | maya.cmds |
| InfraWorks | Autodesk | Planned | InfraWorks JS API |
| ReCap | Autodesk | Planned | limited SDK |
| Forma, Autodesk Construction Cloud | Autodesk | Planned (cloud, needs APS OAuth) | APS REST APIs |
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
