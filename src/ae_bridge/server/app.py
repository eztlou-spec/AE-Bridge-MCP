"""The AE Bridge MCP server: universal tools + Revit tools."""
from __future__ import annotations

import hashlib
import json
import shutil
import time
from pathlib import Path
from typing import Annotated, Any, Literal

import anyio
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from .. import __version__
from ..adapters import apps as other_apps
from ..adapters import revit
from ..adapters.catalog import APPS, BY_KEY
from ..core import paths
from ..core.protocol import BridgeError, running_bridges
from ..core.settings import Settings
from ..discovery.apps import detect_apps
from ..security import audit, policy

INSTRUCTIONS = """\
AE Bridge MCP connects you to design applications running on the user's computer.
Revit is tested. AutoCAD (and AutoCAD-based products), 3ds Max, Maya, Fusion, Inventor and Robot tools
(autocad_*, max_*, maya_*, fusion_*, inventor_*, robot_*) are EXPERIMENTAL: report their errors honestly.

Conventions:
* Lengths and coordinates use the `units` argument (default metres). Points are [x, y] or [x, y, z]
  in the project's internal coordinate system (origin = Revit project base/internal origin), z relative to the level.
* Call `revit_document_info` and `revit_list_levels` before creating geometry; reuse ids returned by tools.
* Use `revit_list_types` to find exact family/type names before placing doors, windows, furniture or columns.
* Prefer `revit_batch` for multi-step designs: all steps succeed or all are rolled back as one Undo step.
* Deleting needs explicit user approval: `revit_delete_elements` first returns a preview and an approval code.
  Show the preview to the user and only repeat the call with the code if the user agrees.
* Exports are written only inside the user's AE-Bridge output folder unless the user allowed another folder.
* The user may write in Arabic, English or Turkish; answer in their language. Tool arguments stay in English.
* Never claim a change was made unless the tool result confirms it.
"""

mcp = MCPServer(
    name="AE Bridge MCP",
    instructions=INSTRUCTIONS,
    version=__version__,
    website_url="https://ahmedeztlou.com",
)

READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
DESTRUCTIVE = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)

Units = Annotated[Literal["m", "cm", "mm", "ft", "in"], Field(description="Units of all lengths/coordinates in this call.")]
Point = Annotated[list[float], Field(min_length=2, max_length=3, description="[x, y] or [x, y, z]")]
Doc = Annotated[str | None, Field(description="Document title; omit for the active document.")]


def _out_dir(folder: str | None, sub: str) -> Path:
    try:
        return policy.resolve_output_path(_settings(), folder, sub)
    except policy.PermissionDenied as e:
        raise ToolError(str(e)) from None


def _settings() -> Settings:
    return Settings.load()


async def _revit(method: str, params: dict[str, Any], *, write: bool = False, tool: str = "", timeout: float | None = None) -> Any:
    s = _settings()
    clean = {k: v for k, v in params.items() if v is not None}
    try:
        if write:
            policy.require_write(s)
        result = await anyio.to_thread.run_sync(
            lambda: revit.call(method, clean, timeout=timeout or s.request_timeout)
        )
    except (BridgeError, policy.PermissionDenied) as e:
        audit.record(tool or method, "revit", clean, False, str(e))
        raise ToolError(str(e)) from None
    audit.record(tool or method, "revit", clean, True, policy.summarize(result))
    return result


# ======================================================================= universal

@mcp.tool(annotations=READ)
def apps_list() -> dict:
    """List design/engineering applications: installed on this PC, integration status, and live connections."""
    installed = {(a.spec.key, a.version): a for a in detect_apps()}
    live = running_bridges()
    rows = []
    for spec in APPS:
        versions = sorted(v for (k, v) in installed if k == spec.key)
        rows.append({
            "app": spec.key,
            "name": spec.name,
            "vendor": spec.vendor,
            "installed_versions": versions,
            "integration_status": spec.status,
            "connected": [b.label for b in live if b.app == spec.key],
            "api": spec.api,
            "notes": spec.notes,
        })
    rows.sort(key=lambda r: (not r["installed_versions"], r["integration_status"] == "planned", r["name"]))
    return {"apps": rows}


