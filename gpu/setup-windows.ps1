# gpu/setup-windows.ps1 - install the GPU worker (douglas-gpu) on the
# workstation, under Windows. The same worker is installed under Linux by
# gpu/setup-linux.sh; Douglas sees the two as one machine.
#
# Run ON THE WORKSTATION, in Windows, from a checkout, in an elevated
# PowerShell:
#     .\gpu\setup-windows.ps1
#     .\gpu\setup-windows.ps1 -Token <token>   the token Linux already has
#     .\gpu\setup-windows.ps1 -SkipEngine      the worker without its engine
#     .\gpu\setup-windows.ps1 -Off             stop it and remove its task
#
# What it leaves behind:
#   account  douglas-gpu, a standard local user nobody signs in as: its
#            password is random and kept nowhere but in the task, and it is
#            not shown on the sign-in screen
#   code     C:\ProgramData\douglas-gpu\ (douglas-gpu.py, douglas_engine.py,
#            engines\, run-gpu.cmd), readable by that account and by
#            administrators only
#   config   C:\ProgramData\douglas-gpu\gpu.env (written only if missing)
#   token    C:\ProgramData\dualboot\gpu.token, made once and kept
#   engine   a Python environment with faster-whisper and the CUDA libraries
#            it needs, and the model
#   task     DouglasGpuWorker: started when Windows starts, as that account,
#            whether or not anyone signs in. No automatic sign-in is set up
#            and none is needed.
#   firewall one rule: port 9113, from the tailnet only
#
# What it does not do: touch his face (douglas-avatar keeps its own start,
# by hand or at sign-in, and the worker only watches it), set any threshold
# (tools\gpu-bench.py measures them), or change Tailscale's settings.
#
# This file is ASCII on purpose: see tests/test_ps1_encoding.sh.
param(
    [string]$Token = '',
    [string]$Model = 'large-v3-turbo',
    [string]$Python = '',
    [switch]$SkipEngine,
    [switch]$Off
)
$ErrorActionPreference = 'Stop'

$dest = 'C:\ProgramData\douglas-gpu'
$tokenDir = 'C:\ProgramData\dualboot'
$tokenFile = "$tokenDir\gpu.token"
$task = 'DouglasGpuWorker'
$account = 'douglas-gpu'
$rule = 'Douglas GPU worker 9113'
$port = 9113
$here = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
        ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'run this in an elevated PowerShell (Run as administrator)'
}

if ($Off) {
    Stop-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $task -Confirm:$false -ErrorAction SilentlyContinue
    Remove-NetFirewallRule -DisplayName $rule -ErrorAction SilentlyContinue
    Write-Host 'douglas-gpu is off. Its folder, its settings, its token and its account are where they were.'
    return
}

# -- the card ------------------------------------------------------------
$uuid = ''
$smi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($smi) {
    try {
        $uuid = ((& nvidia-smi --query-gpu=uuid --format=csv,noheader) | Select-Object -First 1).Trim()
        Write-Host ('the card: ' + ((& nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader) | Select-Object -First 1))
    } catch { $uuid = '' }
}
if (-not $uuid) {
    Write-Host 'nvidia-smi does not answer: no driver, or the card is not connected. The worker is installed'
    Write-Host 'all the same and says that it has no card.'
}

# -- a Python to run it with ---------------------------------------------
if (-not $Python) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $Python = (& py -3 -c 'import sys; print(sys.executable)').Trim()
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        $Python = (Get-Command python).Source
    }
}
if (-not $Python -or -not (Test-Path $Python)) {
    throw 'no Python was found: install Python 3.10 or later, or name one with -Python'
}

# -- the files -------------------------------------------------------------
foreach ($d in $dest, "$dest\engines", "$dest\models", "$dest\state", "$dest\logs", "$dest\hf", $tokenDir) {
    New-Item -ItemType Directory -Force -Path $d | Out-Null
}
Copy-Item "$here\douglas-gpu.py" "$dest\douglas-gpu.py" -Force
Copy-Item "$here\douglas_engine.py" "$dest\douglas_engine.py" -Force
Copy-Item "$here\engines\transcribe.py" "$dest\engines\transcribe.py" -Force

# -- the token: the one given, else the one made before, else a new one ----
if ($Token -and $Token -notmatch '^[A-Za-z0-9._-]{16,}$') {
    throw '-Token has to be 16 or more letters, digits, dots and dashes'
}
if ($Token) {
    Set-Content $tokenFile $Token -Encoding ascii
} elseif (-not (Test-Path $tokenFile)) {
    $bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    (-join ($bytes | ForEach-Object { $_.ToString('x2') })) | Set-Content $tokenFile -Encoding ascii
}
$Token = (Get-Content $tokenFile -TotalCount 1).Trim()
# SYSTEM and administrators, and nobody else: S-1-5-18, S-1-5-32-544.
& icacls $tokenFile /inheritance:r /grant:r '*S-1-5-18:F' '*S-1-5-32-544:F' | Out-Null

