[CmdletBinding()]
param([switch]$IncludeQgis)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$RuntimeDirectory = Join-Path $ProjectRoot ".runtime"
$EnvPath = Join-Path $ProjectRoot ".env"

if (-not (Test-Path -LiteralPath $EnvPath -PathType Leaf)) {
    throw "Missing .env. Run bootstrap_windows.ps1 first."
}
New-Item -ItemType Directory -Force -Path $RuntimeDirectory | Out-Null

function Get-EnvValue([string]$Name) {
    $line = Get-Content -LiteralPath $EnvPath | Where-Object {
        $_ -match ("^" + [regex]::Escape($Name) + "=")
    } | Select-Object -Last 1
    if ($null -eq $line) { return "" }
    return ($line -split "=", 2)[1].Trim()
}

function Stop-Managed([string]$Name) {
    $path = Join-Path $RuntimeDirectory "$Name.pid"
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { return }
    $value = [System.IO.File]::ReadAllText($path).Trim()
    $managedPid = 0
    if ([int]::TryParse($value, [ref]$managedPid)) {
        Stop-Process -Id $managedPid -Force -ErrorAction SilentlyContinue
    }
    Remove-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
}

function Start-Managed([string]$Name, [string]$Program, [string[]]$Arguments, [string]$WorkingDirectory) {
    Stop-Managed $Name
    $process = Start-Process -FilePath $Program -ArgumentList $Arguments `
        -WorkingDirectory $WorkingDirectory -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $RuntimeDirectory "$Name.stdout.log") `
        -RedirectStandardError (Join-Path $RuntimeDirectory "$Name.stderr.log") -PassThru
    Start-Sleep -Seconds 2
    $process.Refresh()
    if ($process.HasExited) {
        throw "$Name failed to start. Inspect .runtime/$Name.stderr.log and check for an occupied port."
    }
    [System.IO.File]::WriteAllText((Join-Path $RuntimeDirectory "$Name.pid"), [string]$process.Id)
}

function Wait-Ready([string]$Url, [int]$Attempts = 60) {
    for ($i = 1; $i -le $Attempts; $i++) {
        try {
            $code = (& curl.exe -s -o NUL -w "%{http_code}" --noproxy "*" --max-time 3 $Url 2>$null)
            if ($code -match "^[23]\d\d$") { return }
        } catch {}
        Start-Sleep -Seconds 2
    }
    throw "Readiness check failed: $Url"
}

function Free-Port([int]$Port) {
    $conns = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    foreach ($c in $conns) {
        $ownerPid = [int]$c.OwningProcess
        if ($ownerPid -gt 0) {
            # Also kill orphaned child processes (e.g. uvicorn multiprocessing.spawn workers holding inherited sockets)
            $children = Get-CimInstance Win32_Process -Filter "ParentProcessId = $ownerPid" -ErrorAction SilentlyContinue
            foreach ($child in $children) {
                Stop-Process -Id ([int]$child.ProcessId) -Force -ErrorAction SilentlyContinue
            }
            Stop-Process -Id $ownerPid -Force -ErrorAction SilentlyContinue
        }
    }
    for ($i = 0; $i -lt 15; $i++) {
        $left = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
        if (-not $left) { break }
        Start-Sleep -Milliseconds 200
    }
}

# Clear any system proxy variables that can break localhost connections
Remove-Item Env:HTTP_PROXY, Env:HTTPS_PROXY, Env:http_proxy, Env:https_proxy, Env:ALL_PROXY -ErrorAction SilentlyContinue
$env:NO_PROXY = "localhost,127.0.0.1"
$env:GRAPHDB_URL = "http://127.0.0.1:7201"
if ([string]::IsNullOrWhiteSpace($env:AI_SU_DATA_ROOT)) {
    $env:AI_SU_DATA_ROOT = Join-Path $RuntimeDirectory "data"
}
foreach ($sub in @("artifacts", "forecast", "parser", "eo", "derived_gis")) {
    New-Item -ItemType Directory -Force -Path (Join-Path $env:AI_SU_DATA_ROOT $sub) | Out-Null
}

