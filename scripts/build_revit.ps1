# Builds the AE Bridge Revit add-in into bridges/revit/dist/<version>/.
# Usage: powershell -File scripts/build_revit.ps1 [-Versions 2025,2026]
# Needs the .NET 8 SDK and the matching Revit installed (for RevitAPI.dll references).
param([string[]]$Versions = @("2025", "2026"))
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$proj = Join-Path $root "bridges\revit\src\AEBridge.Revit.csproj"
$dotnet = (Get-Command dotnet -ErrorAction SilentlyContinue).Source
if (-not $dotnet) { $dotnet = "C:\Program Files\dotnet\dotnet.exe" }
foreach ($v in $Versions) {
    $api = "C:\Program Files\Autodesk\Revit $v\RevitAPI.dll"
    if (-not (Test-Path $api)) { Write-Host "[SKIP] Revit $v not installed"; continue }
    $out = Join-Path $root "bridges\revit\dist\$v"
    $art = Join-Path $env:TEMP "ae-bridge-artifacts-$v"
    & $dotnet build $proj -c Release "-p:RevitVersion=$v" --artifacts-path $art -o $out -nologo -v q
    if ($LASTEXITCODE -ne 0) { throw "Build failed for Revit $v" }
    Get-ChildItem $out | Where-Object { $_.Name -notmatch '^AEBridge\.Revit\.(dll|pdb)$' } | Remove-Item -Force
    Write-Host "[ OK ] Revit $v -> $out"
}
