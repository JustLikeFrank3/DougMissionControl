#!/usr/bin/env bash
# gpu/setup-linux.sh - install the GPU worker (douglas-gpu) on the
# workstation, under Linux. The same worker is installed under Windows by
# gpu/setup-windows.ps1; Douglas sees the two as one machine.
#
# Run ON THE WORKSTATION, in Linux, from a checkout:
#     sudo ./gpu/setup-linux.sh
#     sudo ./gpu/setup-linux.sh off      stop and disable it; nothing removed
#
# What it leaves behind:
#   user     douglas-gpu (the service: it may read the card and write its
#            own folder, and nothing else)
#   code     /opt/douglas-gpu/douglas-gpu.py, douglas_engine.py, engines/
#   config   /opt/douglas-gpu/gpu.env (written only if missing)
#   token    /etc/dualboot/gpu.token, made once and kept across re-runs.
#            GPU_TOKEN=... in front of the command uses that one instead, to
#            give this system the token the other already has
#   engine   /opt/douglas-gpu/venv with faster-whisper and the CUDA libraries
#            it needs, and the model in /var/lib/douglas-gpu/models.
#            GPU_SKIP_ENGINE=1 leaves both out; GPU_MODEL names another model
#   unit     douglas-gpu.service, started at boot, before anyone signs in
#   pictures only where it is told the image models are:
#                sudo GPU_IMAGE_MODELS=/a/folder ./gpu/setup-linux.sh
#            The folder is laid out as Douglas's own /srv/models/draw is
#            (diffusion_models/, text_encoders/, vae/). Its files are given
#            a second name under /srv/models/draw (no second copy where the
#            disk is the same one), the image engine's lines are added to
#            gpu.env once, and stable-diffusion.cpp's sd-server is put at
#            /opt/douglas-gpu/bin/sd-server: the one named by
#            GPU_IMAGE_SD_SERVER=/a/built/sd-server, or else built here from
#            SD_REF with CUDA, which needs the CUDA toolkit and a quarter of
#            an hour. GPU_IMAGE_NEEDS_MIB=<n> writes how much of the card
#            must be free for a picture to be taken; nobody's number but
#            the one given
#
# What it does not do: install the NVIDIA driver (say `ubuntu-drivers
# install` yourself, and restart), set any threshold (tools/gpu-bench.py
# measures them), or touch his face. The face under Linux has an
# installer of its own (avatar/setup-linux.sh).
#
# Idempotent. It restarts the worker, which keeps nothing: a job in hand is
# sent again by Douglas.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# For the tests: everything is put under this folder, and nobody need be root.
R="${DOUGLAS_SETUP_ROOT:-}"
[ -n "$R" ] || [ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }
opt="$R/opt/douglas-gpu"
var="$R/var/lib/douglas-gpu"
env="$opt/gpu.env"
token_file="$R/etc/dualboot/gpu.token"
unit="$R/etc/systemd/system/douglas-gpu.service"
model="${GPU_MODEL:-large-v3-turbo}"
# The image server: the same source Douglas builds his from (douglas/provision.sh).
SD_REF="${SD_REF:-master-1117-0d71f96}"
draw="$R/srv/models/draw"
sd="$opt/bin/sd-server"

if [ "${1:-on}" = off ]; then
    systemctl disable --now douglas-gpu.service 2>/dev/null || true
    rm -f "$unit"
    systemctl daemon-reload 2>/dev/null || true
    echo "douglas-gpu is off. Its folder, its settings and its token are where they were."
    exit 0
fi
[ "${1:-on}" = on ] || { echo "usage: $0 [off]"; exit 1; }

# The card. Not having one is said and is not an error: the worker says so
# too, and Douglas does the work himself.
uuid=""
if command -v nvidia-smi >/dev/null 2>&1; then
    uuid="$(nvidia-smi --query-gpu=uuid --format=csv,noheader 2>/dev/null | head -n1 | tr -d '[:space:]')" || uuid=""
fi
if [ -n "$uuid" ]; then
    echo "the card: $(nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader 2>/dev/null | head -n1)"
else
    echo "nvidia-smi does not answer: no driver, or no card. The worker is installed all the same and"
    echo "says that it has no card. Install the driver (ubuntu-drivers install), restart, and run this again."
