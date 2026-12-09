"""End-to-end over a real MCP stdio session: client -> ae-bridge serve -> (fake) Revit bridge."""
import json
import os
import sys

import anyio
import pytest
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client


async def _session_calls(calls):
    params = StdioServerParameters(command=sys.executable, args=["-m", "ae_bridge", "serve"], env=dict(os.environ))
    results = {}
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            results["__tools__"] = [t.name for t in (await s.list_tools()).tools]
            for key, name, args in calls:
                res = await s.call_tool(name, args)
                text = res.content[0].text if res.content else ""
                results[key] = (res.is_error, text)
    return results


def run(calls):
    return anyio.run(_session_calls, calls)


def test_tools_listed_and_revit_reachable(fake_revit):
    res = run([
        ("status", "app_status", {"app": "revit"}),
        ("walls", "revit_create_walls", {"points": [[0, 0], [5, 0]], "units": "m"}),
    ])
    tools = res["__tools__"]
    assert {"apps_list", "revit_create_walls", "revit_delete_elements", "revit_batch"} <= set(tools)
    err, text = res["status"]
    assert not err and json.loads(text)["connected"] is True
    err, text = res["walls"]
    assert not err and json.loads(text)["count"] == 1
    sent = [c for c in fake_revit.calls if c["method"] == "wall.create"][0]
    assert sent["params"]["points"] == [[0, 0], [5, 0]]
    assert "level" not in sent["params"]  # None values are not forwarded


def test_delete_requires_approval(fake_revit):
    res = run([("first", "revit_delete_elements", {"ids": [10, 11]})])
    err, text = res["first"]
    body = json.loads(text)
    assert not err and body["status"] == "approval_required" and body["approval_code"]
    assert not any(c["method"] == "elements.delete" for c in fake_revit.calls)


def test_delete_with_wrong_code_does_not_delete(fake_revit):
    res = run([("x", "revit_delete_elements", {"ids": [10], "approval_code": "ZZZZZZ"})])
    assert json.loads(res["x"][1])["status"] == "approval_required"
    assert not any(c["method"] == "elements.delete" for c in fake_revit.calls)


def test_read_only_mode_blocks_writes(fake_revit):
    from ae_bridge.core.settings import Settings

    Settings(permission="read").save()
    res = run([("w", "revit_create_walls", {"points": [[0, 0], [1, 0]]})])
    err, text = res["w"]
    assert err and "read-only" in text
    assert not any(c["method"] == "wall.create" for c in fake_revit.calls)


def test_export_outside_allowed_folder_is_refused(fake_revit, tmp_path):
    res = run([
        ("bad", "revit_export", {"format": "png", "folder": str(tmp_path / "nope")}),
        ("good", "revit_export", {"format": "png"}),
    ])
    assert res["bad"][0] and "not allowed" in res["bad"][1]
    assert not res["good"][0]


def test_export_never_reuses_existing_name(fake_revit, isolated_home):
    folder = isolated_home / "out" / "images"
    folder.mkdir(parents=True)
    (folder / "plan - Floor Plan - L1.png").write_text("old")
    run([("e", "revit_export", {"format": "png", "name": "plan"})])
    sent = [c for c in fake_revit.calls if c["method"] == "export.image"][0]["params"]
    assert sent["name"].startswith("plan-") and sent["name"] != "plan"


def test_not_connected_message(isolated_home):
    res = run([("s", "revit_info", {})])
    err, text = res["s"]
    assert err and "Revit is not connected" in text


def test_batch_rejects_delete(fake_revit):
    res = run([("b", "revit_batch", {"operations": [{"method": "elements.delete", "params": {"ids": [1]}}]})])
    assert res["b"][0] and "Not allowed" in res["b"][1]
