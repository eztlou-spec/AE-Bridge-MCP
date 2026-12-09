"""Tests for the AutoCAD / 3ds Max / Maya / Fusion / Inventor / Robot integration layer.

What these prove: the MCP tools are generated correctly, they speak the real bridge protocol,
security rules (write permission, two-step delete, output folders) apply, installers write only
their own files, and every method the server can send exists in the matching bridge.
What they cannot prove: that the bridges work inside the real applications (none is installed here).
"""
import ast
import asyncio
import json
import re
from pathlib import Path

import pytest

from ae_bridge.adapters import apps as A
from ae_bridge.adapters import com_apps, installers

ROOT = Path(__file__).resolve().parents[1]
HOSTS = ROOT / "src" / "ae_bridge" / "hosts"


# --------------------------------------------------------------- bridge <-> registry consistency
def _py_handlers(path: Path, var: str = "HANDLERS") -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == var for t in node.targets):
            return {k.value for k in node.value.keys}
    raise AssertionError(f"{var} not found in {path}")


def _cs_handlers() -> set[str]:
    src = (ROOT / "bridges" / "autocad" / "src" / "Commands.cs").read_text(encoding="utf-8")
    block = src[src.index("Map = new()"):src.index("};", src.index("Map = new()"))]
    return set(re.findall(r'\["([a-z_.]+)"\]', block))


BRIDGE_METHODS = {
    "autocad": _cs_handlers,
    "3dsmax": lambda: _py_handlers(HOSTS / "max_bridge.py"),
    "maya": lambda: _py_handlers(HOSTS / "maya_bridge.py"),
    "fusion": lambda: _py_handlers(HOSTS / "fusion" / "AEBridge" / "AEBridge.py"),
    "inventor": lambda: set(com_apps.HANDLERS["inventor"]),
    "robot": lambda: set(com_apps.HANDLERS["robot"]),
}


@pytest.mark.parametrize("key", [b.key for b in A.BRIDGES])
def test_every_server_method_exists_in_bridge(key):
    spec = A.BY_KEY[key]
    have = BRIDGE_METHODS[key]()
    missing = A.all_methods(spec) - have
    assert not missing, f"{key}: server would call methods the bridge does not have: {missing}"


def test_python_bridges_compile():
    for f in [HOSTS / "aebridge_host.py", HOSTS / "max_bridge.py", HOSTS / "maya_bridge.py", HOSTS / "fusion" / "AEBridge" / "AEBridge.py"]:
        compile(f.read_text(encoding="utf-8"), str(f), "exec")
    json.loads((HOSTS / "fusion" / "AEBridge" / "AEBridge.manifest").read_text(encoding="utf-8"))


# --------------------------------------------------------------- MCP tools over a fake AutoCAD bridge
@pytest.fixture
def fake_autocad(isolated_home):
    from conftest import FakeBridge
    from ae_bridge.security.token import get_token

    def handler(method, params):
        if method == "app.info":
            return {"product": "ACAD", "version": "2026", "active_document": "Drawing1.dwg", "build": "25.1s"}
        if method == "document.info":
            return {"title": "Drawing1.dwg", "drawing_units": "mm"}
        if method == "entities.get":
            return {"entities": [{"handle": h, "type": "LINE"} for h in params["handles"]]}
        if method == "entities.delete":
            return {"deleted": len(params["handles"])}
        if method == "draw.line":
            return {"handle": "2A", "type": "LINE", "length": 5.0, "echo": params}
        if method == "export.dxf":
            return {"file": str(Path(params["folder"]) / (params["name"] + ".dxf"))}
        raise ValueError(f"unexpected {method}")

    b = FakeBridge(get_token(), handler)
    b.announce(isolated_home / "home", app="autocad", version="2026")
    yield b
    b.close()


def _server(monkeypatch):
    monkeypatch.setenv("AE_BRIDGE_TOOLS", "all")
    import importlib

    import ae_bridge.server.app as app_mod

    return importlib.reload(app_mod)


def _run(mcp, name, args):
    async def go():
        return await mcp.call_tool(name, args)
    return asyncio.run(go())


def _payload(res):
    content = res[0] if isinstance(res, tuple) else res
    if hasattr(content, "structured_content") and content.structured_content is not None:
        sc = content.structured_content
        return sc.get("result", sc) if isinstance(sc, dict) else sc
    items = getattr(content, "content", content)
    return json.loads(items[0].text)


def test_tools_registered_for_all_apps(monkeypatch):
    srv = _server(monkeypatch)
    names = set(srv.OTHER_APP_TOOLS)
    for p in ("autocad", "max", "maya", "fusion", "inventor", "robot"):
        assert {f"{p}_info", f"{p}_query", f"{p}_command"} <= names
    assert "autocad_delete" in names and "inventor_delete" not in names
    assert "robot_export" not in names and "fusion_export" in names


def test_autocad_command_and_audit(monkeypatch, fake_autocad):
    srv = _server(monkeypatch)
    res = _payload(_run(srv.mcp, "autocad_command", {"method": "draw.line", "params": {"start": [0, 0], "end": [5, 0]}}))
    assert res["handle"] == "2A" and res["echo"]["end"] == [5, 0]
    from ae_bridge.security import audit
    assert any(e["tool"] == "autocad_command" and e["ok"] for e in audit.tail(5))