@mcp.tool(annotations=READ)
async def app_status(app: Annotated[str, Field(description="Application key, e.g. 'revit', 'autocad', '3dsmax', 'maya', 'fusion', 'inventor', 'robot'")] = "revit") -> dict:
    """Check whether an application is connected and responding right now."""
    spec = BY_KEY.get(app)
    if spec is None:
        raise ToolError(f"Unknown app '{app}'. Known: {', '.join(BY_KEY)}")
    bridge_key = "revit" if app == "revit" else getattr(other_apps.BY_CATALOG_KEY.get(app), "key", None)
    if spec.status == "planned" or bridge_key is None:
        return {"app": app, "connected": False, "integration_status": "planned",
                "message": f"No {spec.name} integration exists yet ({spec.api})."}
    out: dict[str, Any] = {"app": app, "bridge": bridge_key, "integration_status": spec.status, "instances": []}
    if bridge_key != "revit" and other_apps.BY_KEY[bridge_key].transport == "com":
        try:
            info = await anyio.to_thread.run_sync(lambda: other_apps.call(bridge_key, "app.info", {}, timeout=15))
            out["instances"].append({"responding": True, **info})
        except BridgeError as e:
            out["instances"].append({"responding": False, "error": str(e)})
        out["connected"] = out["instances"][0]["responding"]
        return out
    live = running_bridges(bridge_key)
    for b in live:
        entry: dict[str, Any] = {"version": b.version, "pid": b.pid, "port": b.port, "product": b.extra.get("product")}
        try:
            if bridge_key == "revit":
                info = await anyio.to_thread.run_sync(lambda: revit.call("app.info", {}, timeout=15, version=b.version))
            else:
                info = await anyio.to_thread.run_sync(lambda: other_apps.call(bridge_key, "app.info", {}, timeout=15, version=b.version))
            entry.update(responding=True, active_document=info.get("active_document"), build=info.get("build"))
        except BridgeError as e:
            entry.update(responding=False, error=str(e))
        out["instances"].append(entry)
    out["connected"] = any(i.get("responding") for i in out["instances"])
    if not live:
        out["message"] = f"{spec.name} is not running with the AE Bridge add-in."
    return out


@mcp.tool(annotations=READ)
def bridge_settings() -> dict:
    """Show AE Bridge security settings: permission mode, allowed output folders, log locations."""
    s = _settings()
    return {
        "version": __version__,
        "permission": s.permission,
        "default_units": s.default_units,
        "output_folders": [str(p) for p in policy.allowed_output_dirs(s)],
        "audit_log": str(paths.logs_dir() / "audit.jsonl"),
        "home": str(paths.home()),
    }


@mcp.tool(annotations=READ)
def audit_log(count: Annotated[int, Field(ge=1, le=200)] = 20) -> dict:
    """Return the most recent tool calls recorded in the AE Bridge audit log."""
    return {"entries": audit.tail(count)}


# ======================================================================= revit: read

@mcp.tool(annotations=READ)
async def revit_info() -> dict:
    """Revit version, build, active document and the list of bridge methods."""
    return await _revit("app.info", {}, tool="revit_info")


@mcp.tool(annotations=READ)
async def revit_documents() -> dict:
    """List documents open in Revit."""
    return await _revit("document.list", {}, tool="revit_documents")


@mcp.tool(annotations=READ)
async def revit_document_info(document: Doc = None) -> dict:
    """Details of the active (or named) document: path, units, levels, active view, element count."""
    return await _revit("document.info", {"document": document}, tool="revit_document_info")


@mcp.tool(annotations=READ)
async def revit_get_selection() -> dict:
    """Elements currently selected by the user in Revit."""
    return await _revit("selection.get", {}, tool="revit_get_selection")


@mcp.tool(annotations=READ)
async def revit_query_elements(
    category: Annotated[str | None, Field(description="e.g. Walls, Doors, Windows, Floors, Furniture, Rooms, StructuralColumns")] = None,
    level: Annotated[str | None, Field(description="Level name")] = None,
    name_contains: str | None = None,
    view_id: Annotated[int | None, Field(description="Only elements visible in this view")] = None,
    limit: Annotated[int, Field(ge=1, le=2000)] = 100,
    offset: Annotated[int, Field(ge=0)] = 0,
    units: Units = "m",
    document: Doc = None,
) -> dict:
    """Find model elements by category/level/name. Returns ids, types, levels and locations."""
    return await _revit("elements.query", locals(), tool="revit_query_elements")


