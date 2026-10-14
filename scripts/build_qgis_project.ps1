[CmdletBinding()]
param([switch]$SkipExport, [switch]$SkipRestart)

$ErrorActionPreference = "Stop"
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$pythonPath = Join-Path $projectRoot ".venv\Scripts\python.exe"
$composePath = Join-Path $projectRoot "docker-compose.qgis.yml"
$projectPath = Join-Path $projectRoot "qgis\projects\energy_kz.qgz"

Push-Location $projectRoot
$restoreQgis = $false
try {
    if (-not $SkipRestart) {
        # QGIS/OGR keeps the bind-mounted GeoJSON files open on Windows.
        # Stop only this read-only renderer so os.replace stays atomic.
        docker compose -f $composePath stop qgis-server
        if ($LASTEXITCODE -ne 0) { throw "Could not stop QGIS Server for refresh." }
        $restoreQgis = $true
    }
    if (-not $SkipExport) {
        if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) {
            throw "Root virtual environment is missing: $pythonPath"
        }
        Get-ChildItem -LiteralPath (Join-Path $projectRoot "qgis\data\generated") -Filter ".*.tmp" -File -ErrorAction SilentlyContinue |
            Remove-Item -Force
        & $pythonPath "scripts\export_qgis_layers.py"
        if ($LASTEXITCODE -ne 0) { throw "GeoJSON export failed." }
        & $pythonPath "scripts\export_basin_boundary.py"
        if ($LASTEXITCODE -ne 0) { throw "Basin boundary export failed." }
    }
    foreach ($name in @("basin_boundary", "semantic_relation_links", "energy_network_links", "reference_rivers", "reference_lakes", "reference_reservoirs", "hpp", "station", "reservoir", "river", "river_point", "lake", "other")) {
        $path = Join-Path $projectRoot "qgis\data\generated\$name.geojson"
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
            throw "Generated layer is missing: $path"
        }
    }
    docker run --rm --entrypoint /bin/bash -e QGIS_PREFIX_PATH=/usr -e QT_QPA_PLATFORM=offscreen -v "${projectRoot}\qgis:/data" qgis/qgis-server:3.44.14-noble -lc "python3 /data/build_project.py"
    if ($LASTEXITCODE -ne 0) { throw "PyQGIS project build failed." }
    if (-not (Test-Path -LiteralPath $projectPath -PathType Leaf)) {
        throw "QGIS project was not created: $projectPath"
    }
    if (-not $SkipRestart) {
        docker compose -f $composePath up -d
        if ($LASTEXITCODE -ne 0) { throw "QGIS compose startup failed." }
        $restoreQgis = $false
    }
    Write-Host "QGIS project ready: $projectPath"
}
finally {
    if ($restoreQgis) {
        docker compose -f $composePath up -d qgis-server qgis-nginx | Out-Host
    }
    Pop-Location
}
