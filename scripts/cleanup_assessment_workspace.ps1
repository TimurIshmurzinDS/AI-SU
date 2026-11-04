[CmdletBinding()]
param(
    [switch]$Execute,
    [string]$ApprovedManifest,
    [string[]]$ResumePartialNames = @(),
    [datetime]$OlderThan = [datetime]::Today
)

$ErrorActionPreference = 'Stop'
$workspaceRoot = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..')).TrimEnd('\', '/')
$workspacePrefix = $workspaceRoot + [System.IO.Path]::DirectorySeparatorChar
if (-not (Test-Path -LiteralPath (Join-Path $workspaceRoot '.git'))) {
    throw 'Expected project Git workspace; refusing cleanup.'
}

function Assert-WorkspaceChild([string]$Target) {
    $absolute = [System.IO.Path]::GetFullPath($Target)
    if (-not $absolute.StartsWith($workspacePrefix, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Target escapes workspace: $absolute"
    }
    return $absolute
}

function Inspect-Candidate([System.IO.DirectoryInfo]$Directory) {
    $targetPath = Assert-WorkspaceChild $Directory.FullName
    $reasons = [System.Collections.Generic.List[string]]::new()
    # A prior partial deletion changes directory timestamps, but never permits
    # recently modified files. Resume names are still restricted by manifest.
    $resumePartial = $Execute -and $Directory.Name -in $ResumePartialNames
    if ($Directory.LastWriteTime -ge $OlderThan -and -not $resumePartial) { $reasons.Add('RECENT_DIRECTORY') }
    if ($Directory.Name -like '.tmp-assessment*') { $reasons.Add('ACTIVE_ASSESSMENT_EXCLUDED') }
    if (($Directory.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
        $reasons.Add('REPARSE_POINT')
    }
    $tracked = @(& git -C $workspaceRoot ls-files -- $Directory.Name)
    if ($LASTEXITCODE -ne 0) { throw 'Could not inspect tracked files; refusing cleanup.' }
    if ($tracked.Count -gt 0) { $reasons.Add('TRACKED_FILES') }
    [long]$bytes = 0
    [long]$files = 0
    $stack = [System.Collections.Generic.Stack[string]]::new()
    if (-not $reasons.Contains('REPARSE_POINT')) { $stack.Push($targetPath) }
    while ($stack.Count -gt 0) {
        $current = $stack.Pop()
        foreach ($entry in Get-ChildItem -LiteralPath $current -Force) {
            $child = Assert-WorkspaceChild $entry.FullName
            if (($entry.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
                if (-not $reasons.Contains('REPARSE_DESCENDANT')) { $reasons.Add('REPARSE_DESCENDANT') }
                continue
            }
            if ($entry.LastWriteTime -ge $OlderThan -and -not ($resumePartial -and $entry.PSIsContainer) -and -not $reasons.Contains('RECENT_DESCENDANT')) {
                $reasons.Add('RECENT_DESCENDANT')
            }
            if ($entry.PSIsContainer) { $stack.Push($child) }
            else { $bytes += $entry.Length; $files++ }
        }
    }
    [pscustomobject]@{
        path = $targetPath
        name = $Directory.Name
        eligible = ($reasons.Count -eq 0)
        bytes = $bytes
        files = $files
        reasons = @($reasons.ToArray())
    }
}

$candidates = @(Get-ChildItem -LiteralPath $workspaceRoot -Force -Directory | Where-Object {
    $_.Name -like '.tmp-*' -or $_.Name -in @('.pytest_cache', '.matplotlib-cache')
})
$inspected = @($candidates | ForEach-Object { Inspect-Candidate $_ })
$removed = [System.Collections.Generic.List[string]]::new()
if ($Execute) {
    if (-not $ApprovedManifest) { throw 'Execution requires the approved dry-run manifest path.' }
    $approved = Get-Content -LiteralPath $ApprovedManifest -Raw | ConvertFrom-Json
    if ($approved.mode -ne 'DRY_RUN' -or $approved.workspace -ne $workspaceRoot) {
        throw 'Approved manifest must be a dry-run for this exact workspace.'
    }
    $approvedPaths = @($approved.candidates | Where-Object eligible | ForEach-Object { $_.path })
    foreach ($candidate in $inspected | Where-Object { $_.eligible -and $_.path -in $approvedPaths }) {
        # Re-inspect immediately before deletion, including tracked paths and links.
        $fresh = Inspect-Candidate (Get-Item -LiteralPath $candidate.path -Force)
        if (-not $fresh.eligible) { throw "Candidate became unsafe: $($candidate.path)" }
        $verifiedTarget = Assert-WorkspaceChild $fresh.path
        # Windows PowerShell's legacy MAX_PATH limit needs the extended prefix.
        # Apply it only after validating the ordinary absolute workspace path.
        Remove-Item -LiteralPath ('\\?\' + $verifiedTarget) -Recurse -Force
        $removed.Add($verifiedTarget)
    }
}
$eligible = @($inspected | Where-Object eligible)
[pscustomobject]@{
    mode = $(if ($Execute) { 'EXECUTED' } else { 'DRY_RUN' })
    workspace = $workspaceRoot
    older_than_local = $OlderThan.ToString('o')
    generated_at = [datetime]::UtcNow.ToString('o')
    candidate_count = $inspected.Count
    eligible_count = $eligible.Count
    eligible_bytes = [long](($eligible | Measure-Object -Property bytes -Sum).Sum)
    eligible_files = [long](($eligible | Measure-Object -Property files -Sum).Sum)
    excluded_count = $inspected.Count - $eligible.Count
    removed = @($removed.ToArray())
    candidates = $inspected
} | ConvertTo-Json -Depth 5
