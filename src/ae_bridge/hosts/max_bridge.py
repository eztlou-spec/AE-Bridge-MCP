"""AE Bridge for Autodesk 3ds Max (2023+; Python 3 + pymxs).

Started by ``aebridge_startup.ms`` in the user's startup scripts folder. Requests are run on
3ds Max's main thread through a Qt timer. Every change is wrapped in an undo record, so the
user can press Ctrl+Z.

Status: EXPERIMENTAL - written against the documented pymxs API, not yet run in 3ds Max.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import aebridge_host as H  # noqa: E402
from pymxs import runtime as rt  # noqa: E402  (only exists inside 3ds Max)
import pymxs  # noqa: E402

APP = "3dsmax"


# ------------------------------------------------------------------ helpers
def _scene_units() -> str:
    u = str(rt.units.SystemType).lower()  # #meters, #centimeters, #millimeters, #feet, #inches ...
    return {"meters": "m", "centimeters": "cm", "millimeters": "mm", "feet": "ft", "inches": "in"}.get(u.strip("#"), "in")


def _k(p: dict) -> float:
    """Factor from the caller's units to 3ds Max system units."""
    return H.to_unit(1.0, p.get("units") or "m", _scene_units())


def _p3(v, k: float):
    v = list(v) + [0.0] * (3 - len(v))
    return rt.Point3(v[0] * k, v[1] * k, v[2] * k)


def _obj(name: str):
    o = rt.getNodeByName(name)
    if o is None:
        raise H.BridgeError("not_found", f"No object named '{name}'")
    return o


def _describe(o, inv: float) -> dict:
    bb_min, bb_max = o.min, o.max
    return {
        "name": str(o.name),
        "class": str(rt.classOf(o)),
        "layer": str(o.layer.name) if o.layer else None,
        "position": [round(o.position.x * inv, 6), round(o.position.y * inv, 6), round(o.position.z * inv, 6)],
        "bbox_min": [round(bb_min.x * inv, 6), round(bb_min.y * inv, 6), round(bb_min.z * inv, 6)],
        "bbox_max": [round(bb_max.x * inv, 6), round(bb_max.y * inv, 6), round(bb_max.z * inv, 6)],
        "material": str(o.material.name) if o.material else None,
        "hidden": bool(o.isHidden),
    }


def _undoable(label: str, fn):
    with pymxs.undo(True, label):
        result = fn()
    rt.redrawViews()
    return result


# ------------------------------------------------------------------ handlers
def app_info(p):
    return {
        "product": "3ds Max",
        "version": VERSION,
        "build": str(rt.maxVersion()),
        "active_document": str(rt.maxFileName) or None,
        "scene_units": _scene_units(),
    }


def scene_info(p):
    path = os.path.join(str(rt.maxFilePath), str(rt.maxFileName)) if str(rt.maxFileName) else None
    return {
        "file": path,
        "saved": bool(path and os.path.exists(path)),
        "is_modified": bool(rt.getSaveRequired()),
        "objects": len(rt.objects),
        "geometry": len(rt.geometry),
        "lights": len(rt.lights),
        "cameras": len(rt.cameras),
        "layers": rt.LayerManager.count,
        "scene_units": _scene_units(),
        "frame_range": [int(rt.animationRange.start.frame), int(rt.animationRange.end.frame)],
    }


def objects_list(p):
    inv = 1.0 / _k(p)
    cls = (p.get("class") or "").lower()
    layer = p.get("layer")
    limit = max(1, min(int(p.get("limit") or 500), 5000))
    rows = []
    total = 0
    for o in rt.objects:
        if cls and str(rt.classOf(o)).lower() != cls:
            continue
        if layer and (not o.layer or str(o.layer.name) != layer):
            continue
        total += 1
        if len(rows) < limit:
            rows.append(_describe(o, inv))
    return {"total": total, "returned": len(rows), "objects": rows, "units": p.get("units") or "m"}


def objects_get(p):
    inv = 1.0 / _k(p)
    out = []
    for n in H.need(p, "names"):
        o = rt.getNodeByName(n)
        out.append(_describe(o, inv) if o is not None else {"name": n, "error": "not found"})
    return {"objects": out}


def materials_list(p):
    return {"materials": [{"name": str(m.name), "class": str(rt.classOf(m))} for m in rt.sceneMaterials]}


def layers_list(p):
    rows = []
    for i in range(rt.LayerManager.count):
        lay = rt.LayerManager.getLayer(i)
        rows.append({"name": str(lay.name), "on": bool(lay.on), "current": bool(lay.current)})
    return {"layers": rows}


_PRIMS = {
    "box": lambda k, p: rt.Box(length=p["length"] * k, width=p["width"] * k, height=p["height"] * k),
    "cylinder": lambda k, p: rt.Cylinder(radius=p["radius"] * k, height=p["height"] * k, sides=int(p.get("sides") or 24)),
    "sphere": lambda k, p: rt.Sphere(radius=p["radius"] * k, segments=int(p.get("segments") or 32)),
    "plane": lambda k, p: rt.Plane(length=p["length"] * k, width=p["width"] * k),
    "cone": lambda k, p: rt.Cone(radius1=p["radius"] * k, radius2=float(p.get("radius2") or 0) * k, height=p["height"] * k),
    "teapot": lambda k, p: rt.Teapot(radius=p["radius"] * k),
}
_PRIM_PARAMS = {"box": ("length", "width", "height"), "cylinder": ("radius", "height"), "sphere": ("radius",),
                "plane": ("length", "width"), "cone": ("radius", "height"), "teapot": ("radius",)}