@mcp.tool(annotations=READ)
async def revit_get_elements(
    ids: Annotated[list[int], Field(min_length=1, max_length=200)],
    include_type_parameters: bool = False,
    units: Units = "m",
    document: Doc = None,
) -> dict:
    """All parameters, location and bounding box of specific elements."""
    return await _revit("elements.get", locals(), tool="revit_get_elements")


@mcp.tool(annotations=READ)
async def revit_list_types(
    category: Annotated[str | None, Field(description="e.g. Walls, Doors, Windows, Furniture, Floors, StructuralColumns, TitleBlocks")] = None,
    limit: Annotated[int, Field(ge=1, le=2000)] = 300,
    document: Doc = None,
) -> dict:
    """Family/type names loaded in the project (needed before placing or creating elements)."""
    return await _revit("types.list", locals(), tool="revit_list_types")


@mcp.tool(annotations=READ)
async def revit_list_levels(units: Units = "m", document: Doc = None) -> dict:
    """Levels with elevations."""
    return await _revit("levels.list", locals(), tool="revit_list_levels")


@mcp.tool(annotations=READ)
async def revit_list_views(
    view_type: Annotated[str | None, Field(description="FloorPlan, CeilingPlan, Section, Elevation, ThreeD, DrawingSheet, Schedule...")] = None,
    document: Doc = None,
) -> dict:
    """Views and sheets in the project."""
    return await _revit("views.list", locals(), tool="revit_list_views")


@mcp.tool(annotations=READ)
async def revit_list_rooms(document: Doc = None) -> dict:
    """Rooms with number, name, level, area and placement state."""
    return await _revit("rooms.list", locals(), tool="revit_list_rooms")


@mcp.tool(annotations=READ)
async def revit_list_materials(name_contains: str | None = None, document: Doc = None) -> dict:
    """Materials defined in the project."""
    return await _revit("materials.list", locals(), tool="revit_list_materials")


@mcp.tool(annotations=READ)
async def revit_quantity_takeoff(
    categories: Annotated[list[str] | None, Field(description="Categories to measure; default: main building categories")] = None,
    units: Annotated[Literal["m", "ft"], Field(description="m -> m/m2/m3, ft -> ft/ft2/ft3")] = "m",
    document: Doc = None,
) -> dict:
    """BIM quantity takeoff grouped by category and type: count, length, area, volume."""
    return await _revit("quantities.takeoff", locals(), tool="revit_quantity_takeoff")


@mcp.tool(annotations=READ)
async def revit_audit_model(document: Doc = None) -> dict:
    """Model quality audit: warnings, room problems, in-place families, CAD imports, views off sheets, purgeable items."""
    return await _revit("model.audit", locals(), tool="revit_audit_model", timeout=600)


# ======================================================================= revit: create / modify

@mcp.tool(annotations=WRITE)
async def revit_new_project(
    name: Annotated[str | None, Field(description="File name without extension")] = None,
    template: Annotated[str | None, Field(description="'default' (Revit's default template), 'none', or a .rte path")] = "default",
    unit_system: Literal["metric", "imperial"] = "metric",
) -> dict:
    """Create a NEW Revit project file in the AE-Bridge output folder and make it active. Never overwrites files."""
    folder = _out_dir(None, "projects")
    return await _revit("document.new", {"name": name, "template": template, "unit_system": unit_system, "folder": str(folder)},
                        write=True, tool="revit_new_project", timeout=300)


@mcp.tool(annotations=WRITE)
async def revit_select(ids: list[int], zoom: bool = True) -> dict:
    """Select (and optionally zoom to) elements in the Revit UI."""
    return await _revit("selection.set", locals(), write=True, tool="revit_select")


@mcp.tool(annotations=WRITE)
async def revit_create_level(elevation: float, name: str | None = None, create_plan: bool = True, units: Units = "m", document: Doc = None) -> dict:
    """Create a level (and its floor plan view)."""
    return await _revit("level.create", locals(), write=True, tool="revit_create_level")


@mcp.tool(annotations=WRITE)
async def revit_create_grid(start: Point, end: Point, name: str | None = None, units: Units = "m", document: Doc = None) -> dict:
    """Create a straight grid line."""
    return await _revit("grid.create", locals(), write=True, tool="revit_create_grid")


