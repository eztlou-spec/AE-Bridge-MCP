# Publishes AE Bridge MCP to GitHub (maintainer tool, run by the project owner).
#   1. Signs in to GitHub if needed (you approve in the browser).
#   2. Puts your GitHub username into the docs / install prompt / pyproject.
#   3. Commits with your private GitHub "noreply" e-mail.
#   4. Creates the repository, pushes main and tag vX.Y.Z (the Release workflow then builds the release).
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\publish_release.ps1 [-Visibility public|private]
param([ValidateSet("public", "private")][string]$Visibility = "public",
      [string]$RepoName = "AE-Bridge-MCP")
# "Continue": Windows PowerShell 5.1 turns any stderr text of gh/git into a fatal error under "Stop".
# Every native call below is checked through $LASTEXITCODE instead.
$ErrorActionPreference = "Continue"
Set-Location (Split-Path -Parent $PSScriptRoot)
$gh = (Get-Command gh -ErrorAction SilentlyContinue).Source
if (-not $gh) { $gh = "C:\Program Files\GitHub CLI\gh.exe" }
$git = (Get-Command git -ErrorAction SilentlyContinue).Source
if (-not $git) { $git = "C:\Program Files\Git\cmd\git.exe" }

function Step($m) { Write-Host "`n== $m" -ForegroundColor Cyan }

Step "GitHub sign-in"
& $gh auth status *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Answer Y to the first question, then enter the one-time code in the browser."
    Write-Host "Keep this window open until it says 'Logged in as ...'." -ForegroundColor Yellow
    & $gh auth login --hostname github.com --git-protocol https --web
    if ($LASTEXITCODE -ne 0) { throw "GitHub sign-in did not complete. Run this script again." }
}
& $gh auth setup-git
$login = "$(& $gh api user --jq .login)".Trim()
if (-not $login) { throw "Could not read your GitHub account." }
$id = (& $gh api user --jq .id).Trim()
$name = (& $gh api user --jq '.name // .login').Trim()
Write-Host "Signed in as $login" -ForegroundColor Green

Step "Checking that $login/$RepoName does not exist yet"
& $gh repo view "$login/$RepoName" *> $null
if ($LASTEXITCODE -eq 0) { throw "$login/$RepoName already exists. Nothing was changed." }

Step "Writing the repository address into the documentation"
$files = & $git ls-files --cached --others --exclude-standard | Where-Object { $_ -match '\.(md|toml|py|yml)$' }
$n = 0
foreach ($f in $files) {
    $t = [IO.File]::ReadAllText($f)
    if ($t.Contains("GITHUB-USERNAME")) {
        [IO.File]::WriteAllText($f, $t.Replace("GITHUB-USERNAME", $login), (New-Object Text.UTF8Encoding $false))
        $n++
    }
}
Write-Host "Updated $n files"

$version = (Select-String -Path pyproject.toml -Pattern '^version = "(.+)"').Matches[0].Groups[1].Value
Step "Committing version $version"
& $git config user.name $name
& $git config user.email "$id+$login@users.noreply.github.com"
& $git add -A
& $git commit -q -m "AE Bridge MCP $version" -m "First public preview. Revit 2026 bridge tested live (41/41); see docs/test-report.md."
if ($LASTEXITCODE -ne 0) { throw "git commit failed" }
& $git tag -a "v$version" -m "AE Bridge MCP $version"

Step "Creating $Visibility repository and pushing"
& $gh repo create "$login/$RepoName" "--$Visibility" --source . --remote origin --push `
    --description "Connect. Design. Automate. - MCP server connecting AI assistants to Revit and other design applications" `
    --homepage "https://ahmedeztlou.com"
if ($LASTEXITCODE -ne 0) { throw "Creating the repository failed" }
& $git push origin "v$version"
& $gh repo edit "$login/$RepoName" --add-topic mcp --add-topic revit --add-topic bim --add-topic autodesk --add-topic architecture --add-topic ai

Step "Done"
Write-Host "Repository: https://github.com/$login/$RepoName" -ForegroundColor Green
Write-Host "Release build: https://github.com/$login/$RepoName/actions"
Write-Host "Students install with:  uv tool install git+https://github.com/$login/$RepoName.git"
