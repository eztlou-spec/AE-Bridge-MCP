"""Register AE Bridge with AI clients by editing their MCP configuration files.

Rules:
* Only the ``ae-bridge`` entry is added/replaced; every other setting is preserved.
* The original file is copied to ``~/.ae-bridge/backups`` before any change.
* A file that cannot be parsed is never touched (reported as an error instead).
* Writes are atomic (temp file + replace).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from ..core import paths

SERVER_NAME = "ae-bridge"


def server_command() -> tuple[str, list[str]]:
    """Absolute command that starts the MCP server over stdio.

    GUI clients often do not inherit the shell PATH, so an absolute path is used.
    """
    exe = shutil.which("ae-bridge")
    if exe:
        return str(Path(exe).resolve()), ["serve"]
    return str(Path(sys.executable).resolve()), ["-m", "ae_bridge", "serve"]


@dataclass
class Client:
    key: str
    name: str
    kind: str  # "json-mcpServers" | "json-servers" | "toml-codex" | "manual"
    config: Callable[[], Path | None]
    detect: Callable[[], bool]
    notes: str = ""


def _p(*parts: str) -> Path:
    return paths.user_profile().joinpath(*parts)


def _claude_desktop_cfg() -> Path:
    return paths.appdata() / "Claude" / "claude_desktop_config.json"


def _claude_desktop_detect() -> bool:
    pkgs = paths.local_appdata() / "Packages"
    msix = pkgs.exists() and any(pkgs.glob("Claude_*"))
    return (paths.appdata() / "Claude").exists() or msix or (paths.local_appdata() / "AnthropicClaude").exists()


CLIENTS: list[Client] = [
    Client("claude", "Claude Desktop", "json-mcpServers", _claude_desktop_cfg, _claude_desktop_detect,
           "Restart Claude Desktop after configuring."),
    Client("claude-code", "Claude Code", "json-mcpServers", lambda: _p(".claude.json"),
           lambda: _p(".claude.json").exists() or _p(".claude").exists(),
           "User-scope server in ~/.claude.json. Start a new Claude Code session."),
    Client("codex", "OpenAI Codex", "toml-codex", lambda: _p(".codex", "config.toml"),
           lambda: _p(".codex").exists(), "Restart Codex (CLI, IDE extension or app)."),
    Client("gemini", "Gemini CLI", "json-mcpServers", lambda: _p(".gemini", "settings.json"),
           lambda: _p(".gemini", "settings.json").exists() or bool(shutil.which("gemini"))),
    Client("antigravity", "Google Antigravity", "json-mcpServers", lambda: _p(".gemini", "config", "mcp_config.json"),
           lambda: _p(".gemini", "config").exists() or _p(".gemini", "antigravity").exists(),
           "Reload MCP servers in Antigravity (Agent panel > MCP)."),
    Client("cursor", "Cursor", "json-mcpServers", lambda: _p(".cursor", "mcp.json"),
           lambda: _p(".cursor").exists()),
    Client("windsurf", "Windsurf", "json-mcpServers", lambda: _p(".codeium", "windsurf", "mcp_config.json"),
           lambda: _p(".codeium", "windsurf").exists()),
    Client("vscode", "VS Code / GitHub Copilot", "json-servers", lambda: paths.appdata() / "Code" / "User" / "mcp.json",
           lambda: (paths.appdata() / "Code" / "User").exists(), "Copilot Chat in Agent mode picks it up."),
    Client("chatgpt", "ChatGPT (web/desktop)", "manual", lambda: None, lambda: False,
           "ChatGPT only accepts remote HTTPS MCP servers. Run 'ae-bridge serve --http' and expose it through a "
           "tunnel you control; see docs/clients.md. Not configured automatically."),
]
BY_KEY = {c.key: c for c in CLIENTS}


@dataclass
class ConfigResult:
    client: str
    ok: bool
    changed: bool
    path: str
    message: str


def _backup(path: Path, client: str) -> Path | None:
    if not path.exists():
        return None
    dst = paths.backups_dir() / f"{client}-{time.strftime('%Y%m%d-%H%M%S')}-{path.name}"
    shutil.copy2(path, dst)
    return dst


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".ae-bridge.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _entry(kind: str) -> dict:
    cmd, args = server_command()
    e: dict = {"command": cmd, "args": args}
    if kind == "json-servers":
        e = {"type": "stdio", **e}
    return e


def _configure_json(client: Client, path: Path, remove: bool) -> ConfigResult:
    top = "servers" if client.kind == "json-servers" else "mcpServers"
    data: dict = {}
    if path.exists():
        raw = path.read_text(encoding="utf-8-sig")
        if raw.strip():
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as e:
                return ConfigResult(client.key, False, False, str(path), f"Existing file is not valid JSON ({e}); left untouched.")
        if not isinstance(data, dict):
            return ConfigResult(client.key, False, False, str(path), "Unexpected file layout; left untouched.")
    servers = data.get(top)
    if servers is None:
        servers = {}
    if not isinstance(servers, dict):
        return ConfigResult(client.key, False, False, str(path), f"'{top}' is not an object; left untouched.")
    if remove:
        if SERVER_NAME not in servers:
            return ConfigResult(client.key, True, False, str(path), "Not configured.")
        del servers[SERVER_NAME]
    else:
        new = _entry(client.kind)
        if servers.get(SERVER_NAME) == new:
            return ConfigResult(client.key, True, False, str(path), "Already configured.")
        servers[SERVER_NAME] = new
    data[top] = servers
    _backup(path, client.key)
    _atomic_write(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    return ConfigResult(client.key, True, True, str(path), "Removed." if remove else "Configured.")


_TOML_HEADER = re.compile(r"^\s*\[\[?\s*([^\]]+?)\s*\]\]?\s*(#.*)?$")


def _toml_quote(s: str) -> str:
    return json.dumps(s)  # JSON string syntax is valid TOML basic-string syntax


def _strip_codex_table(text: str) -> tuple[str, bool]:
    """Remove [mcp_servers.ae-bridge] and its sub-tables from TOML text."""
    lines = text.splitlines(keepends=True)
    out, skipping, found = [], False, False
    names = {f"mcp_servers.{SERVER_NAME}", f'mcp_servers."{SERVER_NAME}"'}
    for ln in lines:
        m = _TOML_HEADER.match(ln)
        if m:
            name = m.group(1).replace(" ", "")
            skipping = any(name == n or name.startswith(n + ".") for n in names)
            found = found or skipping
        if not skipping:
            out.append(ln)
    return "".join(out), found


def _configure_codex(client: Client, path: Path, remove: bool) -> ConfigResult:
    import tomllib

    text = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        return ConfigResult(client.key, False, False, str(path), f"Existing file is not valid TOML ({e}); left untouched.")
    stripped, found = _strip_codex_table(text)
    if remove:
        if not found:
            return ConfigResult(client.key, True, False, str(path), "Not configured.")
        new_text = stripped
    else:
        cmd, args = server_command()
        block = (
            f"\n[mcp_servers.{SERVER_NAME}]\n"
            f"command = {_toml_quote(cmd)}\n"
            f"args = [{', '.join(_toml_quote(a) for a in args)}]\n"
            f"startup_timeout_sec = 30\n"
            f"tool_timeout_sec = 300\n"
        )
        new_text = stripped.rstrip("\n") + ("\n" if stripped.strip() else "") + block
        if new_text == text:
            return ConfigResult(client.key, True, False, str(path), "Already configured.")
    tomllib.loads(new_text)  # never write something we cannot parse back
    _backup(path, client.key)
    _atomic_write(path, new_text)
    return ConfigResult(client.key, True, True, str(path), "Removed." if remove else "Configured.")


def configure(key: str, remove: bool = False) -> ConfigResult:
    client = BY_KEY.get(key)
    if client is None:
        return ConfigResult(key, False, False, "", f"Unknown client '{key}'. Known: {', '.join(BY_KEY)}")
    if client.kind == "manual":
        return ConfigResult(key, False, False, "", client.notes)
    path = client.config()
    assert path is not None
    try:
        if client.kind == "toml-codex":
            return _configure_codex(client, path, remove)
        return _configure_json(client, path, remove)
    except OSError as e:
        return ConfigResult(key, False, False, str(path), f"Could not write: {e}")


def is_configured(key: str) -> bool:
    client = BY_KEY[key]
    path = client.config()
    if path is None or not path.exists():
        return False
    try:
        text = path.read_text(encoding="utf-8-sig")
        if client.kind == "toml-codex":
            return _strip_codex_table(text)[1]
        data = json.loads(text)
        top = "servers" if client.kind == "json-servers" else "mcpServers"
        return SERVER_NAME in (data.get(top) or {})
    except (OSError, ValueError):
        return False


def detected_clients() -> list[Client]:
    return [c for c in CLIENTS if c.kind != "manual" and c.detect()]
