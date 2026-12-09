"""``ae-bridge`` command-line interface."""
from __future__ import annotations

import argparse
import asyncio
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from .. import __version__
from ..adapters import apps as other_apps
from ..adapters import installers, revit
from ..adapters.catalog import APPS, BY_KEY
from ..clients import configure as cc
from ..core import paths
from ..core.protocol import BridgeClient, BridgeError, running_bridges
from ..core.settings import Settings
from ..discovery.apps import detect_apps
from ..security.token import get_token, rotate_token

OK, BAD, WARN, INFO = "[ OK ]", "[FAIL]", "[WARN]", "[ .. ]"

# apps whose bridge can be installed by this version
INSTALLABLE = {"revit": revit, **installers.INSTALLERS}


def _covers(key: str) -> tuple[str, ...]:
    b = other_apps.BY_KEY.get(key)
    return b.covers if b else (key,)


def out(tag: str, msg: str) -> None:
    print(f"{tag} {msg}", flush=True)


def head(msg: str) -> None:
    print(f"\n== {msg}", flush=True)


# ------------------------------------------------------------------ commands

def cmd_apps(_a) -> int:
    installed = detect_apps()
    live = running_bridges()
    head("Installed applications")
    if not installed:
        out(INFO, "No supported design applications detected.")
    for a in installed:
        conn = [b for b in live if b.app == a.spec.key and (not a.version or b.version == a.version)]
        state = "connected" if conn else ""
        out(OK, f"{a.spec.name} {a.version}  ({a.build})  integration: {a.spec.status} {state}")
    head("Integration status of all known applications")
    for s in APPS:
        print(f"  {s.name:<28} {s.status:<13} {s.api}")
    return 0


def _install_app(key: str) -> tuple[int, bool]:
    """Returns (failures, restart_needed)."""
    spec = BY_KEY.get(key)
    if spec is None:
        out(BAD, f"Unknown application '{key}'.")
        return 1, False
    mod = INSTALLABLE.get(key)
    if mod is None:
        out(WARN, f"{spec.name}: no bridge available yet (status: {spec.status}).")
        return 0, False
    covers = _covers(key)
    versions = sorted({a.version for a in detect_apps() if a.spec.key in covers})
    if not versions:
        out(INFO, f"{spec.name} is not installed on this computer (skipped).")
        return 0, False
    if getattr(mod, "SUPPORTED", None) == ("",):
        versions = [""]  # Fusion: one add-in for every version
    elif key == "autocad":
        versions = [v for v in versions if v in mod.SUPPORTED][:1] or versions[:1]  # one bundle serves all R25 products
    fails, restart = 0, False
    note = "" if key == "revit" else " [experimental: not yet verified in the real application]"
    for v in versions:
        r = mod.install(v)
        label = f"{spec.name} {v}".strip()
        out(OK if r.ok else BAD, f"{label}: {r.message}{note if r.ok else ''}")
        fails += 0 if r.ok else 1
        if r.restart_required:
            out(WARN, f"{spec.name} is running: restart it to load AE Bridge.")
        restart = restart or r.restart_required
    return fails, restart


def cmd_install(a) -> int:
    keys = list(INSTALLABLE) if a.all or not a.app else [a.app]
    fails, restart = 0, False
    for k in keys:
        f, r = _install_app(k)
        fails += f
        restart = restart or r
    return 1 if fails else 0


def cmd_uninstall(a) -> int:
    keys = [a.app] if a.app else list(INSTALLABLE)
    for k in keys:
        mod = INSTALLABLE.get(k)
        if not mod:
            continue
        for v in mod.installed_versions():
            r = mod.uninstall(v)
            out(OK if r.ok else BAD, f"{BY_KEY[k].name} {v}: {r.message}")
    if a.clients or not a.app:
        for c in cc.CLIENTS:
            if c.kind != "manual" and cc.is_configured(c.key):
                r = cc.configure(c.key, remove=True)
                out(OK if r.ok else BAD, f"{c.name}: {r.message} {r.path}")
    out(INFO, f"Settings, token and logs are kept in {paths.home()} (delete the folder to remove them).")
    out(INFO, "Remove the program itself with: uv tool uninstall ae-bridge-mcp")
    return 0


