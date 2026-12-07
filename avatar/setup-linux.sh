#!/usr/bin/env bash
# avatar/setup-linux.sh - install Douglas's face (douglas-avatar) on the
# workstation, under Linux. Under Windows it was set up by hand and runs in
# a window (avatar/README.md). This is the same service, the same Ditto at
# the same commit with the same changes, and engines built again here: an
# engine belongs to the system and the card that built it.
#
# Run ON THE WORKSTATION, in Linux, from a checkout:
#     sudo AVATAR_TOKEN=<the one in Windows' avatar.env> \
#          AVATAR_PORTRAIT_FROM=/path/to/douglas-portrait.png ./avatar/setup-linux.sh
#     sudo ./avatar/setup-linux.sh        again, later: only what is missing is done
#     sudo ./avatar/setup-linux.sh off    stop it, and not at boot; nothing is removed
#
# What it leaves behind:
#   user      douglas-avatar (the service: it may use the card and write its
#             own folder, and nothing else)
#   code      /opt/douglas-avatar/douglas-avatar.py and bench/
#   python    Python 3.10, which is what Windows runs it with. The system's
#             python3.10 where there is one (or AVATAR_PYTHON=); else a build
#             of it unpacked into /opt/douglas-avatar/python, fetched from
#             its release on github.com and taken only if it is, byte for
#             byte, the file this was tried with
#   packages  /opt/douglas-avatar/venv: what avatar/requirements-ditto.lock.txt
#             pins, without the two packages only Windows needs (or
#             avatar/requirements-ditto-linux.lock.txt, once there is one)
#   ditto     /opt/douglas-avatar/ditto-talkinghead: upstream at the commit
#             avatar/patches/ditto-upstream.txt names, with
#             avatar/patches/ditto-windows.patch applied; its checkpoints,
#             from Hugging Face at the revision Windows has; and the twelve
#             engines, built here
#   config    /opt/douglas-avatar/avatar.env (written only if missing)
#   token     /etc/dualboot/avatar.token. node1 and Douglas each hold one
#             token for his face, so both systems want the same one:
#             AVATAR_TOKEN=... in front of the command gives this system
#             the one Windows has
#   portrait  /var/lib/douglas-avatar/portrait.<png|jpg|webp>, copied from
#             AVATAR_PORTRAIT_FROM (it is not in git)
#   unit      douglas-avatar.service: installed, and started to see that it
#             draws. It is NOT set to start at boot: that is
#             `systemctl enable douglas-avatar`, and yours to say
#   and       where the GPU worker is installed here and its gpu.env has no
#             GPU_FACE_URL: the two lines that tell it where his face is,
#             so that it gives the card up while he is being drawn
#
# What it does not do: install the NVIDIA driver, add a package source to
# this system, or change anything on node1 or Douglas (it says what they
# want). About 26 GB, most of it once.
#
#   AVATAR_SKIP_ENGINE=1   the Python, the packages, Ditto, its checkpoints
#                          and the engines are left as they are
#   AVATAR_REBUILD=1       the engines are built again (after a new driver
#                          or a new TensorRT)
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# For the tests: everything is put under this folder, and nobody need be root.
R="${DOUGLAS_SETUP_ROOT:-}"
[ -n "$R" ] || [ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }
opt="$R/opt/douglas-avatar"
var="$R/var/lib/douglas-avatar"
env="$opt/avatar.env"
token_file="$R/etc/dualboot/avatar.token"
unit="$R/etc/systemd/system/douglas-avatar.service"
venv="$opt/venv"
ditto="$opt/ditto-talkinghead"
ck="$ditto/checkpoints"
gpu_env="$R/opt/douglas-gpu/gpu.env"

