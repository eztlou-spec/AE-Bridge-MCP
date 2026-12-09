# Builds the AE Bridge Revit add-in into bridges/revit/dist/<version>/.
# Usage: powershell -File scripts/build_revit.ps1 [-Versions 2023,2024,2025,2026]
# Needs only the .NET 8 SDK. A locally installed Revit is used for API references when present;
# otherwise reference-only NuGet packages (Nice3point.Revit.Api.*) are used.
#   2025/2026 -> net8.0-windows (one DLL)
#   2023/2024 -> net48 (DLL + System.Text.Json and its dependencies, loaded from the add-in folder)
param([string[]]$Versions = @("2023", "2024", "2025", "2026"))
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$proj = Join-Path $root "bridges\revit\src\AEBridge.Revit.csproj"
$dotnet = (Get-Command dotnet -ErrorAction SilentlyContinue).Source
if (-not $dotnet) { $dotnet = "C:\Program Files\dotnet\dotnet.exe" }
foreach ($v in $Versions) {
    $out = Join-Path $root "bridges\revit\dist\$v"
    $art = Join-Path $env:TEMP "ae-bridge-artifacts-$v"
    if (Test-Path $out) { Remove-Item $out -Recurse -Force }
    & $dotnet build $proj -c Release "-p:RevitVersion=$v" --artifacts-path $art -o $out -nologo -v q
    if ($LASTEXITCODE -ne 0) { throw "Build failed for Revit $v" }
    # Keep the add-in and the runtime libraries it needs; drop build metadata.
    Get-ChildItem $out | Where-Object { $_.Extension -notin ".dll", ".pdb" } | Remove-Item -Force
    $src = if (Test-Path "C:\Program Files\Autodesk\Revit $v\RevitAPI.dll") { "local Revit" } else { "NuGet reference assemblies" }
    Write-Host "[ OK ] Revit $v -> $out  (API: $src)"
}
