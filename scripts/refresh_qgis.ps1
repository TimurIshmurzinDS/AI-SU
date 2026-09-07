[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$projectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$composePath = Join-Path $projectRoot "docker-compose.qgis.yml"

Push-Location $projectRoot
try {
    & (Join-Path $PSScriptRoot "build_qgis_project.ps1")
    if ($LASTEXITCODE -ne 0) { throw "QGIS build workflow failed." }
    $gateway = Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 -Uri "http://localhost:8081/"
    if ($gateway.StatusCode -ne 200) { throw "QGIS HTTP gateway failed." }
    $url = "http://localhost:8081/qgis-server/?SERVICE=WMS&VERSION=1.3.0&REQUEST=GetCapabilities"
    $capabilities = Invoke-WebRequest -UseBasicParsing -TimeoutSec 30 -Uri $url
    if ($capabilities.StatusCode -ne 200 -or $capabilities.Content -notmatch "WMS_Capabilities") {
        throw "QGIS GetCapabilities validation failed."
    }
    [xml]$document = $capabilities.Content
    $names = @($document.SelectNodes("//*[local-name()='Layer' and not(*[local-name()='Layer'])]/*[local-name()='Name']") | ForEach-Object { $_.InnerText })
    Write-Host "QGIS gateway: $($gateway.Content.Trim())"
    Write-Host "Published layers: $($names -join ', ')"
}
finally { Pop-Location }
