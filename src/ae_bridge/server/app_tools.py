"""MCP tools for AutoCAD, 3ds Max, Maya, Fusion, Inventor and Robot, generated from adapters.apps.

Five tools per application: <prefix>_info, <prefix>_query, <prefix>_command, <prefix>_delete, <prefix>_export.
To keep tool lists short (some clients cap them), tools are registered only for applications that
are installed on this computer. Set AE_BRIDGE_TOOLS=all to register every application.

(No ``from __future__ import annotations`` here: the Literal types are built at runtime.)
"""
import hashlib
import json
import os
import time
from typing import Annotated, Any, Literal

import anyio
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from ..adapters import apps as A
from ..core.protocol import BridgeError, running_bridges
from ..core.settings import Settings
from ..security import audit, policy

READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=False)
DESTRUCTIVE = ToolAnnotations(read_only_hint=False, destructive_hint=True, open_world_hint=False)

EXPERIMENTAL = ("EXPERIMENTAL integration: written against the official API but not yet verified in the real "
                "application - report errors to the user exactly as returned.")


def enabled_bridges() -> list[A.AppBridge]:
    if os.environ.get("AE_BRIDGE_TOOLS", "").lower() == "all":
        return list(A.BRIDGES)
    keys: set[str] = set()
    try:
        from ..discovery.apps import detect_apps

        for x in detect_apps():
            b = A.BY_CATALOG_KEY.get(x.spec.key)
            if b:
                keys.add(b.key)
    except Exception:  # noqa: BLE001 - detection must never stop the server
        pass
    keys |= {b.app for b in running_bridges() if b.app in A.BY_KEY}
    return [b for b in A.BRIDGES if b.key in keys]


async def call(app: str, method: str, params: dict[str, Any], *, write: bool = False, tool: str = "",
               timeout: float | None = None) -> Any:
    s = Settings.load()
    clean = {k: v for k, v in params.items() if v is not None}
    try:
        if write:
            policy.require_write(s)
        result = await anyio.to_thread.run_sync(lambda: A.call(app, method, clean, timeout=timeout or s.request_timeout))
    except (BridgeError, policy.PermissionDenied) as e:
        audit.record(tool or method, app, clean, False, str(e))
        raise ToolError(str(e)) from None
    audit.record(tool or method, app, clean, True, policy.summarize(result))
    return result


def _doc(spec: A.AppBridge, kind: dict[str, str]) -> str:
    return "\n".join(f"  {m} {d}" for m, d in kind.items())


def register(mcp, spec: A.AppBridge) -> list[str]:
    p, app, name = spec.prefix, spec.key, spec.name
    names: list[str] = []
    Doc = Annotated[str | None, Field(description="Document/drawing title; omit for the active one.")]

    async def info(document: Doc = None) -> dict:
        out: dict[str, Any] = {"integration_status": "experimental"}
        for m in spec.info:
            key = m.split(".")[0]
            out[key if key != "app" else "application"] = await call(app, m, {"document": document}, tool=f"{p}_info")
        return out

    mcp.add_tool(info, name=f"{p}_info", annotations=READ,
                 description=f"{name}: application, version and active document/scene summary. Call this first. {EXPERIMENTAL}")
    names.append(f"{p}_info")

    ReadM = Literal[tuple(spec.read)]  # type: ignore[valid-type]

    async def query(method: ReadM, params: Annotated[dict | None, Field(description="Parameters as listed in the description")] = None) -> Any:  # type: ignore[valid-type]
        return await call(app, method, dict(params or {}), tool=f"{p}_query")

    mcp.add_tool(query, name=f"{p}_query", annotations=READ,
                 description=f"Read information from {name}. {A.UNITS_NOTE}\nMethods and params:\n{_doc(spec, spec.read)}\n{EXPERIMENTAL}")
    names.append(f"{p}_query")

    WriteM = Literal[tuple(spec.write)]  # type: ignore[valid-type]

    async def command(method: WriteM, params: Annotated[dict | None, Field(description="Parameters as listed in the description")] = None) -> Any:  # type: ignore[valid-type]
        timeout = 1800 if method in ("calculate", "batch") else None
        return await call(app, method, dict(params or {}), write=True, tool=f"{p}_command", timeout=timeout)

    mcp.add_tool(command, name=f"{p}_command", annotations=WRITE,
                 description=f"Change the {name} model. {A.UNITS_NOTE}\nMethods and params:\n{_doc(spec, spec.write)}\n"
                             f"Never claim a change happened unless the result confirms it. {EXPERIMENTAL}")
    names.append(f"{p}_command")

    if spec.delete:
        d = spec.delete

        async def delete(targets: Annotated[list[str], Field(min_length=1, max_length=5000, description=f"{d.target_param} of the items to delete")],
                         approval_code: Annotated[str | None, Field(description="Leave empty first. Fill only after the USER approved the preview.")] = None,
                         document: Doc = None) -> dict:
            fp = hashlib.sha256(json.dumps([sorted(targets), document, app]).encode()).hexdigest()
            if not policy.consume_approval(approval_code, f"{app}.delete", fp):
                try:
                    policy.require_write(Settings.load())
                except policy.PermissionDenied as e:
                    raise ToolError(str(e)) from None
                prm: dict[str, Any] = {d.target_param: targets[:50], "document": document}
                preview = await call(app, d.preview_method, prm, tool=f"{p}_delete(preview)")
                code = policy.request_approval(f"{app}.delete", fp)
                return {"status": "approval_required",
                        "message": f"About to delete {len(targets)} item(s) in {name}. Ask the user to confirm; if they agree call again with approval_code.",
                        "approval_code": code, "expires_in_seconds": int(policy.APPROVAL_TTL), "preview": preview}
            return await call(app, d.delete_method, {d.target_param: targets, "document": document}, write=True, tool=f"{p}_delete")

        mcp.add_tool(delete, name=f"{p}_delete", annotations=DESTRUCTIVE,
                     description=f"Delete items in {name} ({d.target_param}). Two steps: preview + approval code, then delete only after the user agrees.")
        names.append(f"{p}_delete")

    if spec.export_formats:
        Fmt = Literal[tuple(spec.export_formats)]  # type: ignore[valid-type]

        async def export(format: Fmt,  # type: ignore[valid-type]  # noqa: A002
                         name: str | None = None,
                         folder: Annotated[str | None, Field(description="Inside an allowed output folder; default AE-Bridge/<app>")] = None,
                         selected_only: bool = False, document: Doc = None) -> dict:
            try:
                out = policy.resolve_output_path(Settings.load(), folder, app)
            except policy.PermissionDenied as e:
                raise ToolError(str(e)) from None
            prm = {"format": format, "name": name or f"{app}-{time.strftime('%Y%m%d-%H%M%S')}", "folder": str(out),
                   "selected_only": selected_only or None, "document": document}
            return await call(app, spec.export_method_for(format), prm, tool=f"{p}_export", timeout=1800)

        mcp.add_tool(export, name=f"{p}_export", annotations=WRITE,
                     description=f"Export from {name} to {', '.join(spec.export_formats)}. Writes a new file in the AE-Bridge output "
                                 "folder; never overwrites existing files or the open model.")
        names.append(f"{p}_export")
    return names


def register_all(mcp) -> list[str]:
    out: list[str] = []
    for spec in enabled_bridges():
        out += register(mcp, spec)
    return out
