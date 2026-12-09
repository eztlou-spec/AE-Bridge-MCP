# Security

| Protection | How |
|---|---|
| Localhost only | The Revit add-in binds `127.0.0.1` (ports 48910–48929). The Python client refuses non-loopback hosts. HTTP mode binds `127.0.0.1` unless `--allow-remote`. |
| Authentication | 256-bit random token in `%USERPROFILE%\.ae-bridge\token`, ACL reduced to the current user (`icacls /inheritance:r`). Compared in constant time on every request. HTTP mode uses a separate bearer token. `ae-bridge token --rotate` replaces it (no Revit restart needed). |
| Read / write permission | `ae-bridge permissions read` blocks every modifying tool; `write` (default) allows them. |
| Destructive approval | `revit_delete_elements` returns a preview + one-time code (5 min, bound to the exact ids). The AI must show the preview and get the user's yes before using the code. Deletion is excluded from batches. |
| Transactions | Every change runs in a named Revit transaction; failures roll back. Revit errors roll back the whole transaction; warnings are reported back. `revit_batch` wraps steps in a TransactionGroup (all-or-nothing, one Undo). |
| No silent overwrite | New projects get a unique file name; exports go to new files; IFC export is run in a rolled-back transaction; `revit_backup_document` copies the last-saved file without touching the model. AE Bridge never calls Save on your project. |
| Restricted file access | Exports and new projects only inside `Documents\AE-Bridge` or folders the user added with `ae-bridge allow-folder`. Path traversal is resolved and rejected. |
| No arbitrary code | There is no "run script" tool. Only the typed methods listed by `revit_info` exist. |
| Audit log | Every tool call (parameters, success, summary) → `%USERPROFILE%\.ae-bridge\logs\audit.jsonl`; the add-in logs to `revit-bridge.log`. |
| No telemetry | AE Bridge sends nothing to external services. Your AI client sends tool results to its own model provider — that is the client's data policy. |
| Config safety | Client config files are backed up before edits; unparsable files are left untouched. |

Known limits: any process running **as you** can read your token (same as any per-user secret). The
add-in DLL is unsigned, which is why Revit asks to confirm loading it — signing is planned for releases.
