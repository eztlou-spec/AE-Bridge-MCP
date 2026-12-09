"""Shared secret between the MCP server and the in-application bridges.

The token is a random 256-bit value written to ``~/.ae-bridge/token``. On Windows the
file's ACL is reduced to the current user only. Bridges refuse any request whose
``token`` field does not match, so another local user or a web page cannot drive
Revit through the localhost port.
"""
from __future__ import annotations

import os
import secrets
import subprocess
import sys
from pathlib import Path

from ..core import paths


def token_file() -> Path:
    return paths.home() / "token"


def _restrict(path: Path) -> None:
    if sys.platform != "win32":
        os.chmod(path, 0o600)
        return
    user = os.environ.get("USERNAME")
    if not user:
        return
    # Remove inherited permissions, grant full control to the current user only.
    subprocess.run(
        ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"],
        capture_output=True,
        check=False,
    )


def get_token(create: bool = True) -> str | None:
    f = token_file()
    if f.exists():
        value = f.read_text(encoding="utf-8").strip()
        if len(value) >= 32:
            return value
    if not create:
        return None
    return rotate_token()


def rotate_token() -> str:
    f = token_file()
    value = secrets.token_urlsafe(32)
    if f.exists():
        f.unlink()
    f.write_text(value, encoding="utf-8")
    _restrict(f)
    return value