fi

getent passwd douglas-gpu >/dev/null \
    || useradd --system --user-group --home-dir /var/lib/douglas-gpu --shell /usr/sbin/nologin douglas-gpu
# The groups a card's devices belong to on this system, where there are any.
for g in video render; do
    getent group "$g" >/dev/null && usermod -aG "$g" douglas-gpu 2>/dev/null || true
done

install -d -m 755 "$opt" "$opt/engines" "$R/etc/dualboot" "$R/etc/systemd/system"
install -d -m 750 "$var" "$var/models" "$var/hf"
chown -R douglas-gpu:douglas-gpu "$var"
install -m 644 "$here/douglas-gpu.py" "$opt/douglas-gpu.py"
install -m 644 "$here/douglas_engine.py" "$opt/douglas_engine.py"
install -m 644 "$here/engines/transcribe.py" "$opt/engines/transcribe.py"
install -m 644 "$here/engines/image.py" "$opt/engines/image.py"

# The token: the one given, else the one made before, else a new one.
if [ -n "${GPU_TOKEN:-}" ] && ! printf '%s' "$GPU_TOKEN" | grep -Eqx '[A-Za-z0-9._-]{16,}'; then
    echo "GPU_TOKEN has to be 16 or more letters, digits, dots and dashes"; exit 1
fi
if [ -n "${GPU_TOKEN:-}" ]; then
    (umask 077; printf '%s\n' "$GPU_TOKEN" > "$token_file")
elif [ ! -s "$token_file" ]; then
    (umask 077; python3 -c 'import secrets; print(secrets.token_hex(24))' > "$token_file")
fi
chmod 600 "$token_file"
token="$(head -n1 "$token_file")"

# The engine: a Python of its own, with faster-whisper and the two CUDA
# libraries CTranslate2 loads (cuBLAS and cuDNN, as wheels). Some gigabytes.
py=""
if [ "${GPU_SKIP_ENGINE:-0}" != 1 ]; then
    [ -x "$opt/venv/bin/python" ] || python3 -m venv "$opt/venv" \
        || echo "a Python environment could not be made (apt install python3-venv)"
    if [ -x "$opt/venv/bin/python" ]; then
        "$opt/venv/bin/pip" install -q --upgrade 'faster-whisper>=1.1,<2' nvidia-cublas-cu12 'nvidia-cudnn-cu12>=9,<10' \
            && py="$opt/venv/bin/python" \
            || echo "faster-whisper could not be installed: the worker runs, and says its engine does not start"
    fi
    if [ -n "$py" ] && ! ls "$var/models" 2>/dev/null | grep -q -- "$model"; then
        echo "fetching the model $model (once; over a gigabyte)"
        runuser -u douglas-gpu -- env HF_HOME="$var/hf" "$py" -c \
            'import sys; from faster_whisper import download_model; download_model(sys.argv[1], cache_dir=sys.argv[2])' \
            "$model" "$var/models" >/dev/null \
            || echo "the model could not be fetched: run this again when huggingface.co can be reached"
    fi
fi
[ -x "$opt/venv/bin/python" ] && py="$opt/venv/bin/python"

if [ ! -f "$env" ]; then
    # Where the wheels put the CUDA libraries: CTranslate2 looks for them by name.
    libs=""
    if [ -n "$py" ]; then
        libs="$("$py" -c 'import os, sys
out = []
for p in sys.path:
    for lib in ("cublas", "cudnn"):
        d = os.path.join(p, "nvidia", lib, "lib")
        if os.path.isdir(d): out.append(d)
print(":".join(out))' 2>/dev/null || true)"
    fi
    cat > "$env" <<CONF
