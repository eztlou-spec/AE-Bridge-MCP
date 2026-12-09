import json
import tomllib

from ae_bridge.clients import configure as cc
from ae_bridge.core import paths


def test_json_client_preserves_existing_servers_and_backs_up(isolated_home):
    cfg = paths.user_profile() / ".cursor" / "mcp.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "keep": 1}))
    r = cc.configure("cursor")
    assert r.ok and r.changed
    data = json.loads(cfg.read_text())
    assert data["keep"] == 1 and "other" in data["mcpServers"] and "ae-bridge" in data["mcpServers"]
    assert data["mcpServers"]["ae-bridge"]["args"][-1] == "serve"
    assert any(paths.backups_dir().iterdir())
    assert not cc.configure("cursor").changed  # idempotent
    assert cc.is_configured("cursor")
    r = cc.configure("cursor", remove=True)
    assert r.ok and "ae-bridge" not in json.loads(cfg.read_text())["mcpServers"]


def test_invalid_json_is_left_untouched(isolated_home):
    cfg = paths.user_profile() / ".cursor" / "mcp.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("{ broken")
    r = cc.configure("cursor")
    assert not r.ok and cfg.read_text() == "{ broken"


def test_vscode_uses_servers_key(isolated_home):
    r = cc.configure("vscode")
    assert r.ok
    data = json.loads((paths.appdata() / "Code" / "User" / "mcp.json").read_text())
    assert data["servers"]["ae-bridge"]["type"] == "stdio"


def test_codex_toml_append_replace_remove(isolated_home):
    cfg = paths.user_profile() / ".codex" / "config.toml"
    cfg.parent.mkdir(parents=True)
    original = 'model = "gpt-5"\n\n[mcp_servers.other]\ncommand = "x"\n'
    cfg.write_text(original)
    assert cc.configure("codex").changed
    d = tomllib.loads(cfg.read_text())
    assert d["model"] == "gpt-5" and "other" in d["mcp_servers"] and "ae-bridge" in d["mcp_servers"]
    assert not cc.configure("codex").changed
    # a stale entry with a sub-table is replaced, not duplicated
    cfg.write_text(cfg.read_text() + '\n[mcp_servers.ae-bridge.env]\nX = "1"\n')
    cc.configure("codex")
    d = tomllib.loads(cfg.read_text())
    assert "env" not in d["mcp_servers"]["ae-bridge"]
    cc.configure("codex", remove=True)
    d = tomllib.loads(cfg.read_text())
    assert "ae-bridge" not in d["mcp_servers"] and d["mcp_servers"]["other"]["command"] == "x"


def test_chatgpt_is_manual():
    r = cc.configure("chatgpt")
    assert not r.ok and "HTTPS" in r.message