def test_autocad_write_blocked_in_read_mode(monkeypatch, fake_autocad):
    srv = _server(monkeypatch)
    from ae_bridge.core.settings import Settings
    s = Settings.load(); s.permission = "read"; s.save()
    with pytest.raises(Exception) as e:
        _run(srv.mcp, "autocad_command", {"method": "draw.line", "params": {"start": [0, 0], "end": [1, 0]}})
    assert "read" in str(e.value).lower()
    assert not [c for c in fake_autocad.calls if c["method"] == "draw.line"]


def test_autocad_delete_needs_approval(monkeypatch, fake_autocad):
    srv = _server(monkeypatch)
    first = _payload(_run(srv.mcp, "autocad_delete", {"targets": ["2A", "2B"]}))
    assert first["status"] == "approval_required"
    assert not [c for c in fake_autocad.calls if c["method"] == "entities.delete"]
    # A code approved for 2A+2B must not delete a different set; it is also burnt (single use).
    other = _payload(_run(srv.mcp, "autocad_delete", {"targets": ["2A"], "approval_code": first["approval_code"]}))
    assert other["status"] == "approval_required"
    assert not [c for c in fake_autocad.calls if c["method"] == "entities.delete"]
    again = _payload(_run(srv.mcp, "autocad_delete", {"targets": ["2A", "2B"], "approval_code": first["approval_code"]}))
    assert again["status"] == "approval_required"
    done = _payload(_run(srv.mcp, "autocad_delete", {"targets": ["2A", "2B"], "approval_code": again["approval_code"]}))
    assert done == {"deleted": 2}


def test_autocad_export_goes_to_output_dir(monkeypatch, fake_autocad, isolated_home):
    srv = _server(monkeypatch)
    res = _payload(_run(srv.mcp, "autocad_export", {"format": "dxf", "name": "plan"}))
    assert Path(res["file"]).parent == isolated_home / "out" / "autocad"
    with pytest.raises(Exception):
        _run(srv.mcp, "autocad_export", {"format": "dxf", "folder": "C:/Windows"})


def test_not_connected_message(monkeypatch, isolated_home):
    srv = _server(monkeypatch)
    with pytest.raises(Exception) as e:
        _run(srv.mcp, "max_info", {})
    assert "3ds Max is not connected" in str(e.value)


def test_app_status_autocad(monkeypatch, fake_autocad):
    srv = _server(monkeypatch)
    res = _payload(_run(srv.mcp, "app_status", {"app": "civil3d"}))
    assert res["bridge"] == "autocad" and res["connected"] is True


def test_com_app_not_running_is_clean_error():
    with pytest.raises(Exception) as e:
        com_apps.call("robot", "project.info", {}, timeout=20)
    assert "robot" in str(e.value).lower()


# --------------------------------------------------------------- installers (temp profile only)
def test_autocad_install_uninstall(isolated_home):
    r = installers.autocad.install("2026")
    assert r.ok, r.message
    root = installers.autocad.bundle_dir()
    assert str(root).startswith(str(isolated_home))
    xml = (root / "PackageContents.xml").read_text(encoding="utf-8")
    assert 'SeriesMin="R25.0"' in xml and 'Platform="AutoCAD*"' in xml
    assert (root / "Contents" / "AEBridge.AutoCAD.dll").exists()
    assert installers.autocad.installed_versions()
    assert installers.autocad.uninstall("2026").ok and not root.exists()


def test_max_install_keeps_foreign_startup_script(isolated_home):
    sd = installers.max3d.scripts_dirs("2026")[0]
    other = sd / "startup" / "users_own.ms"
    other.parent.mkdir(parents=True)
    other.write_text("-- user script")
    assert installers.max3d.install("2026").ok
    ms = (sd / "startup" / "aebridge_startup.ms").read_text(encoding="utf-8")
    assert "max_bridge.start()" in ms and (sd / "aebridge" / "aebridge_host.py").exists()
    installers.max3d.uninstall("2026")
    assert other.exists() and not (sd / "startup" / "aebridge_startup.ms").exists()


def test_installer_refuses_to_overwrite_foreign_file(isolated_home):
    mod = installers.maya.mod_file()
    mod.parent.mkdir(parents=True)
    mod.write_text("+ SomeoneElse 1.0 C:/x")
    r = None
    with pytest.raises(RuntimeError):
        r = installers.maya.install("2026")
    assert r is None and mod.read_text() == "+ SomeoneElse 1.0 C:/x"


def test_maya_and_fusion_install(isolated_home):
    assert installers.maya.install("2025").ok
    assert "scripts: scripts" in installers.maya.mod_file().read_text()
    assert (installers.maya.module_root() / "scripts" / "maya_bridge.py").exists()
    assert installers.fusion.install("").ok
    d = installers.fusion.addin_dir()
    assert {p.name for p in d.iterdir()} == {"AEBridge.py", "AEBridge.manifest", "aebridge_host.py"}
    installers.maya.uninstall("2025"); installers.fusion.uninstall("")
    assert not installers.maya.mod_file().exists() and not d.exists()
