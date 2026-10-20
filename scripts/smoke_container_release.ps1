[CmdletBinding()]
param(
    [string]$EnvironmentFile = "",
    [string]$ProjectName = "ai-su-smoke-$([Guid]::NewGuid().ToString('N').Substring(0,8))",
    [int]$Port = 8000,
    [switch]$Keep
)
$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if ([string]::IsNullOrWhiteSpace($EnvironmentFile)) { $EnvironmentFile = Join-Path $ProjectRoot ".env" }
$arguments = @(
    (Join-Path $ProjectRoot "tests\smoke\test_container_release.py"),
    "--env-file", $EnvironmentFile, "--project-name", $ProjectName, "--port", "$Port"
)
if (-not $Keep) { $arguments += "--cleanup" }
python @arguments
if ($LASTEXITCODE -ne 0) { throw "Container release smoke failed." }
