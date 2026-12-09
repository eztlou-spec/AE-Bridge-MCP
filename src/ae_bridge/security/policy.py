"""Permission checks, destructive-operation approval and output path restriction."""
from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core import paths
from ..core.settings import Settings


class PermissionDenied(Exception):
    pass


def require_write(settings: Settings) -> None:
    if settings.permission != "write":
        raise PermissionDenied(
            "AE Bridge is in read-only mode. The user can allow changes with: ae-bridge permissions write"
        )


# --- Two-step approval for destructive operations ---------------------------------
# The first call returns a preview and a short code; the AI must show the preview to
# the user and call again with the code. Codes are single-use and expire.

APPROVAL_TTL = 300.0


@dataclass
class _Pending:
    action: str
    fingerprint: str
    expires: float


_pending: dict[str, _Pending] = {}
_plock = threading.Lock()


def request_approval(action: str, fingerprint: str) -> str:
    code = secrets.token_hex(3).upper()
    with _plock:
        now = time.time()
        for k in [k for k, v in _pending.items() if v.expires < now]:
            del _pending[k]
        _pending[code] = _Pending(action, fingerprint, now + APPROVAL_TTL)
    return code


def consume_approval(code: str | None, action: str, fingerprint: str) -> bool:
    if not code:
        return False
    with _plock:
        p = _pending.pop(code.strip().upper(), None)
    return bool(p and p.action == action and p.fingerprint == fingerprint and p.expires >= time.time())


# --- Output path restriction ---------------------------------------------------------

def allowed_output_dirs(settings: Settings) -> list[Path]:
    dirs = [paths.default_output_dir()]
    dirs += [Path(d) for d in settings.allowed_output_dirs]
    return [d.resolve() for d in dirs]


def resolve_output_path(settings: Settings, folder: str | None, sub: str = "") -> Path:
    """Return an absolute output folder, refusing anything outside the allowed roots."""
    base = paths.default_output_dir()
    target = Path(folder) if folder else base / sub if sub else base
    if not target.is_absolute():
        target = base / target
    target = target.resolve()
    for root in allowed_output_dirs(settings):
        if target == root or root in target.parents:
            target.mkdir(parents=True, exist_ok=True)
            return target
    raise PermissionDenied(
        f"Writing to '{target}' is not allowed. Allowed folders: "
        + ", ".join(str(d) for d in allowed_output_dirs(settings))
        + ". The user can add one with: ae-bridge allow-folder <path>"
    )


def summarize(value: Any, limit: int = 200) -> str:
    s = str(value)
    return s if len(s) <= limit else s[:limit] + "..."
