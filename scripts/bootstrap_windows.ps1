[CmdletBinding()]
param(
    [string]$DatasetRepository = "TimurIshmurzinDS/AI-Su-dataset",
    [string]$BundleDirectory = "",
    [switch]$IncludeQgis,
    [switch]$IncludeLocalModel,
    [switch]$Production,
    [switch]$PromptEnvironment
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if ([string]::IsNullOrWhiteSpace($BundleDirectory)) {
    $BundleDirectory = Join-Path $ProjectRoot ".runtime\hf-dataset"
}
$BundleDirectory = [System.IO.Path]::GetFullPath($BundleDirectory)
$BootstrapVenv = Join-Path $ProjectRoot ".install-cache\hf-bootstrap"
$BootstrapPython = Join-Path $BootstrapVenv "Scripts\python.exe"

if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw "Python 3.12 and the Windows Python launcher are required."
}
if ([string]::IsNullOrWhiteSpace($env:HF_TOKEN)) {
    $secureToken = Read-Host "Hugging Face read token for the private dataset" -AsSecureString
    $tokenPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureToken)
    try {
        $env:HF_TOKEN = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($tokenPointer)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($tokenPointer)
    }
}

if (-not (Test-Path -LiteralPath $BootstrapPython -PathType Leaf)) {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $BootstrapVenv) | Out-Null
    & py -3.12 -m venv $BootstrapVenv
    if ($LASTEXITCODE -ne 0) { throw "Could not create the bootstrap Python environment." }
}
& $BootstrapPython -m pip install --disable-pip-version-check --quiet --upgrade huggingface_hub
if ($LASTEXITCODE -ne 0) { throw "Could not install huggingface_hub." }
New-Item -ItemType Directory -Force -Path $BundleDirectory | Out-Null

$downloadCode = @'
import os
import sys
from huggingface_hub import snapshot_download

snapshot_download(
    repo_id=sys.argv[1],
    repo_type="dataset",
    revision="main",
    local_dir=sys.argv[2],
    token=os.environ["HF_TOKEN"],
)
'@
& $BootstrapPython -c $downloadCode $DatasetRepository $BundleDirectory
if ($LASTEXITCODE -ne 0) { throw "The private Hugging Face dataset download failed." }

$installerArguments = @("-BundleDirectory", $BundleDirectory)
if ($IncludeQgis) { $installerArguments += "-IncludeQgis" }
if ($IncludeLocalModel) { $installerArguments += "-IncludeLocalModel" }
if ($Production) { $installerArguments += "-Production" }
if ($PromptEnvironment) { $installerArguments += "-PromptEnvironment" }
try {
    & (Join-Path $PSScriptRoot "install_windows.ps1") @installerArguments
} finally {
    $env:HF_TOKEN = $null
}

