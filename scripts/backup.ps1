<#
.SYNOPSIS
    Local backup of the Viziwall ERP code (git bundle) and downloaded database backups.

.DESCRIPTION
    1. git fetch origin, then writes <Destination>\code\viziwall-quotes-<yyyyMMdd-HHmmss>.bundle
       with `git bundle create --all` (full offline history, including origin/master = what Railway runs).
    2. Moves viziwall-backup-*.zip files from $env:USERPROFILE\Downloads into <Destination>\db\.
    3. Keeps only the newest -Keep files in each of those two subfolders (matching patterns only).
    4. Prints a summary.

    Only reads the git repository and the Downloads folder; only writes under -Destination.
    It never reads or copies backend/.env or backend/dev.db and never contacts production
    (the only network call is `git fetch origin`).

.EXAMPLE
    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\backup.ps1
    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\backup.ps1 -Destination D:\Backups -Keep 60
#>
[CmdletBinding()]
param(
    [string]$Destination = (Join-Path $env:USERPROFILE 'ViziwallBackups'),
    [ValidateRange(1, 100000)]
    [int]$Keep = 30
)

$ErrorActionPreference = 'Stop'

# Absolute path, so git (run with -C <repo>) writes the bundle where the caller meant.
$Destination = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destination)

$repoRoot = Split-Path -Parent $PSScriptRoot
$codeDir = Join-Path $Destination 'code'
$dbDir = Join-Path $Destination 'db'
$downloads = Join-Path $env:USERPROFILE 'Downloads'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'

foreach ($dir in @($codeDir, $dbDir)) {
    if (-not (Test-Path -LiteralPath $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
}

# --- (a) code: git bundle -------------------------------------------------------------------
$bundlePath = Join-Path $codeDir "viziwall-quotes-$stamp.bundle"
$fetchOk = $true
& git -C $repoRoot fetch origin
if ($LASTEXITCODE -ne 0) {
    $fetchOk = $false
    Write-Warning "git fetch origin failed (offline?); bundling the local refs as they are."
}
& git -C $repoRoot bundle create $bundlePath --all
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $bundlePath)) {
    throw "git bundle create failed."
}
$originMaster = '(none)'
try {
    $rev = & git -C $repoRoot rev-parse --verify --quiet --short origin/master
    if ($LASTEXITCODE -eq 0 -and $rev) { $originMaster = $rev }
} catch { }

# --- (b) db: move downloaded backup zips ----------------------------------------------------
$moved = @()
if (Test-Path -LiteralPath $downloads) {
    $zips = Get-ChildItem -LiteralPath $downloads -Filter 'viziwall-backup-*.zip' -File
    foreach ($zip in $zips) {
        $target = Join-Path $dbDir $zip.Name
        if (Test-Path -LiteralPath $target) {
            # Same name already filed: keep both rather than overwrite.
            $target = Join-Path $dbDir ("{0}-dup-{1}{2}" -f $zip.BaseName, $stamp, $zip.Extension)
        }
        Move-Item -LiteralPath $zip.FullName -Destination $target
        $moved += (Split-Path -Leaf $target)
    }
}

# --- (c) retention: newest -Keep files per subfolder, own patterns only ---------------------
function Remove-OldBackups {
    param([string]$Dir, [string]$Pattern, [int]$Keep)
    $files = @(Get-ChildItem -LiteralPath $Dir -Filter $Pattern -File |
        Sort-Object LastWriteTime -Descending)
    $old = @($files | Select-Object -Skip $Keep)
    foreach ($f in $old) {
        Remove-Item -LiteralPath $f.FullName -Force
    }
    return $old.Count
}
$removedCode = Remove-OldBackups -Dir $codeDir -Pattern 'viziwall-quotes-*.bundle' -Keep $Keep
$removedDb = Remove-OldBackups -Dir $dbDir -Pattern 'viziwall-backup-*.zip' -Keep $Keep

# --- (d) summary ----------------------------------------------------------------------------
$bundleSize = [math]::Round((Get-Item -LiteralPath $bundlePath).Length / 1MB, 2)
$codeCount = @(Get-ChildItem -LiteralPath $codeDir -Filter 'viziwall-quotes-*.bundle' -File).Count
$dbCount = @(Get-ChildItem -LiteralPath $dbDir -Filter 'viziwall-backup-*.zip' -File).Count

Write-Host ''
Write-Host 'Viziwall backup summary'
Write-Host "  Destination     : $Destination"
Write-Host "  git fetch origin: $(if ($fetchOk) { 'ok' } else { 'FAILED (local refs only)' })"
Write-Host "  Code bundle     : $bundlePath ($bundleSize MB, origin/master $originMaster)"
Write-Host "  DB zips moved   : $($moved.Count)$(if ($moved.Count) { ' - ' + ($moved -join ', ') })"
Write-Host "  Removed (old)   : $removedCode bundle(s), $removedDb zip(s) (keep $Keep)"
Write-Host "  Now stored      : $codeCount bundle(s) in code\, $dbCount zip(s) in db\"
if ($dbCount -eq 0) {
    Write-Host '  Note: no DB backup stored yet - download one from the Backup page in the app.'
}
