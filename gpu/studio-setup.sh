#!/usr/bin/env bash
# gpu/studio-setup.sh - add the studio's two pieces to a GPU worker that is
# already installed (gpu/setup-linux.sh): filling (kind fill, FLUX.1 Fill on
# the card) and outlining (kinds outline and count, Mask R-CNN and SAM 2.1
# on the processor).
#
# Run ON THE WORKSTATION, in Linux, from a checkout, once:
#     sudo STUDIO_FROM=/a/bench/folder STUDIO_DETECTOR=/a/maskrcnn_resnet50_fpn_v2_coco-73cbd019.pth \
#         ./gpu/studio-setup.sh
#     sudo ... ./gpu/studio-setup.sh --refresh   the outline Python and its weights copied again
#     sudo ./gpu/studio-setup.sh off              the program files and gpu.env as they were before
#
# STUDIO_FROM is a folder laid out as the bench was:
#     models/diffusion_models/flux1-fill-dev-Q8_0.gguf   the filling model
#     venv/                     a Python with torch, torchvision, sam2, numpy, Pillow
#     weights/sam2.1_hiera_large.pt
# and STUDIO_DETECTOR is Mask R-CNN's weight file (torchvision's
# maskrcnn_resnet50_fpn_v2, COCO). Nothing is downloaded.
#
# What it does, and nothing else (it is not setup-linux.sh: the token, the
# unit, the transcription engine and its Python are left as they are):
#   backups  each program file it replaces, and gpu.env, kept once as
#            <name>.before-studio-YYYYMMDD beside it (never a second time)
#   code     douglas-gpu.py, douglas_engine.py, engines/image.py and
#            engines/outline.py, from this checkout, into /opt/douglas-gpu
#   fill     the filling model given a second name under
#            /srv/models/draw/diffusion_models (a copy where the disk is
#            another one)
#   outline  the Python copied to /opt/douglas-gpu/outline-venv (the service
#            may not read a home folder) and the two weight files to
#            /srv/models/outline; the Python is tried as douglas-gpu
#   gpu.env  GPU_IMAGE_FILL, the GPU_OUTLINE_* lines, the memory each of the
#            two engines needs free before it is started, and `outline` in
#            GPU_ENGINES, each once; its owner and mode kept
#   then     douglas-gpu restarted, and the kinds it now offers printed, as
#            it answers them itself
#
# Idempotent. `off` keeps the outline Python and the weights where they are.
# DOUGLAS_SETUP_ROOT=/a/folder puts everything under that folder instead (for
# a dry run: nobody need be root, nothing is restarted).
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
R="${DOUGLAS_SETUP_ROOT:-}"
[ -n "$R" ] || [ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }
opt="$R/opt/douglas-gpu"
env="$opt/gpu.env"
draw="$R/srv/models/draw"
weights="$R/srv/models/outline"
venv="$opt/outline-venv"
fill_model="flux1-fill-dev-Q8_0.gguf"
sam_file="sam2.1_hiera_large.pt"
day="$(date +%Y%m%d)"
programs="douglas-gpu.py douglas_engine.py engines/image.py engines/outline.py"

mode=on
refresh=0
case "${1:-}" in
    "") ;;
    --refresh) refresh=1 ;;
    off) mode=off ;;
    *) echo "usage: $0 [--refresh | off]"; exit 1 ;;
esac
[ -f "$opt/douglas-gpu.py" ] && [ -f "$env" ] \
    || { echo "no GPU worker is installed in $opt: run gpu/setup-linux.sh first"; exit 1; }

# The first backup of a file, if there is one: the file as it was before
# this script first touched it.
first_backup() {
    local b
    for b in "$1".before-studio-*; do
        [ -f "$b" ] && { printf '%s\n' "$b"; return 0; }
    done
    return 1
}

# Kept once, as it was: never over an earlier backup.
backup() {
    [ -f "$1" ] || return 0
    first_backup "$1" >/dev/null && return 0
    cp -p "$1" "$1.before-studio-$day"
}

