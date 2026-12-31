# boot-agent.ps1 - tiny LAN control endpoint on :9107 (Windows), the
# reverse leg of flightsim-boot.sh: lets the Pi send the workstation back
# to Linux.
#
#   GET /status  (and GET /)     -> 200 "windows"
#   GET /reboot?token=<token>    -> 200 "rebooting", reboot in 5 s
#   GET /launch?token=<token>    -> 200 "launching", runs the
#                                   JarvisGreeting task in the logged-on
#                                   user's session (greeting + sim when
#                                   the recorded intent is "sim")
#   POST /save?token=<token>&name=<file>.md, the file base64 in the body
#                                -> 200 "<where it was saved>": into the
#                                   Downloads folder of the user logged on
#                                   (the Douglas Papers' transcript, sent
#                                   from the deck)
#
# The /llama routes are gone: local inference moved to Douglas, a box of its
# own, and this machine's GPU belongs to the games again.
#
# Token: first line of C:\ProgramData\dualboot\boot-agent.token
# (created by windows/setup.ps1, mirrored into /etc/flightsim/boot.env on
# the Pi). Raw TcpListener rather than HttpListener: the latter needs a
# urlacl reservation for non-localhost prefixes, a hand-rolled HTTP/1.1
# response needs nothing. Runs as SYSTEM at startup (FlightSimBootAgent
# task) so a reboot works even before anyone logs on.

$ErrorActionPreference = 'SilentlyContinue'
$token = (Get-Content 'C:\ProgramData\dualboot\boot-agent.token' -TotalCount 1)
if ($token) { $token = $token.Trim() }

# Arming the firmware for one boot of GRUB is how /reboot reaches Linux now
# that a cold power-on is pointed at Windows. Copied beside this script by
# setup.ps1; if it is missing, /reboot falls back to a plain reboot, which
# is what this agent always used to do.
. "$PSScriptRoot\efi-entry.ps1"

$logFile = "$PSScriptRoot\boot-agent.log"
function Write-AgentLog($msg) {
    try { "$(Get-Date -Format s) $msg" | Add-Content $logFile } catch { }
}

