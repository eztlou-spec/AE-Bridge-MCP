"""Bridges for applications other than Revit.

Each ``AppBridge`` describes the commands one application bridge understands. The MCP server
generates five tools per application from this table (info / query / command / delete / export),
so adding a command means adding a line here and a handler in the bridge.

Transports:
* ``socket`` - an add-in/script inside the application listens on 127.0.0.1 (AutoCAD, 3ds Max, Maya, Fusion).
* ``com``    - the application's COM automation interface, used from this process (Inventor, Robot).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..core.protocol import BridgeClient, BridgeError, BridgeInfo, running_bridges
from ..security.token import get_token
from . import com_apps

UNITS_NOTE = "Lengths use 'units' (m default; cm, mm, ft, in)."


@dataclass(frozen=True)
class Delete:
    target_param: str          # name of the list parameter: "handles" or "names"
    preview_method: str
    delete_method: str


@dataclass(frozen=True)
class AppBridge:
    key: str
    prefix: str
    name: str
    transport: str
    covers: tuple[str, ...]
    info: tuple[str, ...]
    read: dict[str, str]
    write: dict[str, str]
    delete: Delete | None = None
    export_formats: tuple[str, ...] = ()
    export_method: dict[str, str] = field(default_factory=dict)  # format -> method (default "export")
    notes: str = ""

    def export_method_for(self, fmt: str) -> str:
        return self.export_method.get(fmt, "export")


BRIDGES: list[AppBridge] = [
    AppBridge(
        key="autocad", prefix="autocad", name="AutoCAD", transport="socket",
        covers=("autocad", "autocad_architecture", "autocad_mep", "autocad_electrical", "civil3d", "plant3d", "advance_steel"),
        info=("app.info", "document.info"),
        read={
            "documents.list": "{} - open drawings.",
            "document.info": "{document?} - units, extents, entity count, current layer.",
            "layers.list": "{} - layers with colour/on/frozen/locked.",
            "blocks.list": "{} - block definitions and reference counts.",
            "entities.query": "{type? (DXF name: LINE, LWPOLYLINE, CIRCLE, ARC, INSERT, MTEXT, TEXT, DIMENSION, HATCH...), layer?, limit?=500} - model-space entities with handle, bbox, length/area.",
            "entities.get": "{handles: [hex]} - details of specific entities.",
        },
        write={
            "layer.create": "{name, color? (ACI 1-255), make_current?}",
            "draw.line": "{start: [x,y(,z)], end, layer?, color?}",
            "draw.polyline": "{points: [[x,y],...], closed?, layer?, color?}",
            "draw.rectangle": "{corner: [x,y], width, height, layer?}",
            "draw.circle": "{center, radius, layer?}",
            "draw.arc": "{center, radius, start_angle (deg), end_angle (deg), layer?}",
            "draw.text": "{point, text, height?, rotation? (deg), layer?}",
            "draw.dimension": "{p1, p2, dim_line_point, layer?} - aligned dimension.",
            "block.insert": "{name, point, scale?, rotation? (deg), attributes? {TAG: value}, layer?}",
            "entities.move": "{handles, offset: [dx,dy(,dz)]}",
            "entities.set_layer": "{handles, layer}",
            "batch": "{operations: [{method, params}]} - several draw/layer steps; all kept or nothing kept.",
            "view.zoom_extents": "{}",
            "undo": "{} - undo one step (like typing U).",
        },
        delete=Delete("handles", "entities.get", "entities.delete"),
        export_formats=("dwg", "dxf"),
        export_method={"dwg": "export.dwg", "dxf": "export.dxf"},
        notes="One add-in for AutoCAD 2025/2026 and the AutoCAD-based products (Architecture, MEP, Electrical, "
              "Civil 3D, Plant 3D, Advance Steel). Vertical-specific objects (Civil 3D alignments, AEC walls...) "
              "are visible only as their DXF type; no vertical-specific commands yet.",
    ),
    AppBridge(
        key="3dsmax", prefix="max", name="3ds Max", transport="socket", covers=("3dsmax",),
        info=("app.info", "scene.info"),
        read={
            "scene.info": "{} - file, object counts, units, frame range.",
            "objects.list": "{class? (Box, Editable_Poly...), layer?, limit?} - objects with position and bbox.",
            "objects.get": "{names: [...]}",
            "materials.list": "{}",
            "layers.list": "{}",
            "selection.get": "{}",
        },
        write={
            "object.create": "{kind: box|cylinder|sphere|plane|cone|teapot, length?, width?, height?, radius?, position?, rotation? [deg x,y,z], name?, color? [r,g,b]}",
            "objects.transform": "{names, move? [dx,dy,dz], rotate? [deg x,y,z], scale? number|[sx,sy,sz]}",
            "material.assign": "{names, material? (name), color? [r,g,b]}",
            "selection.set": "{names}",
            "undo": "{}",
        },
        delete=Delete("names", "objects.get", "objects.delete"),
        export_formats=("fbx", "obj", "max", "png"),
        notes="Startup script for 3ds Max 2023+ (Python 3, pymxs). Every change is one undo step.",
    ),
    AppBridge(
        key="maya", prefix="maya", name="Maya", transport="socket", covers=("maya",),
        info=("app.info", "scene.info"),
        read={
            "scene.info": "{} - file, counts, units, frame range.",
            "objects.list": "{type? (mesh, nurbsSurface...), limit?} - transforms with position and bbox.",
            "objects.get": "{names}",
            "materials.list": "{}",
            "selection.get": "{}",
        },
        write={
            "object.create": "{kind: box|cylinder|sphere|plane|cone|torus, length?, width?, height?, radius?, position? [x,y,z] (z up), rotation?, name?}",
            "objects.transform": "{names, move? [dx,dy,dz] (z up), rotate?, scale?}",
            "material.assign": "{names, material? (name), color? [r,g,b] 0-255}",
            "selection.set": "{names}",
            "undo": "{}",
        },
        delete=Delete("names", "objects.get", "objects.delete"),
        export_formats=("fbx", "obj", "ma", "mb"),
        notes="Maya module for Maya 2023+ (maya.cmds). AE Bridge points are z-up; Maya's y-up is converted.",
    ),
    AppBridge(
        key="fusion", prefix="fusion", name="Fusion", transport="socket", covers=("fusion",),
        info=("app.info", "document.info"),
        read={
            "document.info": "{} - design type, units, components, bodies, parameters.",
            "bodies.list": "{limit?} - bodies with bbox, volume, area, material.",
            "parameters.list": "{include_model?} - user parameters (and model parameters).",
        },
        write={
            "parameter.set": "{name, expression ('120 mm'), create?, unit?, comment?} - change or add a parameter.",
            "box.create": "{length, width, height, position? [x,y,z], name?, operation? new|join|cut}",
            "cylinder.create": "{radius, height, position?, name?, operation?}",
            "profile.extrude": "{points: [[x,y],...] (closed outline), height, plane? xy|xz|yz, name?, operation?}",
            "bodies.move": "{names, offset: [dx,dy,dz]}",
        },
        delete=Delete("names", "bodies.list", "bodies.delete"),
        export_formats=("step", "stl", "f3d", "iges", "smt"),
        notes="Fusion add-in (runs on start-up). Changes appear in the timeline and can be undone with Ctrl+Z.",
    ),
    AppBridge(
        key="inventor", prefix="inventor", name="Inventor", transport="com", covers=("inventor",),
        info=("app.info", "document.info"),
        read={
            "documents.list": "{}",
            "document.info": "{document?} - type, iProperties, mass/volume/area, counts.",
            "parameters.list": "{document?}",
            "occurrences.list": "{document?} - assembly components.",
        },
        write={
            "parameter.set": "{name, expression ('120 mm'), create?, units?, document?} - then the model updates.",
            "iproperty.set": "{property: Part Number|Description|Title|Author|Comments|Project, value, document?}",
            "document.update": "{document?} - rebuild.",
        },
        export_formats=("step", "iges", "stl", "pdf", "dwg"),
        notes="Uses Inventor's COM API (no add-in). Inventor must be running.",
    ),
    AppBridge(
        key="robot", prefix="robot", name="Robot Structural Analysis", transport="com", covers=("robot",),
        info=("app.info", "project.info"),
        read={
            "project.info": "{} - counts of nodes, bars, load cases; results available.",
            "nodes.list": "{limit?}",
            "bars.list": "{limit?}",
            "cases.list": "{}",
            "results.nodes": "{nodes: [numbers], case} - displacements and reactions.",
        },
        write={
            "node.create": "{point: [x,y,z], number?, units?}",
            "bar.create": "{start_node, end_node, number?}",
            "calculate": "{} - run the structural calculation (may take a while).",
        },
        notes="Uses Robot's COM API (no add-in). Robot must be running with a project open.",
    ),
]

BY_KEY = {b.key: b for b in BRIDGES}
BY_CATALOG_KEY = {c: b for b in BRIDGES for c in b.covers}


# ------------------------------------------------------------------ runtime
def bridges(app: str) -> list[BridgeInfo]:
    return running_bridges(app)


def _pick(app: str, version: str | None) -> BridgeInfo:
    live = bridges(app)
    if version:
        live = [b for b in live if b.version == version]
    if not live:
        b = BY_KEY[app]
        raise BridgeError(f"{app}_not_connected",
                          f"{b.name} is not connected. Open {b.name} (with the AE Bridge add-in loaded). "
                          f"If it is not installed run: ae-bridge install {app}")
    return sorted(live, key=lambda x: x.file.stat().st_mtime)[-1]


def call(app: str, method: str, params: dict[str, Any] | None = None, timeout: float = 120.0,
         version: str | None = None) -> Any:
    spec = BY_KEY.get(app)
    if spec is None:
        raise BridgeError("unknown_app", f"Unknown application '{app}'")
    if spec.transport == "com":
        return com_apps.call(app, method, params or {}, timeout=timeout)
    b = _pick(app, version)
    token = get_token(create=False)
    if not token:
        raise BridgeError("no_token", "No AE Bridge token. Run: ae-bridge setup")
    return BridgeClient(b.port, token).call(method, params or {}, timeout=timeout)


def all_methods(spec: AppBridge) -> set[str]:
    m = set(spec.info) | set(spec.read) | set(spec.write)
    if spec.delete:
        m |= {spec.delete.preview_method, spec.delete.delete_method}
    if spec.export_formats:
        m |= {spec.export_method_for(f) for f in spec.export_formats}
    return m