def object_create(p):
    kind = (p.get("kind") or "").lower()
    if kind not in _PRIMS:
        raise H.BridgeError("invalid_argument", f"kind must be one of {sorted(_PRIMS)}")
    for n in _PRIM_PARAMS[kind]:
        H.need(p, n)
    k = _k(p)

    def make():
        o = _PRIMS[kind](k, p)
        o.position = _p3(p.get("position") or [0, 0, 0], k)
        if p.get("name"):
            o.name = p["name"]
        if p.get("rotation"):
            r = p["rotation"]
            o.rotation = rt.EulerAngles(r[0], r[1], r[2] if len(r) > 2 else 0)
        if p.get("color"):
            c = p["color"]
            o.wirecolor = rt.Color(c[0], c[1], c[2])
        return _describe(o, 1.0 / k)

    return _undoable("AE Bridge: create", make)


def objects_transform(p):
    names = H.need(p, "names")
    k = _k(p)
    objs = [_obj(n) for n in names]

    def go():
        for o in objs:
            if p.get("move"):
                rt.move(o, _p3(p["move"], k))
            if p.get("rotate"):
                r = p["rotate"]
                rt.rotate(o, rt.EulerAngles(r[0], r[1], r[2] if len(r) > 2 else 0))
            if p.get("scale"):
                s = p["scale"]
                s = [s, s, s] if isinstance(s, (int, float)) else s
                rt.scale(o, rt.Point3(*s))
        return {"changed": len(objs)}

    return _undoable("AE Bridge: transform", go)


def material_assign(p):
    names = H.need(p, "names")
    color = p.get("color") or [200, 200, 200]
    mat_name = p.get("material") or "AE Bridge material"
    objs = [_obj(n) for n in names]

    def go():
        mat = next((m for m in rt.sceneMaterials if str(m.name) == mat_name), None)
        if mat is None:
            mat = rt.PhysicalMaterial(name=mat_name) if hasattr(rt, "PhysicalMaterial") else rt.StandardMaterial(name=mat_name)
            try:
                mat.base_color = rt.Color(*color)
            except Exception:  # noqa: BLE001 - StandardMaterial
                mat.diffuse = rt.Color(*color)
        for o in objs:
            o.material = mat
        return {"material": str(mat.name), "assigned": len(objs)}

    return _undoable("AE Bridge: material", go)


def objects_delete(p):
    objs = [_obj(n) for n in H.need(p, "names")]
    return _undoable("AE Bridge: delete", lambda: (rt.delete(objs), {"deleted": len(objs)})[1])


def selection_set(p):
    objs = [_obj(n) for n in (p.get("names") or [])]
    rt.clearSelection()
    if objs:
        rt.select(objs)
    rt.redrawViews()
    return {"selected": len(objs)}


def selection_get(p):
    inv = 1.0 / _k(p)
    return {"objects": [_describe(o, inv) for o in rt.selection]}


def export(p):
    fmt = (H.need(p, "format")).lower()
    if fmt not in ("fbx", "obj", "max", "png"):
        raise H.BridgeError("invalid_argument", "format must be fbx, obj, max (copy of the scene) or png (viewport)")
    path = H.safe_output(H.need(p, "folder"), p.get("name") or "export", fmt)
    if fmt == "max":
        rt.saveMaxFile(str(path), useNewFile=False, quiet=True)  # saves a copy; current file name is kept
    elif fmt == "png":
        img = rt.gw.getViewportDib()
        img.filename = str(path)
        rt.save(img)
        rt.close(img)
    else:
        sel = bool(p.get("selected_only"))
        rt.exportFile(str(path), rt.Name("noPrompt"), selectedOnly=sel)
    if not path.exists():
        raise H.BridgeError("export_failed", f"3ds Max did not write {path.name} (is the {fmt.upper()} exporter installed?)")
    return {"file": str(path), "bytes": path.stat().st_size}


def undo(p):
    rt.execute("max undo")
    return {"requested": "undo (one step)"}


HANDLERS = {
    "app.info": app_info,
    "scene.info": scene_info,
    "objects.list": objects_list,
    "objects.get": objects_get,
    "materials.list": materials_list,
    "layers.list": layers_list,
    "selection.get": selection_get,
    "object.create": object_create,
    "objects.transform": objects_transform,
    "material.assign": material_assign,
    "selection.set": selection_set,
    "objects.delete": objects_delete,
    "export": export,
    "undo": undo,
}

VERSION = ""


# ------------------------------------------------------------------ start-up
def _qt():
    try:
        from PySide6 import QtCore  # 3ds Max 2025+
    except ImportError:
        from PySide2 import QtCore  # 3ds Max 2023-2024
    return QtCore


def start():
    global VERSION, _HOST, _TIMER
    if globals().get("_HOST") is not None and _HOST.running:
        return _HOST.port
    year = 1998 + int(rt.maxVersion()[0] // 1000)  # 27000 -> 2025
    VERSION = str(year)
    queue = H.MainThreadQueue()
    QtCore = _qt()
    _TIMER = QtCore.QTimer()
    _TIMER.setInterval(50)
    _TIMER.timeout.connect(queue.drain)
    _TIMER.start()
    _HOST = H.BridgeHost(APP, VERSION, HANDLERS, run_on_main=queue.run, product="3ds Max")
    port = _HOST.start()
    print(f"AE Bridge MCP: 3ds Max bridge listening on 127.0.0.1:{port}")
    rt.callbacks.addScript(rt.Name("preSystemShutdown"), "python.execute \"import max_bridge; max_bridge.stop()\"",
                           id=rt.Name("aebridge"))
    return port


def stop():
    global _HOST
    h = globals().get("_HOST")
    if h is not None:
        h.stop()
        _HOST = None


_HOST = None
_TIMER = None
