"""AE Bridge for Autodesk Maya (2023+; Python 3 + maya.cmds).

Loaded by the AE Bridge Maya module (``userSetup.py``). Requests run on Maya's main thread via
``maya.utils.executeInMainThreadWithResult``. Every change is one undo chunk (Ctrl+Z).

Status: EXPERIMENTAL - written against the documented maya.cmds API, not yet run in Maya.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import aebridge_host as H  # noqa: E402
import maya.cmds as cmds  # noqa: E402  (only exists inside Maya)
import maya.utils  # noqa: E402

APP = "maya"
VERSION = ""


def _scene_units() -> str:
    u = cmds.currentUnit(query=True, linear=True)  # mm, cm, m, in, ft, yd
    return u if u in ("mm", "cm", "m", "in", "ft") else "cm"


def _k(p: dict) -> float:
    return H.to_unit(1.0, p.get("units") or "m", _scene_units())


def _exists(name: str) -> str:
    if not cmds.objExists(name):
        raise H.BridgeError("not_found", f"No object named '{name}'")
    return name


def _describe(t: str, inv: float) -> dict:
    bb = cmds.exactWorldBoundingBox(t)
    pos = cmds.xform(t, query=True, worldSpace=True, translation=True)
    shapes = cmds.listRelatives(t, shapes=True, fullPath=False) or []
    sg = cmds.listConnections(shapes[0], type="shadingEngine") if shapes else None
    return {
        "name": t,
        "type": cmds.nodeType(shapes[0]) if shapes else cmds.nodeType(t),
        "position": [round(v * inv, 6) for v in pos],
        "bbox_min": [round(v * inv, 6) for v in bb[:3]],
        "bbox_max": [round(v * inv, 6) for v in bb[3:]],
        "shading_group": sg[0] if sg else None,
        "visible": bool(cmds.getAttr(t + ".visibility")),
    }


def _undoable(label: str, fn):
    cmds.undoInfo(openChunk=True, chunkName=label)
    try:
        return fn()
    finally:
        cmds.undoInfo(closeChunk=True)


def app_info(p):
    return {"product": "Maya", "version": VERSION, "build": cmds.about(version=True) + " " + cmds.about(cutIdentifier=True),
            "active_document": os.path.basename(cmds.file(query=True, sceneName=True)) or None, "scene_units": _scene_units()}


def scene_info(p):
    path = cmds.file(query=True, sceneName=True) or None
    return {
        "file": path,
        "saved": bool(path and os.path.exists(path)),
        "is_modified": bool(cmds.file(query=True, modified=True)),
        "transforms": len(cmds.ls(type="transform")),
        "meshes": len(cmds.ls(type="mesh")),
        "cameras": len(cmds.ls(type="camera")),
        "lights": len(cmds.ls(lights=True)),
        "scene_units": _scene_units(),
        "frame_range": [cmds.playbackOptions(query=True, minTime=True), cmds.playbackOptions(query=True, maxTime=True)],
    }


def objects_list(p):
    inv = 1.0 / _k(p)
    typ = p.get("type")
    limit = max(1, min(int(p.get("limit") or 500), 5000))
    transforms = []
    for shape in cmds.ls(type=typ or "geometryShape", long=False) or []:
        parent = (cmds.listRelatives(shape, parent=True) or [None])[0]
        if parent and parent not in transforms:
            transforms.append(parent)
    return {"total": len(transforms), "returned": min(limit, len(transforms)),
            "objects": [_describe(t, inv) for t in transforms[:limit]], "units": p.get("units") or "m"}


def objects_get(p):
    inv = 1.0 / _k(p)
    return {"objects": [_describe(n, inv) if cmds.objExists(n) else {"name": n, "error": "not found"} for n in H.need(p, "names")]}


def materials_list(p):
    mats = cmds.ls(materials=True) or []
    return {"materials": [{"name": m, "type": cmds.nodeType(m)} for m in mats]}


def selection_get(p):
    inv = 1.0 / _k(p)
    return {"objects": [_describe(t, inv) for t in cmds.ls(selection=True, type="transform") or []]}


_PRIMS = {
    "box": (lambda k, p: cmds.polyCube(width=p["width"] * k, depth=p["length"] * k, height=p["height"] * k), ("length", "width", "height")),
    "cylinder": (lambda k, p: cmds.polyCylinder(radius=p["radius"] * k, height=p["height"] * k, subdivisionsAxis=int(p.get("sides") or 24)), ("radius", "height")),
    "sphere": (lambda k, p: cmds.polySphere(radius=p["radius"] * k), ("radius",)),
    "plane": (lambda k, p: cmds.polyPlane(width=p["width"] * k, height=p["length"] * k), ("length", "width")),
    "cone": (lambda k, p: cmds.polyCone(radius=p["radius"] * k, height=p["height"] * k), ("radius", "height")),
    "torus": (lambda k, p: cmds.polyTorus(radius=p["radius"] * k, sectionRadius=float(p.get("section_radius") or p["radius"] / 4) * k), ("radius",)),
}


def object_create(p):
    kind = (p.get("kind") or "").lower()
    if kind not in _PRIMS:
        raise H.BridgeError("invalid_argument", f"kind must be one of {sorted(_PRIMS)}")
    make, required = _PRIMS[kind]
    for n in required:
        H.need(p, n)
    k = _k(p)

    def go():
        t = make(k, p)[0]
        if p.get("name"):
            t = cmds.rename(t, p["name"])
        pos = list(p.get("position") or [0, 0, 0]) + [0, 0]
        # Maya is Y-up: AE Bridge points are [x, y, z] with z up, like the other applications.
        cmds.xform(t, worldSpace=True, translation=(pos[0] * k, pos[2] * k, -pos[1] * k))
        if p.get("rotation"):
            r = list(p["rotation"]) + [0, 0]
            cmds.xform(t, rotation=(r[0], r[2], r[1]))
        return _describe(t, 1.0 / k)

    return _undoable("AE Bridge: create", go)


def objects_transform(p):
    names = [_exists(n) for n in H.need(p, "names")]
    k = _k(p)

    def go():
        for n in names:
            if p.get("move"):
                m = list(p["move"]) + [0, 0]
                cmds.move(m[0] * k, m[2] * k, -m[1] * k, n, relative=True, worldSpace=True)
            if p.get("rotate"):
                r = list(p["rotate"]) + [0, 0]
                cmds.rotate(r[0], r[2], r[1], n, relative=True)
            if p.get("scale"):
                s = p["scale"]
                s = [s, s, s] if isinstance(s, (int, float)) else s
                cmds.scale(s[0], s[2], s[1], n, relative=True)
        return {"changed": len(names)}

    return _undoable("AE Bridge: transform", go)


def material_assign(p):
    names = [_exists(n) for n in H.need(p, "names")]
    color = [c / 255.0 for c in (p.get("color") or [200, 200, 200])]
    mat_name = p.get("material") or "aeBridgeMaterial"

    def go():
        if cmds.objExists(mat_name):
            mat = mat_name
            sg = (cmds.listConnections(mat, type="shadingEngine") or [None])[0]
        else:
            mat = cmds.shadingNode("lambert", asShader=True, name=mat_name)
            cmds.setAttr(mat + ".color", *color, type="double3")
            sg = None
        if not sg:
            sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=mat + "SG")
            cmds.connectAttr(mat + ".outColor", sg + ".surfaceShader", force=True)
        cmds.sets(names, edit=True, forceElement=sg)
        return {"material": mat, "assigned": len(names)}

    return _undoable("AE Bridge: material", go)


def selection_set(p):
    names = [_exists(n) for n in (p.get("names") or [])]
    cmds.select(names, replace=True) if names else cmds.select(clear=True)
    return {"selected": len(names)}


def objects_delete(p):
    names = [_exists(n) for n in H.need(p, "names")]
    return _undoable("AE Bridge: delete", lambda: (cmds.delete(names), {"deleted": len(names)})[1])


def export(p):
    fmt = H.need(p, "format").lower()
    types = {"fbx": ("fbxmaya", "FBX export"), "obj": ("objExport", "OBJexport"), "ma": (None, "mayaAscii"), "mb": (None, "mayaBinary")}
    if fmt not in types:
        raise H.BridgeError("invalid_argument", "format must be fbx, obj, ma or mb")
    plugin, ftype = types[fmt]
    if plugin and not cmds.pluginInfo(plugin, query=True, loaded=True):
        cmds.loadPlugin(plugin, quiet=True)
    path = H.safe_output(H.need(p, "folder"), p.get("name") or "export", fmt)
    if p.get("selected_only"):
        cmds.file(str(path), exportSelected=True, type=ftype, force=False, preserveReferences=True)
    else:
        cmds.file(str(path), exportAll=True, type=ftype, force=False, preserveReferences=True)
    if not path.exists():
        raise H.BridgeError("export_failed", f"Maya did not write {path.name}")
    return {"file": str(path), "bytes": path.stat().st_size}


def undo(p):
    cmds.undo()
    return {"undone": True}


HANDLERS = {
    "app.info": app_info,
    "scene.info": scene_info,
    "objects.list": objects_list,
    "objects.get": objects_get,
    "materials.list": materials_list,
    "selection.get": selection_get,
    "object.create": object_create,
    "objects.transform": objects_transform,
    "material.assign": material_assign,
    "selection.set": selection_set,
    "objects.delete": objects_delete,
    "export": export,
    "undo": undo,
}

_HOST = None


def start():
    global VERSION, _HOST
    if _HOST is not None and _HOST.running:
        return _HOST.port
    VERSION = str(cmds.about(majorVersion=True))
    _HOST = H.BridgeHost(APP, VERSION, HANDLERS, run_on_main=maya.utils.executeInMainThreadWithResult, product="Maya")
    port = _HOST.start()
    print(f"AE Bridge MCP: Maya bridge listening on 127.0.0.1:{port}")
    return port


def stop():
    global _HOST
    if _HOST is not None:
        _HOST.stop()
        _HOST = None
