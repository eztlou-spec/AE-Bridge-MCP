"""User settings stored in ``~/.ae-bridge/settings.json``."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import paths

PERMISSION_LEVELS = ("read", "write")


@dataclass
class Settings:
    # "read": only inspection tools run. "write": creation/modification allowed.
    # Destructive tools additionally need a per-call approval code (see security.approval).
    permission: str = "write"
    # Extra folders the AI may write exports into (default output dir is always allowed).
    allowed_output_dirs: list[str] = field(default_factory=list)
    # Seconds to wait for an application to answer one request.
    request_timeout: float = 120.0
    # Units assumed when a tool call does not say ("m", "mm", "cm", "ft", "in").
    default_units: str = "m"

    @staticmethod
    def file() -> Path:
        return paths.home() / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        f = cls.file()
        if not f.exists():
            return cls()
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls()
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        s = cls(**known)
        if s.permission not in PERMISSION_LEVELS:
            s.permission = "read"
        return s

    def save(self) -> None:
        self.file().write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
