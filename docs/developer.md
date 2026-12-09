# Developer guide

```powershell
uv venv --python 3.12
uv pip install -e ".[http,dev]"
.venv\Scripts\python -m pytest -q            # unit + MCP stdio tests against a fake bridge
powershell -File scripts\build_revit.ps1      # needs .NET 8 SDK + Revit installed
.venv\Scripts\python scripts\e2e_revit.py     # LIVE test: Revit must be open (creates a new test project)
```

* Tests isolate everything with `AE_BRIDGE_HOME`, `AE_BRIDGE_PROFILE`, `AE_BRIDGE_OUTPUT`.
* The add-in must be rebuilt and Revit restarted after C# changes (Revit locks the DLL).
* Release flow: run `scripts/build_revit.ps1` on a machine with each Revit version, commit
  `bridges/revit/dist/<ver>/`, tag `vX.Y.Z`; the release workflow builds the wheel. CI cannot build
  the add-in because Autodesk's API DLLs are not redistributable.
* Keep `catalog.py` statuses honest: only mark `tested` after a recorded live run (`docs/test-report.md`).
* Bridge methods: add to `Commands.Map` in C#, expose a typed tool in `server/app.py`, and add it to
  `_BATCHABLE` if it is a safe write.