# The worker asked, on this machine, which kinds it offers now. The token is
# read from gpu.env inside Python and sent as a header: never on a command
# line, never printed.
offered() {
    local port i
    port="$(sed -n 's/^GPU_PORT=//p' "$env" | head -n1)"; port="${port:-9113}"
    for i in $(seq 1 30); do
        systemctl is-active --quiet douglas-gpu && curl -s --max-time 2 -o /dev/null "http://127.0.0.1:$port/hello" && break
        sleep 1
        [ "$i" -lt 30 ] || { echo "douglas-gpu did not come back - journalctl -u douglas-gpu"; exit 1; }
    done
    python3 -I - "$env" "$port" <<'PY'
import json, sys, urllib.request
token = ""
with open(sys.argv[1], encoding="utf-8") as f:
    for line in f:
        k, _, v = line.strip().partition("=")
        if k.strip() == "GPU_TOKEN" and not token:
            token = v.strip().strip('"')
req = urllib.request.Request(f"http://127.0.0.1:{sys.argv[2]}/capabilities",
                             headers={"Authorization": "Bearer " + token})
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    with opener.open(req, timeout=10) as r:
        kinds = json.loads(r.read())["kinds"]
except Exception as e:
    print(f"douglas-gpu did not say what it offers ({type(e).__name__})")
    sys.exit(1)
print("douglas-gpu offers:")
for kind, k in sorted(kinds.items()):
    print(f"    {kind:<11} {k.get('engine', '?'):<11} " + ("ready" if k.get("available") else f"not now: {k.get('why', '?')}"))
PY
}

if [ "$mode" = off ]; then
    first_backup "$env" >/dev/null || { echo "nothing to put back: there is no gpu.env.before-studio-* in $opt"; exit 1; }
    for p in $programs gpu.env; do
        if b="$(first_backup "$opt/$p")"; then
            cp -p "$b" "$opt/$p"
            echo "put back: $p (from $(basename "$b"))"
        elif [ "$p" = engines/outline.py ]; then
            rm -f "$opt/$p"                        # it was not there before
            echo "taken away: $p"
        fi
    done
    if [ -z "$R" ]; then
        systemctl restart douglas-gpu
        offered
    fi
    echo "The outline Python ($venv) and the weights ($weights) are where they were."
    exit 0
fi

from="${STUDIO_FROM:-}"
detector="${STUDIO_DETECTOR:-}"
[ -n "$from" ] && [ -d "$from" ] || { echo "STUDIO_FROM has to name the bench folder (models/, venv/, weights/)"; exit 1; }
[ -n "$detector" ] && [ -f "$detector" ] || { echo "STUDIO_DETECTOR has to name Mask R-CNN's weight file"; exit 1; }
[ -f "$from/models/diffusion_models/$fill_model" ] || { echo "there is no models/diffusion_models/$fill_model in $from"; exit 1; }
[ -f "$from/weights/$sam_file" ] || { echo "there is no weights/$sam_file in $from"; exit 1; }
if [ ! -x "$from/venv/bin/python" ] && { [ "$refresh" = 1 ] || [ ! -x "$venv/bin/python" ]; }; then
    echo "there is no venv/bin/python in $from"; exit 1
fi
for f in $programs; do
    [ -f "$here/$f" ] || { echo "this checkout has no gpu/$f"; exit 1; }
done
for part in text_encoders/clip_l.safetensors text_encoders/t5xxl-Q8_0.gguf vae/ae.safetensors; do
    [ -f "$draw/$part" ] || echo "note: $draw/$part is not there, and filling needs it beside the model"
done

# (a) backups, before anything is changed: on the first run only, so that
# what is kept is what was there before the studio (a file this script
# brought, like engines/outline.py, is never taken for the owner's own).
if ! first_backup "$env" >/dev/null; then
    for p in $programs gpu.env; do
        backup "$opt/$p"
    done
fi

# (b) the program files.
install -d -m 755 "$opt/engines"
for p in $programs; do
    install -m 644 "$here/$p" "$opt/$p"
done
echo "installed: $programs"

# (c) the filling model: a second name for the same file, or a copy where
# that cannot be had. Never a symbolic link: the image server does not follow
# one out of its folder.
install -d -m 755 "$draw/diffusion_models"
to="$draw/diffusion_models/$fill_model"
if [ ! -e "$to" ]; then
    if ! ln "$from/models/diffusion_models/$fill_model" "$to" 2>/dev/null; then
        echo "copying the filling model (another disk; some gigabytes)"
        cp "$from/models/diffusion_models/$fill_model" "$to.part"
        mv "$to.part" "$to"
    fi
fi
chmod a+r "$to"
echo "the filling model: $to"

