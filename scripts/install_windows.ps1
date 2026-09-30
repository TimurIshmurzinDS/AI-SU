[CmdletBinding()]
param(
    [string]$BundleDirectory = "",
    [string]$GraphDbLicensePath = "",
    [string]$EnvironmentFile = "",
    [switch]$PromptEnvironment,
    [switch]$SkipDockerImages,
    [switch]$SkipDependencies,
    [switch]$SkipStart,
    [switch]$IncludeQgis
)

$ErrorActionPreference = "Stop"
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if ([string]::IsNullOrWhiteSpace($BundleDirectory)) {
    $BundleDirectory = Split-Path -Parent $ProjectRoot
}
$BundleDirectory = (Resolve-Path $BundleDirectory).Path
$RuntimeDirectory = Join-Path $ProjectRoot ".runtime"
$CacheDirectory = Join-Path $ProjectRoot ".install-cache"

function Require-Command([string]$Name, [string]$InstallHint) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required command '$Name' was not found. $InstallHint"
    }
}

function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed ($LASTEXITCODE): $Program $($Arguments -join ' ')"
    }
}

function Set-EnvValueIfEmpty([string]$Path, [string]$Name, [string]$Value) {
    $content = [System.IO.File]::ReadAllText($Path)
    $emptyPattern = "(?m)^" + [regex]::Escape($Name) + "=\s*$"
    $anyPattern = "(?m)^" + [regex]::Escape($Name) + "=.*$"
    if ([regex]::IsMatch($content, $emptyPattern)) {
        $content = [regex]::Replace($content, $emptyPattern, "$Name=$Value", 1)
        [System.IO.File]::WriteAllText($Path, $content, [System.Text.UTF8Encoding]::new($false))
    } elseif (-not [regex]::IsMatch($content, $anyPattern)) {
        [System.IO.File]::AppendAllText(
            $Path,
            [Environment]::NewLine + "$Name=$Value" + [Environment]::NewLine,
            [System.Text.UTF8Encoding]::new($false)
        )
    }
}

function New-UrlSafeSecret([int]$Bytes) {
    $buffer = New-Object byte[] $Bytes
    $generator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $generator.GetBytes($buffer)
    } finally {
        $generator.Dispose()
    }
    return [Convert]::ToBase64String($buffer).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

function Import-DockerImageBundle([string]$ZipName) {
    $zip = Join-Path $BundleDirectory $ZipName
    if (-not (Test-Path -LiteralPath $zip -PathType Leaf)) {
        return
    }
    $target = Join-Path $CacheDirectory ([System.IO.Path]::GetFileNameWithoutExtension($ZipName))
    New-Item -ItemType Directory -Force -Path $target | Out-Null
    Write-Host "Loading Docker images from $ZipName ..." -ForegroundColor Cyan
    Expand-Archive -LiteralPath $zip -DestinationPath $target -Force
    Get-ChildItem -LiteralPath $target -Filter *.tar -File | ForEach-Object {
        Invoke-Checked "docker" @("load", "--input", $_.FullName)
    }
}

function Wait-Http([string]$Url, [int]$Attempts = 45) {
    for ($attempt = 1; $attempt -le $Attempts; $attempt++) {
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 400) {
                return
            }
        } catch {
            Start-Sleep -Seconds 2
        }
    }
    throw "Service did not become ready: $Url"
}

if ($env:OS -ne "Windows_NT") {
    throw "This installer targets Windows 10/11. Use the manual README steps on another OS."
}

Require-Command "docker" "Install and start Docker Desktop with Linux containers."
Require-Command "py" "Install Python 3.12 and the Python launcher."
Require-Command "node" "Install the current Node.js LTS release."
Require-Command "npm.cmd" "Install the current Node.js LTS release."
Invoke-Checked "docker" @("compose", "version")

New-Item -ItemType Directory -Force -Path $RuntimeDirectory, $CacheDirectory | Out-Null

if (-not $SkipDockerImages) {
    Import-DockerImageBundle "AI-For-Energy-docker-core-images.zip"
    if ($IncludeQgis) {
        Import-DockerImageBundle "AI-For-Energy-docker-qgis-image.zip"
    }
}

