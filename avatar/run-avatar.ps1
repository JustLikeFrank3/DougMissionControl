# run-avatar.ps1 - start Douglas's face on this workstation, in this window.
#
# Nothing is installed and nothing is registered to start by itself: close
# the window, or Ctrl+C, and the feature is off everywhere. (To have it
# start when you log in, see start-at-login.ps1.) Settings come
# from avatar.env beside this file (see README.md); the Python is the one in
# the environment the README has you make.
#
#   .\run-avatar.ps1 -Python C:\DougAvatar\env-ditto\Scripts\python.exe -Ffmpeg C:\DougAvatar\bin
param(
    [string]$Python = "C:\DougAvatar\env-ditto\Scripts\python.exe",
    [string]$Ffmpeg = "C:\DougAvatar\bin"
)
$ErrorActionPreference = "Stop"
if (-not (Test-Path $Python)) { throw "No Python at $Python. See avatar\README.md, 'The workstation'." }
if (-not (Test-Path (Join-Path $PSScriptRoot "avatar.env"))) {
    throw "No avatar.env beside this script. See avatar\README.md for what goes in it."
}
if (Test-Path $Ffmpeg) { $env:PATH = "$Ffmpeg;$env:PATH" }
$env:PYTHONIOENCODING = "utf-8"
& $Python -u (Join-Path $PSScriptRoot "douglas-avatar.py")
