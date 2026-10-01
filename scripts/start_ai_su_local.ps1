param(
    [switch]$Install
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot ".venv-qlora\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $Python)) {
    py -3.11 -m venv (Join-Path $ProjectRoot ".venv-qlora")
}
if ($Install) {
    & $Python -m pip install -r (Join-Path $ProjectRoot "requirements-local-model.txt")
}

Set-Location $ProjectRoot
& $Python -m uvicorn backend.ai_su_local_api:app --host 127.0.0.1 --port 8010
