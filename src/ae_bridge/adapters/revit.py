"""Revit adapter: talks to the AE Bridge add-in running inside Revit, and installs it."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..core import paths
from ..core.protocol import BridgeClient, BridgeError, BridgeInfo, running_bridges
from ..security.token import get_token

APP = "revit"
ADDIN_ID = "6E2C1B7A-4E0B-4C61-9A43-AEB12D6E0001"
SUPPORTED = ("2023", "2024", "2025", "2026")  # 2025/2026: net8; 2023/2024: net48 (+ System.Text.Json beside it)
LIVE_TESTED = ("2026",)


# ----------------------------------------------------------------- runtime calls

def bridges() -> list[BridgeInfo]:
    return running_bridges(APP)


def pick_bridge(version: str | None = None) -> BridgeInfo:
    live = bridges()
    if version:
        live = [b for b in live if b.version == version]
    if not live:
        raise BridgeError(
            "revit_not_connected",
            "Revit is not connected. Make sure Revit is open (with the AE Bridge add-in loaded - see the "
            "'AE Bridge' ribbon tab). If the add-in is not installed run: ae-bridge install revit",
        )
    # Most recently started instance wins when several are open.
    return sorted(live, key=lambda b: b.file.stat().st_mtime)[-1]


def call(method: str, params: dict[str, Any] | None = None, timeout: float = 120.0, version: str | None = None) -> Any:
    b = pick_bridge(version)
    token = get_token(create=False)
    if not token:
        raise BridgeError("no_token", "No AE Bridge token. Run: ae-bridge setup")
    return BridgeClient(b.port, token).call(method, params or {}, timeout=timeout)


# ----------------------------------------------------------------- installation

def addins_root() -> Path:
    return paths.appdata() / "Autodesk" / "Revit" / "Addins"


def revit_install_dir(version: str) -> Path:
    return Path(os.environ.get("ProgramW6432", r"C:\Program Files")) / "Autodesk" / f"Revit {version}"


def _package_root() -> Path:
    """Folder holding bridge sources/binaries: inside the wheel, or the repo checkout."""
    here = Path(__file__).resolve()
    packaged = here.parent.parent / "_bridges" / "revit"
    if packaged.exists():
        return packaged
    return here.parents[3] / "bridges" / "revit"


def prebuilt_dll(version: str) -> Path | None:
    p = _package_root() / "dist" / version / "AEBridge.Revit.dll"
    return p if p.exists() else None


def dotnet_exe() -> str | None:
    exe = shutil.which("dotnet")
    if exe:
        return exe
    p = Path(os.environ.get("ProgramW6432", r"C:\Program Files")) / "dotnet" / "dotnet.exe"
    return str(p) if p.exists() else None


def build_from_source(version: str) -> Path:
    dotnet = dotnet_exe()
    if not dotnet:
        raise RuntimeError("No prebuilt Revit bridge for this version and the .NET SDK is not installed to build it.")
    proj = _package_root() / "src" / "AEBridge.Revit.csproj"
    if not proj.exists():
        raise RuntimeError(f"Bridge source not found: {proj}")
    out = paths.home() / "build" / f"revit-{version}"
    artifacts = paths.home() / "build" / "artifacts"
    cmd = [dotnet, "build", str(proj), "-c", "Release", f"-p:RevitVersion={version}",
           "--artifacts-path", str(artifacts), "-o", str(out), "-nologo", "-v", "q"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    dll = out / "AEBridge.Revit.dll"
    if r.returncode != 0 or not dll.exists():
        tail = "\n".join((r.stdout + r.stderr).splitlines()[-15:])
        raise RuntimeError(f"Building the Revit bridge failed:\n{tail}")
    return dll


MANIFEST = """<?xml version="1.0" encoding="utf-8"?>
<RevitAddIns>
  <AddIn Type="Application">
    <Name>AE Bridge MCP</Name>
    <Assembly>{assembly}</Assembly>
    <AddInId>{addin_id}</AddInId>
    <FullClassName>AEBridge.Revit.App</FullClassName>
    <VendorId>AEBR</VendorId>
    <VendorDescription>AE Bridge MCP - https://ahmedeztlou.com</VendorDescription>
  </AddIn>
</RevitAddIns>
"""


@dataclass
class InstallResult:
    version: str
    ok: bool
    message: str
    restart_required: bool = False


def revit_running() -> bool:
    if sys.platform != "win32":
        return False
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Revit.exe", "/NH"], capture_output=True, text=True)
    return "Revit.exe" in r.stdout


def installed_versions() -> list[str]:
    root = addins_root()
    return sorted(v.name for v in root.glob("*") if (v / "AEBridge.addin").exists()) if root.exists() else []


def install(version: str) -> InstallResult:
    if version not in SUPPORTED:
        return InstallResult(version, False, f"Revit {version} is not supported yet (supported: {', '.join(SUPPORTED)}).")
    if not (revit_install_dir(version) / "RevitAPI.dll").exists():
        return InstallResult(version, False, f"Revit {version} is not installed.")
    try:
        dll = prebuilt_dll(version) or build_from_source(version)
    except RuntimeError as e:
        return InstallResult(version, False, str(e))
    target_dir = addins_root() / version / "AEBridge"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / "AEBridge.Revit.dll"
    try:
        # The add-in plus any runtime libraries it needs (net48 builds ship System.Text.Json etc.).
        for f in dll.parent.iterdir():
            if f.suffix.lower() in (".dll", ".pdb") and (f.name.startswith("AEBridge.") or version < "2025"):
                shutil.copy2(f, target_dir / f.name)
    except PermissionError:
        return InstallResult(version, False, "The add-in file is in use. Close Revit and run the command again.")
    manifest = addins_root() / version / "AEBridge.addin"
    manifest.write_text(MANIFEST.format(assembly=str(target), addin_id=ADDIN_ID), encoding="utf-8")
    get_token(create=True)
    running = revit_running()
    note = "" if version in LIVE_TESTED else " [not yet verified live on this Revit version]"
    return InstallResult(version, True, f"Installed to {target_dir}{note}", restart_required=running)


def uninstall(version: str) -> InstallResult:
    manifest = addins_root() / version / "AEBridge.addin"
    folder = addins_root() / version / "AEBridge"
    try:
        if manifest.exists():
            manifest.unlink()
        if folder.exists():
            shutil.rmtree(folder)
    except PermissionError:
        return InstallResult(version, False, "Files are in use. Close Revit and try again.")
    return InstallResult(version, True, "Removed.", restart_required=revit_running())
