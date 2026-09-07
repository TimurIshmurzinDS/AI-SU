param(
    [string]$DatabaseUrl = $env:DATABASE_URL,
    [string]$GraphDbUrl = "http://localhost:7201",
    [string]$GraphDbRepository = "hydro-kg",
    [string]$SemanticGraph = "https://aiforenergy.kz/graph/semantic",
    [string]$ProvenanceGraph = "https://aiforenergy.kz/graph/provenance"
)

$ErrorActionPreference = "Stop"
$Base = Split-Path -Parent $MyInvocation.MyCommand.Path

function Require-Command([string]$Name) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required command not found: $Name"
    }
}

if ([string]::IsNullOrWhiteSpace($DatabaseUrl)) {
    throw 'Set $env:DATABASE_URL before restore.'
}

Require-Command "pg_restore"

Write-Host "[1/3] Restoring PostgreSQL..." -ForegroundColor Cyan

& pg_restore 
    --dbname="$DatabaseUrl" 
    --clean 
    --if-exists 
    --no-owner 
    --no-acl 
    (Join-Path $Base "postgres\aiforenergy.dump")

if ($LASTEXITCODE -ne 0) {
    throw "pg_restore failed with exit code $LASTEXITCODE"
}

function Clear-NamedGraph([string]$GraphIri) {
    $query = "CLEAR GRAPH <$GraphIri>"
    $endpoint = "$GraphDbUrl/repositories/$GraphDbRepository"
    $body = "update=" + [System.Uri]::EscapeDataString($query)

    Invoke-WebRequest 
        -Uri $endpoint 
        -Method POST 
        -ContentType "application/x-www-form-urlencoded" 
        -Body $body | Out-Null
}

function Import-NTriples {
    param(
        [string]$GraphIri,
        [string]$FilePath
    )

    $endpoint = "$GraphDbUrl/repositories/$GraphDbRepository/statements?context=" +
        [System.Uri]::EscapeDataString("<$GraphIri>")

    Invoke-WebRequest 
        -Uri $endpoint 
        -Method POST 
        -ContentType "application/n-triples" 
        -InFile $FilePath | Out-Null
}

Write-Host "[2/3] Clearing target GraphDB named graphs..." -ForegroundColor Cyan
Clear-NamedGraph $SemanticGraph
Clear-NamedGraph $ProvenanceGraph

Write-Host "[3/3] Importing GraphDB data..." -ForegroundColor Cyan
Import-NTriples 
    -GraphIri $SemanticGraph 
    -FilePath (Join-Path $Base "graphdb\semantic.nt")

Import-NTriples 
    -GraphIri $ProvenanceGraph 
    -FilePath (Join-Path $Base "graphdb\provenance.nt")

Write-Host ""
Write-Host "[OK] Restore completed." -ForegroundColor Green