# -- the engine ------------------------------------------------------------
$venvPy = "$dest\venv\Scripts\python.exe"
$libs = ''
if (-not $SkipEngine) {
    if (-not (Test-Path $venvPy)) { & $Python -m venv "$dest\venv" }
    & $venvPy -m pip install -q --upgrade 'faster-whisper>=1.1,<2' nvidia-cublas-cu12 'nvidia-cudnn-cu12>=9,<10'
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'faster-whisper could not be installed: the worker runs, and says its engine does not start'
    } else {
        Write-Host "fetching the model $Model, if it is not here (once; over a gigabyte)"
        $env:HF_HOME = "$dest\hf"
        & $venvPy -c 'import sys; from faster_whisper import download_model; download_model(sys.argv[1], cache_dir=sys.argv[2])' $Model "$dest\models"
        if ($LASTEXITCODE -ne 0) { Write-Host 'the model could not be fetched: run this again when huggingface.co can be reached' }
    }
}
if (Test-Path $venvPy) {
    # Where the wheels put the CUDA libraries: CTranslate2 loads them by name.
    $site = "$dest\venv\Lib\site-packages\nvidia"
    $libs = (@("$site\cublas\bin", "$site\cudnn\bin") | Where-Object { Test-Path $_ }) -join ';'
}

# -- its settings, written once --------------------------------------------
$envFile = "$dest\gpu.env"
if (-not (Test-Path $envFile)) {
    $lines = @(
        '# douglas-gpu: the workstation''s graphics card, for Douglas.',
        '# After editing:  Stop-ScheduledTask DouglasGpuWorker; Start-ScheduledTask DouglasGpuWorker',
        '#',
        '# Every address, but only this machine and the tailnet are answered, and',
        '# nothing is done without the token.',
        'GPU_BIND=0.0.0.0',
        "GPU_PORT=$port",
        "GPU_TOKEN=$Token",
        '# What this machine is called under both systems: the card''s own id.',
        $(if ($uuid) { "GPU_MACHINE=$uuid" } else { '#GPU_MACHINE=' }),
        "GPU_STATE=$dest\state\state.json",
        '# The engine.',
        $(if (Test-Path $venvPy) { "GPU_TRANSCRIBE_PYTHON=$venvPy" } else { '#GPU_TRANSCRIBE_PYTHON=' }),
        "GPU_TRANSCRIBE_MODEL=$Model",
        'GPU_TRANSCRIBE_DEVICE=cuda',
        "GPU_TRANSCRIBE_MODEL_DIR=$dest\models",
        '# His face (douglas-avatar), when it is running: watched, never started here.',
        'GPU_FACE_URL=http://127.0.0.1:9112',
        '# Programs the background lane gives way to while they run. Check the names',
        '# against tasklist with the simulator and the game running.',
        '#GPU_YIELD_TO=FlightSimulator2024.exe FlightSimulator.exe starwarssquadrons.exe',
        '# How much of the card an engine takes, and what counts as somebody else''s',
        '# load. Not set: nobody has measured them on this card yet. tools\gpu-bench.py',
        '# measures them and prints the lines to put here.',
        '#GPU_ENGINE_TRANSCRIBE_NEEDS_MIB=',
        '#GPU_RESERVE_MIB=',
        '#GPU_BASELINE_MIB=',
        '#GPU_FACE_MIB=',
        '#GPU_FOREIGN_MIB=',
        '#GPU_BUSY_UTIL_PCT=',
        '#GPU_BUSY_FOR_S=',
        '#GPU_QUIET_FOR_S=',
        '#GPU_LISTEN_S='
    )
    Set-Content $envFile $lines -Encoding ascii
} else {
    # The token's line is this script's own, and is kept in step with the token.
    $cur = @(Get-Content $envFile)
    if (-not ($cur -contains "GPU_TOKEN=$Token")) {
        if ($cur -match '^GPU_TOKEN=') {
            $cur = $cur | ForEach-Object { if ($_ -match '^GPU_TOKEN=') { "GPU_TOKEN=$Token" } else { $_ } }
        } else {
            $cur += "GPU_TOKEN=$Token"
        }
        Set-Content $envFile $cur -Encoding ascii
    }
}

