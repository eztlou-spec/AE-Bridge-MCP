"""Filesystem locations used by AE Bridge.

Everything lives under one per-user folder (default ``~/.ae-bridge``) so it can be
inspected, backed up or removed in one place. ``AE_BRIDGE_HOME`` overrides it
(tests use this to stay isolated from the real user profile).
"""
from __future__ import annotations

import os
from pathlib import Path


def home() -> Path:
    override = os.environ.get("AE_BRIDGE_HOME")
    p = Path(override) if override else Path.home() / ".ae-bridge"
    p.mkdir(parents=True, exist_ok=True)
    return p


def bridges_dir() -> Path:
    """Running bridges announce themselves here (one JSON file per process)."""
    p = home() / "bridges"
    p.mkdir(parents=True, exist_ok=True)
    return p


def logs_dir() -> Path:
    p = home() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def backups_dir() -> Path:
    p = home() / "backups"
    p.mkdir(parents=True, exist_ok=True)
    return p


def default_output_dir() -> Path:
    """Default folder for exports/screenshots. Always inside the user profile."""
    override = os.environ.get("AE_BRIDGE_OUTPUT")
    p = Path(override) if override else Path.home() / "Documents" / "AE-Bridge"
    p.mkdir(parents=True, exist_ok=True)
    return p


def user_profile() -> Path:
    """The user's profile root. Client configs are resolved relative to this.

    ``AE_BRIDGE_PROFILE`` lets tests point client configuration at a temp folder.
    """
    override = os.environ.get("AE_BRIDGE_PROFILE")
    return Path(override) if override else Path.home()


def appdata() -> Path:
    if os.environ.get("AE_BRIDGE_PROFILE"):
        return user_profile() / "AppData" / "Roaming"
    return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))


def local_appdata() -> Path:
    if os.environ.get("AE_BRIDGE_PROFILE"):
        return user_profile() / "AppData" / "Local"
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