function Ensure-ContainerRunning([string]$ContainerName, [scriptblock]$ComposeFallback) {
    $running = (& docker ps --filter "name=^/${ContainerName}$" --filter "status=running" --format "{{.Names}}" 2>$null)
    if ($running -eq $ContainerName) {
        Write-Host "[OK] $ContainerName already running" -ForegroundColor DarkGray
        return
    }
    $exists = (& docker ps -a --filter "name=^/${ContainerName}$" --format "{{.Names}}" 2>$null)
    if ($exists -eq $ContainerName) {
        & docker start $ContainerName | Out-Null
        if ($LASTEXITCODE -eq 0) { return }
    }
    & $ComposeFallback
    if ($LASTEXITCODE -ne 0) { throw "Failed to start $ContainerName." }
}

Ensure-ContainerRunning "ai-energy-app-app-postgres-1" {
    & docker compose --env-file $EnvPath -f (Join-Path $ProjectRoot "docker-compose.yml") --profile core -p ai-energy-app up -d app-postgres
}
Ensure-ContainerRunning "hydro-data-platform-dwh" {
    & docker compose --env-file $EnvPath -f (Join-Path $ProjectRoot "AI-For-Energy-parser\docker-compose.dwh.yml") -p ai-energy-dwh up -d
}
$license = Join-Path $ProjectRoot "AI-For-Energy-parser\secrets\graphdb.license"
if (Test-Path -LiteralPath $license -PathType Leaf) {
    Ensure-ContainerRunning "hydro-data-platform-graphdb" {
        & docker compose --env-file $EnvPath -f (Join-Path $ProjectRoot "AI-For-Energy-parser\docker-compose.graphdb.yml") -p ai-for-energy-parser up -d
    }
}
if ($IncludeQgis) {
    Ensure-ContainerRunning "ai-energy-qgis-nginx" {
        & docker compose --env-file $EnvPath -f (Join-Path $ProjectRoot "docker-compose.qgis.yml") -p ai-energy-qgis up -d
    }
}

$localEnabled = (Get-EnvValue "AI_SU_LOCAL_ENABLED") -match "^(1|true|yes|on)$"
if ($localEnabled) {
    $localContainer = (& docker ps --filter "name=^/aisu-local-runtime$" --filter "status=running" --format "{{.Names}}" 2>$null)
    if ($localContainer -eq "aisu-local-runtime") {
        Write-Host "[OK] aisu-local-runtime container already running on port 8010" -ForegroundColor DarkGray
    } else {
        $localPython = Join-Path $ProjectRoot ".venv-qlora\Scripts\python.exe"
        if (Test-Path -LiteralPath $localPython -PathType Leaf) {
            Start-Managed "ai-su-local" $localPython @("-m", "uvicorn", "backend.ai_su_local_api:app", "--host", "127.0.0.1", "--port", "8010") $ProjectRoot
            Wait-Ready "http://127.0.0.1:8010/health" 90
        }
    }
}

$python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw "Missing .venv." }
& $python -m backend.database.migrate --wait-seconds 60
if ($LASTEXITCODE -ne 0) { throw "Application database migration failed." }
& $python -c "from datetime import datetime, timezone; from backend.database.deployment_state import SCHEMA_VERSION, data_root, ensure_artifact_directories, write_deployment_state; root = data_root(); ensure_artifact_directories(root); write_deployment_state(root, {'status': 'ready', 'schema_version': SCHEMA_VERSION, 'action': 'local_windows_start', 'completed_at': datetime.now(timezone.utc).isoformat()})"
if ($LASTEXITCODE -ne 0) { throw "Failed to write local deployment state." }
Free-Port 8000
Start-Managed "backend" $python @("-m", "uvicorn", "backend.api:app", "--host", "127.0.0.1", "--port", "8000") $ProjectRoot
Wait-Ready "http://127.0.0.1:8000/api/ready"
& $python (Join-Path $ProjectRoot "scripts\publish_application_snapshot.py") | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Application snapshot publication failed." }

$production = (Get-EnvValue "APP_ENV").ToLowerInvariant() -eq "production"
if ($production) {
    Wait-Ready "http://127.0.0.1:8000/"
    Write-Host "AI-Su started: http://127.0.0.1:8000" -ForegroundColor Green
} else {
    Start-Managed "frontend" "npm.cmd" @("run", "dev", "--", "--host", "127.0.0.1") (Join-Path $ProjectRoot "frontend")
    Wait-Ready "http://127.0.0.1:5173"
    Write-Host "AI-Su started: http://127.0.0.1:5173" -ForegroundColor Green
}