# What the task runs: the worker, its journal kept in a file (sizes and
# timings, never words), turned over when it grows.
$runPy = $Python
$cmd = @(
    '@echo off',
    'cd /d "%~dp0"',
    'if exist logs\worker.log for %%F in (logs\worker.log) do if %%~zF GTR 5000000 move /y logs\worker.log logs\worker.log.1 >nul',
    $(if ($libs) { "set ""PATH=$libs;%PATH%""" } else { 'rem no CUDA libraries were found beside the engine' }),
    "set ""HF_HOME=$dest\hf""",
    """$runPy"" -I ""%~dp0douglas-gpu.py"" >> logs\worker.log 2>&1"
)
Set-Content "$dest\run-gpu.cmd" $cmd -Encoding ascii

# -- the account it runs as -------------------------------------------------
# A standard user. Its password is made here, given to the task, and kept
# nowhere else; a new one is made each time this is run.
$pwBytes = New-Object byte[] 30
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($pwBytes)
$plain = [Convert]::ToBase64String($pwBytes) + 'aA1!'
$secure = ConvertTo-SecureString $plain -AsPlainText -Force
if (Get-LocalUser -Name $account -ErrorAction SilentlyContinue) {
    Set-LocalUser -Name $account -Password $secure -PasswordNeverExpires $true
} else {
    New-LocalUser -Name $account -Password $secure -PasswordNeverExpires -UserMayNotChangePassword `
        -AccountNeverExpires -Description 'Runs the GPU worker for Douglas. Nobody signs in as this.' | Out-Null
}
# S-1-5-32-545 is Users, whatever language Windows is in.
if (-not (Get-LocalGroupMember -SID 'S-1-5-32-545' -Member $account -ErrorAction SilentlyContinue)) {
    Add-LocalGroupMember -SID 'S-1-5-32-545' -Member $account
}
# Not offered on the sign-in screen.
$hide = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon\SpecialAccounts\UserList'
New-Item -Path $hide -Force | Out-Null
New-ItemProperty -Path $hide -Name $account -Value 0 -PropertyType DWord -Force | Out-Null

# Its folder: the account may read and run it, and write only where it keeps
# its models, its switch and its journal. Other users of this machine may not
# read it at all: the token is in gpu.env.
& icacls $dest /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' "${account}:(OI)(CI)RX" | Out-Null
foreach ($d in 'models', 'state', 'logs', 'hf') {
    & icacls "$dest\$d" /grant "${account}:(OI)(CI)M" | Out-Null
}

# -- the door ---------------------------------------------------------------
# The tailnet's addresses and no others. The worker checks the same, and the
# token as well.
Remove-NetFirewallRule -DisplayName $rule -ErrorAction SilentlyContinue
New-NetFirewallRule -DisplayName $rule -Direction Inbound -Protocol TCP -LocalPort $port -Action Allow `
    -Profile Any -RemoteAddress '100.64.0.0/10', 'fd7a:115c:a1e0::/48' | Out-Null

# -- the task ---------------------------------------------------------------
# At startup, as that account, with no end and started again if it stops.
$action = New-ScheduledTaskAction -Execute "$dest\run-gpu.cmd" -WorkingDirectory $dest
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
Stop-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Settings $settings `
    -User $account -Password $plain -RunLevel Limited -Force | Out-Null
$plain = $null
Start-ScheduledTask -TaskName $task

# -- asked the way Douglas first asks: who are you? --------------------------
$who = $null
foreach ($i in 1..20) {
    Start-Sleep -Seconds 1
    try { $who = Invoke-RestMethod -Uri "http://127.0.0.1:$port/hello" -TimeoutSec 3; break } catch { $who = $null }
}
if ($who -and $who.worker -eq 'douglas-gpu') {
    Write-Host "douglas-gpu is up: machine $($who.machine), $($who.os)"
} else {
    Write-Host "douglas-gpu did not answer on $port. Look at $dest\logs\worker.log, and at the task's last result:"
    Write-Host "    Get-ScheduledTaskInfo -TaskName $task"
    Write-Host 'If the task could not log on, the account needs "Log on as a batch job" (secpol.msc, User Rights Assignment).'
}

# Douglas reaches it over the tailnet, which has to be up before anyone signs in.
$ts = Get-Command tailscale -ErrorAction SilentlyContinue
if ($ts) {
    try {
        $prefs = (& tailscale debug prefs) | ConvertFrom-Json
        if (-not $prefs.ForceDaemon) {
            Write-Host 'Tailscale is not set to run unattended: it goes down when nobody is signed in, and the worker'
            Write-Host 'cannot be reached then. To change that:  tailscale up --unattended'
        }
    } catch {
        Write-Host 'Tailscale''s settings could not be read: check that it runs unattended (tailscale up --unattended)'
    }
} else {
    Write-Host 'tailscale was not found: Douglas reaches the worker over the tailnet'
}

Write-Host ''
Write-Host 'The worker''s token. On Douglas, add it to COMPUTE_GPU_TOKEN in /etc/douglas/compute.env'
Write-Host '(with a space after the other system''s, if that has one of its own), and restart douglas-compute:'
Write-Host "    $Token"
Write-Host 'To give Linux the same token:  sudo GPU_TOKEN=<that> ./gpu/setup-linux.sh'
