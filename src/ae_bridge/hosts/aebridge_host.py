"""AE Bridge host runtime for applications that embed Python (3ds Max, Maya, Fusion).

This single file is copied next to each application's bridge script. It has no
dependencies outside the Python standard library and it never imports ae_bridge,
so it runs inside any application's own Python interpreter.

Protocol (same as the Revit add-in):
  TCP 127.0.0.1, ports 48910-48929. One JSON object per line.
  -> {"id", "token", "method", "params"}
  <- {"id", "ok": true, "result"} | {"id", "ok": false, "error": {"code", "message"}}

The token is read from ~/.ae-bridge/token (or %AE_BRIDGE_HOME%\\token). A running
bridge announces itself in ~/.ae-bridge/bridges/<app>-<pid>.json.

Most applications only allow their API to be used from the main (UI) thread. The
socket threads therefore never call handlers directly: they hand each request to
``run_on_main``, a function supplied by the application-specific script (Qt timer,
maya.utils, Fusion custom events, ...).
"""
from __future__ import annotations

import hmac
import json
import os
import socket
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Callable

PROTOCOL_VERSION = 1
FIRST_PORT = 48910
PORT_COUNT = 20
MAX_REQUEST = 16 * 1024 * 1024
HOST_VERSION = "0.2.0"

Handler = Callable[[dict], Any]


