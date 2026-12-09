# Builds the AutoCAD bridge (AutoCAD 2025/2026, release series R25) into bridges/autocad/dist/R25.
# Needs only the .NET 8 SDK: Autodesk's reference assemblies come from NuGet (AutoCAD.NET), so AutoCAD
# itself does not have to be installed to build.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$proj = Join-Path $root "bridges\autocad\src\AEBridge.AutoCAD.csproj"
$out = Join-Path $root "bridges\autocad\dist\R25"
$art = Join-Path $env:TEMP "aebridge-autocad-artifacts"
$dotnet = (Get-Command dotnet -ErrorAction SilentlyContinue).Source
if (-not $dotnet) { $dotnet = "C:\Program Files\dotnet\dotnet.exe" }
& $dotnet build $proj -c Release --artifacts-path $art -o $out -nologo -v q
if ($LASTEXITCODE -ne 0) { throw "Build failed" }
Get-ChildItem $out -Exclude "AEBridge.AutoCAD.dll", "AEBridge.AutoCAD.pdb" | Remove-Item -Force
Get-ChildItem $out | Select-Object Name, Length
