# avatar/export-ditto-patch.ps1 - write down, as a patch, what was changed in
# the Ditto checkout on this machine, so that the changes are in the
# repository and not only on this disk.
#
# His face has only ever been run under Windows, from a checkout of
# antgroup/ditto-talkinghead with three small changes made by hand, in two
# files (avatar/README.md says which). Setting the face up under Linux
# starts from the same upstream commit and wants to know exactly what those
# changes were: which are Windows' own, and which any current toolchain
# needs.
#
# Run ON THE WORKSTATION, in Windows, from a checkout of this repository.
# Windows does not run a .ps1 unasked ("running scripts is disabled on this
# system"), so it is started the way the other scripts here are, which lifts
# that for the one run and changes no policy:
#     powershell -ExecutionPolicy Bypass -File avatar\export-ditto-patch.ps1
#     powershell -ExecutionPolicy Bypass -File avatar\export-ditto-patch.ps1 -Ditto D:\somewhere\ditto-talkinghead
#
# It writes avatar\patches\ditto-windows.patch (what `git diff` says against
# the commit the checkout is on) and avatar\patches\ditto-upstream.txt (where
# the checkout came from, its commit, and which files differ). It changes
# nothing in the Ditto checkout. Commit the two files it writes.
#
# This file is ASCII on purpose: see tests/test_ps1_encoding.sh.
param(
    [string]$Ditto = 'C:\DougAvatar\ditto-talkinghead',
    [string]$Out = ''
)
$ErrorActionPreference = 'Stop'

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not $Out) { $Out = Join-Path $here 'patches' }
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { throw 'git was not found on the PATH' }
if (-not (Test-Path (Join-Path $Ditto '.git'))) {
    throw "$Ditto is not a git checkout. Name the Ditto checkout with -Ditto. If it was unpacked from an archive and not cloned, the changed files have to be compared with upstream by hand."
}
New-Item -ItemType Directory -Force -Path $Out | Out-Null

$commit = (& git -C $Ditto rev-parse HEAD).Trim()
$remote = (& git -C $Ditto config --get remote.origin.url)
$changed = @(& git -C $Ditto diff --name-only HEAD)
$untracked = @(& git -C $Ditto ls-files --others --exclude-standard)

$patch = Join-Path $Out 'ditto-windows.patch'
# git writes the file itself: PowerShell's own redirection would re-encode it.
& git -C $Ditto diff --no-color --no-ext-diff "--output=$patch" HEAD
if ($LASTEXITCODE -ne 0) { throw 'git diff failed' }

$note = @(
    '# What avatar/patches/ditto-windows.patch applies to. Written by',
    '# avatar/export-ditto-patch.ps1 on the workstation; not edited by hand.',
    "upstream: $remote",
    "commit: $commit",
    "exported: $((Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ'))",
    "changed files: $($changed.Count)"
) + ($changed | ForEach-Object { "  $_" }) + @(
    "files git does not know (not in the patch): $($untracked.Count)"
) + ($untracked | Select-Object -First 40 | ForEach-Object { "  $_" })
Set-Content (Join-Path $Out 'ditto-upstream.txt') $note -Encoding ascii

Write-Host "Ditto is at $commit, with $($changed.Count) changed file(s):"
$changed | ForEach-Object { Write-Host "    $_" }
if ($changed.Count -eq 0) {
    Write-Host 'Nothing differs from that commit. If the changes were committed in the checkout, the patch is'
    Write-Host 'empty: say which commit upstream was at (avatar/README.md names c3e47ee) and diff against that.'
}
Write-Host "Written: $patch"
Write-Host "         $(Join-Path $Out 'ditto-upstream.txt')"
Write-Host 'Commit both. Engines built here are for this card under this driver and are not carried over.'