def cmd_clients(_a) -> int:
    head("AI clients")
    for c in cc.CLIENTS:
        if c.kind == "manual":
            out(INFO, f"{c.name}: manual - {c.notes}")
            continue
        found = c.detect()
        conf = cc.is_configured(c.key)
        tag = OK if conf else (WARN if found else INFO)
        state = "configured" if conf else ("detected, not configured" if found else "not detected")
        out(tag, f"{c.name:<26} {state:<26} {c.config()}")
    return 0


def cmd_configure(a) -> int:
    if a.all or not a.client:
        targets = [c.key for c in cc.detected_clients()]
        if not targets:
            out(WARN, "No supported AI clients detected. Name one explicitly, e.g. ae-bridge configure claude")
            return 1
    else:
        targets = [a.client]
    fails = 0
    for k in targets:
        r = cc.configure(k, remove=a.remove)
        name = cc.BY_KEY[k].name if k in cc.BY_KEY else k
        out(OK if r.ok else BAD, f"{name}: {r.message} {r.path}")
        if r.ok and r.changed and k in cc.BY_KEY and cc.BY_KEY[k].notes:
            out(INFO, f"    {cc.BY_KEY[k].notes}")
        fails += 0 if r.ok else 1
    return 1 if fails else 0


def _test_bridges() -> tuple[int, int]:
    token = get_token(create=False)
    good = bad = 0
    live = running_bridges()
    if not live:
        out(INFO, "No application bridge is running (open Revit to test the connection).")
    for b in live:
        try:
            pong = BridgeClient(b.port, token or "").call("bridge.ping", {}, timeout=10)
            out(OK, f"{b.label} reachable on 127.0.0.1:{b.port} (protocol {b.protocol})")
            info = BridgeClient(b.port, token or "").call("app.info", {}, timeout=60)
            doc = info.get("active_document") or "no document open"
            out(OK, f"{b.label} API responding - build {info.get('build')}, active document: {doc}")
            good += 1
        except BridgeError as e:
            out(BAD, f"{b.label}: {e}")
            bad += 1
    return good, bad


async def _mcp_selftest() -> list[str]:
    """Start the real stdio server as a subprocess and talk MCP to it."""
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    cmd, args = cc.server_command()
    params = StdioServerParameters(command=cmd, args=args)
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            res = await s.call_tool("app_status", {"app": "revit"})
            text = res.content[0].text if res.content else ""
            return [t.name for t in tools.tools] + [f"__status__:{text}"]


def cmd_test(_a) -> int:
    head("MCP server self-test (stdio)")
    try:
        names = asyncio.run(_mcp_selftest())
        status = next((n for n in names if n.startswith("__status__:")), "")
        tools = [n for n in names if not n.startswith("__status__:")]
        out(OK, f"MCP server started and answered: {len(tools)} tools available")
        out(INFO, f"app_status(revit) -> {status[11:][:300]}")
    except Exception as e:  # noqa: BLE001 - report any failure to the user
        out(BAD, f"MCP server self-test failed: {e!r}")
        return 1
    head("Application bridges")
    good, bad = _test_bridges()
    return 1 if bad else 0


def cmd_status(_a) -> int:
    s = Settings.load()
    head(f"AE Bridge MCP {__version__}")
    out(INFO, f"Home: {paths.home()}")
    out(INFO, f"Permission mode: {s.permission}")
    out(OK if get_token(create=False) else BAD, "Bridge token present" if get_token(create=False) else "No token - run ae-bridge setup")
    for v in revit.installed_versions():
        out(OK, f"Revit {v} add-in installed")
    for b in running_bridges():
        out(OK, f"Live bridge: {b.label} on port {b.port}")
    cmd_clients(_a)
    return 0