# The Downloads folder of whoever is logged on at the console: their own
# setting for it if they moved it (OneDrive, another drive), else the one in
# their profile. $null when nobody is logged on.
function Get-UserDownloads {
    $who = (Get-CimInstance Win32_ComputerSystem).UserName
    if (-not $who) { return $null }
    $sid = ([System.Security.Principal.NTAccount]$who).Translate([System.Security.Principal.SecurityIdentifier]).Value
    $profileDir = (Get-CimInstance Win32_UserProfile | Where-Object { $_.SID -eq $sid }).LocalPath
    if (-not $profileDir) { return $null }
    $key = "Registry::HKEY_USERS\$sid\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
    # Read as it is written, %USERPROFILE% and all. Get-ItemProperty would
    # fill that in with the profile of whoever is asking, and this runs as
    # SYSTEM: the file went to SYSTEM's own Downloads, where nobody looks.
    $set = $null
    $shell = Get-Item -LiteralPath $key -ErrorAction SilentlyContinue
    if ($shell) {
        $set = $shell.GetValue('{374DE290-123F-4565-9164-39C4925E467B}', $null,
            [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
    }
    if ($set) { return ($set -replace '%USERPROFILE%', $profileDir) }
    return (Join-Path $profileDir 'Downloads')
}

# Never over a file that is there already: name-2.md, name-3.md...
function Save-Download($name, [byte[]]$bytes) {
    $dir = Get-UserDownloads
    if (-not $dir) { return $null }
    if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
    $stem = $name.Substring(0, $name.Length - 3)
    for ($n = 1; $n -lt 100; $n++) {
        $path = Join-Path $dir ($(if ($n -eq 1) { $name } else { "$stem-$n.md" }))
        try {
            $fs = [System.IO.File]::Open($path, [System.IO.FileMode]::CreateNew, [System.IO.FileAccess]::Write)
        } catch { continue }
        try { $fs.Write($bytes, 0, $bytes.Length) } finally { $fs.Close() }
        return $path
    }
    return $null
}

$listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Any, 9107)
$listener.Start()

while ($true) {
    $client = $listener.AcceptTcpClient()
    $reboot = $false
    $launch = $false
    $off = $false
    try {
        $stream = $client.GetStream()
        $stream.ReadTimeout = 3000
        $reader = New-Object System.IO.StreamReader($stream)
        $request = $reader.ReadLine()
        $length = 0
        while (($line = $reader.ReadLine()) -and $line -ne '') {  # drain headers
            if ($line -match '^Content-Length:\s*(\d+)\s*$') { $length = [int64]$Matches[1] }
        }

        $status = '404 Not Found'; $body = 'not found'
        # "/" answers as well as "/status": the Pi's win_up() probe hits the
        # root path, so WIN_PORT can point here instead of at the exporter.
        # Mirrors linux/boot-agent.py. Both are reads, so both stay open.
        if ($request -match '^GET /(status)?(\s|\?)') {
            $status = '200 OK'; $body = 'windows'
        } elseif ($request -match '^POST /save\?token=([^&\s]+)&name=([A-Za-z0-9][A-Za-z0-9._-]{0,79}\.md) ') {
            $saveName = $Matches[2]
            if (-not ($token -and ($Matches[1] -ceq $token))) {
                $status = '403 Forbidden'; $body = 'forbidden'
            } elseif ($length -le 0 -or $length -gt 33554432) {
                $status = '400 Bad Request'; $body = 'bad request'
            } else {
                # Base64 is ASCII, so the characters read are the bytes sent.
                $stream.ReadTimeout = 15000
                $buf = New-Object char[] $length
                $got = 0
                while ($got -lt $length) {
                    $n = $reader.Read($buf, $got, $length - $got)
                    if ($n -le 0) { break }
                    $got += $n
                }
                try {
                    $bytes = [Convert]::FromBase64CharArray($buf, 0, $got)
                    $saved = Save-Download $saveName $bytes
                    if ($saved) { $status = '200 OK'; $body = $saved; Write-AgentLog "save: $saved" }
                    else { $status = '500 Internal Server Error'; $body = 'not saved: nobody is logged on' }
                } catch {
                    $status = '400 Bad Request'; $body = 'bad request'
                }
            }
        } elseif ($request -match '^GET /(reboot|launch|shutdown)\?token=([^ ]+)') {
            if ($token -and ($Matches[2] -ceq $token)) {
                $status = '200 OK'
                # /shutdown, not just /reboot. The panel could start this
                # machine and send it to the other OS but never stop it, so the
                # desk had a touchscreen that could only ever turn things ON.
                switch ($Matches[1]) {
                    'reboot'   {
                        # Point the firmware at GRUB for exactly one boot.
                        # Reboot regardless of the outcome: where the
                        # firmware order was never changed, GRUB's saved
                        # default is still Linux and a plain reboot lands
                        # there - the behaviour this agent shipped with.
                        $armed = $false
                        if (Get-Command Set-NextBootLinux -ErrorAction SilentlyContinue) {
                            $armed = Set-NextBootLinux
                        }
                        if (-not $armed) {
                            Write-AgentLog 'reboot: no Linux firmware entry - relying on the GRUB saved default'
                        }
                        $body = 'rebooting'; $reboot = $true
                    }
                    'launch'   { $body = 'launching';    $launch = $true }
                    'shutdown' { $body = 'powering off'; $off    = $true }
                }
            } else {
                $status = '403 Forbidden'; $body = 'forbidden'
            }
        }

        $bytes = [System.Text.Encoding]::UTF8.GetBytes($body + "`n")
        $head = "HTTP/1.1 $status`r`nContent-Type: text/plain`r`nContent-Length: $($bytes.Length)`r`nConnection: close`r`n`r`n"
        $headBytes = [System.Text.Encoding]::ASCII.GetBytes($head)
        $stream.Write($headBytes, 0, $headBytes.Length)
        $stream.Write($bytes, 0, $bytes.Length)
        $stream.Flush()
    } catch { } finally { $client.Close() }

    if ($reboot) { & shutdown /r /t 5 /f }
    # /t 5 like the reboot: long enough for the reply to leave the wire, short
    # enough that nobody wonders whether the tap registered.
    if ($off) { & shutdown /s /t 5 /f }
    if ($launch) { Start-ScheduledTask -TaskName 'JarvisGreeting' }
}