# Python 3.10, where the system has none: python-build-standalone's release
# 20260718, the file this was tried with.
py_from="${AVATAR_PYTHON_FROM:-https://github.com/astral-sh/python-build-standalone/releases/download/20260718}"
py_file='cpython-3.10.20+20260718-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz'
py_sum=3d71c71aad818dab1776dca94f76667d88126e06623d916a21371117d17d21e7
# Ditto: where it comes from, and the commit Windows is on unless the note
# beside the patch says another.
ditto_from="${AVATAR_DITTO_FROM:-https://github.com/antgroup/ditto-talkinghead}"
ditto_commit=c3e47eee2e626500017a0556b470d6d4182f85e8
patch="$here/patches/ditto-windows.patch"
note="$here/patches/ditto-upstream.txt"
# Its checkpoints: the revision Windows has, and the three folders it uses.
ck_repo=digital-avatar/ditto-talkinghead
ck_rev=e4a2f60328ee
cfg="$ck/ditto_cfg/v0.4_hubert_cfg_trt_online_local.pkl"

sum_of() { sha256sum "$1" 2>/dev/null | cut -d' ' -f1; }
# A value from a KEY=value file, without running it as shell.
envval() { sed -n "s/^$2=//p" "$1" 2>/dev/null | tail -n1 | sed 's/^"\(.*\)"$/\1/'; }
stop() { echo "$*"; echo "Nothing was started."; exit 1; }
# As the service's own user: what is fetched and built is its to read, and
# is not run as root.
as_it() { runuser -u douglas-avatar -- env HOME=/var/lib/douglas-avatar HF_HOME=/var/lib/douglas-avatar/hf "$@"; }

if [ "${1:-on}" = off ]; then
    systemctl disable --now douglas-avatar.service 2>/dev/null || true
    echo "His face is off under this system, and does not start at boot. Nothing was removed:"
    echo "  sudo systemctl start douglas-avatar     brings it back"
    exit 0
fi
[ "${1:-on}" = on ] || { echo "usage: $0 [off]"; exit 1; }

# ── the card ─────────────────────────────────────────────────────────────
card=""
if command -v nvidia-smi >/dev/null 2>&1; then
    card="$(nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader 2>/dev/null | head -n1)" || card=""
fi
if [ -n "$card" ]; then
    echo "the card: $card"
else
    echo "nvidia-smi does not answer: no driver, or no card. His face is drawn on the card and on"
    echo "nothing else. Install the driver (ubuntu-drivers install), restart, and run this again."
    [ "${AVATAR_SKIP_ENGINE:-0}" = 1 ] || stop "Nothing that needs the card was done."
fi

# ── the service's user, its folders, its code ────────────────────────────
getent passwd douglas-avatar >/dev/null \
    || useradd --system --user-group --home-dir /var/lib/douglas-avatar --shell /usr/sbin/nologin douglas-avatar
# The groups a card's devices belong to on this system, where there are any.
for g in video render; do
    getent group "$g" >/dev/null && usermod -aG "$g" douglas-avatar 2>/dev/null || true
done

install -d -m 755 "$opt" "$opt/bench" "$R/etc/dualboot" "$R/etc/systemd/system"
install -d -m 750 "$var" "$var/cache"
install -m 644 "$here/douglas-avatar.py" "$opt/douglas-avatar.py"
install -D -m 644 "$here/assets/douglas-canonical.jpeg" "$opt/assets/douglas-canonical.jpeg"
for f in ditto_build_trt.py ditto_bench.py service_bench.py frames.py; do
    [ -f "$here/bench/$f" ] && install -m 644 "$here/bench/$f" "$opt/bench/$f"
done

# ── the token: the one given, else the one made before, else a new one ───
if [ -n "${AVATAR_TOKEN:-}" ] && ! printf '%s' "$AVATAR_TOKEN" | grep -Eqx '[A-Za-z0-9._-]{16,}'; then
    echo "AVATAR_TOKEN has to be 16 or more letters, digits, dots and dashes"; exit 1
fi
made_token=0
if [ -n "${AVATAR_TOKEN:-}" ]; then
    (umask 077; printf '%s\n' "$AVATAR_TOKEN" > "$token_file")
elif [ ! -s "$token_file" ]; then
    (umask 077; python3 -c 'import secrets; print(secrets.token_hex(24))' > "$token_file")
    made_token=1
fi
chmod 600 "$token_file"
token="$(head -n1 "$token_file")"