@mcp.tool(annotations=WRITE)
async def revit_create_walls(
    points: Annotated[list[Point], Field(min_length=2, description="Wall centreline polyline")],
    closed: Annotated[bool, Field(description="Close the loop (last point back to first)")] = False,
    level: str | None = None,
    type: Annotated[str | None, Field(description="Wall type name, e.g. 'Generic - 200mm' or a curtain wall type")] = None,
    height: float | None = None,
    base_offset: float | None = None,
    structural: bool = False,
    units: Units = "m",
    document: Doc = None,
) -> dict:
    """Create walls along a polyline (use closed=true for a room/building outline). Curtain walls: pass a curtain wall type."""
    return await _revit("wall.create", locals(), write=True, tool="revit_create_walls")


@mcp.tool(annotations=WRITE)
async def revit_create_wall_type(
    name: str,
    layers: Annotated[list[dict], Field(description="Exterior to interior: [{'function': 'finish1|substrate|insulation|structure|membrane|finish2', 'thickness': 0.02, 'material': 'Plaster'}]")],
    base_type: str | None = None,
    units: Units = "m",
    document: Doc = None,
) -> dict:
    """Create a basic wall type with explicit compound layers. Missing materials are created."""
    return await _revit("wall_type.create", locals(), write=True, tool="revit_create_wall_type")


@mcp.tool(annotations=WRITE)
async def revit_create_floor(
    points: Annotated[list[Point], Field(min_length=3, description="Closed boundary (do not repeat first point)")],
    level: str | None = None, type: str | None = None, offset: float | None = None,
    units: Units = "m", document: Doc = None,
) -> dict:
    """Create a floor slab from a boundary polygon."""
    return await _revit("floor.create", locals(), write=True, tool="revit_create_floor")


@mcp.tool(annotations=WRITE)
async def revit_create_ceiling(
    points: Annotated[list[Point], Field(min_length=3)],
    level: str | None = None, type: str | None = None,
    height: Annotated[float | None, Field(description="Height above level")] = None,
    units: Units = "m", document: Doc = None,
) -> dict:
    """Create a ceiling from a boundary polygon."""
    return await _revit("ceiling.create", locals(), write=True, tool="revit_create_ceiling")


@mcp.tool(annotations=WRITE)
async def revit_create_roof(
    points: Annotated[list[Point], Field(min_length=3, description="Footprint polygon")],
    level: Annotated[str | None, Field(description="Level the roof sits on (usually the top level)")] = None,
    type: str | None = None,
    slope_deg: Annotated[float, Field(ge=0, le=75, description="0 = flat; >0 = every edge slopes (hip roof)")] = 0,
    base_offset: float | None = None,
    units: Units = "m", document: Doc = None,
) -> dict:
    """Create a footprint roof (flat or hipped)."""
    return await _revit("roof.create", locals(), write=True, tool="revit_create_roof")


@mcp.tool(annotations=WRITE)
async def revit_place_family(
    point: Point,
    type: Annotated[str | None, Field(description="'Family : Type' or type name or id (see revit_list_types)")] = None,
    category: Annotated[str | None, Field(description="Doors, Windows, Furniture, Columns, StructuralColumns, PlumbingFixtures, LightingFixtures, ...")] = None,
    level: str | None = None,
    top_level: Annotated[str | None, Field(description="Columns only")] = None,
    rotation_deg: float = 0,
    host_id: Annotated[int | None, Field(description="Host wall for doors/windows; found automatically when omitted")] = None,
    sill_height: Annotated[float | None, Field(description="Windows only")] = None,
    flip_facing: bool = False, flip_hand: bool = False,
    units: Units = "m", document: Doc = None,
) -> dict:
    """Place a family instance: doors/windows (auto-hosted in the nearest wall), furniture, columns, fixtures, equipment."""
    return await _revit("family.place", locals(), write=True, tool="revit_place_family")


@mcp.tool(annotations=WRITE)
async def revit_create_beam(start: Point, end: Point, type: str | None = None, level: str | None = None,
                            units: Units = "m", document: Doc = None) -> dict:
    """Create a structural framing beam between two points (z relative to the level)."""
    return await _revit("beam.create", locals(), write=True, tool="revit_create_beam")


@mcp.tool(annotations=WRITE)
async def revit_create_wall_foundation(wall_ids: list[int], type: str | None = None, document: Doc = None) -> dict:
    """Create strip (wall) foundations under walls."""
    return await _revit("foundation.wall", locals(), write=True, tool="revit_create_wall_foundation")


