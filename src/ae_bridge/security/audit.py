"""Append-only audit log of every tool call (``~/.ae-bridge/logs/audit.jsonl``).

Parameters are logged, results are summarised (status + size) so the log stays small
and does not duplicate project data.
"""
from __future__ import annotations

import json
import threading
import time
from typing import Any

from ..core import paths

_lock = threading.Lock()
MAX_BYTES = 5 * 1024 * 1024


def _file():
    return paths.logs_dir() / "audit.jsonl"


def record(tool: str, app: str | None, params: dict[str, Any], ok: bool, detail: str = "") -> None:
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "tool": tool,
        "app": app,
        "params": params,
        "ok": ok,
        "detail": detail[:500],
    }
    line = json.dumps(entry, ensure_ascii=False, default=str)
    with _lock:
        f = _file()
        if f.exists() and f.stat().st_size > MAX_BYTES:
            f.replace(f.with_suffix(".1.jsonl"))
        with f.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")


def tail(n: int = 50) -> list[dict[str, Any]]:
    f = _file()
    if not f.exists():
        return []
    lines = f.read_text(encoding="utf-8").splitlines()[-n:]
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except json.JSONDecodeError:
            pass
    return out