def cmd_doctor(_a) -> int:
    head("Environment")
    out(INFO, f"OS: {platform.platform()}")
    out(OK if sys.version_info >= (3, 11) else BAD, f"Python {platform.python_version()} ({sys.executable})")
    try:
        import mcp  # noqa: F401
        from importlib.metadata import version

        out(OK, f"MCP SDK {version('mcp')}")
    except Exception as e:  # noqa: BLE001
        out(BAD, f"MCP SDK missing: {e}")
    exe = shutil.which("ae-bridge")
    out(OK if exe else WARN, f"ae-bridge on PATH: {exe or 'no (GUI clients will use the Python path instead)'}")
    out(OK if shutil.which("uv") else WARN, f"uv: {shutil.which('uv') or 'not found (needed for ae-bridge update)'}")
    dn = revit.dotnet_exe()
    out(INFO, f".NET SDK: {dn or 'not found (only needed to build bridges from source)'}")
    head("Revit")
    for a in [x for x in detect_apps() if x.spec.key == "revit"]:
        api = (revit.revit_install_dir(a.version) / "RevitAPI.dll").exists()
        out(OK if api else BAD, f"Revit {a.version} ({a.build}) API {'found' if api else 'missing'}")
        sup = a.version in revit.SUPPORTED
        out(OK if sup else WARN, f"  bridge build for {a.version}: {'supported' if sup else 'not available yet'}")
        if sup:
            pre = revit.prebuilt_dll(a.version)
            out(OK if pre or dn else BAD, f"  binary: {pre or ('will build from source' if dn else 'missing and no .NET SDK')}")
        out(OK if a.version in revit.installed_versions() else WARN,
            f"  add-in {'installed' if a.version in revit.installed_versions() else 'not installed (ae-bridge install revit)'}")
    out(INFO, f"Revit running: {revit.revit_running()}")
    log = paths.logs_dir() / "revit-bridge.log"
    if log.exists():
        tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-5:]
        out(INFO, "Last bridge log lines:")
        for ln in tail:
            print("      " + ln)
    head("Connections")
    _test_bridges()
    cmd_clients(_a)
    fixes = _doctor_fix() if getattr(_a, "fix", False) else []
    if getattr(_a, "fix", False):
        head("Automatic fixes")
        for f in fixes:
            out(OK, f)
        if not fixes:
            out(OK, "Nothing needed fixing.")
    _next_steps()
    return 0


def _doctor_fix() -> list[str]:
    """Repair what can be repaired without asking: token, output folder, missing bridges, client entries."""
    done: list[str] = []
    if not get_token(create=False):
        get_token(create=True)
        done.append("Created the security token")
    paths.default_output_dir()
    detected = detect_apps()
    for key, mod in INSTALLABLE.items():
        covers = _covers(key)
        versions = sorted({a.version for a in detected if a.spec.key in covers})
        if not versions or getattr(mod, "SUPPORTED", ("",)) == ():
            continue
        if key == "revit":
            missing = [v for v in versions if v in revit.SUPPORTED and
                       (v not in revit.installed_versions() or not (revit.addins_root() / v / "AEBridge" / "AEBridge.Revit.dll").exists())]
        else:
            missing = [] if mod.installed_versions() else versions[:1]
        for v in missing:
            if key == "revit" and revit.revit_running():
                done.append(f"Revit {v}: add-in missing but Revit is open - close Revit and run 'ae-bridge doctor --fix' again")
                continue
            try:
                r = mod.install(v)
            except RuntimeError as e:
                done.append(f"{BY_KEY[key].name}: {e}")
                continue
            done.append(f"{BY_KEY[key].name} {v}: {'installed' if r.ok else 'could not install - ' + r.message}".replace("  ", " "))
    for c in cc.detected_clients():
        if c.kind != "manual" and not cc.is_configured(c.key):
            r = cc.configure(c.key)
            done.append(f"{c.name}: {'configured' if r.ok else 'failed - ' + r.message}")
    return done


def _next_steps() -> None:
    """Plain-language advice for the most likely next action."""
    head("What to do now")
    revit_versions = [a.version for a in detect_apps() if a.spec.key == "revit"]
    live = running_bridges("revit")
    if not revit_versions:
        out(INFO, "Revit is not installed on this computer; AE Bridge works with the other detected applications only.")
    elif live:
        out(OK, "Revit is connected. Ask your assistant: \"Check the AE Bridge connection to Revit.\"")
    elif revit.revit_running():
        out(WARN, "Revit is open but the AE Bridge add-in is not running. Close Revit, run 'ae-bridge doctor --fix', "
                  "open Revit again and click 'Always Load' when asked.")
    else:
        out(INFO, "Open Revit. Click 'Always Load' if it asks about AE Bridge; the 'AE Bridge' tab shows the connection.")
    if not any(cc.is_configured(c.key) for c in cc.CLIENTS if c.kind != "manual"):
        out(WARN, "No AI assistant is configured yet. Run: ae-bridge configure <assistant>  (see: ae-bridge clients)")
    out(INFO, "Practice exercises: ae-bridge examples   (Arabic: ae-bridge examples --lang ar)")