$envPath = Join-Path $ProjectRoot ".env"
if (-not (Test-Path -LiteralPath $envPath -PathType Leaf)) {
    if (-not [string]::IsNullOrWhiteSpace($EnvironmentFile)) {
        Copy-Item -LiteralPath (Resolve-Path $EnvironmentFile).Path -Destination $envPath
    } elseif ($PromptEnvironment) {
        Write-Host "Paste the complete .env content below." -ForegroundColor Cyan
        Write-Host "Finish with a line containing only: __AI_ENERGY_ENV_END__" -ForegroundColor Cyan
        $environmentLines = [System.Collections.Generic.List[string]]::new()
        $environmentTerminated = $false
        while ($true) {
            $environmentLine = Read-Host
            if ($environmentLine -eq "__AI_ENERGY_ENV_END__") {
                $environmentTerminated = $true
                break
            }
            $environmentLines.Add($environmentLine)
        }
        if (-not $environmentTerminated) {
            throw "Environment input ended before __AI_ENERGY_ENV_END__."
        }
        [System.IO.File]::WriteAllText(
            $envPath,
            (($environmentLines -join [Environment]::NewLine) + [Environment]::NewLine),
            [System.Text.UTF8Encoding]::new($false)
        )
    } elseif (Test-Path -LiteralPath (Join-Path $BundleDirectory ".env") -PathType Leaf) {
        Copy-Item -LiteralPath (Join-Path $BundleDirectory ".env") -Destination $envPath
    } else {
        Copy-Item -LiteralPath (Join-Path $ProjectRoot ".env.example") -Destination $envPath
    }
}
Set-EnvValueIfEmpty $envPath "JWT_SECRET_KEY" (New-UrlSafeSecret 48)
Set-EnvValueIfEmpty $envPath "CREDENTIAL_ENCRYPTION_KEY" (New-UrlSafeSecret 32)
Set-EnvValueIfEmpty $envPath "APP_DB_PASSWORD" (New-UrlSafeSecret 32)
Set-EnvValueIfEmpty $envPath "DWH_DB_PASSWORD" (New-UrlSafeSecret 32)

$parserRoot = Join-Path $ProjectRoot "AI-For-Energy-parser"
$parserEnv = Join-Path $parserRoot ".env"
if (-not (Test-Path -LiteralPath $parserEnv -PathType Leaf)) {
    Copy-Item -LiteralPath (Join-Path $parserRoot ".env.example") -Destination $parserEnv
}

$licenseTarget = Join-Path $parserRoot "secrets\graphdb.license"
if (-not (Test-Path -LiteralPath $licenseTarget -PathType Leaf)) {
    $licenseCandidates = @()
    if (-not [string]::IsNullOrWhiteSpace($GraphDbLicensePath)) {
        $licenseCandidates += $GraphDbLicensePath
    }
    $licenseCandidates += (Join-Path $BundleDirectory "graphdb.license")
    $licenseCandidates += (Join-Path $BundleDirectory "KAZNU_GRAPHDB_FREE_v11.3.license")
    $bundledLicense = Get-ChildItem -LiteralPath $BundleDirectory -Filter "graphdb.license" -File -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($bundledLicense) {
        $licenseCandidates += $bundledLicense.FullName
    }
    $sourceLicense = $licenseCandidates | Where-Object {
        Test-Path -LiteralPath $_ -PathType Leaf
    } | Select-Object -First 1
    if ($sourceLicense) {
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $licenseTarget) | Out-Null
        Copy-Item -LiteralPath $sourceLicense -Destination $licenseTarget
    }
}

if (-not $SkipDependencies) {
    $venvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
        Invoke-Checked "py" @("-3.12", "-m", "venv", (Join-Path $ProjectRoot ".venv"))
    }
    Invoke-Checked $venvPython @("-m", "pip", "install", "--upgrade", "pip")
    Invoke-Checked $venvPython @("-m", "pip", "install", "-r", (Join-Path $ProjectRoot "requirements-all.txt"))

    $npmArguments = if (Test-Path -LiteralPath (Join-Path $ProjectRoot "frontend\package-lock.json")) {
        @("ci")
    } else {
        @("install")
    }
    Push-Location (Join-Path $ProjectRoot "frontend")
    try {
        Invoke-Checked "npm.cmd" $npmArguments
    } finally {
        Pop-Location
    }
}

