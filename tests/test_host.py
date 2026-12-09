"""Real protocol tests of the shared Python bridge host (used by 3ds Max, Maya and Fusion bridges).

These start the actual host on a localhost port and talk to it with the same client the
MCP server uses. Only the application API is replaced by plain Python handlers.
"""
import threading
import time

import pytest

from ae_bridge.core.protocol import BridgeClient, BridgeError, running_bridges
from ae_bridge.hosts import aebridge_host as H
from ae_bridge.security.token import get_token


@pytest.fixture
def host(isolated_home):
    token = get_token()

    def boom(_p):
        raise ValueError("kaboom")

    def refuse(_p):
        raise H.BridgeError("no_document", "Open a scene first")

    handlers = {"app.info": lambda p: {"product": "Fake", "echo": p}, "fail": boom, "refuse": refuse,
                "slow": lambda p: time.sleep(5)}
    h = H.BridgeHost("fakeapp", "2026", handlers, product="Fake App", request_timeout=1.0)
    h.start()
    yield h, BridgeClient(h.port, token)
    h.stop()


def test_ping_and_announcement(host):
    h, c = host
    assert c.call("bridge.ping")["pong"] is True
    live = running_bridges("fakeapp")
    assert [b.port for b in live] == [h.port]
    assert live[0].extra["product"] == "Fake App"


def test_handler_result_and_params(host):
    _, c = host
    assert c.call("app.info", {"x": [1, 2]}) == {"product": "Fake", "echo": {"x": [1, 2]}}
    assert "app.info" in c.call("bridge.methods")["methods"]


def test_errors_are_mapped(host):
    _, c = host
    with pytest.raises(BridgeError) as e:
        c.call("fail")
    assert e.value.code == "fakeapp_api" and "kaboom" in e.value.message
    with pytest.raises(BridgeError) as e:
        c.call("refuse")
    assert (e.value.code, e.value.message) == ("no_document", "Open a scene first")
    with pytest.raises(BridgeError) as e:
        c.call("nope")
    assert e.value.code == "unknown_method"


def test_bad_token_rejected(host):
    h, _ = host
    with pytest.raises(BridgeError) as e:
        BridgeClient(h.port, "x" * 43).call("bridge.ping")
    assert e.value.code == "unauthorized"


def test_timeout(host):
    _, c = host
    with pytest.raises(BridgeError) as e:
        c.call("slow")
    assert e.value.code == "timeout"


def test_stop_removes_announcement(host):
    h, _ = host
    h.stop()
    assert running_bridges("fakeapp") == []


def test_main_thread_queue_runs_on_draining_thread(isolated_home):
    q = H.MainThreadQueue()
    seen = {}
    stop = threading.Event()

    def ui_loop():
        seen["ui"] = threading.get_ident()
        while not stop.is_set():
            q.drain()
            time.sleep(0.01)

    t = threading.Thread(target=ui_loop, daemon=True)
    t.start()
    get_token()
    h = H.BridgeHost("queued", "1", {"where": lambda p: threading.get_ident()}, run_on_main=q.run)
    h.start()
    try:
        tid = BridgeClient(h.port, get_token()).call("where")
        assert tid == seen["ui"]
    finally:
        h.stop()
        stop.set()


def test_helpers(tmp_path):
    assert H.to_unit(1000, "mm", "m") == 1.0
    assert abs(H.to_unit(1, "ft", "cm") - 30.48) < 1e-9
    with pytest.raises(H.BridgeError):
        H.to_unit(1, "yd", "m")
    p1 = H.safe_output(str(tmp_path), "a/b", "fbx")
    p1.write_text("x")
    p2 = H.safe_output(str(tmp_path), "a/b", "fbx")
    assert p1.name == "ab.fbx" and p2 != p1