# ── the engine: Python, packages, Ditto, checkpoints, engines ────────────
if [ "${AVATAR_SKIP_ENGINE:-0}" != 1 ]; then
    for c in git curl tar; do
        command -v "$c" >/dev/null 2>&1 || stop "$c is not installed (apt install $c)."
    done
    [ -s "$patch" ] || stop "There is no $patch, or it is empty: the changes made to Ditto under Windows have
not been written down yet. In Windows:  powershell -ExecutionPolicy Bypass -File avatar\\export-ditto-patch.ps1
and commit the two files it writes."
    free="$(df --output=avail -BG "$opt" 2>/dev/null | tail -n1 | tr -dc '0-9')"
    [ -d "$ditto" ] || [ -z "$free" ] || [ "$free" -ge 30 ] \
        || echo "There are ${free} GB free where $opt is: all of this wants about 26."

    # Python 3.10.
    python="${AVATAR_PYTHON:-}"
    if [ -z "$python" ] && [ ! -x "$venv/bin/python" ]; then
        if [ -x "$opt/python/bin/python3.10" ]; then
            python="$opt/python/bin/python3.10"
        elif command -v python3.10 >/dev/null 2>&1; then
            python="$(command -v python3.10)"
        else
            [ "$(uname -m)" = x86_64 ] || stop "There is no python3.10 here, and the build this fetches is for x86_64."
            echo "fetching Python 3.10 (30 MB; there is no python3.10 on this system)"
            got="$opt/.python.tar.gz.part"
            curl -fsSL --max-time 600 -o "$got" "$py_from/${py_file//+/%2B}" \
                || { unlink "$got" 2>/dev/null || true; stop "Python 3.10 could not be fetched from $py_from."; }
            if [ "$(sum_of "$got")" != "$py_sum" ]; then
                unlink "$got"
                stop "Python 3.10, as fetched from $py_from, is not the file this was tried with: it was not unpacked."
            fi
            install -d -m 755 "$opt/python.part"
            tar -xzf "$got" -C "$opt/python.part" --strip-components=1 \
                || stop "Python 3.10 could not be unpacked into $opt."
            unlink "$got"
            mv "$opt/python.part" "$opt/python"
            python="$opt/python/bin/python3.10"
        fi
    fi
    if [ ! -x "$venv/bin/python" ]; then
        "$python" -m venv "$venv" \
            || stop "A Python environment could not be made with $python (for the system's own: apt install python3.10-venv)."
    fi
    py="$venv/bin/python"

    # The packages. Windows' lock is the list until this system has one of
    # its own: what only Windows needs is left out, and what only Linux
    # needs (the CUDA libraries, as wheels) pip adds.
    req="$here/requirements-ditto-linux.lock.txt"
    if [ ! -f "$req" ]; then
        req="$opt/requirements-from-windows.txt"
        grep -v -i -E '^(pyreadline3|colorama)==' "$here/requirements-ditto.lock.txt" > "$req"
    fi
    if [ "$(cat "$venv/.douglas-requirements" 2>/dev/null)" != "$(sum_of "$req")" ]; then
        echo "installing the packages (some gigabytes, once)"
        "$venv/bin/pip" install -r "$req" \
            --extra-index-url https://download.pytorch.org/whl/cu128 --extra-index-url https://pypi.nvidia.com \
            || stop "The packages could not be installed."
        sum_of "$req" > "$venv/.douglas-requirements"
        "$venv/bin/pip" freeze > "$opt/requirements-ditto-linux.lock.txt"
    fi
    seen="$("$py" -I -c 'import torch, tensorrt
