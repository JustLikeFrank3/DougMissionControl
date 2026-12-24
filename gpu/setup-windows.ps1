# gpu/setup-windows.ps1 - install the GPU worker (douglas-gpu) on the
# workstation, under Windows. The same worker is installed under Linux by
# gpu/setup-linux.sh; Douglas sees the two as one machine.
#
# Run ON THE WORKSTATION, in Windows, from a checkout, in an elevated
# PowerShell:
#     .\gpu\setup-windows.ps1
#     .\gpu\setup-windows.ps1 -Token <token>   the token Linux already has
#     .\gpu\setup-windows.ps1 -SkipEngine      the worker without its engine
#     .\gpu\setup-windows.ps1 -ImageModels D:\models\draw
#                                              pictures too: the folder that has
#                                              diffusion_models\, text_encoders\, vae\
#     .\gpu\setup-windows.ps1 -ImageServer D:\sd  where sd-server.exe and its
#                                              libraries are, if they are here already
#     .\gpu\setup-windows.ps1 -Studio D:\studio   cards from a photograph too
#                                              (docs/agent/studio.md): the folder
#                                              gpu/studio-stage-windows.sh made
#     .\gpu\setup-windows.ps1 -YieldTo 'a.exe b.exe'   more programs the card is
#                                              the owner's while they run
#     .\gpu\setup-windows.ps1 -Off             stop it and remove its task
#
# What it leaves behind:
#   account  douglas-gpu, a standard local user nobody signs in as: its
#            password is random and kept nowhere but in the task, and it is
#            not shown on the sign-in screen. It is given one right, to log
#            on as a batch job, without which its task never starts
#   code     C:\ProgramData\douglas-gpu\ (douglas-gpu.py, douglas_engine.py,
#            engines\, run-gpu.cmd), readable by that account and by
#            administrators only
#   config   C:\ProgramData\douglas-gpu\gpu.env (written only if missing)
#   token    C:\ProgramData\dualboot\gpu.token, made once and kept
#   engine   a Python environment with faster-whisper and the CUDA libraries
#            it needs, and the model
#   python   C:\ProgramData\douglas-gpu\python\, a copy of the Python it was
#            given, only where that one is inside somebody's own folder (a
#            Python installed for one person), which the account cannot read
#   pictures with -ImageModels: the models in C:\ProgramData\douglas-gpu\draw\
#            (moved there when they are on this drive, else copied), and
#            stable-diffusion.cpp's image server with its CUDA libraries in
#            bin\: from -ImageServer, else the release named below, fetched
#            from GitHub (a gigabyte, once) and checked against its SHA-256
#   studio   with -Studio: a second Python environment for the outliner
#            (outline-venv\: torch for the processor, torchvision, SAM 2) made
#            from the packages in that folder and from nowhere else, each
#            checked against the SHA-256 listed beside it, and its two weights
#            in outline\. The model that fills is one of the picture models:
#            it comes with -ImageModels, in diffusion_models\
#   report   C:\ProgramData\douglas-gpu\logs\setup-report.txt: what this run
#            found and did. Never the token.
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
    [string]$ImageModels = '',
    [string]$ImageServer = '',
    [string]$Studio = '',
    [string]$YieldTo = '',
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

# The image server: stable-diffusion.cpp at the commit gpu/setup-linux.sh
# builds (SD_REF there), as its authors built it for Windows with CUDA 12,
# and the CUDA libraries it needs beside it. Each is checked against the
# SHA-256 GitHub gives for it before anything in it is used.
$sdBase = 'https://github.com/leejet/stable-diffusion.cpp/releases/download/master-1117-0d71f96'
$sdZips = @(
    @{ Name = 'sd-master-0d71f96-bin-win-cuda12-x64.zip'
       Sha = 'b2db431b50e5c5b87c25b6b52006627eae866193634112f68c57daf7c1c8cb0d' },
    @{ Name = 'cudart-sd-bin-win-cu12-x64.zip'
       Sha = 'fe20366827d357c00797eebb58244dddab7fd9a348d70090c3871004c320f38d' }
)
# The programs the worker gives the card up to unless told otherwise
# (YIELD_TO in douglas-gpu.py): -YieldTo adds to these.
$yieldUsual = 'FlightSimulator2024.exe FlightSimulator.exe starwarssquadrons.exe'

