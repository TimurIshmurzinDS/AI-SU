param([switch]$Execute)

$ErrorActionPreference = 'Stop'
$workspaceRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$registeredWorktrees = @(git -C $workspaceRoot worktree list --porcelain |
    Where-Object { $_.StartsWith('worktree ') } |
    ForEach-Object { [IO.Path]::GetFullPath($_.Substring(9)) })
$protectedPaths = @(
    'transfer', '.git', '.env', '.venv', '.runtime', '.superpowers', '~',
    'research/model-cache', 'research/releases/AI-Su-model-8b-v0.3.0',
    'release/staging/hf-dataset/deployment_snapshot',
    '.cleanup-backups/satellite-v1-acceptance-20261008'
)
$candidates = @(
    '.test-tmp', '.pytest_tmp', '.pytest_cache', '.tmp', '.worktrees',
    '.venv-qlora', 'research/.venv-qlora', 'research/checkpoints', 'research/diagnostics',
    'AI-For-Energy-parser/.venv', 'AI-For-Energy-parser/.test-tmp',
    'AI-For-Energy-parser/.tmp', 'AI-For-Energy-parser/.pytest_cache',
    'AI-For-Energy-parser/.tmp_pytest_canonical_fast',
    'AI-For-Energy-parser/.tmp_pytest_source_closure',
    'AI-For-Energy-parser/storage/temp', 'AI-For-Energy-parser/storage/backups',
    'release/staging/hf-dataset/source_archive',
    'release/staging/hf-dataset/AI-For-Energy-source.zip',
    'release/staging/hf-dataset/AI-SU-source-2dd3cdd.zip',
    'PROJECT_FULL_DESCRIPTION_AND_STATUS_2026-10-01.txt',
    'PROJECT_FULL_REPORT_2026-10-05.txt'
)
$backupRoot = Join-Path $workspaceRoot '.cleanup-backups'
if (Test-Path -LiteralPath $backupRoot) {
    $candidates += @(Get-ChildItem -LiteralPath $backupRoot -Directory -Force |
        Where-Object Name -ne 'satellite-v1-acceptance-20261008' |
        ForEach-Object { '.cleanup-backups/' + $_.Name })
}
$targets = @(foreach ($relative in $candidates) {
    $absolute = [IO.Path]::GetFullPath((Join-Path $workspaceRoot $relative))
    if (-not $absolute.StartsWith($workspaceRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Target escaped workspace: $relative"
    }
    foreach ($protected in $protectedPaths) {
        $protectedAbsolute = [IO.Path]::GetFullPath((Join-Path $workspaceRoot $protected))
        if ($absolute -eq $protectedAbsolute -or $absolute.StartsWith($protectedAbsolute + '\', [StringComparison]::OrdinalIgnoreCase) -or $protectedAbsolute.StartsWith($absolute + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw "Protected target: $relative"
        }
    }
    if (-not (Test-Path -LiteralPath $absolute)) { continue }
    foreach ($worktree in $registeredWorktrees) {
        if ($worktree -ne $workspaceRoot -and ($worktree -eq $absolute -or $worktree.StartsWith($absolute + '\', [StringComparison]::OrdinalIgnoreCase))) {
            throw "Remove registered worktree through Git first: $worktree"
        }
    }
    $tracked = @(git -C $workspaceRoot ls-files -- $relative)
    if ($LASTEXITCODE -ne 0 -or $tracked.Count -gt 0) { throw "Tracked files in cleanup target: $relative" }
    $item = Get-Item -LiteralPath $absolute -Force
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw "Linked target: $relative" }
    if ($item.PSIsContainer) {
        $links = @(Get-ChildItem -LiteralPath $absolute -Recurse -Force -Attributes ReparsePoint)
        if ($links.Count -gt 0) { throw "Linked child in cleanup target: $relative" }
        $bytes = (Get-ChildItem -LiteralPath $absolute -Recurse -File -Force | Measure-Object Length -Sum).Sum
    } else { $bytes = $item.Length }
    [PSCustomObject]@{Relative=$relative; Path=$absolute; Bytes=[long]$bytes}
})
$report = [ordered]@{
    Mode = $(if ($Execute) { 'execute' } else { 'preview' })
    Targets = $targets
    TotalBytes = ($targets | Measure-Object Bytes -Sum).Sum
    ProtectedPaths = $protectedPaths
}
if ($Execute) {
    $skipped = @()
    foreach ($target in $targets) {
        try { Remove-Item -LiteralPath $target.Path -Recurse -Force }
        catch {
            $skipped += [PSCustomObject]@{Relative=$target.Relative; Reason=$_.Exception.Message}
            Write-Warning "Retained locked target: $($target.Relative)"
        }
    }
    $report['Skipped'] = $skipped
    $reportPath = Join-Path $workspaceRoot '.runtime/workspace-cleanup-20261021.json'
    $report | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $reportPath -Encoding UTF8
}
$report | ConvertTo-Json -Depth 5