@mcp.tool(annotations=WRITE)
async def revit_create_room(point: Point, name: str | None = None, number: str | None = None, level: str | None = None,
                            units: Units = "m", document: Doc = None) -> dict:
    """Place a room at a point inside an enclosed area and set its name/number."""
    return await _revit("room.create", locals(), write=True, tool="revit_create_room")


@mcp.tool(annotations=WRITE)
async def revit_set_parameter(
    ids: list[int], name: Annotated[str, Field(description="Parameter name as shown in Revit, or a BuiltInParameter name")],
    value: Annotated[str | float | int | bool, Field(description="Numbers use `units` for lengths; strings like '3000 mm' use Revit's parser")],
    target: Literal["instance", "type"] = "instance",
    units: Units = "m", document: Doc = None,
) -> dict:
    """Set an instance or type parameter (comments, marks, heights, offsets, materials by id, etc.)."""
    return await _revit("parameter.set", locals(), write=True, tool="revit_set_parameter")


@mcp.tool(annotations=WRITE)
async def revit_create_material(name: str, color: Annotated[list[int] | None, Field(min_length=3, max_length=3, description="[r,g,b] 0-255")] = None,
                                transparency: Annotated[int | None, Field(ge=0, le=100)] = None,
                                material_class: str | None = None, document: Doc = None) -> dict:
    """Create a material (or update colour of an existing one with the same name)."""
    return await _revit("material.create", locals(), write=True, tool="revit_create_material")


@mcp.tool(annotations=WRITE)
async def revit_move_elements(ids: list[int], vector: Point, copy: bool = False, units: Units = "m", document: Doc = None) -> dict:
    """Move (or copy) elements by a translation vector."""
    return await _revit("elements.move", locals(), write=True, tool="revit_move_elements")


@mcp.tool(annotations=WRITE)
async def revit_create_view(
    kind: Literal["floor_plan", "ceiling_plan", "section", "3d"],
    name: str | None = None,
    level: Annotated[str | None, Field(description="Plans only")] = None,
    start: Annotated[Point | None, Field(description="Sections: cut line start")] = None,
    end: Annotated[Point | None, Field(description="Sections: cut line end")] = None,
    height: float | None = None, depth: float | None = None,
    units: Units = "m", document: Doc = None,
) -> dict:
    """Create a floor/ceiling plan, a section (looking to the left of start->end), or a 3D view."""
    p = locals().copy()
    method = {"floor_plan": "view.create_plan", "ceiling_plan": "view.create_plan", "section": "view.create_section", "3d": "view.create_3d"}[kind]
    p["kind"] = "ceiling" if kind == "ceiling_plan" else "floor"
    return await _revit(method, p, write=True, tool="revit_create_view")


@mcp.tool(annotations=WRITE)
async def revit_create_sheet(number: str | None = None, name: str | None = None,
                             titleblock: str | None = None, document: Doc = None) -> dict:
    """Create a sheet (first loaded title block unless one is named)."""
    return await _revit("sheet.create", locals(), write=True, tool="revit_create_sheet")


@mcp.tool(annotations=WRITE)
async def revit_place_view_on_sheet(sheet_id: int, view_id: int,
                                    point: Annotated[Point | None, Field(description="Position on the sheet")] = None,
                                    units: Units = "m", document: Doc = None) -> dict:
    """Place a view or schedule on a sheet."""
    return await _revit("sheet.add_view", locals(), write=True, tool="revit_place_view_on_sheet")


@mcp.tool(annotations=WRITE)
async def revit_create_schedule(category: str, fields: list[str] | None = None, name: str | None = None, document: Doc = None) -> dict:
    """Create a schedule for a category with the given fields (e.g. ['Family and Type', 'Count', 'Area'])."""
    return await _revit("schedule.create", locals(), write=True, tool="revit_create_schedule")


@mcp.tool(annotations=WRITE)
async def revit_create_stairs(
    start: Annotated[Point, Field(description="Start of the run (bottom step), on base_level")],
    base_level: str, top_level: str,
    direction: Annotated[Point | None, Field(description="Climbing direction [dx, dy]; default [1, 0]")] = None,
    width: Annotated[float | None, Field(description="Run width; default 1.2 m")] = None,
    railings: bool = True, type: str | None = None, railing_type: str | None = None,
    units: Units = "m", document: Doc = None,
) -> dict:
    """Create a straight stair between two levels (riser count from the stair type rules) and add railings on both sides."""
    return await _revit("stairs.create", locals(), write=True, tool="revit_create_stairs")


