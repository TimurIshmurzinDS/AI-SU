[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$SnapshotDirectory,
    [string]$DwhContainer = "hydro-data-platform-dwh",
    [string]$GraphDbUrl = "http://localhost:7201",
    [string]$GraphDbRepository = "hydro-kg",
    [switch]$SkipGraphDb
)

$ErrorActionPreference = "Stop"
Write-Warning "Explicit restore replaces DWH contents and GraphDB statements. Take a backup before continuing."
$SnapshotDirectory = (Resolve-Path $SnapshotDirectory).Path
$ManifestPath = Join-Path $SnapshotDirectory "ai-energy-deployment-snapshot.json"
$DumpPath = Join-Path $SnapshotDirectory "hydro_dwh.dump"
$NQuadsPath = Join-Path $SnapshotDirectory "hydro_kg.nq"
$RepositoryConfigPath = Join-Path $SnapshotDirectory "repository-config.ttl"
$requiredPaths = @($ManifestPath, $DumpPath)
if (-not $SkipGraphDb) { $requiredPaths += @($NQuadsPath, $RepositoryConfigPath) }
foreach ($path in $requiredPaths) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Snapshot file is missing: $path"
    }
}

$manifest = Get-Content -LiteralPath $ManifestPath -Raw | ConvertFrom-Json
$checksumFiles = @("hydro_dwh.dump")
if (-not $SkipGraphDb) { $checksumFiles += @("hydro_kg.nq", "repository-config.ttl") }
foreach ($name in $checksumFiles) {
    $path = Join-Path $SnapshotDirectory $name
    $actual = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
    $expected = $manifest.files.$name.sha256.ToLowerInvariant()
    if ($actual -ne $expected) {
        throw "Checksum mismatch: $name"
    }
}

Write-Host "[1/4] Restoring DWH..." -ForegroundColor Cyan
docker cp $DumpPath "${DwhContainer}:/tmp/ai-energy-hydro-dwh.dump" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "docker cp failed" }
docker exec $DwhContainer pg_restore -U hydro -d hydro_dwh --clean --if-exists --no-owner --no-acl /tmp/ai-energy-hydro-dwh.dump
if ($LASTEXITCODE -ne 0) { throw "pg_restore failed" }
docker exec $DwhContainer rm -f /tmp/ai-energy-hydro-dwh.dump

if (-not $SkipGraphDb) {
    Write-Host "[2/4] Checking GraphDB repository..." -ForegroundColor Cyan
    $graphBase = $GraphDbUrl.TrimEnd('/')
    $repositories = Invoke-RestMethod -Uri "$graphBase/rest/repositories" -TimeoutSec 30
    $exists = @($repositories) | Where-Object { $_.id -eq $GraphDbRepository }
    if (-not $exists) {
        & curl.exe --silent --show-error --fail -X POST "$graphBase/rest/repositories" -F "config=@$RepositoryConfigPath" | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "GraphDB repository creation failed" }
    }
    $repositoryEndpoint = "$graphBase/repositories/$GraphDbRepository"

    Write-Host "[3/4] Replacing GraphDB statements..." -ForegroundColor Cyan
    Invoke-WebRequest -Uri "$repositoryEndpoint/statements" -Method Delete -UseBasicParsing -TimeoutSec 60 | Out-Null
    Invoke-WebRequest -Uri "$repositoryEndpoint/statements" -Method Post -ContentType "application/n-quads" -InFile $NQuadsPath -UseBasicParsing -TimeoutSec 300 | Out-Null
}

Write-Host "[4/4] Verifying counts..." -ForegroundColor Cyan
$dwhRows = [int64]0
foreach ($property in $manifest.dwh.table_row_counts.PSObject.Properties) {
    $table = [string]$property.Name
    if ($table -notmatch '^[a-zA-Z_][a-zA-Z0-9_]*$') {
        throw "Unsafe table identifier in manifest: $table"
    }
    $actualCount = docker exec $DwhContainer psql -U hydro -d hydro_dwh -At -c "SELECT COUNT(*) FROM public.`"$table`";"
    if ($LASTEXITCODE -ne 0) { throw "DWH verification failed for $table" }
    if ([int64]$actualCount -ne [int64]$property.Value) {
        throw "DWH count mismatch for $table`: expected $($property.Value), got $actualCount"
    }
    $dwhRows += [int64]$actualCount
}
if ($dwhRows -ne [int64]$manifest.dwh.table_rows_sum) {
    throw "DWH total mismatch: expected $($manifest.dwh.table_rows_sum), got $dwhRows"
}
if (-not $SkipGraphDb) {
    $query = [System.Uri]::EscapeDataString("SELECT (COUNT(*) AS ?count) WHERE { ?s ?p ?o }")
    $result = Invoke-RestMethod -Uri "$repositoryEndpoint?query=$query" -Headers @{Accept="application/sparql-results+json"} -TimeoutSec 60
    $triples = [int64]$result.results.bindings[0].count.value
    if ($triples -ne [int64]$manifest.graphdb.total_triples) {
        throw "GraphDB count mismatch: expected $($manifest.graphdb.total_triples), got $triples"
    }
    Write-Host "Restore completed. DWH rows=$dwhRows; GraphDB triples=$triples" -ForegroundColor Green
} else {
    Write-Host "DWH restore completed; GraphDB restore skipped." -ForegroundColor Yellow
}