# What this run found and did, for the report. Never the token.
$report = New-Object System.Collections.Generic.List[string]
function Say([string]$line) {
    Write-Host $line
    $report.Add($line)
}

# Everything below is one attempt: however it ends, what it found and did is
# written down (the end of this file), and a run that stops says where.
try {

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
        Say ('the card: ' + ((& nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader) | Select-Object -First 1))
    } catch { $uuid = '' }
}
if (-not $uuid) {
    Say 'nvidia-smi does not answer: no driver, or the card is not connected. The worker is installed'
    Say 'all the same and says that it has no card.'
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
Copy-Item "$here\engines\image.py" "$dest\engines\image.py" -Force
Copy-Item "$here\engines\outline.py" "$dest\engines\outline.py" -Force

# -- a Python the worker's account can read ---------------------------------
# A Python installed for one person is inside that person's own folder, and
# no other account of this machine can read it: the task would start and end
# at once. Its files are copied beside the worker then (without the packages
# that person added: the worker needs none of them), and the copy is used.
$pyHome = ''
try { $pyHome = (& $Python -c 'import sys; print(sys.base_prefix)').Trim() } catch { $pyHome = '' }
if ($pyHome -and (Test-Path "$pyHome\python.exe") -and ($pyHome -like "$env:SystemDrive\Users\*")) {
    & robocopy $pyHome "$dest\python" /E /XD "$pyHome\Lib\site-packages" __pycache__ /NFL /NDL /NJH /NJS /NP /R:1 /W:1 | Out-Null
    if ($LASTEXITCODE -ge 8 -or -not (Test-Path "$dest\python\python.exe")) {
        throw "the Python in $pyHome could not be copied to $dest\python (robocopy said $LASTEXITCODE)"
    }
    $Python = "$dest\python\python.exe"
    Say "python: a copy of $pyHome, in $dest\python (that one is in a folder the worker's account cannot read)"
} else {
    Say "python: $Python"
}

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
# SYSTEM and administrators, and nobody else: S-1-5-18, S-1-5-32-544. A file
# that was put here by somebody else (from Linux, say) may let anybody read
# it: what it came with is taken away first, and then what it inherits.
& icacls $tokenFile /reset /Q | Out-Null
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

# -- pictures ---------------------------------------------------------------
# The models where -ImageModels says they are, and the image server. Nothing
# here stops the rest: a worker without pictures is still a worker, and what
# went wrong is said.
$drawDir = "$dest\draw"
$binDir = "$dest\bin"
$sdExe = "$binDir\sd-server.exe"
$pictures = $false
if ($ImageModels -or (Test-Path "$drawDir\diffusion_models")) {
    try {
        if ($ImageModels) {
            if (-not (Test-Path "$ImageModels\diffusion_models")) {
                throw "-ImageModels: there is no diffusion_models folder in $ImageModels"
            }
            $from = (Resolve-Path $ImageModels).Path.TrimEnd('\')
            if ($from -ne $drawDir) {
                $same = ([IO.Path]::GetPathRoot($from)) -eq ([IO.Path]::GetPathRoot($dest))
                $moved = 0
                foreach ($f in Get-ChildItem -LiteralPath $from -Recurse -File) {
                    $rel = $f.FullName.Substring($from.Length + 1)
                    $to = Join-Path $drawDir $rel
                    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $to) | Out-Null
                    if (Test-Path -LiteralPath $to) {
                        if ((Get-Item -LiteralPath $to).Length -eq $f.Length) { continue }
                        Remove-Item -LiteralPath $to -Force       # a piece of one, from a run that was stopped
                    }
                    if ($same) { Move-Item -LiteralPath $f.FullName -Destination $to } else { Copy-Item -LiteralPath $f.FullName -Destination $to }
                    $moved++
                }
                Say "pictures: $moved model files $(if ($same) { 'moved' } else { 'copied' }) from $from to $drawDir"
            }
        }
        foreach ($f in Get-ChildItem -LiteralPath $drawDir -Recurse -File) {
            $rel = $f.FullName.Substring($drawDir.Length + 1)
            $gb = [math]::Round($f.Length / 1GB, 1)
            Say "pictures: model  $gb GB  $rel"
        }

        # The image server: from the folder given, else as it is here, else fetched.
        New-Item -ItemType Directory -Force -Path $binDir | Out-Null
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $unpack = {
            param($zip)
            $z = [IO.Compression.ZipFile]::OpenRead($zip)
            try {
                foreach ($e in $z.Entries) {
                    if ($e.Name -and $e.Name -match '\.(exe|dll)$') {
                        [IO.Compression.ZipFileExtensions]::ExtractToFile($e, (Join-Path $binDir $e.Name), $true)
                    }
                }
            } finally { $z.Dispose() }
        }
        if ($ImageServer) {
            $exe = Get-ChildItem -LiteralPath $ImageServer -Recurse -File -Filter 'sd-server.exe' | Select-Object -First 1
            if ($exe) {
                Get-ChildItem -LiteralPath $exe.DirectoryName -File | Where-Object { $_.Extension -in '.exe', '.dll' } |
                    ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $binDir $_.Name) -Force }
                Say "pictures: the image server and its libraries copied from $($exe.DirectoryName)"
            } else {
                foreach ($z in $sdZips) {
                    $zip = Join-Path $ImageServer $z.Name
                    if (-not (Test-Path -LiteralPath $zip)) { throw "-ImageServer: neither sd-server.exe nor $($z.Name) is in $ImageServer" }
                    if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $z.Sha) { throw "$zip is not the file GitHub lists (its SHA-256 differs): not used" }
                    & $unpack $zip
                }
                Say "pictures: the image server unpacked from the archives in $ImageServer (SHA-256 checked)"
            }
        } elseif (-not (Test-Path $sdExe)) {
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            $dl = "$dest\dl"
            New-Item -ItemType Directory -Force -Path $dl | Out-Null
            $quiet = $ProgressPreference
            $ProgressPreference = 'SilentlyContinue'      # its progress bar makes a download many times slower
            try {
                foreach ($z in $sdZips) {
                    $zip = Join-Path $dl $z.Name
                    if (-not ((Test-Path -LiteralPath $zip) -and ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -eq $z.Sha))) {
                        Write-Host "fetching $($z.Name) from GitHub (once; this one is hundreds of megabytes)"
                        Invoke-WebRequest -Uri "$sdBase/$($z.Name)" -OutFile $zip -UseBasicParsing
                    }
                    if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $z.Sha) { throw "$($z.Name) came back different from the file GitHub lists (its SHA-256 differs): not used" }
                    & $unpack $zip
                }
            } finally { $ProgressPreference = $quiet }
            Remove-Item -LiteralPath $dl -Recurse -Force -ErrorAction SilentlyContinue
            Say 'pictures: the image server fetched from GitHub (SHA-256 checked) and unpacked'
        }
        if (-not (Test-Path $sdExe)) { throw "there is no sd-server.exe in $binDir" }
        if (-not (Test-Path "$env:windir\System32\msvcp140.dll")) {
            Say 'pictures: the Visual C++ 2015-2022 x64 runtime is not installed, and the image server needs it'
            Say '          (https://aka.ms/vs/17/release/vc_redist.x64.exe). Install it and run this again.'
        }

        # Asked what it can draw on, as the engine asks before it starts it.
        # (What it writes beside its answer is not an error of this script's.)
        $stop = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try { $found = @(& $sdExe --list-devices 2>&1 | ForEach-Object { "$_" }) } finally { $ErrorActionPreference = $stop }
        foreach ($ln in $found) { Say "pictures: the image server sees  $ln" }
        if (-not ($found -match '^\s*cuda')) {
            Say 'pictures: the image server finds no CUDA card. The engine refuses pictures until it does,'
            Say '          and Douglas draws himself. (A library missing beside it shows as no output at all.)'
        }
        $pictures = $true
    } catch {
        Say "pictures: not set up: $($_.Exception.Message)"
        Say '          The worker is installed all the same. Put right what it names and run this again.'
    }
}

