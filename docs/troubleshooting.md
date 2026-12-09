# Troubleshooting

Run `ae-bridge doctor` first — it checks Python, the MCP SDK, Revit versions, the add-in, the token,
live connections and shows the last lines of the Revit bridge log.

| Symptom | Fix |
|---|---|
| `ae-bridge` is not recognized | Run `uv tool update-shell`, then open a new PowerShell window. |
| "Revit is not connected" | Revit must be open. Look for the **AE Bridge** tab. If missing: close Revit, `ae-bridge install revit`, reopen and click **Always Load**. |
| Revit asks "publisher could not be verified" | Expected for unsigned add-ins. Click **Always Load**. It returns after each add-in update. |
| "The add-in file is in use" during install | Close Revit, run the command again. |
| Timeout: "Revit did not run the request in time" | A dialog or edit mode (sketch, family editor) is open in Revit. Finish or cancel it. |
| "Invalid or missing token" | Run `ae-bridge setup` (or `repair`). |
| AI assistant does not show AE Bridge tools | Restart the assistant. Check `ae-bridge clients`. |
| "Writing to … is not allowed" | Exports are limited to `Documents\AE-Bridge`. Allow another folder: `ae-bridge allow-folder D:\Exports`. |
| "AE Bridge is in read-only mode" | `ae-bridge permissions write`. |
| Windows "Smart App Control blocked this file" | Smart App Control can block unsigned DLLs. Retry later or install a signed release; do not disable security features just for this. |
| Type not found (door/window/column) | Ask the AI to call `revit_list_types` for that category, or load the family in Revit first. |

Logs: `%USERPROFILE%\.ae-bridge\logs\revit-bridge.log` (add-in) and `audit.jsonl` (tool calls).
Client config backups: `%USERPROFILE%\.ae-bridge\backups`.
