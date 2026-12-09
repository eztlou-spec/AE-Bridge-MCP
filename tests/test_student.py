"""Student-facing commands: doctor --fix, examples, and the new Revit detailing tools' wiring."""
import asyncio

import pytest

from ae_bridge.cli import main as cli


def test_examples_all_languages(capsys):
    for lang, probe in (("en", "LEVEL 1"), ("ar", "المستوى ١"), ("tr", "SEVİYE 1")):
        assert cli.main(["examples", "--lang", lang]) == 0
        text = capsys.readouterr().out
        assert probe in text and "<!--" not in text


def test_doctor_fix_recreates_token_and_installs(monkeypatch, isolated_home, capsys):
    from ae_bridge.adapters.catalog import BY_KEY
    from ae_bridge.discovery.apps import InstalledApp
    from ae_bridge.security import token

    fake = [InstalledApp(BY_KEY["3dsmax"], "Autodesk 3ds Max 2026", "2026", "28.0", "")]
    monkeypatch.setattr(cli, "detect_apps", lambda: fake)
    monkeypatch.setattr(cli.cc, "detected_clients", lambda: [])
    assert token.get_token(create=False) is None
    assert cli.main(["doctor", "--fix"]) == 0
    out = capsys.readouterr().out
    assert "Created the security token" in out and "3ds Max 2026: installed" in out
    assert token.get_token(create=False)
    # Second run: nothing left to fix for 3ds Max.
    cli.main(["doctor", "--fix"])
    assert "3ds Max 2026: installed" not in capsys.readouterr().out


def test_new_revit_tools_registered():
    from ae_bridge.server import app

    names = {t.name for t in asyncio.run(app.mcp.list_tools())}
    for n in ("revit_create_stairs", "revit_create_railing", "revit_create_opening", "revit_tag",
              "revit_create_dimension", "revit_create_pipe", "revit_create_duct"):
        assert n in names
    assert {"opening.create", "tag.create", "dimension.create", "pipe.create"} <= app._BATCHABLE
    assert "stairs.create" not in app._BATCHABLE  # stairs use their own edit scope


def test_new_revit_methods_exist_in_addin():
    import re
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "bridges" / "revit" / "src" / "Commands.cs").read_text(encoding="utf-8-sig")
    have = set(re.findall(r'\["([a-z_.0-9]+)"\] = ', src))
    from ae_bridge.server import app

    sent = set(app._BATCHABLE) | {"stairs.create", "railing.create", "opening.create", "tag.create",
                                  "dimension.create", "pipe.create", "duct.create"}
    assert not (sent - have), sent - have


@pytest.mark.parametrize("version", ["2023", "2024", "2025", "2026"])
def test_prebuilt_revit_binaries_present(version):
    from ae_bridge.adapters import revit

    dll = revit.prebuilt_dll(version)
    assert dll is not None
    if version < "2025":
        assert (dll.parent / "System.Text.Json.dll").exists()