# -- the studio ---------------------------------------------------------------
# Cards made from a photograph (docs/agent/studio.md). The card fills in a
# plate around the people and animals of the photograph, with a model that
# is one more of the picture models; who is in the photograph, and their
# outlines, is found on the processor by an engine with a Python of its own.
# Nothing is fetched: the packages, SAM 2 and the weights all come from the
# folder -Studio names (gpu/studio-stage-windows.sh makes it, under Linux),
# and nothing here stops the rest.
$fillModel = 'flux1-fill-dev-Q8_0.gguf'
$samFile = 'sam2.1_hiera_large.pt'
$detFile = 'maskrcnn_resnet50_fpn_v2_coco-73cbd019.pth'
$outVenv = "$dest\outline-venv"
$outPy = "$outVenv\Scripts\python.exe"
$outDir = "$dest\outline"
$fill = $pictures -and (Test-Path "$drawDir\diffusion_models\$fillModel")
$outline = $false
if ($Studio -or (Test-Path $outPy)) {
    try {
        if ($Studio) {
            foreach ($need in 'wheels\requirements.txt', 'sam2\build_sam.py', "weights\$samFile", "weights\$detFile") {
                if (-not (Test-Path -LiteralPath (Join-Path $Studio $need))) { throw "-Studio: there is no $need in $Studio" }
            }
            if (-not (Test-Path $outPy)) { & $Python -m venv $outVenv }
            if (-not (Test-Path $outPy)) { throw "no Python environment could be made in $outVenv" }
            # (No double quote inside what Python is given: PowerShell 5.1 drops them.)
            $pyIs = ((& $outPy -c 'import sys; print(sys.version_info[0], sys.version_info[1])').Trim()) -replace ' ', '.'
            # From that folder only (--no-index), and each file only if it is
            # the one listed (--require-hashes): nothing is asked of the internet.
            & $outPy -m pip install -q --disable-pip-version-check --no-index --find-links "$Studio\wheels" `
                --require-hashes -r "$Studio\wheels\requirements.txt"
            if ($LASTEXITCODE -ne 0) {
                $made = ''
                try { $made = (Get-Content "$Studio\wheels\python.txt" -TotalCount 1).Trim() } catch { }
                throw "the outliner's packages could not be installed from $Studio\wheels (they are for Python $made; this one is $pyIs)"
            }
            # SAM 2 itself is Python files and settings, laid beside the packages.
            & robocopy "$Studio\sam2" "$outVenv\Lib\site-packages\sam2" /E /XD __pycache__ /NFL /NDL /NJH /NJS /NP /R:1 /W:1 | Out-Null
            if ($LASTEXITCODE -ge 8) { throw "SAM 2 could not be copied into $outVenv (robocopy said $LASTEXITCODE)" }
            New-Item -ItemType Directory -Force -Path $outDir | Out-Null
            foreach ($w in $samFile, $detFile) {
                $src = Get-Item -LiteralPath (Join-Path "$Studio\weights" $w)
                $to = Join-Path $outDir $w
                if (-not ((Test-Path -LiteralPath $to) -and ((Get-Item -LiteralPath $to).Length -eq $src.Length))) {
                    Copy-Item -LiteralPath $src.FullName -Destination $to -Force
                }
            }
        }
        foreach ($w in $samFile, $detFile) {
            if (-not (Test-Path -LiteralPath (Join-Path $outDir $w))) { throw "there is no $w in $outDir" }
        }
        # Tried the way the worker starts it: can it load what it needs?
        $stop = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try {
            $found = @(& $outPy -I -c 'import torch, torchvision, sam2, numpy, PIL; print(torch.__version__, torchvision.__version__, numpy.__version__, PIL.__version__)' 2>&1 | ForEach-Object { "$_" })
            $tried = $LASTEXITCODE
        } finally { $ErrorActionPreference = $stop }
        if ($tried -ne 0) { throw ("the outliner's Python cannot load what it needs: " + (($found | Select-Object -Last 1))) }
        Say ("the studio: the outliner's Python works (torch, torchvision, numpy, Pillow: " + ($found | Select-Object -Last 1) + ')')
        $outline = $true
    } catch {
        Say "the studio: the outliner is not set up: $($_.Exception.Message)"
        Say '            The worker is installed all the same. Put right what it names and run this again.'
    }
}
if ($Studio -and -not $fill) {
    Say "the studio: the model that fills ($fillModel) is not among the picture models: put it in the"
    Say '            diffusion_models folder that -ImageModels names, and run this again with -ImageModels.'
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
        $(if ($YieldTo) { "GPU_YIELD_TO=$yieldUsual $YieldTo" } else { "#GPU_YIELD_TO=$yieldUsual" }),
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

# The programs the card is given up to, where the file was here already:
# the ones named now are added to the line, and no name is taken out.
if ($YieldTo) {
    $cur = @(Get-Content $envFile)
    $line = $cur | Where-Object { $_ -match '^GPU_YIELD_TO=' } | Select-Object -First 1
    $have = if ($line) { ($line -replace '^GPU_YIELD_TO=', '') -split '\s+' | Where-Object { $_ } } else { $yieldUsual -split ' ' }
    $all = @($have) + @($YieldTo -split '\s+' | Where-Object { $_ -and ($have -notcontains $_) })
    $new = 'GPU_YIELD_TO=' + ($all -join ' ')
    if ($line) { $cur = $cur | ForEach-Object { if ($_ -match '^GPU_YIELD_TO=') { $new } else { $_ } } } else { $cur += $new }
    Set-Content $envFile $cur -Encoding ascii
    Say ('gives the card up to: ' + ($all -join ' '))
}

# The lines for pictures, added once, where pictures were set up.
if ($pictures) {
    $cur = @(Get-Content $envFile)
    if (-not ($cur -match '^GPU_IMAGE_SERVER=')) {
        $picLines = @(
            '# Pictures (engines\image.py). The image server is the engine''s own: started',
            '# at the first picture, on a port of this machine nobody else is told, and',
            '# ended five minutes after the last (GPU_ENGINE_IMAGE_IDLE_S), or at once',
            '# when the card is the owner''s. FLUX.1 Krea [dev] draws and FLUX.1 Kontext',
            '# [dev] edits unless the lines below say otherwise ("recipe file", the file',
            '# under GPU_IMAGE_MODEL_DIR); an empty GPU_IMAGE_EDIT is a card that only draws.',
            "GPU_IMAGE_SERVER=$sdExe",
            "GPU_IMAGE_MODEL_DIR=$drawDir",
            '#GPU_IMAGE_DRAW=flux1-dev diffusion_models/flux1-krea-dev-Q8_0.gguf',
            '#GPU_IMAGE_DRAW_STEPS=20',
            '#GPU_IMAGE_EDIT=flux1-kontext diffusion_models/flux1-kontext-dev-Q8_0.gguf',
            '#GPU_IMAGE_EDIT_STEPS=8',
            '#GPU_ENGINE_IMAGE_IDLE_S=300',
            '# How much of the card has to be free for a picture to be taken. Not set:',
            '# nobody has measured what a game leaves on this card.',
            '#GPU_ENGINE_IMAGE_NEEDS_MIB='
        )
        Set-Content $envFile (@($cur) + $picLines) -Encoding ascii
    }
    # Which engines it offers. A line the owner wrote is added to, never
    # replaced; with no transcription engine installed, pictures alone.
    $cur = @(Get-Content $envFile)
    $line = $cur | Where-Object { $_ -match '^GPU_ENGINES=' } | Select-Object -First 1
    if (-not $line) {
        Set-Content $envFile (@($cur) + $(if (Test-Path $venvPy) { 'GPU_ENGINES=transcribe image' } else { 'GPU_ENGINES=image' })) -Encoding ascii
    } elseif ($line -notmatch '(=| )image( |$)') {
        $cur = $cur | ForEach-Object { if ($_ -match '^GPU_ENGINES=') { "$_ image" } else { $_ } }
        Set-Content $envFile $cur -Encoding ascii
    }
    Say ('engines: ' + ((Get-Content $envFile | Where-Object { $_ -match '^GPU_ENGINES=' } | Select-Object -First 1) -replace '^GPU_ENGINES=', ''))
}

# The lines for the studio, each added once, where its part was set up. The
# memory figures are what each engine took of the machine's own memory under
# Linux on 2026-12-21 (13.2 GB and 2.1 GB): with less than that to be had the
# job is refused, not started, and the two are never loaded together.
if ($fill -or $outline) {
    $cur = @(Get-Content $envFile)
    $studioLines = @(
        "GPU_IMAGE_FILL=flux1-fill diffusion_models/$fillModel",
        'GPU_ENGINE_IMAGE_NEEDS_RAM_MIB=13500',
        "GPU_OUTLINE_PYTHON=$outPy",
        "GPU_OUTLINE_SAM=$outDir\$samFile",
        "GPU_OUTLINE_DETECTOR=$outDir\$detFile",
        'GPU_OUTLINE_THREADS=4',
        'GPU_ENGINE_OUTLINE_NEEDS_RAM_MIB=2500'
    )
    $add = @()
    foreach ($ln in $studioLines) {
        $key = $ln.Substring(0, $ln.IndexOf('='))
        $forOutline = $key -like '*OUTLINE*'
        if (($forOutline -and -not $outline) -or (-not $forOutline -and -not $fill)) { continue }
        if (-not ($cur -match "^$key=")) { $add += $ln }
    }
    if ($add.Count -gt 0) {
        $add = @('# The studio (docs/agent/studio.md): filling on the card, outlining on the processor.') + $add
        Set-Content $envFile (@($cur) + $add) -Encoding ascii
    }
    if ($outline) {
        # `outline` added to the engines it offers, and what was there kept.
        $cur = @(Get-Content $envFile)
        $line = $cur | Where-Object { $_ -match '^GPU_ENGINES=' } | Select-Object -First 1
        if (-not $line) {
            Set-Content $envFile (@($cur) + $(if (Test-Path $venvPy) { 'GPU_ENGINES=transcribe outline' } else { 'GPU_ENGINES=outline' })) -Encoding ascii
        } elseif ($line -notmatch '(=| )outline( |$)') {
            $cur = $cur | ForEach-Object { if ($_ -match '^GPU_ENGINES=') { "$_ outline" } else { $_ } }
            Set-Content $envFile $cur -Encoding ascii
        }
    }
    Say ('the studio: fills on the card: {0}; outlines: {1}; engines: {2}' -f $(if ($fill) { 'yes' } else { 'no' }),
        $(if ($outline) { 'yes' } else { 'no' }),
        ((Get-Content $envFile | Where-Object { $_ -match '^GPU_ENGINES=' } | Select-Object -First 1) -replace '^GPU_ENGINES=', ''))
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
    # (Windows takes 48 characters for a description and stops at a longer one.)
    New-LocalUser -Name $account -Password $secure -PasswordNeverExpires -UserMayNotChangePassword `
        -AccountNeverExpires -Description 'Runs the GPU worker for Douglas. No sign-in.' | Out-Null
}
# S-1-5-32-545 is Users, whatever language Windows is in.
if (-not (Get-LocalGroupMember -SID 'S-1-5-32-545' -Member $account -ErrorAction SilentlyContinue)) {
    Add-LocalGroupMember -SID 'S-1-5-32-545' -Member $account -ErrorAction SilentlyContinue
}
# Its task is started by logging the account on "as a batch job", which only
# administrators and two groups of operators may do unless told otherwise.
# Registering a task from here does not give the right, as the Task Scheduler
# window does: the task then stays Ready, has "not yet run" (267011), and the
# Security log has a logon of type 4 refused with 0xC000015B. So the right is
# given here, to this one account, and who else holds it is not written again.
$lsaSource = @'
using System;
using System.Runtime.InteropServices;
using System.Security.Principal;
public static class DouglasGpuLsa {
    [StructLayout(LayoutKind.Sequential)]
    struct LSA_UNICODE_STRING { public ushort Length; public ushort MaximumLength; public IntPtr Buffer; }
    [StructLayout(LayoutKind.Sequential)]
    struct LSA_OBJECT_ATTRIBUTES {
        public int Length; public IntPtr RootDirectory; public IntPtr ObjectName;
        public uint Attributes; public IntPtr SecurityDescriptor; public IntPtr SecurityQualityOfService;
    }
    [DllImport("advapi32.dll")]
    static extern uint LsaOpenPolicy(IntPtr SystemName, ref LSA_OBJECT_ATTRIBUTES ObjectAttributes, uint DesiredAccess, out IntPtr PolicyHandle);
    [DllImport("advapi32.dll")]
    static extern uint LsaAddAccountRights(IntPtr PolicyHandle, byte[] AccountSid, LSA_UNICODE_STRING[] UserRights, uint CountOfRights);
    [DllImport("advapi32.dll")]
    static extern uint LsaClose(IntPtr ObjectHandle);
    [DllImport("advapi32.dll")]
    static extern int LsaNtStatusToWinError(uint Status);
    // 0 when the right is the account's; else the Windows error number.
    public static int Add(string sid, string right) {
        SecurityIdentifier s = new SecurityIdentifier(sid);
        byte[] b = new byte[s.BinaryLength];
        s.GetBinaryForm(b, 0);
        LSA_OBJECT_ATTRIBUTES oa = new LSA_OBJECT_ATTRIBUTES();
        oa.Length = Marshal.SizeOf(typeof(LSA_OBJECT_ATTRIBUTES));
        IntPtr h;
        // POLICY_CREATE_ACCOUNT | POLICY_LOOKUP_NAMES
        uint st = LsaOpenPolicy(IntPtr.Zero, ref oa, 0x10 | 0x800, out h);
        if (st != 0) return LsaNtStatusToWinError(st);
        try {
            LSA_UNICODE_STRING[] r = new LSA_UNICODE_STRING[1];
            r[0].Buffer = Marshal.StringToHGlobalUni(right);
            r[0].Length = (ushort)(right.Length * 2);
            r[0].MaximumLength = (ushort)((right.Length + 1) * 2);
            try { st = LsaAddAccountRights(h, b, r, 1); } finally { Marshal.FreeHGlobal(r[0].Buffer); }
            return st == 0 ? 0 : LsaNtStatusToWinError(st);
        } finally { LsaClose(h); }
    }
}
'@
$batch = 'not tried'
try {
    if (-not ('DouglasGpuLsa' -as [type])) { Add-Type -TypeDefinition $lsaSource }
    $rc = [DouglasGpuLsa]::Add("$((Get-LocalUser -Name $account).SID)", 'SeBatchLogonRight')
    $batch = $(if ($rc -eq 0) { 'yes' } else { "no (Windows error $rc)" })
} catch {
    $batch = "no ($($_.Exception.Message))"
}
if ($batch -ne 'yes') {
    Say "the account may log on as a batch job: $batch"
    Say '    Its task cannot start without that. Give it by hand: secpol.msc, Local Policies,'
    Say "    User Rights Assignment, ""Log on as a batch job"", add $account. Then run this again."
}

# Not offered on the sign-in screen.
$hide = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon\SpecialAccounts\UserList'
if (-not (Test-Path $hide)) { New-Item -Path $hide -Force | Out-Null }
New-ItemProperty -Path $hide -Name $account -Value 0 -PropertyType DWord -Force | Out-Null

# Its folder: the account may read and run it, and write only where it keeps
# its models, its switch and its journal. Other users of this machine may not
# read it at all: the token is in gpu.env.
& icacls $dest /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' "${account}:(OI)(CI)RX" | Out-Null
foreach ($d in 'models', 'state', 'logs', 'hf') {
    & icacls "$dest\$d" /grant "${account}:(OI)(CI)M" | Out-Null
}
# What was moved or copied in keeps the permissions it came with (a file put
# on this drive from Linux is anybody's to change): made the folder's own, so
# the account may read and run it and nobody but an administrator change it.
foreach ($d in 'draw', 'bin', 'python', 'engines') {
    if (Test-Path "$dest\$d") { & icacls "$dest\$d" /reset /T /C /Q | Out-Null }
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
foreach ($i in 1..60) {
    Start-Sleep -Seconds 1
    try { $who = Invoke-RestMethod -Uri "http://127.0.0.1:$port/hello" -TimeoutSec 3; break } catch { $who = $null }
}
if ($who -and $who.worker -eq 'douglas-gpu') {
    Say "douglas-gpu is up: machine $($who.machine), $($who.os)"
    # What it offers now, asked the way Douglas asks.
    try {
        $caps = Invoke-RestMethod -Uri "http://127.0.0.1:$port/capabilities" -TimeoutSec 5 -Headers @{ Authorization = "Bearer $Token" }
        foreach ($k in $caps.kinds.PSObject.Properties) {
            Say ('offers {0}: {1}' -f $k.Name, $(if ($k.Value.available) { 'yes' } else { "not now ($($k.Value.why))" }))
        }
    } catch {
        Say "what it offers could not be asked: $($_.Exception.Message)"
    }
} else {
    Say "douglas-gpu did not answer on $port. Look at $dest\logs\worker.log, and at the task's last result:"
    Say "    Get-ScheduledTaskInfo -TaskName $task"
    Say 'If the task could not log on, the account needs "Log on as a batch job" (secpol.msc, User Rights Assignment).'
    try { Say ("the task's last result: " + (Get-ScheduledTaskInfo -TaskName $task).LastTaskResult) } catch { }
}

# Douglas reaches it over the tailnet, which has to be up before anyone signs in.
$ts = Get-Command tailscale -ErrorAction SilentlyContinue
if ($ts) {
    try {
        $prefs = (& tailscale debug prefs) | ConvertFrom-Json
        if (-not $prefs.ForceDaemon) {
            Say 'Tailscale is not set to run unattended: it goes down when nobody is signed in, and the worker'
            Say 'cannot be reached then. To change that:  tailscale up --unattended'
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

} catch {
    $report.Add('STOPPED: ' + $_.Exception.Message)
    throw
} finally {
    # What this run found and did, where it can be read afterwards (from
    # Linux too). The token is not in it.
    if ($report.Count -gt 0) {
        try {
            New-Item -ItemType Directory -Force -Path "$dest\logs" | Out-Null
            Set-Content "$dest\logs\setup-report.txt" (@("setup-windows.ps1, $(Get-Date -Format 'yyyy-MM-dd HH:mm')") + $report) -Encoding ascii
        } catch { }
    }
}
