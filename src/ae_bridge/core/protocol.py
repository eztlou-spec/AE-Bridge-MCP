"""Wire protocol between the MCP server and in-application bridges.

Transport: TCP on 127.0.0.1 only. Framing: one UTF-8 JSON object per line.

Request:  {"id": "...", "token": "...", "method": "wall.create", "params": {...}}
Response: {"id": "...", "ok": true,  "result": {...}}
          {"id": "...", "ok": false, "error": {"code": "...", "message": "..."}}

Bridges announce themselves by writing ``~/.ae-bridge/bridges/<app>-<pid>.json``:
{"app": "revit", "version": "2026", "pid": 1234, "port": 48910, "protocol": 1, ...}
"""
from __future__ import annotations

import json
import os
import socket
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import paths

PROTOCOL_VERSION = 1
MAX_LINE = 64 * 1024 * 1024


class BridgeError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


@dataclass
class BridgeInfo:
    app: str
    version: str
    pid: int
    port: int
    protocol: int
    file: Path
    extra: dict[str, Any]

    @property
    def label(self) -> str:
        return f"{self.app} {self.version} (pid {self.pid})"


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes

        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        h = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def running_bridges(app: str | None = None, clean: bool = True) -> list[BridgeInfo]:
    """Bridges whose process is still alive. Stale announcement files are removed."""
    out: list[BridgeInfo] = []
    for f in sorted(paths.bridges_dir().glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8-sig"))
            info = BridgeInfo(
                app=str(d["app"]),
                version=str(d.get("version", "")),
                pid=int(d["pid"]),
                port=int(d["port"]),
                protocol=int(d.get("protocol", 1)),
                file=f,
                extra={k: v for k, v in d.items() if k not in {"app", "version", "pid", "port", "protocol"}},
            )
        except (OSError, ValueError, KeyError, json.JSONDecodeError):
            continue
        if not _pid_alive(info.pid):
            if clean:
                try:
                    f.unlink()
                except OSError:
                    pass
            continue
        if app is None or info.app == app:
            out.append(info)
    return out


class BridgeClient:
    def __init__(self, port: int, token: str, host: str = "127.0.0.1"):
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("Bridges are only reachable on localhost.")
        self.host = host
        self.port = port
        self.token = token

    def call(self, method: str, params: dict[str, Any] | None = None, timeout: float = 120.0) -> Any:
        req = {"id": uuid.uuid4().hex, "token": self.token, "method": method, "params": params or {}}
        data = (json.dumps(req, ensure_ascii=False) + "\n").encode("utf-8")
        try:
            with socket.create_connection((self.host, self.port), timeout=5) as s:
                s.settimeout(timeout)
                s.sendall(data)
                buf = bytearray()
                while not buf.endswith(b"\n"):
                    chunk = s.recv(65536)
                    if not chunk:
                        break
                    buf += chunk
                    if len(buf) > MAX_LINE:
                        raise BridgeError("too_large", "Response exceeded size limit")
        except socket.timeout as e:
            raise BridgeError("timeout", f"No answer within {timeout:.0f}s. The application may be busy or showing a dialog.") from e
        except ConnectionRefusedError as e:
            raise BridgeError("not_running", f"Nothing is listening on port {self.port}.") from e
        except OSError as e:
            raise BridgeError("connection", str(e)) from e
        if not buf:
            raise BridgeError("connection", "Bridge closed the connection without answering.")
        resp = json.loads(buf.decode("utf-8"))
        if resp.get("id") != req["id"]:
            raise BridgeError("protocol", "Response id mismatch")
        if not resp.get("ok"):
            err = resp.get("error") or {}
            raise BridgeError(err.get("code", "error"), err.get("message", "Unknown error"))
        return resp.get("result")