# douglas-gpu: the workstation's graphics card, for Douglas.
# Restart after editing:  sudo systemctl restart douglas-gpu
#
# Every address, but only this machine and the tailnet are answered, and
# nothing is done without the token.
GPU_BIND=0.0.0.0
GPU_PORT=9113
GPU_TOKEN=$token
# What this machine is called under both systems: the card's own id, so that
# Douglas knows the two as one. Set by setup from nvidia-smi; the same line
# belongs in the other system's gpu.env.
${uuid:+GPU_MACHINE=$uuid}
GPU_STATE=/var/lib/douglas-gpu/state.json
# The engine.
${py:+GPU_TRANSCRIBE_PYTHON=$py}
GPU_TRANSCRIBE_MODEL=$model
GPU_TRANSCRIBE_DEVICE=cuda
GPU_TRANSCRIBE_MODEL_DIR=/var/lib/douglas-gpu/models
${libs:+LD_LIBRARY_PATH=$libs}
# His face, where it is installed on this system (avatar/setup-linux.sh, which
# writes the two lines for it): watched, never started here.
#GPU_FACE_URL=http://127.0.0.1:9112
# Programs the background lane gives way to while they run, by name.
#GPU_YIELD_TO=
# How much of the card an engine takes, and what counts as somebody else's
# load. Not set: nobody has measured them on this card yet. tools/gpu-bench.py
# measures them and prints the lines to put here.
#GPU_ENGINE_TRANSCRIBE_NEEDS_MIB=
#GPU_RESERVE_MIB=
#GPU_BASELINE_MIB=
#GPU_FACE_MIB=
#GPU_FOREIGN_MIB=
#GPU_BUSY_UTIL_PCT=
#GPU_BUSY_FOR_S=
#GPU_QUIET_FOR_S=
#GPU_LISTEN_S=
CONF
fi
# Pictures, where the models for them are: given now, or put there by a run
# before this one. Without them the image engine is installed and not offered.
if [ -n "${GPU_IMAGE_MODELS:-}" ]; then
    from="$GPU_IMAGE_MODELS"
    [ -d "$from/diffusion_models" ] || { echo "GPU_IMAGE_MODELS: there is no diffusion_models/ in $from"; exit 1; }
    for sub in diffusion_models text_encoders vae; do
        install -d -m 755 "$draw/$sub"
        for f in "$from/$sub"/*; do
            [ -f "$f" ] || continue
            to="$draw/$sub/$(basename "$f")"
            # A second name for the same file, or a copy where that cannot
            # be had. Never a link that leads out of the folder: the image
            # server does not follow those.
            [ -e "$to" ] || ln "$f" "$to" 2>/dev/null || cp "$f" "$to"
        done
    done
    chmod -R a+rX "$draw"
fi
if [ -d "$draw/diffusion_models" ]; then
    install -d -m 755 "$opt/bin"
    if [ -n "${GPU_IMAGE_SD_SERVER:-}" ]; then
        [ -f "$GPU_IMAGE_SD_SERVER" ] && [ -x "$GPU_IMAGE_SD_SERVER" ] \
            || { echo "GPU_IMAGE_SD_SERVER is not a program: $GPU_IMAGE_SD_SERVER"; exit 1; }
        install -m 755 "$GPU_IMAGE_SD_SERVER" "$sd"
    elif [ ! -x "$sd" ]; then
        nvcc="$(command -v nvcc 2>/dev/null || true)"
        [ -n "$nvcc" ] || { [ -x /usr/local/cuda/bin/nvcc ] && nvcc=/usr/local/cuda/bin/nvcc; } || true
        if [ -z "$nvcc" ]; then
            echo "no CUDA toolkit here (nvcc), so the image server cannot be built: install it, or name one"
            echo "already built with GPU_IMAGE_SD_SERVER=<sd-server>, and run this again. Until then the card"
            echo "does not draw, and Douglas draws himself."
        else
            echo "building stable-diffusion.cpp @ $SD_REF with CUDA (once; a quarter of an hour)"
            src="$R/opt/stable-diffusion.cpp"
            [ -d "$src/.git" ] || git clone --recursive https://github.com/leejet/stable-diffusion.cpp "$src"
            git -C "$src" fetch --tags --force origin
            git -C "$src" checkout -q --detach "$SD_REF" 2>/dev/null \
                || git -C "$src" checkout -q --detach "origin/$SD_REF"
            git -C "$src" submodule update --init --recursive
            PATH="$(dirname "$nvcc"):$PATH" cmake -S "$src" -B "$src/build" -DCMAKE_BUILD_TYPE=Release -DSD_CUDA=ON
            PATH="$(dirname "$nvcc"):$PATH" cmake --build "$src/build" --config Release -j "$(nproc)" --target sd-server
            install -m 755 "$src/build/bin/sd-server" "$sd"
        fi
    fi
    # Its lines in gpu.env: written once, and the owner's from then on.
    if [ -x "$sd" ] && ! grep -q '^GPU_IMAGE_SERVER=' "$env"; then
        cat >> "$env" <<PICTURES
# Pictures (engines/image.py). The image server is the engine's own: started
# at the first picture, on a port of this machine nobody else is told, and
# ended five minutes after the last (GPU_ENGINE_IMAGE_IDLE_S), or at once
# when the card is the owner's. FLUX.1 Krea [dev] draws and FLUX.1 Kontext
# [dev] edits unless the lines below say otherwise ("recipe file", the file
# under GPU_IMAGE_MODEL_DIR); an empty GPU_IMAGE_EDIT is a card that only draws.
GPU_IMAGE_SERVER=/opt/douglas-gpu/bin/sd-server
GPU_IMAGE_MODEL_DIR=/srv/models/draw
#GPU_IMAGE_DRAW=flux1-dev diffusion_models/flux1-krea-dev-Q8_0.gguf
#GPU_IMAGE_DRAW_STEPS=20
#GPU_IMAGE_EDIT=flux1-kontext diffusion_models/flux1-kontext-dev-Q8_0.gguf
#GPU_IMAGE_EDIT_STEPS=8
#GPU_ENGINE_IMAGE_IDLE_S=300
# How much of the card has to be free for a picture to be taken. The image
# server fits itself to what is free, more slowly the less there is; below
# this the card says "no room" and Douglas draws himself. Not set unless
# whoever ran the installer gave a number (GPU_IMAGE_NEEDS_MIB).
${GPU_IMAGE_NEEDS_MIB:+GPU_ENGINE_IMAGE_NEEDS_MIB=$GPU_IMAGE_NEEDS_MIB}
PICTURES
        if grep -q '^GPU_ENGINES=' "$env"; then
            grep -Eq '^GPU_ENGINES=(.* )?image( .*)?$' "$env" || sed -i 's|^GPU_ENGINES=\(.*\)$|GPU_ENGINES=\1 image|' "$env"
        else
            printf 'GPU_ENGINES=transcribe image\n' >> "$env"
        fi
        echo "pictures: the card draws and edits, from the models in /srv/models/draw"
    fi
fi
# The token's line is this script's own, and is kept in step with the token.
if ! grep -qx "GPU_TOKEN=$token" "$env"; then
    if grep -q '^GPU_TOKEN=' "$env"; then
        sed -i "s|^GPU_TOKEN=.*|GPU_TOKEN=$token|" "$env"
    else
        printf 'GPU_TOKEN=%s\n' "$token" >> "$env"
    fi
fi
chown root:douglas-gpu "$env"
chmod 640 "$env"

install -m 644 "$here/douglas-gpu.service" "$unit"
systemctl daemon-reload
systemctl enable douglas-gpu.service >/dev/null 2>&1
systemctl restart douglas-gpu.service

# Asked the way Douglas first asks: who are you?
port="$(sed -n 's/^GPU_PORT=//p' "$env" | tail -n1)"; port="${port:-9113}"
if [ -z "$R" ]; then
    sleep 2
    systemctl is-active --quiet douglas-gpu || { echo "douglas-gpu is not running - journalctl -u douglas-gpu"; exit 1; }
    who="$(curl -s --max-time 5 "http://127.0.0.1:$port/hello" || true)"
    case "$who" in *'"worker": "douglas-gpu"'*) ;; *) echo "douglas-gpu did not answer on $port - journalctl -u douglas-gpu"; exit 1 ;; esac
    echo "douglas-gpu is up: $who"
fi
command -v tailscale >/dev/null 2>&1 && tailscale status >/dev/null 2>&1 \
    || echo "tailscale is not up on this system: Douglas reaches the worker over the tailnet (sudo tailscale up)"
echo
echo "The worker's token. On Douglas, add it to COMPUTE_GPU_TOKEN in /etc/douglas/compute.env"
echo "(with a space after the other system's, if that has one of its own), and restart douglas-compute:"
echo "    $token"
echo "To give Windows the same token:  .\\gpu\\setup-windows.ps1 -Token <that>"
