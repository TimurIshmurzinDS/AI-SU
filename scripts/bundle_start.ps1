[CmdletBinding()]
param(
    [ValidateSet("core", "full")]
    [string]$Profile = "core",
    [switch]$LiveData,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$BundleRoot = (Resolve-Path -LiteralPath $PSScriptRoot).Path
$ImageArchive = Join-Path $BundleRoot "ai-su-app.docker.tar"
$SourceArchive = Join-Path $BundleRoot "AI-For-Energy-source.zip"
$RuntimeRoot = Join-Path $BundleRoot "runtime"
$ProjectRoot = Join-Path $RuntimeRoot "AI-For-Energy"
$EnvironmentFile = Join-Path $BundleRoot ".env"
$SnapshotPath = Join-Path $BundleRoot "AI-Su-dataset\deployment_snapshot"

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker Desktop with Compose v2 is required."
}
& docker compose version | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Docker Compose v2 is unavailable." }

& docker image inspect "ai-su-app:local" *> $null
if ($LASTEXITCODE -ne 0) {
    if (-not (Test-Path -LiteralPath $ImageArchive -PathType Leaf)) {
        throw "Bundled Docker image is missing: $ImageArchive"
    }
    & docker image load --input $ImageArchive
    if ($LASTEXITCODE -ne 0) { throw "Could not load the bundled AI-SU image." }
}

if (-not (Test-Path -LiteralPath (Join-Path $ProjectRoot "docker-compose.yml") -PathType Leaf)) {
    if (-not (Test-Path -LiteralPath $SourceArchive -PathType Leaf)) {
        throw "Source archive is missing: $SourceArchive"
    }
    New-Item -ItemType Directory -Force -Path $RuntimeRoot | Out-Null
    Expand-Archive -LiteralPath $SourceArchive -DestinationPath $RuntimeRoot -Force
}

foreach ($required in @($EnvironmentFile, (Join-Path $SnapshotPath "ai-energy-deployment-snapshot.json"))) {
    if (-not (Test-Path -LiteralPath $required -PathType Leaf)) { throw "Required bundle file is missing: $required" }
}
$env:AI_SU_IMAGE = "ai-su-app:local"
if ($Profile -eq "full") {
    $license = Join-Path $SnapshotPath "licenses\graphdb.license"
    if (-not (Test-Path -LiteralPath $license -PathType Leaf)) { throw "Bundled GraphDB licence is missing." }
    $env:GRAPHDB_LICENSE_PATH = $license
}

& (Join-Path $ProjectRoot "scripts\up.ps1") -Profile $Profile -LiveData:$LiveData -EnvironmentFile $EnvironmentFile -SnapshotPath $SnapshotPath -NoBuild -DryRun:$DryRun
if ($LASTEXITCODE -ne 0) { throw "AI-SU startup failed." }
