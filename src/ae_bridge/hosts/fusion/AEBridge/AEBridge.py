"""AE Bridge for Autodesk Fusion (add-in, runs on start-up).

Fusion only allows API calls on its main thread. Socket threads fire a Fusion custom event; the
event handler (main thread) runs the request and wakes the waiting thread.

Status: EXPERIMENTAL - written against the documented Fusion API, not yet run in Fusion.
Internal Fusion lengths are centimetres; AE Bridge converts from the caller's units.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import traceback
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import adsk.cam  # noqa: E402,F401
import adsk.core  # noqa: E402
import adsk.fusion  # noqa: E402

import aebridge_host as H  # noqa: E402

APP = "fusion"
EVENT_ID = "AEBridgeMCP_Request"
_app: adsk.core.Application | None = None
_host: H.BridgeHost | None = None
_event = None
_handlers_keep = []
_pending: dict[str, tuple] = {}
_lock = threading.Lock()


# ------------------------------------------------------------------ main-thread plumbing
class _OnRequest(adsk.core.CustomEventHandler):
    def notify(self, args):
        key = json.loads(args.additionalInfo)["key"]
        with _lock:
            fn, box, ev = _pending.pop(key, (None, None, None))
        if fn is None:
            return
        try:
            box["result"] = fn()
        except BaseException as e:  # noqa: BLE001
            box["error"] = e
        finally:
            ev.set()


def _run_on_main(fn):
    key = uuid.uuid4().hex
    box: dict = {}
    ev = threading.Event()
    with _lock:
        _pending[key] = (fn, box, ev)
    _app.fireCustomEvent(EVENT_ID, json.dumps({"key": key}))
    ev.wait()
    if "error" in box:
        raise box["error"]
    return box.get("result")


# ------------------------------------------------------------------ helpers
def _cm(p: dict) -> float:
    return H.to_unit(1.0, p.get("units") or "m", "cm")


def _design() -> adsk.fusion.Design:
    d = adsk.fusion.Design.cast(_app.activeProduct)
    if not d:
        raise H.BridgeError("no_document", "No Fusion design is active. Open or create a design first.")
    return d


def _p3(v, k):
    v = list(v) + [0.0] * (3 - len(v))
    return adsk.core.Point3D.create(v[0] * k, v[1] * k, v[2] * k)


def _body_info(b, inv):
    bb = b.boundingBox
    info = {
        "name": b.name,
        "component": b.parentComponent.name,
        "solid": b.isSolid,
        "visible": b.isVisible,
        "bbox_min": [round(bb.minPoint.x * inv, 6), round(bb.minPoint.y * inv, 6), round(bb.minPoint.z * inv, 6)],
        "bbox_max": [round(bb.maxPoint.x * inv, 6), round(bb.maxPoint.y * inv, 6), round(bb.maxPoint.z * inv, 6)],
        "material": b.material.name if b.material else None,
    }
    try:
        info["volume"] = round(b.volume * inv ** 3, 9)
        info["area"] = round(b.area * inv ** 2, 9)
    except Exception:  # noqa: BLE001
        pass
    return info


def _all_bodies(design):
    root = design.rootComponent
    out = list(root.bRepBodies)
    for occ in root.allOccurrences:
        out.extend(occ.bRepBodies)
    return out


# ------------------------------------------------------------------ handlers
def app_info(p):
    doc = _app.activeDocument
    return {"product": "Fusion", "version": _app.version, "build": _app.version,
            "active_document": doc.name if doc else None, "user": None}


def document_info(p):
    d = _design()
    doc = _app.activeDocument
    return {
        "name": doc.name,
        "saved": bool(doc.isSaved),
        "is_modified": bool(doc.isModified),
        "design_type": "parametric" if d.designType == adsk.fusion.DesignTypes.ParametricDesignType else "direct",
        "units": d.unitsManager.defaultLengthUnits,
        "components": d.allComponents.count,
        "bodies": len(_all_bodies(d)),
        "user_parameters": d.userParameters.count,
    }


def bodies_list(p):
    inv = 1.0 / _cm(p)
    bodies = _all_bodies(_design())
    if p.get("names"):
        wanted = set(p["names"])
        bodies = [b for b in bodies if b.name in wanted]
    limit = max(1, min(int(p.get("limit") or 500), 5000))
    return {"total": len(bodies), "bodies": [_body_info(b, inv) for b in bodies[:limit]], "units": p.get("units") or "m"}


def parameters_list(p):
    d = _design()
    rows = [{"name": x.name, "expression": x.expression, "value": x.value, "unit": x.unit, "comment": x.comment, "user": True}
            for x in d.userParameters]
    if p.get("include_model"):
        rows += [{"name": x.name, "expression": x.expression, "value": x.value, "unit": x.unit, "user": False}
                 for x in d.allParameters if not adsk.fusion.UserParameter.cast(x)]
    return {"parameters": rows}


def parameter_set(p):
    d = _design()
    name, expr = H.need(p, "name"), str(H.need(p, "expression"))
    par = d.userParameters.itemByName(name) or d.allParameters.itemByName(name)
    if par is None:
        if not p.get("create"):
            raise H.BridgeError("not_found", f"No parameter '{name}'. Pass create=true to add a user parameter.")
        par = d.userParameters.add(name, adsk.core.ValueInput.createByString(expr), p.get("unit") or "", p.get("comment") or "AE Bridge")
        return {"name": name, "created": True, "expression": par.expression, "value": par.value}
    old = par.expression
    par.expression = expr
    return {"name": name, "old_expression": old, "expression": par.expression, "value": par.value}


def _sketch_on(design, plane: str):
    root = design.rootComponent
    planes = {"xy": root.xYConstructionPlane, "xz": root.xZConstructionPlane, "yz": root.yZConstructionPlane}
    if plane not in planes:
        raise H.BridgeError("invalid_argument", "plane must be xy, xz or yz")
    return root.sketches.add(planes[plane])


def _extrude(design, profile, distance_cm, name, operation):
    root = design.rootComponent
    ops = {"new": adsk.fusion.FeatureOperations.NewBodyFeatureOperation,
           "join": adsk.fusion.FeatureOperations.JoinFeatureOperation,
           "cut": adsk.fusion.FeatureOperations.CutFeatureOperation}
    ext = root.features.extrudeFeatures.addSimple(profile, adsk.core.ValueInput.createByReal(distance_cm), ops[operation])
    body = ext.bodies.item(0) if ext.bodies.count else None
    if body and name:
        body.name = name
    return body


def box_create(p):
    d = _design()
    k = _cm(p)
    for n in ("length", "width", "height"):
        H.need(p, n)
    o = list(p.get("position") or [0, 0, 0]) + [0, 0, 0]
    sk = _sketch_on(d, "xy")
    sk.sketchCurves.sketchLines.addTwoPointRectangle(_p3([o[0], o[1], 0], k), _p3([o[0] + p["length"], o[1] + p["width"], 0], k))
    body = _extrude(d, sk.profiles.item(0), p["height"] * k, p.get("name"), p.get("operation") or "new")
    if body and o[2]:
        _move_bodies(d, [body], [0, 0, o[2] * k])
    return _body_info(body, 1.0 / k) if body else {"created": True}


def cylinder_create(p):
    d = _design()
    k = _cm(p)
    H.need(p, "radius")
    H.need(p, "height")
    o = list(p.get("position") or [0, 0, 0]) + [0, 0, 0]
    sk = _sketch_on(d, "xy")
    sk.sketchCurves.sketchCircles.addByCenterRadius(_p3([o[0], o[1], 0], k), p["radius"] * k)
    body = _extrude(d, sk.profiles.item(0), p["height"] * k, p.get("name"), p.get("operation") or "new")
    if body and o[2]:
        _move_bodies(d, [body], [0, 0, o[2] * k])
    return _body_info(body, 1.0 / k) if body else {"created": True}


def sketch_polyline_extrude(p):
    d = _design()
    k = _cm(p)
    pts = H.need(p, "points")
    if len(pts) < 3:
        raise H.BridgeError("invalid_argument", "Need at least 3 points for a closed profile")
    sk = _sketch_on(d, p.get("plane") or "xy")
    lines = sk.sketchCurves.sketchLines
    for a, b in zip(pts, pts[1:] + pts[:1]):
        lines.addByTwoPoints(_p3(a, k), _p3(b, k))
    body = _extrude(d, sk.profiles.item(0), H.need(p, "height") * k, p.get("name"), p.get("operation") or "new")
    return _body_info(body, 1.0 / k) if body else {"created": True}


def _find_bodies(design, names):
    by = {b.name: b for b in _all_bodies(design)}
    missing = [n for n in names if n not in by]
    if missing:
        raise H.BridgeError("not_found", f"No body named {missing}")
    return [by[n] for n in names]


def _move_bodies(design, bodies, vec_cm):
    root = design.rootComponent
    coll = adsk.core.ObjectCollection.create()
    for b in bodies:
        coll.add(b)
    m = adsk.core.Matrix3D.create()
    m.translation = adsk.core.Vector3D.create(*vec_cm)
    inp = root.features.moveFeatures.createInput2(coll)
    inp.defineAsFreeMove(m)
    root.features.moveFeatures.add(inp)


def bodies_move(p):
    d = _design()
    k = _cm(p)
    v = list(H.need(p, "offset")) + [0, 0]
    bodies = _find_bodies(d, H.need(p, "names"))
    _move_bodies(d, bodies, [v[0] * k, v[1] * k, v[2] * k])
    return {"moved": len(bodies)}


def bodies_delete(p):
    d = _design()
    bodies = _find_bodies(d, H.need(p, "names"))
    root = d.rootComponent
    for b in bodies:
        if d.designType == adsk.fusion.DesignTypes.ParametricDesignType:
            root.features.removeFeatures.add(b)
        else:
            b.deleteMe()
    return {"deleted": len(bodies)}


def export(p):
    fmt = H.need(p, "format").lower()
    if fmt not in ("step", "stl", "f3d", "iges", "smt"):
        raise H.BridgeError("invalid_argument", "format must be step, stl, f3d, iges or smt")
    d = _design()
    em = d.exportManager
    path = H.safe_output(H.need(p, "folder"), p.get("name") or "export", {"step": "step", "iges": "igs"}.get(fmt, fmt))
    root = d.rootComponent
    opts = {
        "step": lambda: em.createSTEPExportOptions(str(path), root),
        "iges": lambda: em.createIGESExportOptions(str(path), root),
        "smt": lambda: em.createSMTExportOptions(str(path), root),
        "f3d": lambda: em.createFusionArchiveExportOptions(str(path), root),
        "stl": lambda: em.createSTLExportOptions(root, str(path)),
    }[fmt]()
    em.execute(opts)
    if not path.exists():
        raise H.BridgeError("export_failed", f"Fusion did not write {path.name}")
    return {"file": str(path), "bytes": path.stat().st_size}


HANDLERS = {
    "app.info": app_info,
    "document.info": document_info,
    "bodies.list": bodies_list,
    "parameters.list": parameters_list,
    "parameter.set": parameter_set,
    "box.create": box_create,
    "cylinder.create": cylinder_create,
    "profile.extrude": sketch_polyline_extrude,
    "bodies.move": bodies_move,
    "bodies.delete": bodies_delete,
    "export": export,
}


# ------------------------------------------------------------------ add-in entry points
def run(context):
    global _app, _host, _event
    try:
        _app = adsk.core.Application.get()
        try:
            _app.unregisterCustomEvent(EVENT_ID)
        except Exception:  # noqa: BLE001
            pass
        _event = _app.registerCustomEvent(EVENT_ID)
        h = _OnRequest()
        _event.add(h)
        _handlers_keep.append(h)
        _host = H.BridgeHost(APP, str(_app.version).split(".")[0], HANDLERS, run_on_main=_run_on_main, product="Fusion")
        _host.start()
    except Exception:  # noqa: BLE001
        H.Log(APP).error("start failed\n" + traceback.format_exc())


def stop(context):
    global _host
    try:
        if _host:
            _host.stop()
            _host = None
        if _event:
            for h in _handlers_keep:
                _event.remove(h)
            _app.unregisterCustomEvent(EVENT_ID)
    except Exception:  # noqa: BLE001
        H.Log(APP).error("stop failed\n" + traceback.format_exc())
