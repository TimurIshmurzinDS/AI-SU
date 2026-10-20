[CmdletBinding()]
param([string]$EnvironmentFile = "")
$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if ([string]::IsNullOrWhiteSpace($EnvironmentFile)) { $EnvironmentFile = Join-Path $ProjectRoot ".env" }
$EnvironmentFile = (Resolve-Path -LiteralPath $EnvironmentFile).Path
$composeArguments = @("compose", "--project-directory", $ProjectRoot, "--env-file", $EnvironmentFile, "down", "--remove-orphans")
& docker @composeArguments
if ($LASTEXITCODE -ne 0) { throw "AI-SU shutdown failed." }
Write-Host "AI-SU stopped. Named data volumes were preserved."