print("torch", torch.__version__ + ",", "tensorrt", tensorrt.__version__)
raise SystemExit(0 if torch.cuda.is_available() else 3)' 2>&1)" \
        || stop "The packages are installed and do not reach the card: $seen"
    echo "the packages: $seen"

    # Ditto, at the commit the patch was made against.
    if [ -f "$note" ]; then
        said="$(sed -n 's/^commit: *//p' "$note" | head -n1 | tr -d '[:space:]')"
        printf '%s' "$said" | grep -Eqx '[0-9a-f]{40}' && ditto_commit="$said"
    fi
    if [ ! -d "$ditto/.git" ]; then
        echo "fetching Ditto"
        git clone -q "$ditto_from" "$ditto" || stop "Ditto could not be fetched from $ditto_from."
    fi
    if [ "$(git -C "$ditto" rev-parse HEAD)" != "$ditto_commit" ]; then
        [ -z "$(git -C "$ditto" status --porcelain --untracked-files=no)" ] \
            || stop "$ditto is at another commit than $ditto_commit and has changes of its own: it was left as it is."
        git -C "$ditto" checkout -q "$ditto_commit" 2>/dev/null \
            || { git -C "$ditto" fetch -q origin && git -C "$ditto" checkout -q "$ditto_commit"; } \
            || stop "Ditto has no commit $ditto_commit."
    fi
    # The same changes Windows has, and no others: what differs from the
    # commit here is either nothing, and the patch is applied, or exactly
    # the patch (by git's own measure of a change, which is blind to line
    # endings), and it is left. Anything else is somebody's, and is not
    # built on.
    is_now="$(git -C "$ditto" diff --no-color --no-ext-diff HEAD | git patch-id --stable | cut -d' ' -f1)"
    wanted="$(git patch-id --stable < "$patch" | cut -d' ' -f1)"
    [ -n "$wanted" ] || stop "avatar/patches/ditto-windows.patch is not a patch git can read."
    if [ -z "$is_now" ]; then
        git -C "$ditto" apply "$patch" 2>/dev/null \
            || stop "avatar/patches/ditto-windows.patch does not apply to Ditto at $ditto_commit: it was made against another commit."
        echo "Ditto is at ${ditto_commit:0:7}, with the changes Windows has"
    elif [ "$is_now" = "$wanted" ]; then
        echo "Ditto is at ${ditto_commit:0:7}, and has the changes Windows has already"
    else
        stop "$ditto has other changes than the ones Windows has (avatar/patches/ditto-windows.patch):
it was left as it is. git -C $ditto diff  says what they are."
    fi

    # Its checkpoints, as the service's user: they are data it reads.
    install -d -m 755 "$ck" "$var/hf"
    chown -R douglas-avatar:douglas-avatar "$ck" "$var"
    if [ "$(cat "$ck/.douglas-revision" 2>/dev/null)" != "$ck_rev" ]; then
        echo "fetching Ditto's checkpoints (several gigabytes, once)"
        # The tool that fetches them is kept out of the environment the face
        # runs in, which stays what the lock says.
        [ -d "$opt/fetch/huggingface_hub" ] \
            || "$venv/bin/pip" install -q --target "$opt/fetch" 'huggingface_hub>=0.30,<2' \
            || stop "The tool that fetches the checkpoints could not be installed."
        as_it "$py" -c 'import sys
sys.path.insert(0, sys.argv[1])
from huggingface_hub import HfApi, snapshot_download
repo, short, dest = sys.argv[2:5]
full = [c.commit_id for c in HfApi().list_repo_commits(repo) if c.commit_id.startswith(short)]
if len(full) != 1:
    sys.exit(f"{repo} has no one revision {short}")
snapshot_download(repo, revision=full[0], local_dir=dest,
                  allow_patterns=["ditto_cfg/*", "ditto_onnx/*", "ditto_pytorch/*"])' \
            "$opt/fetch" "$ck_repo" "$ck_rev" "$ck" \
            || stop "The checkpoints could not be fetched: run this again when huggingface.co can be reached."
        printf '%s\n' "$ck_rev" > "$ck/.douglas-revision"
    fi

    # The engines: built here, for this card under this driver. None is
    # carried over from Windows.
    with="$(printf '%s\n' "$seen" | sed -n 's/.*tensorrt \([^ ]*\).*/tensorrt \1/p' | tail -n1), ${card%%,*}"
    built="$ck/ditto_trt_custom/.douglas-built-with"
    if [ ! -f "$cfg" ] || [ "${AVATAR_REBUILD:-0}" = 1 ]; then
        echo "building the engines for this card (about five minutes under Windows)"
        again=""; [ "${AVATAR_REBUILD:-0}" != 1 ] || again="--rebuild"
        # shellcheck disable=SC2086 - one word, or none
        as_it "$py" "$opt/bench/ditto_build_trt.py" --ditto "$ditto" --fp16 decoder warp_network $again \
            || stop "The engines could not be built."
        printf '%s\n' "$with" > "$built"
    elif [ -f "$built" ] && [ "$(cat "$built")" != "$with" ]; then
        echo "The engines here were built with $(cat "$built"), and this is $with."
        echo "If his face does not start:  sudo AVATAR_REBUILD=1 ./avatar/setup-linux.sh"
    fi
    chown -R douglas-avatar:douglas-avatar "$ck"
