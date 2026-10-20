[CmdletBinding()]
param(
    [ValidateSet("core", "full")]
    [string]$Profile = "core",
    [string]$EnvironmentFile = "",
    [string]$SnapshotPath = "",
    [switch]$LiveData,
    [switch]$NoBuild,
    [switch]$Pull,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if ([string]::IsNullOrWhiteSpace($EnvironmentFile)) {
    $EnvironmentFile = Join-Path $ProjectRoot ".env"
}
if (-not (Test-Path -LiteralPath $EnvironmentFile -PathType Leaf)) {
    throw "Private environment file is missing: $EnvironmentFile. Copy .env.container.example to .env and replace placeholders."
}
$EnvironmentFile = (Resolve-Path -LiteralPath $EnvironmentFile).Path

function Read-DotEnv([string]$Path) {
    $values = @{}
    foreach ($line in Get-Content -LiteralPath $Path) {
        $trimmed = $line.Trim()
        if (-not $trimmed -or $trimmed.StartsWith("#") -or -not $trimmed.Contains("=")) { continue }
        $name, $value = $trimmed.Split("=", 2)
        $values[$name.Trim()] = $value.Trim().Trim('"').Trim("'")
    }
    return $values
}

function Require-Command([string]$Name) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required command '$Name' was not found. Install and start Docker Desktop."
    }
}

function Assert-PortAvailable([int]$Port) {
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
    try { $listener.Start() } catch { throw "Host port $Port is occupied. Change it in the environment file." }
    finally { $listener.Stop() }
}

$settings = Read-DotEnv $EnvironmentFile
foreach ($name in @("APP_DB_PASSWORD", "DWH_DB_PASSWORD", "JWT_SECRET_KEY", "CREDENTIAL_ENCRYPTION_KEY")) {
    $value = [string]$settings[$name]
    if ([string]::IsNullOrWhiteSpace($value) -or $value.Contains("CHANGE_ME")) {
        throw "Required setting $name is empty or still contains CHANGE_ME."
    }
}

if (-not [string]::IsNullOrWhiteSpace($SnapshotPath)) {
    $SnapshotPath = (Resolve-Path -LiteralPath $SnapshotPath).Path
    if (-not (Test-Path -LiteralPath (Join-Path $SnapshotPath "ai-energy-deployment-snapshot.json") -PathType Leaf)) {
        throw "SnapshotPath has no ai-energy-deployment-snapshot.json manifest."
    }
    $env:SNAPSHOT_ROOT = $SnapshotPath
}

if ($Profile -eq "full") {
    $licensePath = [string]$env:GRAPHDB_LICENSE_PATH
    if ([string]::IsNullOrWhiteSpace($licensePath)) { $licensePath = [string]$settings["GRAPHDB_LICENSE_PATH"] }
    if ([string]::IsNullOrWhiteSpace($licensePath)) { throw "GRAPHDB_LICENSE_PATH is required for profile full." }
    if (-not [System.IO.Path]::IsPathRooted($licensePath)) { $licensePath = Join-Path $ProjectRoot $licensePath }
    if (-not (Test-Path -LiteralPath $licensePath -PathType Leaf)) { throw "GraphDB licence was not found: $licensePath" }
    $env:GRAPHDB_LICENSE_PATH = (Resolve-Path -LiteralPath $licensePath).Path
}

Require-Command "docker"
if (-not $DryRun) {
    & docker compose version | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose v2 is unavailable." }
}

$composeArguments = @("compose", "--project-directory", $ProjectRoot, "--env-file", $EnvironmentFile, "--profile", $Profile)
if ($LiveData) { $composeArguments += @("--profile", "live-data") }
$runningApp = ""
if (-not $DryRun) {
    $runningApp = (& docker @composeArguments "ps" "--status" "running" "--quiet" "app" 2>$null | Select-Object -First 1)
}
if ([string]::IsNullOrWhiteSpace($runningApp) -and -not $DryRun) {
    $portNames = @("AI_SU_PORT", "APP_DB_PORT", "DWH_DB_PORT")
    if ($Profile -eq "full") { $portNames += @("GRAPHDB_PORT", "QGIS_PORT") }
    $defaults = @{AI_SU_PORT=8000; APP_DB_PORT=5434; DWH_DB_PORT=5433; GRAPHDB_PORT=7201; QGIS_PORT=8081}
    foreach ($name in $portNames) {
        $raw = [string]$settings[$name]
        $port = if ($raw) { [int]$raw } else { [int]$defaults[$name] }
        Assert-PortAvailable $port
    }
}

if ($Pull -and -not $DryRun) {
    & docker @composeArguments "pull"
    if ($LASTEXITCODE -ne 0) { throw "Image pull failed." }
}
$upArguments = @($composeArguments + @("up"))
if (-not $NoBuild) { $upArguments += "--build" }
$upArguments += "-d"
if ($DryRun) {
    Write-Host "DryRun: docker $($upArguments -join ' ')"
    exit 0
}
& docker @upArguments
if ($LASTEXITCODE -ne 0) { throw "AI-SU Compose startup failed." }

$appPort = if ($settings["AI_SU_PORT"]) { [int]$settings["AI_SU_PORT"] } else { 8000 }
$readyUrl = "http://127.0.0.1:$appPort/api/ready"
for ($attempt = 1; $attempt -le 90; $attempt++) {
    try {
        $response = Invoke-WebRequest -Uri $readyUrl -UseBasicParsing -TimeoutSec 3
        if ($response.StatusCode -eq 200) {
            Write-Host "AI-SU is ready: http://127.0.0.1:$appPort" -ForegroundColor Green
            exit 0
        }
    } catch { Start-Sleep -Seconds 2 }
}
& docker @composeArguments "ps"
& docker @composeArguments "logs" "--tail" "120" "app" "app-migrate" "dwh-init"
throw "AI-SU did not reach /api/ready within 180 seconds."