& docker volume inspect ai_energy_postgres_data *> $null
if ($LASTEXITCODE -ne 0) {
    Invoke-Checked "docker" @("volume", "create", "ai_energy_postgres_data")
}
& docker network inspect ai-energy-gis *> $null
if ($LASTEXITCODE -ne 0) {
    Invoke-Checked "docker" @("network", "create", "ai-energy-gis")
}

Invoke-Checked "docker" @("compose", "--env-file", $envPath, "-f", (Join-Path $ProjectRoot "docker-compose.yml"), "-p", "ai-energy-app", "up", "-d")
Invoke-Checked "docker" @("compose", "--env-file", $envPath, "-f", (Join-Path $parserRoot "docker-compose.dwh.yml"), "-p", "ai-energy-dwh", "up", "-d")

$graphDbStarted = $false
if (Test-Path -LiteralPath $licenseTarget -PathType Leaf) {
    Invoke-Checked "docker" @("compose", "--env-file", $envPath, "-f", (Join-Path $parserRoot "docker-compose.graphdb.yml"), "-p", "ai-energy-graphdb", "up", "-d")
    $graphDbStarted = $true
} else {
    Write-Warning "GraphDB was not started: place graphdb.license beside the bundle or pass -GraphDbLicensePath."
}

$snapshotManifest = Get-ChildItem -LiteralPath $BundleDirectory -Filter "ai-energy-deployment-snapshot.json" -File -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
if ($snapshotManifest) {
    $snapshotDirectory = $snapshotManifest.DirectoryName
    $snapshotTessdata = Join-Path $snapshotDirectory "ocr\tessdata"
    if (Test-Path -LiteralPath $snapshotTessdata -PathType Container) {
        $tessdataTarget = Join-Path $parserRoot "tessdata"
        New-Item -ItemType Directory -Force -Path $tessdataTarget | Out-Null
        Get-ChildItem -LiteralPath $snapshotTessdata -File | Copy-Item -Destination $tessdataTarget -Force
    }
    $snapshotMapshape = Join-Path $snapshotDirectory "gis\mapshape"
    if (Test-Path -LiteralPath $snapshotMapshape -PathType Container) {
        $mapshapeTarget = Join-Path $ProjectRoot "mapshape"
        New-Item -ItemType Directory -Force -Path $mapshapeTarget | Out-Null
        Get-ChildItem -LiteralPath $snapshotMapshape -File | Copy-Item -Destination $mapshapeTarget -Force
    }
    Write-Host "Waiting for data services before snapshot restore..." -ForegroundColor Cyan
    for ($attempt = 1; $attempt -le 60; $attempt++) {
        & docker exec hydro-data-platform-dwh pg_isready -U hydro -d hydro_dwh *> $null
        if ($LASTEXITCODE -eq 0) { break }
        if ($attempt -eq 60) { throw "DWH did not become ready" }
        Start-Sleep -Seconds 2
    }
    if ($graphDbStarted) {
        Wait-Http "http://127.0.0.1:7201/rest/repositories" 90
        & (Join-Path $ProjectRoot "scripts\restore_deployment_snapshot.ps1") -SnapshotDirectory $snapshotManifest.DirectoryName
    } else {
        & (Join-Path $ProjectRoot "scripts\restore_deployment_snapshot.ps1") -SnapshotDirectory $snapshotManifest.DirectoryName -SkipGraphDb
    }
}

if ($IncludeQgis) {
    if ($snapshotManifest) {
        $snapshotQgisData = Join-Path $snapshotManifest.DirectoryName "gis\qgis-data"
        $snapshotQgisProject = Join-Path $snapshotManifest.DirectoryName "gis\energy_kz.qgz"
        if (Test-Path -LiteralPath $snapshotQgisData -PathType Container) {
            $qgisDataTarget = Join-Path $ProjectRoot "qgis\data\generated"
            New-Item -ItemType Directory -Force -Path $qgisDataTarget | Out-Null
            Get-ChildItem -LiteralPath $snapshotQgisData -File | Copy-Item -Destination $qgisDataTarget -Force
        }
        if (Test-Path -LiteralPath $snapshotQgisProject -PathType Leaf) {
            $qgisProjectTarget = Join-Path $ProjectRoot "qgis\projects\energy_kz.qgz"
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $qgisProjectTarget) | Out-Null
            Copy-Item -LiteralPath $snapshotQgisProject -Destination $qgisProjectTarget -Force
        }
    }
    $qgisProject = Join-Path $ProjectRoot "qgis\projects\energy_kz.qgz"
    if (-not (Test-Path -LiteralPath $qgisProject -PathType Leaf)) {
        & (Join-Path $ProjectRoot "scripts\build_qgis_project.ps1") -SkipRestart
        if ($LASTEXITCODE -ne 0) { throw "QGIS project build failed." }
    }
    Invoke-Checked "docker" @("compose", "--env-file", $envPath, "-f", (Join-Path $ProjectRoot "docker-compose.qgis.yml"), "-p", "ai-energy-qgis", "up", "-d")
}

