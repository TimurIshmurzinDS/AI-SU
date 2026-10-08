[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$frontendRoot = Join-Path $projectRoot "frontend"
$python = Join-Path $projectRoot ".venv\Scripts\python.exe"
$runName = Get-Date -Format "yyyyMMdd-HHmmss"
$databaseName = "ai_energy_satellite_e2e_" + (Get-Date -Format "yyyyMMddHHmmss")
$outputRoot = Join-Path $projectRoot ".test-tmp\satellite-browser-acceptance\$runName"
$fixturePath = Join-Path $outputRoot "satellite-e2e.tif"
$backendLog = Join-Path $outputRoot "backend.log"
$backendErrorLog = Join-Path $outputRoot "backend.error.log"
$frontendLog = Join-Path $outputRoot "frontend.log"
$frontendErrorLog = Join-Path $outputRoot "frontend.error.log"
$backendProcess = $null
$frontendProcess = $null
$fixtureInfo = $null
$databaseCreated = $false

New-Item -ItemType Directory -Force -Path $outputRoot | Out-Null

function Wait-Ready([string]$Url, [int]$Attempts = 45) {
    for ($attempt = 0; $attempt -lt $Attempts; $attempt++) {
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 3
            if ($response.StatusCode -lt 400) { return }
        } catch {}
        Start-Sleep -Seconds 1
    }
    throw "Readiness check failed: $Url"
}

function Assert-PortFree([int]$Port) {
    if (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) {
        throw "Port $Port is already in use; refusing to start a duplicate acceptance service."
    }
}

function Get-EnvValue([string]$Name) {
    $line = Get-Content -LiteralPath (Join-Path $projectRoot ".env") | Where-Object {
        $_ -match ("^" + [regex]::Escape($Name) + "=")
    } | Select-Object -Last 1
    if ($null -eq $line) { throw "Missing required private environment setting: $Name" }
    return ($line -split "=", 2)[1].Trim()
}

$databasePassword = Get-EnvValue "APP_DB_PASSWORD"
$encodedDatabasePassword = [Uri]::EscapeDataString($databasePassword)

$savedEnvironment = @{}
$testEnvironment = @{
    DATABASE_URL = "postgresql+psycopg://ai_energy:$encodedDatabasePassword@127.0.0.1:5434/$databaseName"
    JWT_SECRET_KEY = [guid]::NewGuid().ToString("N") + [guid]::NewGuid().ToString("N")
    PLATFORM_ADMIN_EMAILS = "satellite-e2e-admin@example.com"
    REGISTRATION_ENABLED = "true"
    APP_ENV = "development"
    CORS_ORIGINS = "http://127.0.0.1:5174"
    ALLOWED_HOSTS = "127.0.0.1,localhost"
    EO_PROVIDER_ENABLED = "false"
    VITE_API_URL = "http://127.0.0.1:8001"
    SATELLITE_E2E_BACKEND_URL = "http://127.0.0.1:8001"
    SATELLITE_E2E_FRONTEND_URL = "http://127.0.0.1:5174"
    SATELLITE_E2E_EMAIL = "satellite-e2e-admin@example.com"
    SATELLITE_E2E_PASSWORD = "E2E-" + [guid]::NewGuid().ToString("N") + "!aA1"
    SATELLITE_E2E_OUTPUT = $outputRoot
    SATELLITE_E2E_FIXTURE = $fixturePath
}

try {
    Assert-PortFree 8001
    Assert-PortFree 5174
    & docker exec ai-energy-postgres psql -U ai_energy -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE $databaseName" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Unable to create isolated E2E database" }
    $databaseCreated = $true
    foreach ($name in $testEnvironment.Keys) {
        $savedEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
        [Environment]::SetEnvironmentVariable($name, $testEnvironment[$name], "Process")
    }

    $fixtureInfo = (& $python -X utf8 (Join-Path $projectRoot "scripts\create_satellite_e2e_fixture.py") $fixturePath | ConvertFrom-Json)

    $backendProcess = Start-Process -FilePath $python `
        -ArgumentList @("-m", "uvicorn", "backend.api:app", "--host", "127.0.0.1", "--port", "8001") `
        -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $backendLog -RedirectStandardError $backendErrorLog
    Wait-Ready "http://127.0.0.1:8001/api/ready"

    $frontendProcess = Start-Process -FilePath "npm.cmd" `
        -ArgumentList @("run", "dev", "--", "--host", "127.0.0.1", "--port", "5174", "--strictPort") `
        -WorkingDirectory $frontendRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput $frontendLog -RedirectStandardError $frontendErrorLog
    Wait-Ready "http://127.0.0.1:5174"

    Push-Location $frontendRoot
    try {
        & npm.cmd run test:e2e:satellite
        if ($LASTEXITCODE -ne 0) { throw "Satellite browser acceptance failed with exit code $LASTEXITCODE" }
    } finally {
        Pop-Location
    }
    Write-Output "SATELLITE_E2E_OUTPUT=$outputRoot"
} finally {
    if ($frontendProcess -and -not $frontendProcess.HasExited) {
        & taskkill.exe /PID $frontendProcess.Id /T /F 2>$null | Out-Null
    }
    if ($backendProcess -and -not $backendProcess.HasExited) {
        & taskkill.exe /PID $backendProcess.Id /T /F 2>$null | Out-Null
    }

    if ($databaseCreated) {
        & docker exec ai-energy-postgres psql -U ai_energy -d postgres -v ON_ERROR_STOP=1 -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$databaseName';" | Out-Null
        & docker exec ai-energy-postgres psql -U ai_energy -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS $databaseName" | Out-Null
    }

    $incomingRoot = Join-Path $projectRoot "backend\data\incoming\1\eo"
    if (Test-Path -LiteralPath $incomingRoot -PathType Container) {
        $resolvedIncoming = (Resolve-Path -LiteralPath $incomingRoot).Path
        Get-ChildItem -LiteralPath $resolvedIncoming -File -Filter "*_satellite-e2e.tif" | ForEach-Object {
            if ($_.FullName.StartsWith($resolvedIncoming, [StringComparison]::OrdinalIgnoreCase)) {
                Remove-Item -LiteralPath $_.FullName -Force
            }
        }
    }
    if ($fixtureInfo -and $fixtureInfo.sha256) {
        $manifestPath = Join-Path $projectRoot "AI-For-Energy-parser\storage\bronze\manifests\earth_observation_source\asset-eo-$($fixtureInfo.sha256.Substring(0,24)).json"
        if (Test-Path -LiteralPath $manifestPath -PathType Leaf) { Remove-Item -LiteralPath $manifestPath -Force }
    }
    $summaryPath = Join-Path $outputRoot "acceptance-summary.json"
    if (Test-Path -LiteralPath $summaryPath -PathType Leaf) {
        $summary = Get-Content -LiteralPath $summaryPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($summary.local_preview_id -match '^eo-preview-[a-z0-9]+$') {
            $previewPath = Join-Path $projectRoot "backend\data\processed\eo\previews\$($summary.local_preview_id).json"
            if (Test-Path -LiteralPath $previewPath -PathType Leaf) { Remove-Item -LiteralPath $previewPath -Force }
        }
    }
    foreach ($name in $savedEnvironment.Keys) {
        [Environment]::SetEnvironmentVariable($name, $savedEnvironment[$name], "Process")
    }
}