@mcp.tool(annotations=WRITE)
async def revit_create_railing(points: Annotated[list[Point], Field(min_length=2)], level: str | None = None,
                               type: str | None = None, units: Units = "m", document: Doc = None) -> dict:
    """Create a free-standing railing along a path (balconies, terraces)."""
    return await _revit("railing.create", locals(), write=True, tool="revit_create_railing")


@mcp.tool(annotations=WRITE)
async def revit_create_opening(
    kind: Literal["wall", "floor", "shaft"],
    host_id: Annotated[int | None, Field(description="wall: the wall; floor: a floor, roof or ceiling")] = None,
    distance: Annotated[float | None, Field(description="wall: distance from the wall start to the opening edge")] = None,
    width: float | None = None, height: float | None = None, sill_height: float | None = None,
    points: Annotated[list[Point] | None, Field(description="floor/shaft: closed outline")] = None,
    base_level: str | None = None, top_level: str | None = None,
    units: Units = "m", document: Doc = None,
) -> dict:
    """Cut an opening: a rectangular hole in a wall, a hole in a floor/roof/ceiling, or a vertical shaft between levels."""
    return await _revit("opening.create", locals(), write=True, tool="revit_create_opening")


@mcp.tool(annotations=WRITE)
async def revit_tag(
    target: Literal["rooms", "elements"] = "rooms",
    ids: Annotated[list[int] | None, Field(description="elements: ids to tag (doors, windows, walls...)")] = None,
    view_id: int | None = None, level: str | None = None, leader: bool = False, document: Doc = None,
) -> dict:
    """Add tags in a plan view: all untagged rooms, or specific elements (uses the loaded tag family of each category)."""
    return await _revit("tag.create", locals(), write=True, tool="revit_tag")


@mcp.tool(annotations=WRITE)
async def revit_create_dimension(
    ids: Annotated[list[int], Field(min_length=2, description="Grids, levels (in a section/elevation) or parallel walls")],
    point: Annotated[Point, Field(description="A point the dimension line passes through")],
    view_id: int | None = None, wall_face: Literal["exterior", "interior"] = "exterior",
    units: Units = "m", document: Doc = None,
) -> dict:
    """Create a linear dimension string between grids, levels or walls; returns the measured values."""
    return await _revit("dimension.create", locals(), write=True, tool="revit_create_dimension")


@mcp.tool(annotations=WRITE)
async def revit_create_pipe(start: Point, end: Point, level: str | None = None, diameter: float | None = None,
                            system_type: str | None = None, type: str | None = None,
                            units: Units = "m", document: Doc = None) -> dict:
    """Create a pipe between two points (z relative to the level). Needs pipe and piping-system types in the project (MEP/plumbing template)."""
    return await _revit("pipe.create", locals(), write=True, tool="revit_create_pipe")


@mcp.tool(annotations=WRITE)
async def revit_create_duct(start: Point, end: Point, level: str | None = None,
                            width: float | None = None, height: float | None = None, diameter: float | None = None,
                            system_type: str | None = None, type: str | None = None,
                            units: Units = "m", document: Doc = None) -> dict:
    """Create a duct between two points (z relative to the level). Needs duct and mechanical-system types (MEP template)."""
    return await _revit("duct.create", locals(), write=True, tool="revit_create_duct")


_BATCHABLE = {
    "level.create", "grid.create", "wall.create", "wall_type.create", "floor.create", "ceiling.create", "roof.create",
    "family.place", "beam.create", "foundation.wall", "room.create", "parameter.set", "material.create",
    "elements.move", "view.create_plan", "view.create_section", "view.create_3d", "sheet.create", "sheet.add_view",
    "schedule.create", "selection.set", "railing.create", "opening.create", "tag.create", "dimension.create",
    "pipe.create", "duct.create",
}


@mcp.tool(annotations=WRITE)
async def revit_batch(
    operations: Annotated[list[dict], Field(description=(
        "[{'method': 'wall.create', 'params': {...}}, ...]. Methods: " + ", ".join(sorted(_BATCHABLE)) +
        ". Params are the same as the matching revit_* tool."))],
    name: str = "AI design step",
    units: Units = "m",
    document: Doc = None,
) -> dict:
    """Run several creation steps atomically: all succeed (one Undo step) or everything is rolled back."""
    bad = [op.get("method") for op in operations if op.get("method") not in _BATCHABLE]
    if bad:
        raise ToolError(f"Not allowed in a batch: {bad}. Allowed: {sorted(_BATCHABLE)}")
    return await _revit("batch", locals(), write=True, tool="revit_batch", timeout=900)


