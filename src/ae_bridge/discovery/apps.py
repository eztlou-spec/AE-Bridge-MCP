"""Detect installed engineering applications (Windows registry, read-only)."""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass

from ..adapters.catalog import APPS, AppSpec

_UNINSTALL_KEYS = [
    r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
    r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
]


@dataclass
class InstalledApp:
    spec: AppSpec
    display_name: str
    version: str          # product year/major, e.g. "2026"
    build: str            # DisplayVersion from registry
    location: str


def installed_programs() -> list[tuple[str, str, str]]:
    """(DisplayName, DisplayVersion, InstallLocation) for every installed program."""
    if sys.platform != "win32":
        return []
    import winreg

    seen: set[str] = set()
    out: list[tuple[str, str, str]] = []
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for path in _UNINSTALL_KEYS:
            try:
                root = winreg.OpenKey(hive, path)
            except OSError:
                continue
            with root:
                for i in range(winreg.QueryInfoKey(root)[0]):
                    try:
                        with winreg.OpenKey(root, winreg.EnumKey(root, i)) as k:
                            name = _val(k, "DisplayName")
                            if not name or name in seen:
                                continue
                            seen.add(name)
                            out.append((name, _val(k, "DisplayVersion"), _val(k, "InstallLocation")))
                    except OSError:
                        continue
    return out


def _val(key, name: str) -> str:
    import winreg

    try:
        return str(winreg.QueryValueEx(key, name)[0])
    except OSError:
        return ""


def detect_apps(programs: list[tuple[str, str, str]] | None = None) -> list[InstalledApp]:
    programs = installed_programs() if programs is None else programs
    found: list[InstalledApp] = []
    seen: set[tuple[str, str]] = set()
    for spec in APPS:
        rx = re.compile(spec.detect, re.IGNORECASE)
        for name, build, loc in programs:
            m = rx.search(name)
            if not m:
                continue
            year = next((g for g in m.groups() if g and re.fullmatch(r"\d{1,4}", g)), "") if m.groups() else ""
            if not year:
                y = re.search(r"(20\d\d)", name)
                year = y.group(1) if y else (build.split(".")[0] if build else "")
            if (spec.key, year) in seen:
                continue
            seen.add((spec.key, year))
            found.append(InstalledApp(spec, name, year, build, loc))
    return found
