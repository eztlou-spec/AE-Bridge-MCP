import json
import os

import pytest

from ae_bridge.adapters.catalog import APPS, STATUSES
from ae_bridge.core.protocol import BridgeClient, BridgeError, running_bridges
from ae_bridge.core.settings import Settings
from ae_bridge.discovery.apps import detect_apps
from ae_bridge.security import policy
from ae_bridge.security.token import get_token, rotate_token


def test_token_is_stable_and_rotates():
    t1 = get_token()
    assert len(t1) >= 32 and get_token() == t1
    assert rotate_token() != t1


def test_bridge_roundtrip_and_token_rejection(fake_revit):
    token = get_token()
    assert BridgeClient(fake_revit.port, token).call("app.info")["product"] == "Revit"
    with pytest.raises(BridgeError) as e:
        BridgeClient(fake_revit.port, "wrong-token").call("app.info")
    assert e.value.code == "unauthorized"


def test_bridge_client_refuses_remote_hosts():
    with pytest.raises(ValueError):
        BridgeClient(1234, "x", host="10.0.0.5")


def test_stale_announcements_are_cleaned(isolated_home, fake_revit):
    d = isolated_home / "home" / "bridges"
    (d / "revit-999999.json").write_text(json.dumps({"app": "revit", "pid": 999999, "port": 1}))
    live = running_bridges("revit")
    assert [b.pid for b in live] == [os.getpid()]
    assert not (d / "revit-999999.json").exists()


def test_detect_apps_from_program_list():
    progs = [("Autodesk Revit 2026", "26.0.4.409", ""), ("Revit 2026", "26.0.4.409", ""),
             ("AutoCAD 2025 - English", "25.0", ""), ("Blender", "4.2", ""), ("Notepad++", "8", "")]
    found = {(a.spec.key, a.version) for a in detect_apps(progs)}
    assert ("revit", "2026") in found and ("autocad", "2025") in found and any(k == "blender" for k, _ in found)
    assert sum(1 for k, _ in found if k == "revit") == 1


def test_catalog_statuses_are_valid():
    assert all(a.status in STATUSES for a in APPS)
    assert len({a.key for a in APPS}) == len(APPS)


def test_output_path_restriction(isolated_home):
    s = Settings()
    ok = policy.resolve_output_path(s, None, "ifc")
    assert ok.is_relative_to((isolated_home / "out").resolve())
    with pytest.raises(policy.PermissionDenied):
        policy.resolve_output_path(s, str(isolated_home / "elsewhere"))
    with pytest.raises(policy.PermissionDenied):
        policy.resolve_output_path(s, "..\\..\\escape")
    s.allowed_output_dirs.append(str(isolated_home / "elsewhere"))
    assert policy.resolve_output_path(s, str(isolated_home / "elsewhere" / "a"))


def test_approval_codes_are_single_use_and_bound():
    code = policy.request_approval("revit.delete", "abc")
    assert not policy.consume_approval(code, "revit.delete", "other")  # wrong fingerprint consumes it
    code = policy.request_approval("revit.delete", "abc")
    assert policy.consume_approval(code.lower(), "revit.delete", "abc")
    assert not policy.consume_approval(code, "revit.delete", "abc")


def test_settings_roundtrip_and_invalid_permission(isolated_home):
    s = Settings(permission="read")
    s.save()
    assert Settings.load().permission == "read"
    Settings.file().write_text(json.dumps({"permission": "root"}))
    assert Settings.load().permission == "read"
