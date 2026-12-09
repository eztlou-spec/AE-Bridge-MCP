"""Live test of the detailing tools (stairs, railings, openings, tags, dimensions, MEP) in a running Revit.

Drives the real MCP server over stdio, in a NEW disposable project (Documents/AE-Bridge/projects).
Usage:  python scripts/e2e_revit_detail.py      (results -> e2e-detail-results.json)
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

            async def call(name: str, args: dict | None = None, expect_error: bool | None = False):
                t = time.time()
                res = await s.call_tool(name, args or {})
                text = res.content[0].text if res.content else ""
                try:
                    body = json.loads(text)
                except json.JSONDecodeError:
                    body = text
                ok = True if expect_error is None else res.is_error == expect_error
                RESULTS.append({"tool": name, "args": args, "ok": ok, "is_error": res.is_error,
                                "seconds": round(time.time() - t, 2), "result": body})
                mark = "PASS" if ok else "FAIL"
                if expect_error is None:
                    mark = "INFO"
                print(f"[{mark}] {name} ({time.time() - t:.1f}s) {str(body)[:220]}", flush=True)
                return body

            await call("revit_new_project", {"name": "AE-Bridge-E2E-Detail", "template": "default", "unit_system": "metric"})
            l1 = (await call("revit_list_levels"))["levels"][0]["name"]
            l2 = (await call("revit_create_level", {"elevation": 3.2, "name": "E2E Level 2"}))
            l2name = "E2E Level 2"

            # 12 x 8 m box, floor on both levels
            outline = [[0, 0], [12, 0], [12, 8], [0, 8]]
            walls = await call("revit_create_walls", {"points": outline, "closed": True, "level": l1, "height": 3.2})
            wall_ids = [w["id"] for w in walls["created"]]
            await call("revit_create_floor", {"points": outline, "level": l1})
            upper = await call("revit_create_floor", {"points": outline, "level": l2name})
            upper_id = upper["created"][0]["id"]

            # Stairs L1 -> L2 with railings, and the stair hole in the upper floor
            stairs = await call("revit_create_stairs", {"start": [1.5, 1.0], "direction": [1, 0], "width": 1.2,
                                                        "base_level": l1, "top_level": l2name})
            run = stairs.get("run_length", 5.0) if isinstance(stairs, dict) else 5.0
            await call("revit_create_opening", {"kind": "floor", "host_id": upper_id,
                                                "points": [[1.4, 0.3], [1.6 + run, 0.3], [1.6 + run, 1.7], [1.4, 1.7]]})
            # Window-sized hole in the south wall, a shaft, a balcony railing
            await call("revit_create_opening", {"kind": "wall", "host_id": wall_ids[0], "distance": 8, "width": 1.5,
                                                "height": 1.2, "sill_height": 0.9})
            await call("revit_create_opening", {"kind": "shaft", "base_level": l1, "top_level": l2name,
                                                "points": [[10, 6], [11, 6], [11, 7], [10, 7]]})
            await call("revit_create_railing", {"points": [[0, 8.0], [12, 8.0]], "level": l2name})
            await call("revit_create_opening", {"kind": "wall", "host_id": wall_ids[0], "distance": 11.5, "width": 2,
                                                "height": 1}, expect_error=True)  # does not fit: must be refused

            # Rooms + tags
            await call("revit_create_room", {"point": [6, 5], "name": "Hall", "number": "001", "level": l1})
            tags = await call("revit_tag", {"target": "rooms", "level": l1})
            doors = (await call("revit_list_types", {"category": "Doors"})).get("types", [])
            if doors:
                d = await call("revit_place_family", {"point": [5, 0], "type": str(doors[0]["id"]), "level": l1})
                await call("revit_tag", {"target": "elements", "ids": [d["created"][0]["id"]], "level": l1})

            # Grids + dimensions (grid spacing and wall-to-wall)
            g1 = await call("revit_create_grid", {"start": [0, -2], "end": [0, 10], "name": "A"})
            g2 = await call("revit_create_grid", {"start": [6, -2], "end": [6, 10], "name": "B"})
            g3 = await call("revit_create_grid", {"start": [12, -2], "end": [12, 10], "name": "C"})
            gids = [g["created"][0]["id"] for g in (g1, g2, g3)]
            await call("revit_create_dimension", {"ids": gids, "point": [0, 9.5]})
            # walls[1] = east (x=12), walls[3] = west (x=0): parallel
            await call("revit_create_dimension", {"ids": [wall_ids[3], wall_ids[1]], "point": [0, -1], "wall_face": "exterior"})

            # MEP: the default architectural template may not contain pipe/duct types -> recorded, not asserted
            await call("revit_create_pipe", {"start": [2, 6, 2.8], "end": [9, 6, 2.8], "level": l1, "diameter": 0.05}, expect_error=None)
            await call("revit_create_duct", {"start": [2, 7, 2.9], "end": [9, 7, 2.9], "level": l1, "width": 0.4, "height": 0.25}, expect_error=None)

            await call("revit_quantity_takeoff", {"categories": ["Stairs", "Railings", "Floors", "Walls"]}, expect_error=None)
            v3d = await call("revit_create_view", {"kind": "3d", "name": "E2E Detail 3D"})
            await call("revit_export", {"format": "png", "view_ids": [v3d["id"]], "name": "e2e-detail-3d", "pixel_size": 1600})

    out = Path("e2e-detail-results.json")
    out.write_text(json.dumps(RESULTS, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    fails = [r for r in RESULTS if not r["ok"]]
    print(f"\n{len(RESULTS) - len(fails)}/{len(RESULTS)} steps as expected -> {out}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(anyio.run(main))