def cmd_examples(a) -> int:
    from importlib.resources import files

    text = files("ae_bridge").joinpath("data", "exercises.md").read_text(encoding="utf-8")
    marker = {"en": "<!-- en -->", "ar": "<!-- ar -->", "tr": "<!-- tr -->"}[a.lang]
    part = text.split(marker, 1)[1].split("<!-- end -->", 1)[0]
    print(part.strip())
    return 0


def cmd_setup(a) -> int:
    print(f"AE Bridge MCP {__version__} - Connect. Design. Automate.")
    head("1. System")
    out(OK, f"{platform.system()} {platform.release()} ({platform.machine()}), Python {platform.python_version()}")
    if platform.system() != "Windows":
        out(WARN, "Autodesk desktop integrations require Windows. Only the server and planned cloud adapters apply here.")
    head("2-4. Engineering applications")
    apps = detect_apps()
    for x in apps:
        bkey = "revit" if x.spec.key == "revit" else getattr(other_apps.BY_CATALOG_KEY.get(x.spec.key), "key", None)
        compat = f"bridge available ({x.spec.status})" if bkey else f"integration {x.spec.status}"
        out(OK, f"{x.spec.name} {x.version} ({x.build}) - {compat}")
    if not apps:
        out(INFO, "No supported applications found.")
    head("5. AI assistants")
    clients = cc.detected_clients()
    for c in clients:
        out(OK, f"{c.name} detected")
    if not clients:
        out(INFO, "No AI clients detected automatically.")
    head("Security token")
    get_token(create=True)
    out(OK, f"Token ready ({paths.home() / 'token'}, readable only by you)")
    head("6. Installing application bridges")
    fails, restart = 0, False
    if a.skip_apps:
        out(INFO, "Skipped (--skip-apps).")
    else:
        for key in INSTALLABLE:
            f, r = _install_app(key)
            fails += f
            restart = restart or r
    head("7. Configuring AI assistants")
    configured = []
    if a.skip_clients:
        out(INFO, "Skipped (--skip-clients).")
    else:
        targets = [a.client] if a.client else [c.key for c in clients]
        for k in targets:
            r = cc.configure(k)
            out(OK if r.ok else BAD, f"{cc.BY_KEY[k].name if k in cc.BY_KEY else k}: {r.message} {r.path}")
            if r.ok:
                configured.append(k)
            else:
                fails += 1
    head("8. Dependencies")
    try:
        from importlib.metadata import version

        out(OK, f"MCP SDK {version('mcp')}")
    except Exception as e:  # noqa: BLE001
        out(BAD, f"MCP SDK: {e}")
        fails += 1
    head("9-10. Testing connections")
    if cmd_test(a) != 0:
        fails += 1
    head("11. Next steps")
    if restart:
        out(WARN, "Restart the applications named above so they load AE Bridge (Revit: click 'Always Load' if asked).")
    elif any(x.spec.key == "revit" for x in apps) and not running_bridges("revit"):
        out(INFO, "Open Revit. Click 'Always Load' if asked about the AE Bridge add-in. The 'AE Bridge' tab shows the status.")
    for k in configured:
        note = cc.BY_KEY[k].notes
        out(INFO, f"{cc.BY_KEY[k].name}: {note or 'restart the app to load AE Bridge.'}")
    out(INFO, "Then ask your assistant: \"Check the AE Bridge connection to Revit.\"")
    return 1 if fails else 0


def cmd_repair(a) -> int:
    get_token(create=True)
    for k, mod in INSTALLABLE.items():
        for v in mod.installed_versions() or []:
            r = mod.install(v)
            out(OK if r.ok else BAD, f"{BY_KEY[k].name} {v}: {r.message}")
    for c in cc.CLIENTS:
        if c.kind != "manual" and cc.is_configured(c.key):
            r = cc.configure(c.key)
            out(OK if r.ok else BAD, f"{c.name}: {r.message}")
    return cmd_test(a)


def cmd_update(a) -> int:
    uv = shutil.which("uv")
    if not uv:
        out(BAD, "uv not found. Reinstall with: uv tool install --force <repository URL>")
        return 1
    r = subprocess.run([uv, "tool", "upgrade", "ae-bridge-mcp"])
    if r.returncode != 0:
        out(BAD, "Upgrade failed.")
        return 1
    out(OK, "Program updated. Updating installed bridges...")
    return subprocess.run([shutil.which("ae-bridge") or "ae-bridge", "repair"]).returncode


