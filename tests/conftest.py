import json
import os
import socket
import threading
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Every test runs against a temporary AE Bridge home, profile and output dir."""
    monkeypatch.setenv("AE_BRIDGE_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("AE_BRIDGE_PROFILE", str(tmp_path / "profile"))
    monkeypatch.setenv("AE_BRIDGE_OUTPUT", str(tmp_path / "out"))
    (tmp_path / "profile").mkdir()
    return tmp_path


class FakeBridge:
    """Speaks the bridge protocol like the Revit add-in does (token check, JSON lines)."""

    def __init__(self, token: str, handler):
        self.token = token
        self.handler = handler
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen()
        self.port = self.sock.getsockname()[1]
        self.calls = []
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()

    def _loop(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                buf = b""
                while not buf.endswith(b"\n"):
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    buf += chunk
                req = json.loads(buf)
                self.calls.append(req)
                if req.get("token") != self.token:
                    resp = {"id": req["id"], "ok": False, "error": {"code": "unauthorized", "message": "bad token"}}
                else:
                    try:
                        resp = {"id": req["id"], "ok": True, "result": self.handler(req["method"], req["params"])}
                    except Exception as e:  # noqa: BLE001
                        resp = {"id": req["id"], "ok": False, "error": {"code": "revit_api", "message": str(e)}}
                conn.sendall((json.dumps(resp) + "\n").encode())

    def announce(self, home: Path, app="revit", version="2026"):
        d = home / "bridges"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{app}-{os.getpid()}.json").write_text(json.dumps(
            {"app": app, "version": version, "pid": os.getpid(), "port": self.port, "protocol": 1}))

    def close(self):
        self.sock.close()


@pytest.fixture
def fake_revit(isolated_home):
    from ae_bridge.security.token import get_token

    token = get_token()

    def handler(method, params):
        if method == "app.info":
            return {"product": "Revit", "version": "2026", "build": "fake", "active_document": "Test"}
        if method == "elements.get":
            return {"elements": [{"id": i, "category": "Walls", "type": "Generic"} for i in params["ids"]]}
        if method == "elements.delete":
            return {"requested": len(params["ids"]), "deleted_total_including_dependents": len(params["ids"])}
        if method == "wall.create":
            return {"created": [{"id": 1}], "count": 1, "units": params.get("units", "m")}
        if method == "export.image":
            return {"files": [params["folder"] + "\\x.png"]}
        raise RuntimeError(f"unhandled {method}")

    fb = FakeBridge(token, handler)
    fb.announce(isolated_home / "home")
    yield fb
    fb.close()
