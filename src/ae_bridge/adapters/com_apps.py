"""Inventor and Robot Structural Analysis through their COM automation interfaces.

These applications expose a documented COM API to other processes, so no add-in is installed:
AE Bridge attaches to the *running* application (it never starts one) with pywin32.

Status: EXPERIMENTAL - written against the documented COM APIs, not yet run against Inventor or Robot.
Every COM call runs in a dedicated thread with its own COM apartment.
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

from ..core.protocol import BridgeError

PROGIDS = {"inventor": "Inventor.Application", "robot": "Robot.Application"}
UNIT_TO_M = {"m": 1.0, "cm": 0.01, "mm": 0.001, "ft": 0.3048, "in": 0.0254}


def _com_call(app: str, fn: Callable[[Any], Any], timeout: float) -> Any:
    try:
        import pythoncom  # type: ignore
        import win32com.client  # type: ignore
    except ImportError as e:
        raise BridgeError("missing_dependency", "pywin32 is required for Inventor/Robot (it is installed with AE Bridge on Windows).") from e
    box: dict[str, Any] = {}

    def worker() -> None:
        pythoncom.CoInitialize()
        try:
            try:
                obj = win32com.client.GetActiveObject(PROGIDS[app])
            except pythoncom.com_error as e:
                raise BridgeError(f"{app}_not_connected",
                                  f"{'Inventor' if app == 'inventor' else 'Robot Structural Analysis'} is not running. Open it first.") from e
            obj = win32com.client.dynamic.Dispatch(obj)
            box["result"] = fn(obj)
        except BridgeError as e:
            box["error"] = e
        except Exception as e:  # noqa: BLE001
            msg = getattr(e, "excepinfo", None)
            text = (msg[2] if msg and len(msg) > 2 and msg[2] else str(e))
            box["error"] = BridgeError(f"{app}_api", text)
        finally:
            pythoncom.CoUninitialize()

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise BridgeError("timeout", f"{app} did not answer within {timeout:.0f}s (busy or showing a dialog).")
    if "error" in box:
        raise box["error"]
    return box.get("result")


def running(app: str) -> bool:
    try:
        _com_call(app, lambda o: True, 10)
        return True
    except BridgeError:
        return False


def _safe_path(folder: str, name: str, ext: str) -> Path:
    d = Path(folder)
    d.mkdir(parents=True, exist_ok=True)
    stem = "".join(c for c in (name or "export") if c not in '<>:"/\\|?*').strip() or "export"
    p = d / f"{stem}.{ext}"
    return p if not p.exists() else d / f"{stem}-{time.strftime('%Y%m%d-%H%M%S')}.{ext}"


# ============================================================== Inventor
_INV_DOC_TYPES = {12290: "part", 12291: "assembly", 12292: "drawing", 12293: "presentation"}


def _inv_doc(inv, title: str | None):
    if title:
        for i in range(1, inv.Documents.Count + 1):
            d = inv.Documents.Item(i)
            if title.lower() in (str(d.DisplayName).lower(), Path(str(d.FullFileName)).name.lower()):
                return d
        raise BridgeError("no_document", f"No open Inventor document named '{title}'")
    d = inv.ActiveDocument
    if d is None:
        raise BridgeError("no_document", "No document is open in Inventor.")
    return d


def _inv_prop(doc, set_name: str, prop: str):
    try:
        return str(doc.PropertySets.Item(set_name).Item(prop).Value)
    except Exception:  # noqa: BLE001
        return None


def inv_app_info(inv, p):
    d = inv.ActiveDocument
    return {"product": "Inventor", "version": str(inv.SoftwareVersion.DisplayVersion), "build": str(inv.SoftwareVersion.DisplayName),
            "documents": inv.Documents.Count, "active_document": str(d.DisplayName) if d is not None else None}


def inv_documents(inv, p):
    rows = []
    for i in range(1, inv.Documents.Count + 1):
        d = inv.Documents.Item(i)
        rows.append({"title": str(d.DisplayName), "path": str(d.FullFileName) or None,
                     "type": _INV_DOC_TYPES.get(int(d.DocumentType), str(d.DocumentType)), "modified": bool(d.Dirty)})
    return {"documents": rows}


def inv_document_info(inv, p):
    d = _inv_doc(inv, p.get("document"))
    kind = _INV_DOC_TYPES.get(int(d.DocumentType), str(d.DocumentType))
    out: dict[str, Any] = {
        "title": str(d.DisplayName), "path": str(d.FullFileName) or None, "type": kind, "is_modified": bool(d.Dirty),
        "part_number": _inv_prop(d, "Design Tracking Properties", "Part Number"),
        "description": _inv_prop(d, "Design Tracking Properties", "Description"),
        "title_property": _inv_prop(d, "Inventor Summary Information", "Title"),
    }
    if kind in ("part", "assembly"):
        cd = d.ComponentDefinition
        try:
            mp = cd.MassProperties
            out.update(mass_kg=round(mp.Mass, 6), volume_m3=round(mp.Volume * 1e-6, 9), area_m2=round(mp.Area * 1e-4, 9))
        except Exception:  # noqa: BLE001
            pass
        if kind == "part":
            out["material"] = _inv_prop(d, "Design Tracking Properties", "Material")
            out["bodies"] = cd.SurfaceBodies.Count
            out["features"] = cd.Features.Count
        else:
            out["occurrences"] = cd.Occurrences.Count
    if kind == "drawing":
        out["sheets"] = d.Sheets.Count
    return out


def inv_parameters(inv, p):
    d = _inv_doc(inv, p.get("document"))
    try:
        params = d.ComponentDefinition.Parameters
    except Exception:  # noqa: BLE001
        raise BridgeError("not_supported", "Parameters exist only in part and assembly documents.") from None
    up = params.UserParameters
    user_names = {str(up.Item(i).Name) for i in range(1, up.Count + 1)}
    rows = []
    for i in range(1, params.Count + 1):
        x = params.Item(i)
        rows.append({"name": str(x.Name), "expression": str(x.Expression), "units": str(x.Units),
                     "value_internal": x.Value, "user": str(x.Name) in user_names})
    return {"parameters": rows, "note": "value_internal is in Inventor database units (cm, rad)."}


def inv_occurrences(inv, p):
    d = _inv_doc(inv, p.get("document"))
    if _INV_DOC_TYPES.get(int(d.DocumentType)) != "assembly":
        raise BridgeError("not_supported", "The document is not an assembly.")
    occ = d.ComponentDefinition.Occurrences
    rows = []
    for i in range(1, occ.Count + 1):
        o = occ.Item(i)
        rows.append({"name": str(o.Name), "file": str(o.ReferencedDocumentDescriptor.FullDocumentName),
                     "suppressed": bool(o.Suppressed), "visible": bool(o.Visible)})
    return {"occurrences": rows}


def inv_parameter_set(inv, p):
    d = _inv_doc(inv, p.get("document"))
    name, expr = p.get("name"), p.get("expression")
    if not name or expr is None:
        raise BridgeError("missing_param", "name and expression are required (e.g. expression='120 mm').")
    params = d.ComponentDefinition.Parameters
    try:
        par = params.Item(name)
    except Exception:  # noqa: BLE001
        par = None
    if par is None:
        if not p.get("create"):
            raise BridgeError("not_found", f"No parameter '{name}'. Pass create=true to add a user parameter.")
        par = params.UserParameters.AddByExpression(name, str(expr), p.get("units") or "mm")
        d.Update()
        return {"name": name, "created": True, "expression": str(par.Expression)}
    old = str(par.Expression)
    par.Expression = str(expr)
    d.Update()
    return {"name": name, "old_expression": old, "expression": str(par.Expression)}


def inv_iproperty_set(inv, p):
    d = _inv_doc(inv, p.get("document"))
    allowed = {"Part Number": "Design Tracking Properties", "Description": "Design Tracking Properties",
               "Title": "Inventor Summary Information", "Author": "Inventor Summary Information",
               "Comments": "Inventor Summary Information", "Project": "Design Tracking Properties"}
    prop = p.get("property")
    if prop not in allowed:
        raise BridgeError("invalid_argument", f"property must be one of {sorted(allowed)}")
    item = d.PropertySets.Item(allowed[prop]).Item(prop)
    old = str(item.Value)
    item.Value = str(p.get("value", ""))
    return {"property": prop, "old": old, "value": str(item.Value)}


def inv_export(inv, p):
    d = _inv_doc(inv, p.get("document"))
    fmt = (p.get("format") or "").lower()
    ext = {"step": "stp", "iges": "igs", "stl": "stl", "pdf": "pdf", "dwg": "dwg"}.get(fmt)
    if not ext:
        raise BridgeError("invalid_argument", "format must be step, iges, stl, pdf (drawings) or dwg (drawings)")
    path = _safe_path(p["folder"], p.get("name") or Path(str(d.DisplayName)).stem, ext)
    d.SaveAs(str(path), True)  # True = save a copy; the open document keeps its own file
    if not path.exists():
        raise BridgeError("export_failed", f"Inventor did not write {path.name}")
    return {"file": str(path), "bytes": path.stat().st_size}


def inv_update(inv, p):
    d = _inv_doc(inv, p.get("document"))
    d.Update()
    return {"updated": str(d.DisplayName)}


# ============================================================== Robot
def _robot_project(r):
    proj = r.Project
    try:
        if not proj.IsActive:
            raise BridgeError("no_document", "No project is open in Robot.")
    except AttributeError:
        pass
    return proj


def _coll(c):
    return [c.Get(i) for i in range(1, c.Count + 1)]


def rob_app_info(r, p):
    proj = r.Project
    name = None
    try:
        name = str(proj.Name) if proj.IsActive else None
    except Exception:  # noqa: BLE001
        pass
    return {"product": "Robot Structural Analysis", "version": str(getattr(r, "Version", "")), "active_document": name,
            "visible": bool(getattr(r, "Visible", True))}


def rob_project_info(r, p):
    proj = _robot_project(r)
    st = proj.Structure
    return {"name": str(proj.Name), "file": str(proj.FileName) or None, "nodes": st.Nodes.GetAll().Count,
            "bars": st.Bars.GetAll().Count, "load_cases": st.Cases.GetAll().Count,
            "results_available": bool(st.Results.Available) if hasattr(st.Results, "Available") else None,
            "units": "SI (m, kN as configured in Robot)"}


def rob_nodes(r, p):
    st = _robot_project(r).Structure
    limit = int(p.get("limit") or 1000)
    nodes = _coll(st.Nodes.GetAll())
    return {"total": len(nodes), "nodes": [{"number": n.Number, "x": n.X, "y": n.Y, "z": n.Z} for n in nodes[:limit]], "units": "m"}


def rob_bars(r, p):
    st = _robot_project(r).Structure
    limit = int(p.get("limit") or 1000)
    bars = _coll(st.Bars.GetAll())
    return {"total": len(bars), "bars": [{"number": b.Number, "start_node": b.StartNode, "end_node": b.EndNode,
                                          "length": getattr(b, "Length", None)} for b in bars[:limit]], "units": "m"}


def rob_cases(r, p):
    st = _robot_project(r).Structure
    return {"cases": [{"number": c.Number, "name": str(c.Name)} for c in _coll(st.Cases.GetAll())]}


def rob_node_results(r, p):
    st = _robot_project(r).Structure
    case = int(p.get("case") or 1)
    out = []
    for n in p.get("nodes") or []:
        d = st.Results.Nodes.Displacements.Value(int(n), case)
        row: dict[str, Any] = {"node": int(n), "ux": d.UX, "uy": d.UY, "uz": d.UZ, "rx": d.RX, "ry": d.RY, "rz": d.RZ}
        try:
            re = st.Results.Nodes.Reactions.Value(int(n), case)
            row.update(fx=re.FX, fy=re.FY, fz=re.FZ, mx=re.MX, my=re.MY, mz=re.MZ)
        except Exception:  # noqa: BLE001
            pass
        out.append(row)
    return {"case": case, "results": out, "units": "displacements m/rad, forces N/N*m (Robot SI)"}


def rob_node_create(r, p):
    st = _robot_project(r).Structure
    k = UNIT_TO_M[p.get("units") or "m"]
    num = int(p.get("number") or st.Nodes.FreeNumber)
    x, y, z = (list(p["point"]) + [0, 0])[:3]
    st.Nodes.Create(num, x * k, y * k, z * k)
    return {"number": num}


def rob_bar_create(r, p):
    st = _robot_project(r).Structure
    num = int(p.get("number") or st.Bars.FreeNumber)
    st.Bars.Create(num, int(p["start_node"]), int(p["end_node"]))
    return {"number": num}


def rob_calculate(r, p):
    proj = _robot_project(r)
    t0 = time.time()
    rc = proj.CalcEngine.Calculate()
    return {"return_code": rc, "seconds": round(time.time() - t0, 1),
            "note": "Return code 0 means Robot reported success; check warnings in Robot."}


HANDLERS: dict[str, dict[str, Callable[[Any, dict], Any]]] = {
    "inventor": {
        "app.info": inv_app_info, "documents.list": inv_documents, "document.info": inv_document_info,
        "parameters.list": inv_parameters, "occurrences.list": inv_occurrences,
        "parameter.set": inv_parameter_set, "iproperty.set": inv_iproperty_set, "document.update": inv_update,
        "export": inv_export,
    },
    "robot": {
        "app.info": rob_app_info, "project.info": rob_project_info, "nodes.list": rob_nodes, "bars.list": rob_bars,
        "cases.list": rob_cases, "results.nodes": rob_node_results,
        "node.create": rob_node_create, "bar.create": rob_bar_create, "calculate": rob_calculate,
    },
}


def call(app: str, method: str, params: dict | None = None, timeout: float = 120.0) -> Any:
    handlers = HANDLERS.get(app, {})
    if method == "bridge.ping":
        return _com_call(app, lambda o: {"pong": True}, min(timeout, 15))
    fn = handlers.get(method)
    if fn is None:
        raise BridgeError("unknown_method", f"Unknown method '{method}' for {app}")
    params = dict(params or {})
    return _com_call(app, lambda o: fn(o, params), timeout)


def is_windows() -> bool:
    return os.name == "nt"