@mcp.tool(annotations=WRITE)
async def revit_undo() -> dict:
    """Undo the last change in Revit (same as Ctrl+Z, one step)."""
    return await _revit("undo", {}, write=True, tool="revit_undo")


@mcp.tool(annotations=DESTRUCTIVE)
async def revit_delete_elements(
    ids: Annotated[list[int], Field(min_length=1, max_length=5000)],
    approval_code: Annotated[str | None, Field(description="Leave empty on the first call. Only fill after the USER approved the preview.")] = None,
    document: Doc = None,
) -> dict:
    """Delete elements. Two steps: the first call returns a preview and an approval code; call again with the code only after the user confirms."""
    fingerprint = hashlib.sha256(json.dumps([sorted(ids), document]).encode()).hexdigest()
    if not policy.consume_approval(approval_code, "revit.delete", fingerprint):
        try:
            policy.require_write(_settings())
        except policy.PermissionDenied as e:
            raise ToolError(str(e)) from None
        preview = await _revit("elements.get", {"ids": ids[:50], "document": document}, tool="revit_delete_elements(preview)")
        code = policy.request_approval("revit.delete", fingerprint)
        summary = [{k: e.get(k) for k in ("id", "category", "family", "type", "level", "error")} for e in preview.get("elements", [])]
        return {
            "status": "approval_required",
            "message": f"About to delete {len(ids)} element(s) (dependent elements such as hosted doors are deleted too). "
                       "Ask the user to confirm. If they agree, call again with approval_code.",
            "approval_code": code,
            "expires_in_seconds": int(policy.APPROVAL_TTL),
            "preview": summary,
        }
    return await _revit("elements.delete", {"ids": ids, "document": document}, write=True, tool="revit_delete_elements")


# ======================================================================= revit: export / backup

@mcp.tool(annotations=WRITE)
async def revit_export(
    format: Literal["dwg", "ifc", "png"],
    view_ids: Annotated[list[int] | None, Field(description="DWG/PNG: views or sheets; default = active view")] = None,
    name: str | None = None,
    folder: Annotated[str | None, Field(description="Must be inside an allowed output folder; default AE-Bridge/<format>")] = None,
    ifc_version: Literal["IFC4", "IFC2x3"] = "IFC4",
    pixel_size: Annotated[int, Field(ge=256, le=8000)] = 1600,
    document: Doc = None,
) -> dict:
    """Export DWG (views/sheets), IFC (whole model) or PNG image (screenshot of views). Files never overwrite the model."""
    out = _out_dir(folder, {"png": "images"}.get(format, format))
    method = {"dwg": "export.dwg", "ifc": "export.ifc", "png": "export.image"}[format]
    if name and any(p.name.lower().startswith(name.lower()) for p in out.iterdir()):
        name = f"{name}-{time.strftime('%Y%m%d-%H%M%S')}"  # Revit overwrites silently; never let it
    if not name:
        name = f"{format}-{time.strftime('%Y%m%d-%H%M%S')}"
    params = {"view_ids": view_ids, "name": name, "folder": str(out), "version": ifc_version, "pixel_size": pixel_size, "document": document}
    return await _revit(method, params, tool="revit_export", timeout=1800)


@mcp.tool(annotations=READ)
async def revit_backup_document(document: Doc = None) -> dict:
    """Copy the document's last-saved file to the AE-Bridge backups folder (the open model is not changed)."""
    info = await _revit("document.info", {"document": document}, tool="revit_backup_document")
    src = Path(info.get("path") or "")
    if not info.get("saved") or not src.exists():
        raise ToolError("The document has never been saved, so there is no file to back up. Ask the user to save it first.")
    dst_dir = _out_dir(None, "backups")
    dst = dst_dir / f"{src.stem}-{time.strftime('%Y%m%d-%H%M%S')}{src.suffix}"
    await anyio.to_thread.run_sync(lambda: shutil.copy2(src, dst))
    note = "Unsaved changes in Revit are NOT in this backup." if info.get("is_modified") else ""
    return {"backup": str(dst), "source": str(src), "note": note}


# ======================================================================= other applications
from .app_tools import register_all as _register_other_apps  # noqa: E402

OTHER_APP_TOOLS = _register_other_apps(mcp)