if (-not $SkipStart) {
    $venvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
        throw "Python environment is missing. Run without -SkipDependencies first."
    }
    $backendOut = Join-Path $RuntimeDirectory "backend.stdout.log"
    $backendErr = Join-Path $RuntimeDirectory "backend.stderr.log"
    $frontendOut = Join-Path $RuntimeDirectory "frontend.stdout.log"
    $frontendErr = Join-Path $RuntimeDirectory "frontend.stderr.log"
    Start-Process -FilePath $venvPython -ArgumentList @(
        "-m", "uvicorn", "backend.api:app", "--host", "127.0.0.1", "--port", "8000"
    ) -WorkingDirectory $ProjectRoot -WindowStyle Hidden -RedirectStandardOutput $backendOut -RedirectStandardError $backendErr
    Start-Process -FilePath "npm.cmd" -ArgumentList @(
        "run", "dev", "--", "--host", "127.0.0.1"
    ) -WorkingDirectory (Join-Path $ProjectRoot "frontend") -WindowStyle Hidden -RedirectStandardOutput $frontendOut -RedirectStandardError $frontendErr
    Wait-Http "http://127.0.0.1:8000/api/ready"
    Wait-Http "http://127.0.0.1:5173"

    $adminEmail = "admin@ai-energy.local"
    $adminPassword = New-UrlSafeSecret 24
    $env:AI_ENERGY_INITIAL_ADMIN_PASSWORD = $adminPassword
    try {
        Invoke-Checked $venvPython @(
            (Join-Path $ProjectRoot "scripts\create_admin.py"),
            "--email", $adminEmail,
            "--password-env", "AI_ENERGY_INITIAL_ADMIN_PASSWORD",
            "--reset-existing-password"
        )
    } finally {
        Remove-Item Env:AI_ENERGY_INITIAL_ADMIN_PASSWORD -ErrorAction SilentlyContinue
    }
    $credentialsPath = Join-Path $RuntimeDirectory "initial_admin.txt"
    [System.IO.File]::WriteAllText(
        $credentialsPath,
        "email=$adminEmail$([Environment]::NewLine)password=$adminPassword$([Environment]::NewLine)",
        [System.Text.UTF8Encoding]::new($false)
    )
    $credentialAcl = New-Object System.Security.AccessControl.FileSecurity
    $credentialAcl.SetAccessRuleProtection($true, $false)
    $credentialRule = [System.Security.AccessControl.FileSystemAccessRule]::new(
        [System.Security.Principal.WindowsIdentity]::GetCurrent().Name,
        [System.Security.AccessControl.FileSystemRights]::FullControl,
        [System.Security.AccessControl.AccessControlType]::Allow
    )
    $credentialAcl.AddAccessRule($credentialRule)
    Set-Acl -LiteralPath $credentialsPath -AclObject $credentialAcl
}

Write-Host ""
Write-Host "AI-For-Energy installation completed." -ForegroundColor Green
Write-Host "Frontend: http://127.0.0.1:5173"
Write-Host "Backend:  http://127.0.0.1:8000/docs"
Write-Host "DWH:      localhost:5433"
Write-Host "App DB:   localhost:5434"
if ($graphDbStarted) {
    Write-Host "GraphDB:  http://127.0.0.1:7201"
}
if ($IncludeQgis) {
    Write-Host "QGIS:     http://127.0.0.1:8081/qgis-server/"
}
Write-Host "Runtime logs: $RuntimeDirectory"
if (-not $SkipStart) {
    Write-Host "Initial admin credentials: $(Join-Path $RuntimeDirectory 'initial_admin.txt')"
}