# (d) the outline Python, and its weights.
if [ ! -x "$venv/bin/python" ] || [ "$refresh" = 1 ]; then
    echo "copying the outline Python (about a gigabyte)"
    rm -rf "$venv.new"
    mkdir -p "$venv.new"
    cp -a "$from/venv/." "$venv.new/"
    [ -n "$R" ] || chown -R root:root "$venv.new"
    chmod -R u+rwX,go+rX,go-w "$venv.new"
    rm -rf "$venv"
    mv "$venv.new" "$venv"
fi
install -d -m 755 "$weights"
for w in "$from/weights/$sam_file" "$detector"; do
    if [ ! -f "$weights/$(basename "$w")" ] || [ "$refresh" = 1 ]; then
        install -m 644 "$w" "$weights/$(basename "$w").part"
        mv "$weights/$(basename "$w").part" "$weights/$(basename "$w")"
    fi
done
echo "the outline Python: $venv; its weights: $weights"

# (e) the outline Python, tried as the service will run it.
as_service=()
[ -n "$R" ] || as_service=(runuser -u douglas-gpu --)
if ! (cd / && "${as_service[@]}" "$venv/bin/python" -I -c "import torch, torchvision, sam2, numpy, PIL") >/dev/null 2>&1; then
    echo "the outline Python in $venv cannot import torch, torchvision, sam2, numpy and Pillow"
    echo "as douglas-gpu. Nothing in gpu.env was changed and the worker was not restarted:"
    echo "the program files are new, the old ones beside them (*.before-studio-*); ./gpu/studio-setup.sh off"
    echo "puts them back."
    exit 1
fi
for w in "$weights/$sam_file" "$weights/$(basename "$detector")" "$to"; do
    "${as_service[@]}" test -r "$w" || { echo "douglas-gpu cannot read $w"; exit 1; }
done
echo "the outline Python works as ${R:+$(id -un), in this dry run (the service is }douglas-gpu${R:+)}"

# (f) gpu.env: each line once, the owner's file kept as it is (owner, mode,
# and every line already there). The paths are as the service sees them.
lines=(
    "GPU_IMAGE_FILL=flux1-fill diffusion_models/$fill_model"
    "GPU_OUTLINE_PYTHON=/opt/douglas-gpu/outline-venv/bin/python"
    "GPU_OUTLINE_SAM=/srv/models/outline/$sam_file"
    "GPU_OUTLINE_DETECTOR=/srv/models/outline/$(basename "$detector")"
    "GPU_OUTLINE_THREADS=4"
    # The machine's own memory each takes, measured 2026-12-21 (13.2 GB and
    # 2.1 GB): with less than this to be had, the job is refused, not started.
    "GPU_ENGINE_IMAGE_NEEDS_RAM_MIB=13500"
    "GPU_ENGINE_OUTLINE_NEEDS_RAM_MIB=2500"
)
new="$(mktemp)"
trap 'rm -f "$new" "$new.2"' EXIT
cat "$env" > "$new"
added=0
for line in "${lines[@]}"; do
    key="${line%%=*}"
    if ! grep -q "^$key=" "$new"; then
        if [ "$added" = 0 ]; then
            printf '%s\n' "# The studio (gpu/studio-setup.sh): filling on the card, outlining on the processor." >> "$new"
            added=1
        fi
        printf '%s\n' "$line" >> "$new"
    fi
done
if grep -q '^GPU_ENGINES=' "$new"; then
    # `outline` added to the first (the one the worker reads), and what was there kept.
    awk 'BEGIN { done = 0 }
         /^GPU_ENGINES=/ && !done { done = 1; v = substr($0, 13); n = split(v, w, /[ \t]+/); has = 0
             for (i = 1; i <= n; i++) if (w[i] == "outline") has = 1
             if (!has) { sub(/[ \t]+$/, "", $0); $0 = $0 " outline" } }
         { print }' "$new" > "$new.2"
    mv "$new.2" "$new"
else
    printf 'GPU_ENGINES=transcribe outline\n' >> "$new"
fi
if cmp -s "$new" "$env"; then
    echo "gpu.env: already as it should be"
else
    cat "$new" > "$env"                            # written into the same file: its owner and mode stay
    echo "gpu.env: $(grep -c . "$new") lines; GPU_ENGINES=$(sed -n 's/^GPU_ENGINES=//p' "$env" | head -n1)"
fi

# (g) the worker, restarted, asked what it offers now.
if [ -z "$R" ]; then
    systemctl restart douglas-gpu
    offered
fi