fi

# ── the portrait ─────────────────────────────────────────────────────────
portrait=""
[ ! -f "$env" ] || portrait="$(envval "$env" AVATAR_PORTRAIT)"
if [ -n "${AVATAR_PORTRAIT_FROM:-}" ]; then
    [ -f "$AVATAR_PORTRAIT_FROM" ] || { echo "AVATAR_PORTRAIT_FROM ($AVATAR_PORTRAIT_FROM) is not a file"; exit 1; }
    case "${AVATAR_PORTRAIT_FROM,,}" in
        *.png) ext=png ;; *.jpg|*.jpeg) ext=jpg ;; *.webp) ext=webp ;;
        *) echo "The portrait is a PNG, a JPEG or a WebP"; exit 1 ;;
    esac
    install -m 644 "$AVATAR_PORTRAIT_FROM" "$var/portrait.$ext"
    portrait="/var/lib/douglas-avatar/portrait.$ext"
fi
[ -n "$portrait" ] || portrait=/var/lib/douglas-avatar/portrait.png
chown -R douglas-avatar:douglas-avatar "$var"

# ── its settings ─────────────────────────────────────────────────────────
if [ ! -f "$env" ]; then
    cat > "$env" <<CONF
# douglas-avatar: Douglas's face, under Linux. The same settings Windows has
# in avatar.env beside its copy; the paths are this system's.
# Restart after editing:  sudo systemctl restart douglas-avatar
#
# Every address, but the unit lets only this machine and the tailnet reach
# it, and nothing is drawn without the token.
AVATAR_BIND=0.0.0.0
AVATAR_PORT=9112
AVATAR_TOKEN=$token
AVATAR_DITTO_ROOT=/opt/douglas-avatar/ditto-talkinghead
AVATAR_PORTRAIT=$portrait
AVATAR_CACHE=/var/lib/douglas-avatar/cache
# What Windows runs with unless its avatar.env says otherwise: change one,
# change both, or the two systems no longer draw the same face.
#AVATAR_DITTO_STEPS=6
#AVATAR_SIZE=512
#AVATAR_JPEG_QUALITY=80
CONF
fi
# The token's line and, when a portrait was just given, the portrait's are
# this script's own, and are kept in step.
setline() {
    if grep -qx "$1=$2" "$env"; then return; fi
    if grep -q "^$1=" "$env"; then sed -i "s|^$1=.*|$1=$2|" "$env"; else printf '%s=%s\n' "$1" "$2" >> "$env"; fi
}
setline AVATAR_TOKEN "$token"
[ -z "${AVATAR_PORTRAIT_FROM:-}" ] || setline AVATAR_PORTRAIT "$portrait"
chown root:douglas-avatar "$env"
chmod 640 "$env"
port="$(envval "$env" AVATAR_PORT)"; port="${port:-9112}"

install -m 644 "$here/douglas-avatar.service" "$unit"
systemctl daemon-reload

