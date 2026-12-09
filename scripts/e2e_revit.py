"""Live end-to-end test against a running Revit with the AE Bridge add-in.

Drives the real MCP server over stdio (exactly like an AI client does) and builds a
small house in a NEW disposable project under Documents/AE-Bridge/projects.
Usage:  python scripts/e2e_revit.py            (results -> e2e-results.json)
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import anyio
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

RESULTS: list[dict] = []


async def main() -> int:
    params = StdioServerParameters(command=sys.executable, args=["-m", "ae_bridge", "serve"])
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()

            async def call(name: str, args: dict | None = None, expect_error: bool = False):
                t = time.time()
                res = await s.call_tool(name, args or {})
                text = res.content[0].text if res.content else ""
                try:
                    body = json.loads(text)
                except json.JSONDecodeError:
                    body = text
                ok = res.is_error == expect_error
                RESULTS.append({"tool": name, "args": args, "ok": ok, "is_error": res.is_error,
                                "seconds": round(time.time() - t, 2), "result": body})
                mark = "PASS" if ok else "FAIL"
                print(f"[{mark}] {name} ({time.time() - t:.1f}s) {str(body)[:160]}", flush=True)
                return body

            await call("app_status", {"app": "revit"})
            await call("revit_new_project", {"name": "AE-Bridge-E2E", "template": "default", "unit_system": "metric"})
            info = await call("revit_document_info")
            levels = (await call("revit_list_levels"))["levels"]
            l1 = levels[0]["name"]
            await call("revit_create_level", {"elevation": 3.5, "name": "E2E Roof Level"})

            # Wall type with compound layers + material
            await call("revit_create_material", {"name": "E2E Plaster", "color": [230, 225, 210]})
            wt = await call("revit_create_wall_type", {"name": "E2E Exterior 300", "layers": [
                {"function": "finish1", "thickness": 0.02, "material": "E2E Plaster"},
                {"function": "insulation", "thickness": 0.05, "material": "E2E Insulation"},
                {"function": "structure", "thickness": 0.20, "material": "E2E Concrete"},
                {"function": "finish2", "thickness": 0.02, "material": "E2E Plaster"}]})

            # 10 x 8 m house outline
            outline = [[0, 0], [10, 0], [10, 8], [0, 8]]
            walls = await call("revit_create_walls", {"points": outline, "closed": True, "level": l1,
                                                      "type": "E2E Exterior 300", "height": 3.5})
            wall_ids = [e["id"] for e in walls["created"]]
            await call("revit_create_walls", {"points": [[6, 0], [6, 8]], "level": l1, "height": 3.5})  # partition
            await call("revit_create_floor", {"points": outline, "level": l1})
            await call("revit_create_roof", {"points": [[-0.5, -0.5], [10.5, -0.5], [10.5, 8.5], [-0.5, 8.5]],
                                             "level": "E2E Roof Level", "slope_deg": 25})

            doors = (await call("revit_list_types", {"category": "Doors"}))["types"]
            windows = (await call("revit_list_types", {"category": "Windows"}))["types"]
            if doors:
                await call("revit_place_family", {"point": [3, 0], "type": str(doors[0]["id"]), "level": l1})
            if windows:
                await call("revit_place_family", {"point": [8, 8], "type": str(windows[0]["id"]), "level": l1, "sill_height": 0.9})
            await call("revit_create_room", {"point": [3, 4], "name": "Living", "number": "101", "level": l1})
            await call("revit_create_room", {"point": [8, 4], "name": "Bedroom", "number": "102", "level": l1})
            await call("revit_set_parameter", {"ids": wall_ids[:1], "name": "Comments", "value": "Created by AE Bridge E2E"})
            await call("revit_get_elements", {"ids": wall_ids[:1]})
            await call("revit_query_elements", {"category": "Walls"})

            # Batch that must roll back completely (second op references a missing level)
            before = (await call("revit_query_elements", {"category": "Grids"}))["total"]
            await call("revit_batch", {"operations": [
                {"method": "grid.create", "params": {"start": [0, -3], "end": [10, -3], "name": "E2E-A"}},
                {"method": "wall.create", "params": {"points": [[0, 20], [5, 20]], "level": "NO SUCH LEVEL"}}]},
                expect_error=True)
            after = (await call("revit_query_elements", {"category": "Grids"}))["total"]
            RESULTS.append({"tool": "check:batch_rollback", "ok": before == after, "result": {"before": before, "after": after}})
            print(f"[{'PASS' if before == after else 'FAIL'}] batch rollback grids before={before} after={after}")
            await call("revit_batch", {"operations": [
                {"method": "grid.create", "params": {"start": [0, -3], "end": [10, -3], "name": "E2E-A"}},
                {"method": "grid.create", "params": {"start": [0, -3], "end": [0, 11], "name": "E2E-1"}}]})

            # Documentation
            sec = await call("revit_create_view", {"kind": "section", "start": [-1, 4], "end": [11, 4], "name": "E2E Section"})
            v3d = await call("revit_create_view", {"kind": "3d", "name": "E2E 3D"})
            sheet = await call("revit_create_sheet", {"number": "E2E-01", "name": "AE Bridge Test"})
            await call("revit_place_view_on_sheet", {"sheet_id": sheet["id"], "view_id": sec["id"], "point": [0.3, 0.2]})
            await call("revit_create_schedule", {"category": "Walls", "fields": ["Family and Type", "Length", "Area"], "name": "E2E Wall Schedule"})
            await call("revit_list_rooms")
            await call("revit_quantity_takeoff")
            await call("revit_audit_model")

            # Exports
            await call("revit_export", {"format": "png", "view_ids": [v3d["id"]], "name": "e2e-3d"})
            await call("revit_export", {"format": "dwg", "view_ids": [sheet["id"]], "name": "e2e-sheet"})
            await call("revit_export", {"format": "ifc", "name": "e2e-model"})
            await call("revit_export", {"format": "png", "folder": "C:\\Windows\\Temp"}, expect_error=True)

            # Destructive op: approval flow
            gate = await call("revit_delete_elements", {"ids": wall_ids[-1:]})
            assert gate["status"] == "approval_required"
            await call("revit_delete_elements", {"ids": wall_ids[-1:], "approval_code": gate["approval_code"]})
            await call("revit_backup_document")
            await call("revit_undo")
    Path("e2e-results.json").write_text(json.dumps(RESULTS, indent=2, ensure_ascii=False), encoding="utf-8")
    failed = [r for r in RESULTS if not r["ok"]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} steps passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(anyio.run(main))
