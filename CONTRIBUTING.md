# Contributing

Thanks for helping. AE Bridge values **working, verified integrations over long feature lists**.

1. Read [docs/architecture.md](docs/architecture.md) and [docs/developer.md](docs/developer.md).
2. Run the tests: `uv venv --python 3.12; uv pip install -e ".[http,dev]"; .venv\Scripts\python -m pytest -q`.
3. For bridge changes, run the live script against the real application, and include the output in your PR.
4. Never mark an integration `tested` in `src/ae_bridge/adapters/catalog.py` without a recorded live run.
5. Never add a tool that runs arbitrary code, writes outside the allowed folders, or deletes without the approval flow.
6. Use only official, documented application APIs, and respect third-party licenses. Do not commit
   Autodesk (or other vendor) binaries.
7. Write user-facing text in plain English. Translations (Arabic and Turkish) are welcome in `docs/ar` and `docs/tr`.

By contributing you agree your work is released under the MIT License.