# ── the GPU worker is told where his face is ─────────────────────────────
# So that it gives the card up while he is drawn. The two lines under our
# own are ours; a GPU_FACE_URL that is there without it is the owner's.
if [ -f "$gpu_env" ]; then
    if grep -q '^# douglas-avatar:' "$gpu_env"; then
        if ! grep -qx "GPU_FACE_TOKEN=$token" "$gpu_env" || ! grep -qx "GPU_FACE_URL=http://127.0.0.1:$port" "$gpu_env"; then
            sed -i -e "s|^GPU_FACE_TOKEN=.*|GPU_FACE_TOKEN=$token|" -e "s|^GPU_FACE_URL=.*|GPU_FACE_URL=http://127.0.0.1:$port|" "$gpu_env"
            systemctl try-restart douglas-gpu.service 2>/dev/null || true
        fi
    elif ! grep -q '^GPU_FACE_URL=' "$gpu_env"; then
        printf '\n# douglas-avatar: his face on this machine, watched so that the card is given up while he is drawn (avatar/setup-linux.sh wrote these two).\nGPU_FACE_URL=http://127.0.0.1:%s\nGPU_FACE_TOKEN=%s\n' \
            "$port" "$token" >> "$gpu_env"
        systemctl try-restart douglas-gpu.service 2>/dev/null || true
        echo "The GPU worker here was told where his face is: it gives the card up while he is drawn."
    elif ! grep -q '^GPU_FACE_TOKEN=' "$gpu_env"; then
        echo "The GPU worker's gpu.env has a GPU_FACE_URL of your own and no GPU_FACE_TOKEN: his face answers"
        echo "nobody without its token, so the worker cannot see when he is being drawn."
    fi
fi

# ── started, to see that it draws ────────────────────────────────────────
lacks=""
[ -x "$venv/bin/python" ] || lacks="$lacks its Python environment;"
[ -f "$cfg" ] || lacks="$lacks the engines;"
[ -f "$R$portrait" ] || lacks="$lacks the portrait (AVATAR_PORTRAIT_FROM=/path/to/the-picture in front of the command);"
echo
if [ -n "$lacks" ]; then
    echo "His face is installed and was not started. It still lacks:$lacks"
else
    systemctl restart douglas-avatar.service
    if [ -z "$R" ]; then
        # The first start draws the three loops before it is ready for speech.
        said=""
        for _ in $(seq 90); do
            said="$(curl -s --max-time 3 -H "Authorization: Bearer $token" "http://127.0.0.1:$port/health" || true)"
            case "$said" in *'"ok": true'*|*'"error"'*) break ;; esac
            systemctl is-active --quiet douglas-avatar || break
            sleep 2
        done
        case "$said" in
            *'"error"'*) echo "His face does not start: $said"; echo "journalctl -u douglas-avatar  has the rest."; exit 1 ;;
            *'"ok": true'*) echo "His face is up under Linux: $said" ;;
            *) echo "His face did not answer within three minutes - journalctl -u douglas-avatar"; exit 1 ;;
        esac
    fi
    echo "It is running now and holds its share of the card while it does. It does not start at boot:"
    echo "  sudo systemctl stop douglas-avatar       the off switch, as closing the window is under Windows"
    echo "  sudo systemctl enable douglas-avatar     to have it start with this system"
fi
if [ -f "$opt/requirements-ditto-linux.lock.txt" ] && [ ! -f "$here/requirements-ditto-linux.lock.txt" ]; then
    echo
    echo "What was installed is written in $opt/requirements-ditto-linux.lock.txt:"
    echo "copy it into the checkout as avatar/requirements-ditto-linux.lock.txt and commit it, so that this"
    echo "system is built from the same list the next time."
fi
echo
if [ "$made_token" = 1 ]; then
    echo "A token was made for it, because none was given. node1 and Douglas hold one token for his face, so"
    echo "the two systems want the same one. Either run this again with Windows' in front:"
    echo "    sudo AVATAR_TOKEN=<AVATAR_TOKEN from Windows' avatar.env> ./avatar/setup-linux.sh"
    echo "or put this one in Windows' avatar.env, in node1's boot.env and in Douglas's voice.env:"
    echo "    $token"
    echo
fi
echo "node1 (/etc/flightsim/boot.env) and Douglas (/etc/douglas/voice.env) find his face by AVATAR_URL. It"
echo "takes both of this machine's names, with a space between, and uses whichever answers:"
echo "    AVATAR_URL=http://<its name under Windows>:9112 http://<its name under Linux>:9112"
echo "Before it is offered here, the same speech is drawn under both systems and compared:"
echo "    avatar/README.md, \"Under Linux\""