def cmd_serve(a) -> int:
    if a.http:
        from ..server.http import run_http

        run_http(a.host, a.port, a.allow_remote)
        return 0
    from ..server.app import mcp

    get_token(create=True)
    mcp.run("stdio")
    return 0


def cmd_permissions(a) -> int:
    s = Settings.load()
    if a.mode:
        s.permission = a.mode
        s.save()
    out(OK, f"Permission mode: {s.permission}")
    return 0


def cmd_allow_folder(a) -> int:
    s = Settings.load()
    p = str(Path(a.path).resolve())
    if p not in s.allowed_output_dirs:
        s.allowed_output_dirs.append(p)
        s.save()
    out(OK, f"AI exports may now be written to {p}")
    return 0


def cmd_token(a) -> int:
    if a.rotate:
        rotate_token()
        out(OK, "Token rotated. Restart Revit is NOT required (the add-in reads the token on every request).")
    else:
        out(INFO, f"Token file: {paths.home() / 'token'}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ae-bridge", description="AE Bridge MCP - Connect. Design. Automate.")
    p.add_argument("--version", action="version", version=f"ae-bridge {__version__}")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("setup", help="Detect everything, install bridges, configure AI clients, test")
    s.add_argument("--client", help="Configure only this AI client")
    s.add_argument("--skip-apps", action="store_true")
    s.add_argument("--skip-clients", action="store_true")
    s.set_defaults(fn=cmd_setup)

    sub.add_parser("apps", help="List detected applications and integration status").set_defaults(fn=cmd_apps)

    s = sub.add_parser("install", help="Install an application bridge (e.g. revit)")
    s.add_argument("app", nargs="?")
    s.add_argument("--all", action="store_true")
    s.set_defaults(fn=cmd_install)

    s = sub.add_parser("uninstall", help="Remove bridges and client entries")
    s.add_argument("app", nargs="?")
    s.add_argument("--clients", action="store_true", help="Also remove AI client entries")
    s.set_defaults(fn=cmd_uninstall)

    sub.add_parser("clients", help="List AI clients and configuration state").set_defaults(fn=cmd_clients)

    s = sub.add_parser("configure", help="Register AE Bridge with an AI client")
    s.add_argument("client", nargs="?", help=", ".join(cc.BY_KEY))
    s.add_argument("--all", action="store_true")
    s.add_argument("--remove", action="store_true")
    s.set_defaults(fn=cmd_configure)

    sub.add_parser("status", help="Short status overview").set_defaults(fn=cmd_status)
    s = sub.add_parser("doctor", help="Diagnose problems (--fix repairs what it can)")
    s.add_argument("--fix", action="store_true", help="Install missing bridges, recreate the token, configure detected assistants")
    s.set_defaults(fn=cmd_doctor)

    s = sub.add_parser("examples", help="Practice exercises to try with your AI assistant")
    s.add_argument("--lang", choices=["en", "ar", "tr"], default="en")
    s.set_defaults(fn=cmd_examples)
    sub.add_parser("test", help="Test MCP server and live application connections").set_defaults(fn=cmd_test)
    sub.add_parser("update", help="Update AE Bridge and its bridges").set_defaults(fn=cmd_update)
    sub.add_parser("repair", help="Reinstall bridges and client entries").set_defaults(fn=cmd_repair)

    s = sub.add_parser("serve", help="Run the MCP server (stdio by default)")
    s.add_argument("--http", action="store_true", help="Streamable HTTP instead of stdio")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--allow-remote", action="store_true")
    s.set_defaults(fn=cmd_serve)

    s = sub.add_parser("permissions", help="Show or set permission mode (read/write)")
    s.add_argument("mode", nargs="?", choices=["read", "write"])
    s.set_defaults(fn=cmd_permissions)

    s = sub.add_parser("allow-folder", help="Allow AI exports into another folder")
    s.add_argument("path")
    s.set_defaults(fn=cmd_allow_folder)

    s = sub.add_parser("token", help="Show or rotate the bridge token")
    s.add_argument("--rotate", action="store_true")
    s.set_defaults(fn=cmd_token)
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
    p = build_parser()
    a = p.parse_args(argv)
    if not getattr(a, "fn", None):
        p.print_help()
        return 0
    return int(a.fn(a) or 0)
