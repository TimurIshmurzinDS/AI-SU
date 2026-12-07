<#
.SYNOPSIS
One-command AI-SU deployment for Windows PowerShell.
.EXAMPLE
irm https://raw.githubusercontent.com/TimurIshmurzinDS/AI-SU/main/scripts/quick_deploy.ps1 | iex
#>
[CmdletBinding()]
param(
    [ValidateSet("core", "full")]
    [string]$Profile = "core",
    [string]$TargetDir = "AI-SU",
    [switch]$Build
)

$ErrorActionPreference = "Stop"
$RepoUrl = if ($env:AI_SU_REPO_URL) { $env:AI_SU_REPO_URL } else { "https://github.com/TimurIshmurzinDS/AI-SU.git" }

foreach ($cmd in @("git", "docker", "python")) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) {
        throw "Required command '$cmd' was not found. Please install Git, Python 3.11+, and Docker Desktop."
    }
}
& docker compose version | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Docker Compose v2 is unavailable. Ensure Docker Desktop is running." }

if ((Test-Path ".\docker-compose.yml") -and (Test-Path ".\scripts\download_hf_dataset.py")) {
    $ProjectRoot = (Get-Location).Path
} else {
    if (-not (Test-Path (Join-Path $TargetDir ".git"))) {
        Write-Host "[1/4] Cloning $RepoUrl -> $TargetDir ..." -ForegroundColor Cyan
        & git clone $RepoUrl $TargetDir
        if ($LASTEXITCODE -ne 0) { throw "git clone failed." }
    }
    Set-Location $TargetDir
    $ProjectRoot = (Get-Location).Path
}

Write-Host "[2/4] Downloading AI-SU dataset, DWH/GraphDB snapshot, ML models & container from Hugging Face..." -ForegroundColor Cyan
if (-not (Test-Path ".\.venv-deploy\Scripts\python.exe")) {
    & python -m venv .venv-deploy
}
$DlPy = (Resolve-Path ".\.venv-deploy\Scripts\python.exe").Path
& $DlPy -m pip install -q --upgrade huggingface_hub
if ($Build) {
    & $DlPy scripts\download_hf_dataset.py --dest .\dataset
} else {
    & $DlPy scripts\download_hf_dataset.py --dest .\dataset --load-containers
}
if ($LASTEXITCODE -ne 0) { throw "Hugging Face dataset download failed." }

if (-not (Test-Path ".\.env")) {
    Write-Host "[3/4] Generating secure local .env from .env.container.example..." -ForegroundColor Cyan
    & $DlPy -c "import base64, secrets; from pathlib import Path; t = Path('.env.container.example').read_text(encoding='utf-8'); [t := t.replace(k, v) for k, v in {'CHANGE_ME_APP_DB': secrets.token_urlsafe(24), 'CHANGE_ME_DWH_DB': secrets.token_urlsafe(24), 'CHANGE_ME_64_RANDOM_CHARS': secrets.token_hex(32), 'CHANGE_ME_FERNET_KEY': base64.urlsafe_b64encode(secrets.token_bytes(32)).decode('ascii')}.items()]; Path('.env').write_text(t, encoding='utf-8')"
    if ($LASTEXITCODE -ne 0) { throw "Failed to generate .env." }
} else {
    Write-Host "[3/4] Existing .env preserved." -ForegroundColor Yellow
}

Write-Host "[4/4] Starting AI-SU stack (profile: $Profile)..." -ForegroundColor Cyan
$upArgs = @("-Profile", $Profile)
if (-not $Build) { $upArgs += "-NoBuild" }
& powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\up.ps1 @upArgs
if ($LASTEXITCODE -ne 0) { throw "AI-SU startup failed." }

Write-Host ""
Write-Host "AI-SU is live at http://127.0.0.1:8000" -ForegroundColor Green
Write-Host "Open http://127.0.0.1:8000/register to create the initial administrator account." -ForegroundColor Green