class BridgeError(Exception):
    """Raise inside a handler to return a clean error code/message to the AI."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def home() -> Path:
    override = os.environ.get("AE_BRIDGE_HOME")
    p = Path(override) if override else Path.home() / ".ae-bridge"
    p.mkdir(parents=True, exist_ok=True)
    return p


def read_token() -> str | None:
    f = home() / "token"
    try:
        value = f.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return value if len(value) >= 32 else None


class Log:
    def __init__(self, app: str):
        d = home() / "logs"
        d.mkdir(parents=True, exist_ok=True)
        self.path = d / f"{app}-bridge.log"
        self._lock = threading.Lock()

    def write(self, level: str, msg: str) -> None:
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} [{level}] {msg}\n"
        with self._lock:
            try:
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(line)
            except OSError:
                pass

    def info(self, msg: str) -> None:
        self.write("INFO", msg)

    def error(self, msg: str) -> None:
        self.write("ERROR", msg)


def direct(fn: Callable[[], Any]) -> Any:
    """``run_on_main`` for applications (and tests) that allow API calls from any thread."""
    return fn()


class BridgeHost:
    """Localhost JSON-lines server that forwards requests to ``handlers`` on the main thread."""

    def __init__(self, app: str, version: str, handlers: dict[str, Handler],
                 run_on_main: Callable[[Callable[[], Any]], Any] = direct,
                 product: str = "", request_timeout: float = 600.0):
        self.app = app
        self.version = str(version)
        self.product = product or app
        self.handlers = dict(handlers)
        self.run_on_main = run_on_main
        self.request_timeout = request_timeout
        self.log = Log(app)
        self.port = 0
        self.requests = 0
        self._sock: socket.socket | None = None
        self._announce: Path | None = None
        self._stop = threading.Event()

    # ------------------------------------------------------------ lifecycle
    def start(self) -> int:
        if self._sock is not None:
            return self.port
        for p in range(FIRST_PORT, FIRST_PORT + PORT_COUNT):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                s.bind(("127.0.0.1", p))
            except OSError:
                s.close()
                continue
            s.listen(8)
            self._sock, self.port = s, p
            break
        if self._sock is None:
            raise RuntimeError(f"No free port in {FIRST_PORT}-{FIRST_PORT + PORT_COUNT - 1}")
        self._write_announcement()
        threading.Thread(target=self._accept_loop, name=f"aebridge-{self.app}", daemon=True).start()
        self.log.info(f"{self.product} {self.version}: listening on 127.0.0.1:{self.port}")
        return self.port

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        if self._announce is not None:
            try:
                self._announce.unlink()
            except OSError:
                pass
        self.log.info("stopped")

    @property
    def running(self) -> bool:
        return self._sock is not None

    def _write_announcement(self) -> None:
        d = home() / "bridges"
        d.mkdir(parents=True, exist_ok=True)
        self._announce = d / f"{self.app}-{os.getpid()}.json"
        data = {"app": self.app, "version": self.version, "pid": os.getpid(), "port": self.port,
                "protocol": PROTOCOL_VERSION, "product": self.product, "host": HOST_VERSION,
                "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
        self._announce.write_text(json.dumps(data), encoding="utf-8")

    # ------------------------------------------------------------ networking
    def _accept_loop(self) -> None:
        while not self._stop.is_set() and self._sock is not None:
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn: socket.socket) -> None:
        with conn:
            conn.settimeout(30)
            buf = bytearray()
            try:
                while not buf.endswith(b"\n"):
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    buf += chunk
                    if len(buf) > MAX_REQUEST:
                        self._send(conn, {"id": None, "ok": False, "error": {"code": "too_large", "message": "Request too large"}})
                        return
            except OSError:
                return
            if not buf.strip():
                return
            resp = self.handle_line(bytes(buf))
            self._send(conn, resp)

    @staticmethod
    def _send(conn: socket.socket, resp: dict) -> None:
        try:
            conn.sendall((json.dumps(resp, ensure_ascii=False, default=str) + "\n").encode("utf-8"))
        except OSError:
            pass

    # ------------------------------------------------------------ requests
    def handle_line(self, raw: bytes) -> dict:
        try:
            req = json.loads(raw.decode("utf-8"))
            if not isinstance(req, dict):
                raise ValueError("not an object")
        except (ValueError, UnicodeDecodeError):
            return {"id": None, "ok": False, "error": {"code": "bad_request", "message": "Invalid JSON"}}
        rid = req.get("id")
        expected = read_token()
        given = str(req.get("token") or "")
        if not expected or not hmac.compare_digest(given.encode(), expected.encode()):
            self.log.error("rejected request with invalid token")
            return {"id": rid, "ok": False, "error": {"code": "unauthorized", "message": "Invalid or missing token"}}
        method = str(req.get("method") or "")
        params = req.get("params") or {}
        if not isinstance(params, dict):
            return {"id": rid, "ok": False, "error": {"code": "bad_request", "message": "params must be an object"}}
        self.requests += 1
        if method == "bridge.ping":
            return {"id": rid, "ok": True, "result": {"pong": True, "app": self.app, "version": self.version,
                                                     "protocol": PROTOCOL_VERSION, "host": HOST_VERSION}}
        if method == "bridge.methods":
            return {"id": rid, "ok": True, "result": {"methods": sorted(self.handlers)}}
        handler = self.handlers.get(method)
        if handler is None:
            return {"id": rid, "ok": False, "error": {"code": "unknown_method", "message": f"Unknown method '{method}'"}}
        t0 = time.time()
        try:
            result = self._run_with_timeout(lambda: handler(params))
        except BridgeError as e:
            self.log.info(f"{method}: {e.code}: {e.message}")
            return {"id": rid, "ok": False, "error": {"code": e.code, "message": e.message}}
        except TimeoutError:
            return {"id": rid, "ok": False, "error": {"code": "timeout", "message": f"{self.product} did not finish within {self.request_timeout:.0f}s (busy or a dialog is open)."}}
        except Exception as e:  # noqa: BLE001 - every application error goes back to the AI as text
            self.log.error(f"{method} failed: {e}\n{traceback.format_exc()}")
            return {"id": rid, "ok": False, "error": {"code": f"{self.app}_api", "message": f"{type(e).__name__}: {e}"}}
        self.log.info(f"{method} ok ({(time.time() - t0) * 1000:.0f} ms)")
        return {"id": rid, "ok": True, "result": result}

    def _run_with_timeout(self, fn: Callable[[], Any]) -> Any:
        """Run ``fn`` through ``run_on_main`` but never block the socket thread forever."""
        box: dict[str, Any] = {}
        done = threading.Event()

        def worker() -> None:
            try:
                box["result"] = self.run_on_main(fn)
            except BaseException as e:  # noqa: BLE001
                box["error"] = e
            finally:
                done.set()

        threading.Thread(target=worker, daemon=True).start()
        if not done.wait(self.request_timeout):
            raise TimeoutError
        if "error" in box:
            raise box["error"]
        return box.get("result")


class MainThreadQueue:
    """Helper for hosts with a UI timer: worker threads enqueue, the timer drains on the main thread.

    Usage: ``q = MainThreadQueue()``; pass ``q.run`` as ``run_on_main``; call ``q.drain()``
    from a timer that fires on the application's main thread.
    """

    def __init__(self) -> None:
        self._items: list[tuple[Callable[[], Any], dict, threading.Event]] = []
        self._lock = threading.Lock()

    def run(self, fn: Callable[[], Any]) -> Any:
        box: dict[str, Any] = {}
        ev = threading.Event()
        with self._lock:
            self._items.append((fn, box, ev))
        ev.wait()
        if "error" in box:
            raise box["error"]
        return box.get("result")

    def drain(self) -> None:
        with self._lock:
            items, self._items = self._items, []
        for fn, box, ev in items:
            try:
                box["result"] = fn()
            except BaseException as e:  # noqa: BLE001
                box["error"] = e
            finally:
                ev.set()


# --------------------------------------------------------------------- shared helpers
UNIT_TO_M = {"m": 1.0, "cm": 0.01, "mm": 0.001, "ft": 0.3048, "in": 0.0254}


def to_unit(value: float, from_units: str, to_units: str) -> float:
    try:
        return value * UNIT_TO_M[from_units] / UNIT_TO_M[to_units]
    except KeyError as e:
        raise BridgeError("bad_units", f"Unknown units '{e.args[0]}' (use m, cm, mm, ft, in)") from None


def need(params: dict, name: str) -> Any:
    if params.get(name) is None:
        raise BridgeError("missing_param", f"Parameter '{name}' is required")
    return params[name]


def safe_output(folder: str, name: str, ext: str) -> Path:
    """Path inside ``folder`` that never overwrites an existing file."""
    d = Path(folder)
    d.mkdir(parents=True, exist_ok=True)
    stem = "".join(c for c in name if c not in '<>:"/\\|?*').strip() or "export"
    p = d / f"{stem}.{ext}"
    if p.exists():
        p = d / f"{stem}-{time.strftime('%Y%m%d-%H%M%S')}.{ext}"
    return p
