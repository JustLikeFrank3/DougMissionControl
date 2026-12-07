# start-at-login.ps1 - have Douglas's face start by itself when you log in.
#
#   powershell -ExecutionPolicy Bypass -File avatar\start-at-login.ps1
#   powershell -ExecutionPolicy Bypass -File avatar\start-at-login.ps1 -Remove
#
# It puts one small file, douglas-face.cmd, in your Startup folder. At login
# that file opens run-avatar.ps1 in a window of its own, minimised. Nothing
# else is installed: no service, no scheduled task, no administrator needed.
# The window is still the off switch: close it and the face is off until the
# next login. To stop it starting by itself, run this with -Remove, delete
# the file, or switch it off under Task Manager > Startup apps.
#
# It does not start the face now: for that, run-avatar.ps1 as before.
#
# The face holds about 2.7 GB of the graphics card for as long as it runs,
# so with this it does so from every login: close its window before a flight.
#
# -Python and -Ffmpeg are passed on to run-avatar.ps1, for an install that
# is not where that script expects it.
param(
    [switch]$Remove,
    [string]$Python = "",
    [string]$Ffmpeg = ""
)
$ErrorActionPreference = "Stop"
$startup = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup"
$file = Join-Path $startup "douglas-face.cmd"

if ($Remove) {
    if (Test-Path $file) {
        Remove-Item $file
        Write-Host "Removed $file - the face no longer starts at login."
    } else {
        Write-Host "Nothing to remove: the face was not set to start at login."
    }
    exit 0
}

$run = Join-Path $PSScriptRoot "run-avatar.ps1"
if (-not (Test-Path $run)) { throw "No run-avatar.ps1 beside this script." }
if (-not (Test-Path (Join-Path $PSScriptRoot "avatar.env"))) {
    throw "No avatar.env beside this script. Get the face running by hand first (see README.md)."
}
if (-not (Test-Path $startup)) { throw "No Startup folder at $startup." }

$line = "@start `"Douglas face`" /min powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$run`""
if ($Python) { $line = "$line -Python `"$Python`"" }
if ($Ffmpeg) { $line = "$line -Ffmpeg `"$Ffmpeg`"" }
Set-Content -Path $file -Value $line -Encoding ASCII
Write-Host "Wrote $file"
Write-Host "The face starts, minimised, the next time you log in. It is not started now."
