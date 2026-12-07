#!/usr/bin/env bash
# The installer of Douglas's face under Linux, run for real into a folder of
# its own, from a copy of the checkout, with stand-ins for what changes a
# machine (systemctl, useradd, chown, runuser) and for what is not here: the
# card, the gigabytes of packages, Hugging Face. What it puts where, what it
# keeps across a second run, what it refuses, that the changes Windows made
# to Ditto are applied once and only to the commit they were made against,
# and that nothing is ever set to start at boot.
#
# What this does not show: that the packages install against the card, that
# the checkpoints are fetched, that the engines build, or that the face is
# drawn. Those are the workstation's to show, under Linux.
#
#   AVATAR_TEST_PYTHON=<folder>   holds the Python 3.10 build the installer
#       fetches (the file it names): the fetch, the check and the unpacking
#       are then run to the end, and the Python that comes out is started
#   AVATAR_TEST_FACE_PYTHON=<python>   one with numpy and OpenCV: what was
#       installed is then started from where it was put, and asked for /health
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
pids=()
trap 'for p in "${pids[@]:-}"; do [ -n "$p" ] && kill "$p" 2>/dev/null || true; done; rm -rf "$tmp"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

bash -n "$repo_dir/avatar/setup-linux.sh" || fail "avatar/setup-linux.sh does not parse"

# The installer reads the patch from beside itself, so it is run from a copy
# of the checkout: the test writes a patch of its own there, never here.
co="$tmp/checkout"
mkdir -p "$co"
cp -r "$repo_dir/avatar" "$co/avatar"
find "$co/avatar/patches" -type f ! -name README.md -delete
[ ! -e "$co/avatar/requirements-ditto-linux.lock.txt" ] || unlink "$co/avatar/requirements-ditto-linux.lock.txt"
setup="$co/avatar/setup-linux.sh"

# ── stand-ins ────────────────────────────────────────────────────────────
bin="$tmp/bin"; calls="$tmp/calls"; known="$tmp/known"
mkdir -p "$bin"; : > "$calls"; : > "$known"
for c in systemctl useradd groupadd usermod chown apt-get add-apt-repository; do
    printf '#!/bin/sh\necho "%s $*" >> "%s"\n' "$c" "$calls" > "$bin/$c"
done
# Who and what exists on this machine is what the file says.
printf '#!/bin/sh\ngrep -qx "$1 $2" "%s"\n' "$known" > "$bin/getent"
cat > "$bin/nvidia-smi" <<'SH'
#!/bin/sh
case "$*" in
    *name*) echo "NVIDIA GeForce RTX 5060 Ti, 580.65.06, 16311 MiB" ;;
    *) exit 1 ;;
esac
SH
# As another user: said, and then done as whoever runs the test.
cat > "$bin/runuser" <<SH
#!/bin/sh
echo "runuser \$*" >> "$calls"
[ "\$1" = -u ] && shift 2
[ "\$1" = -- ] && shift
exec "\$@"
SH
chmod +x "$bin"/*
export PATH="$bin:$PATH"
called() { grep -c -- "$1" "$calls" || true; }

# A Python 3.10 that is there already, as far as the installer can tell, and
# the environment it makes: a pip that says what it was asked for, and a
# Python that stands in for torch, for the fetching of checkpoints and for
# the building of engines.
py310="$tmp/py310"; mkdir -p "$py310"
cat > "$py310/python3.10" <<SH
#!/bin/sh
echo "python3.10 \$*" >> "$calls"
[ "\$1" = -m ] && [ "\$2" = venv ] || exit 1
mkdir -p "\$3/bin"
cp "$tmp/venv-python" "\$3/bin/python"; cp "$tmp/venv-pip" "\$3/bin/pip"
SH
cat > "$tmp/venv-pip" <<SH
#!/bin/sh
echo "pip \$*" >> "$calls"
[ ! -e "$tmp/pip-fails" ] || exit 1
case "\$1" in
    freeze) printf 'torch==2.7.1+cu128\nnvidia-cudnn-cu12==9.9.0.1\n' ;;
    install)
        prev=""
        for a in "\$@"; do
            [ "\$prev" = -r ] && cp "\$a" "$tmp/asked-for.txt"
            [ "\$prev" = --target ] && mkdir -p "\$a/huggingface_hub"
            prev="\$a"
        done ;;
esac
exit 0
SH
cat > "$tmp/venv-python" <<SH
#!/bin/sh
echo "python \$*" >> "$calls"
case "\$*" in
    *"import torch, tensorrt"*)
        echo "torch 2.7.1+cu128, tensorrt 11.5.0.63"
        [ ! -e "$tmp/no-cuda" ] || exit 3 ;;
    *snapshot_download*)
        [ ! -e "$tmp/no-hub" ] || exit 1
        for last in "\$@"; do :; done
        mkdir -p "\$last/ditto_cfg" "\$last/ditto_onnx" "\$last/ditto_pytorch"
        : > "\$last/ditto_cfg/v0.4_hubert_cfg_trt_online.pkl" ;;
    *ditto_build_trt.py*)
        [ ! -e "$tmp/no-build" ] || exit 1
        root=""; prev=""
        for a in "\$@"; do [ "\$prev" = --ditto ] && root="\$a"; prev="\$a"; done
        mkdir -p "\$root/checkpoints/ditto_trt_custom"
        : > "\$root/checkpoints/ditto_cfg/v0.4_hubert_cfg_trt_online_local.pkl" ;;
esac
exit 0
SH
chmod +x "$py310/python3.10" "$tmp/venv-pip" "$tmp/venv-python"

# An upstream of our own: two files where Ditto has them, one commit, and
# the changes "Windows" made to them, as the export tool would write them.
up="$tmp/upstream"
mkdir -p "$up/core/utils/blend"
printf 'import pyximport\npyximport.install()\n\nfrom .blend import blend_images_cy\n' > "$up/core/utils/blend/__init__.py"
printf 'from cuda import cuda, cudart, nvrtc\nimport tensorrt as trt\n' > "$up/core/utils/tensorrt_utils.py"
printf 'print("ditto")\n' > "$up/inference.py"
git -C "$up" init -q
git -C "$up" -c user.name=t -c user.email=t@example.invalid add -A
git -C "$up" -c user.name=t -c user.email=t@example.invalid commit -q -m upstream
commit="$(git -C "$up" rev-parse HEAD)"
work="$tmp/windows"; git clone -q "$up" "$work"
printf 'import numpy as np\n\ndef blend_images_cy(a, b, m):\n    return a * m + b * (1 - m)\n' > "$work/core/utils/blend/__init__.py"
printf 'from cuda.bindings import driver as cuda, runtime as cudart\ntry:\n    from cuda.bindings import nvrtc\nexcept Exception:\n    nvrtc = None\nimport tensorrt as trt\n' > "$work/core/utils/tensorrt_utils.py"
write_patch() {
    git -C "$work" diff --no-color HEAD > "$co/avatar/patches/ditto-windows.patch"
    printf '# test\nupstream: %s\ncommit: %s\nchanged files: 2\n' "$up" "$commit" > "$co/avatar/patches/ditto-upstream.txt"
}

# ═══ without the engine: what an update of the code does ═════════════════
R="$tmp/ws"
opt="$R/opt/douglas-avatar"; var="$R/var/lib/douglas-avatar"
light() { DOUGLAS_SETUP_ROOT="$R" AVATAR_SKIP_ENGINE=1 "$setup" "$@"; }
out="$(light)"

cmp -s "$repo_dir/avatar/douglas-avatar.py" "$opt/douglas-avatar.py" || fail "douglas-avatar.py was not installed as it is in the checkout"
for f in ditto_build_trt.py ditto_bench.py service_bench.py frames.py; do
    cmp -s "$repo_dir/avatar/bench/$f" "$opt/bench/$f" || fail "bench/$f was not installed"
done
cmp -s "$repo_dir/avatar/douglas-avatar.service" "$R/etc/systemd/system/douglas-avatar.service" || fail "the unit was not installed"
token="$(cat "$R/etc/dualboot/avatar.token")"
grep -Eqx '[0-9a-f]{48}' <<<"$token" || fail "the token is not 48 hex digits: $token"
[ "$(stat -c %a "$R/etc/dualboot/avatar.token")" = 600 ] || fail "the token file can be read by others"
[ "$(stat -c %a "$opt/avatar.env")" = 640 ] || fail "avatar.env can be read by everyone"
for line in "AVATAR_TOKEN=$token" AVATAR_BIND=0.0.0.0 AVATAR_PORT=9112 \
            AVATAR_DITTO_ROOT=/opt/douglas-avatar/ditto-talkinghead \
            AVATAR_PORTRAIT=/var/lib/douglas-avatar/portrait.png AVATAR_CACHE=/var/lib/douglas-avatar/cache; do
    grep -qx "$line" "$opt/avatar.env" || fail "avatar.env does not have $line"
done
grep -q 'chown root:douglas-avatar .*avatar.env' "$calls" || fail "avatar.env was not given to the service's group"
[ "$(called 'useradd .*douglas-avatar')" -eq 1 ] || fail "the service's user was not made"
# A token that was made here is said, with what to do about the other system.
[ "$(grep -c "$token" <<<"$out")" -eq 1 ] || fail "a token made here is to be printed once: $out"
grep -q "Windows' avatar.env" <<<"$out" || fail "nobody was told that the two systems want one token"
# Nothing to draw with yet: not started, and said, with what it lacks.
grep -q 'was not started' <<<"$out" || fail "an installation with nothing to draw with was not said to be one: $out"
grep -q 'the portrait' <<<"$out" && grep -q 'the engines' <<<"$out" || fail "what it lacks was not said: $out"
[ "$(called 'systemctl restart douglas-avatar')" -eq 0 ] || fail "it was started with nothing to draw with"
[ ! -d "$opt/venv" ] && [ ! -d "$opt/ditto-talkinghead" ] || fail "AVATAR_SKIP_ENGINE=1 touched the engine"

# A second run: the same token, and what the owner wrote is kept.
echo "passwd douglas-avatar" >> "$known"
echo "AVATAR_DITTO_STEPS=8" >> "$opt/avatar.env"
out="$(light)"
[ "$(cat "$R/etc/dualboot/avatar.token")" = "$token" ] || fail "a second run made a new token"
grep -qx 'AVATAR_DITTO_STEPS=8' "$opt/avatar.env" || fail "a second run wrote over the owner's settings"
[ "$(called 'useradd .*douglas-avatar')" -eq 1 ] || fail "a second run made the user again"
grep -q "$token" <<<"$out" && fail "a token that was there already was printed again"

# Windows' token, given: it replaces this one everywhere, once.
given="token-from-windows-0123456789"
out="$(DOUGLAS_SETUP_ROOT="$R" AVATAR_SKIP_ENGINE=1 AVATAR_TOKEN="$given" "$setup")"
[ "$(cat "$R/etc/dualboot/avatar.token")" = "$given" ] || fail "the token given was not kept"
[ "$(grep -c '^AVATAR_TOKEN=' "$opt/avatar.env")" -eq 1 ] || fail "avatar.env has more than one token line"
grep -qx "AVATAR_TOKEN=$given" "$opt/avatar.env" || fail "avatar.env still has the old token"
grep -qx 'AVATAR_DITTO_STEPS=8' "$opt/avatar.env" || fail "giving a token wrote over the owner's settings"
grep -q "$given" <<<"$out" && fail "a token that was given was printed back"
DOUGLAS_SETUP_ROOT="$R" AVATAR_SKIP_ENGINE=1 AVATAR_TOKEN='short' "$setup" >/dev/null 2>&1 && fail "a token of five letters was taken"
DOUGLAS_SETUP_ROOT="$R" AVATAR_SKIP_ENGINE=1 AVATAR_TOKEN='has a space and & in it' "$setup" >/dev/null 2>&1 \
    && fail "a token with a space and an ampersand was taken"
light sideways >/dev/null 2>&1 && fail "an argument it does not know was taken"

# The portrait: copied in, by its kind, and avatar.env says where.
printf 'not really a picture' > "$tmp/douglas-portrait.JPG"
DOUGLAS_SETUP_ROOT="$R" AVATAR_SKIP_ENGINE=1 AVATAR_PORTRAIT_FROM="$tmp/douglas-portrait.JPG" "$setup" >/dev/null
cmp -s "$tmp/douglas-portrait.JPG" "$var/portrait.jpg" || fail "the portrait was not copied"
grep -qx 'AVATAR_PORTRAIT=/var/lib/douglas-avatar/portrait.jpg' "$opt/avatar.env" || fail "avatar.env does not name the portrait that was given"
[ "$(grep -c '^AVATAR_PORTRAIT=' "$opt/avatar.env")" -eq 1 ] || fail "avatar.env names two portraits"
: > "$tmp/portrait.txt"
DOUGLAS_SETUP_ROOT="$R" AVATAR_SKIP_ENGINE=1 AVATAR_PORTRAIT_FROM="$tmp/portrait.txt" "$setup" >/dev/null 2>&1 \
    && fail "a portrait that is no picture was taken"
DOUGLAS_SETUP_ROOT="$R" AVATAR_SKIP_ENGINE=1 AVATAR_PORTRAIT_FROM="$tmp/none.png" "$setup" >/dev/null 2>&1 \
    && fail "a portrait that is not there was taken"
# Run again with none given, the one it has is kept.
light >/dev/null
grep -qx 'AVATAR_PORTRAIT=/var/lib/douglas-avatar/portrait.jpg' "$opt/avatar.env" || fail "a later run forgot the portrait"

# The GPU worker, where it is installed: told where his face is, once, under
# a line of the installer's own; kept in step with the token; and a line of
# the owner's is left alone.
[ ! -e "$R/opt/douglas-gpu" ] || fail "the test's root has a GPU worker before it was given one"
genv="$R/opt/douglas-gpu/gpu.env"; mkdir -p "$R/opt/douglas-gpu"
printf 'GPU_PORT=9113\n#GPU_FACE_URL=http://127.0.0.1:9112\n' > "$genv"
out="$(light)"
grep -qx 'GPU_FACE_URL=http://127.0.0.1:9112' "$genv" || fail "the GPU worker was not told where his face is"
grep -qx "GPU_FACE_TOKEN=$given" "$genv" || fail "the GPU worker was not given the token his face wants"
[ "$(called 'systemctl try-restart douglas-gpu')" -eq 1 ] || fail "the GPU worker was not restarted to read it"
grep -q 'gives the card up while he is drawn' <<<"$out" || fail "nobody was told the GPU worker's settings were added to"
light >/dev/null
[ "$(grep -c '^GPU_FACE_URL=' "$genv")" -eq 1 ] || fail "a second run told the GPU worker twice"
[ "$(called 'systemctl try-restart douglas-gpu')" -eq 1 ] || fail "a second run restarted the GPU worker for nothing"
DOUGLAS_SETUP_ROOT="$R" AVATAR_SKIP_ENGINE=1 AVATAR_TOKEN="another-token-0123456789" "$setup" >/dev/null
grep -qx 'GPU_FACE_TOKEN=another-token-0123456789' "$genv" || fail "a new token did not reach the GPU worker's settings"
[ "$(called 'systemctl try-restart douglas-gpu')" -eq 2 ] || fail "the GPU worker was not restarted for the new token"
DOUGLAS_SETUP_ROOT="$R" AVATAR_SKIP_ENGINE=1 AVATAR_TOKEN="$given" "$setup" >/dev/null
printf 'GPU_PORT=9113\nGPU_FACE_URL=http://127.0.0.1:9000\n' > "$genv"
out="$(light)"
[ "$(cat "$genv")" = "$(printf 'GPU_PORT=9113\nGPU_FACE_URL=http://127.0.0.1:9000')" ] || fail "a GPU_FACE_URL of the owner's was written over"
grep -q 'no GPU_FACE_TOKEN' <<<"$out" || fail "an owner's GPU_FACE_URL with no token beside it was not remarked on"
unlink "$genv"

# off: stopped, and not at boot. Nothing is removed.
out="$(light off)"
[ "$(called 'systemctl disable --now douglas-avatar.service')" -eq 1 ] || fail "off did not stop it"
[ -f "$R/etc/systemd/system/douglas-avatar.service" ] && [ -f "$opt/avatar.env" ] && [ -f "$var/portrait.jpg" ] \
    || fail "off took something away"

# No card, or no driver: said; and with the engine wanted, nothing more is done.
mv "$bin/nvidia-smi" "$tmp/nvidia-smi.real"
printf '#!/bin/sh\nexit 9\n' > "$bin/nvidia-smi"; chmod +x "$bin/nvidia-smi"
out="$(DOUGLAS_SETUP_ROOT="$tmp/nocard" AVATAR_SKIP_ENGINE=1 "$setup")"
grep -q 'nvidia-smi does not answer' <<<"$out" || fail "a machine with no card was not said to be one"
out="$(DOUGLAS_SETUP_ROOT="$tmp/nocard2" PATH="$py310:$PATH" "$setup" 2>&1)" && fail "with no card, the engine was gone on with"
grep -q 'Nothing that needs the card was done' <<<"$out" || fail "with no card it did not say why it stopped: $out"
[ ! -e "$tmp/nocard2/opt/douglas-avatar/venv" ] || fail "with no card an environment was made all the same"
mv "$tmp/nvidia-smi.real" "$bin/nvidia-smi"
grep -Eq '^(apt-get|add-apt-repository) ' "$calls" && fail "the installer reached for a package or a package source by itself"

# ═══ with the engine: stand-ins for the gigabytes, a real git ════════════
E="$tmp/eng"
eopt="$E/opt/douglas-avatar"; evar="$E/var/lib/douglas-avatar"; d="$eopt/ditto-talkinghead"
heavy() { DOUGLAS_SETUP_ROOT="$E" PATH="$py310:$PATH" AVATAR_DITTO_FROM="$up" "$setup" "$@"; }

# Before the changes made under Windows are written down, nothing is begun.
out="$(heavy 2>&1)" && fail "it went on with no patch"
grep -q 'export-ditto-patch.ps1' <<<"$out" || fail "with no patch it did not say how one is made: $out"
grep -q 'powershell -ExecutionPolicy Bypass -File' <<<"$out" || fail "it named the export tool in a way Windows refuses"
[ ! -e "$eopt/venv" ] || fail "with no patch an environment was made all the same"
: > "$co/avatar/patches/ditto-windows.patch"
heavy >/dev/null 2>&1 && fail "an empty patch was taken"
write_patch

# torch that cannot see the card: said, and Ditto is not begun.
: > "$tmp/no-cuda"
out="$(heavy 2>&1)" && fail "packages that do not reach the card were gone on with"
grep -q 'do not reach the card' <<<"$out" || fail "torch without the card was not said: $out"
[ ! -e "$d" ] || fail "Ditto was fetched for packages that do not reach the card"
unlink "$tmp/no-cuda"
[ "$(called 'pip install -r')" -eq 1 ] || fail "the packages were not asked for once"

# The first whole run.
printf 'a picture, for the test' > "$tmp/portrait.png"
: > "$calls"
out="$(AVATAR_PORTRAIT_FROM="$tmp/portrait.png" heavy)"
[ "$(called 'python3.10 -m venv')" -eq 0 ] || fail "the environment that was there was made again"
[ "$(called 'pip install -r')" -eq 0 ] || fail "packages that were installed were asked for again"
# What pip was asked for: Windows' list without what only Windows needs,
# and from where the card's own builds are.
asked="$tmp/asked-for.txt"
grep -Eqi '^(pyreadline3|colorama)==' "$asked" && fail "pip was asked for a package only Windows needs"
grep -qx 'torch==2.7.1+cu128' "$asked" || fail "pip was not asked for the torch Windows has"
grep -q '^tensorrt-cu12==' "$asked" || fail "pip was not asked for TensorRT"
[ "$(wc -l < "$asked")" -eq "$(( $(grep -c . "$repo_dir/avatar/requirements-ditto.lock.txt") - 2 ))" ] \
    || fail "the list for Linux is not Windows' less the two packages only Windows needs"
cmp -s "$eopt/requirements-ditto-linux.lock.txt" <(printf 'torch==2.7.1+cu128\nnvidia-cudnn-cu12==9.9.0.1\n') \
    || fail "what was installed was not written down"
grep -q 'avatar/requirements-ditto-linux.lock.txt and commit it' <<<"$out" || fail "nobody was told to commit this system's list"
# Ditto: the commit the note names, with the changes, applied once.
[ "$(git -C "$d" rev-parse HEAD)" = "$commit" ] || fail "Ditto is not at the commit the patch was made against"
cmp -s "$d/core/utils/blend/__init__.py" "$work/core/utils/blend/__init__.py" || fail "the blend is not the one Windows has"
cmp -s "$d/core/utils/tensorrt_utils.py" "$work/core/utils/tensorrt_utils.py" || fail "the TensorRT helper is not the one Windows has"
cmp -s "$d/inference.py" "$up/inference.py" || fail "a file the patch does not touch was changed"
grep -q 'with the changes Windows has' <<<"$out" || fail "it did not say the changes were applied: $out"
# The checkpoints and the engines: fetched and built as the service's user.
[ "$(cat "$d/checkpoints/.douglas-revision")" = e4a2f60328ee ] || fail "the checkpoints' revision was not written down"
# (The program it is handed has lines of its own: the call is read as one.)
tr '\n' ' ' < "$calls" | grep -q 'runuser -u douglas-avatar [^|]*snapshot_download.* digital-avatar/ditto-talkinghead e4a2f60328ee ' \
    || fail "the checkpoints were not fetched as the service's user, at the revision Windows has"
grep -q 'pip install -q --target .*/opt/douglas-avatar/fetch huggingface_hub' "$calls" \
    || fail "the tool that fetches checkpoints was put into the face's own environment"
grep -q "runuser -u douglas-avatar .*bench/ditto_build_trt.py --ditto $d --fp16 decoder warp_network\$" "$calls" \
    || fail "the engines were not built as the service's user, the way Windows builds them: $(grep build_trt "$calls")"
[ "$(cat "$d/checkpoints/ditto_trt_custom/.douglas-built-with")" = "tensorrt 11.5.0.63, NVIDIA GeForce RTX 5060 Ti" ] \
    || fail "what the engines were built with was not written down"
# Started, to see that it draws; and never set to start at boot.
[ "$(called 'systemctl restart douglas-avatar.service')" -eq 1 ] || fail "it was not started once everything was there"
grep -q 'does not start at boot' <<<"$out" || fail "nobody was told it does not start at boot"
grep -q 'AVATAR_URL=http://<its name under Windows>:9112 http://<its name under Linux>:9112' <<<"$out" \
    || fail "nobody was told how node1 and Douglas find it under both systems"

# A second whole run: nothing fetched, built or applied again.
: > "$calls"
out="$(heavy)"
[ "$(called 'pip ')" -eq 0 ] || fail "a second run went to pip: $(grep '^pip' "$calls")"
[ "$(called 'snapshot_download')" -eq 0 ] || fail "a second run fetched the checkpoints again"
[ "$(called 'ditto_build_trt')" -eq 0 ] || fail "a second run built the engines again"
grep -q 'has the changes Windows has already' <<<"$out" || fail "a second run did not find the changes in place: $out"
cmp -s "$d/core/utils/blend/__init__.py" "$work/core/utils/blend/__init__.py" || fail "a second run changed Ditto"
[ "$(called 'systemctl restart douglas-avatar.service')" -eq 1 ] || fail "a second run did not start it"

# The engines again, when asked; and not when AVATAR_REBUILD is 0.
: > "$calls"
AVATAR_REBUILD=0 heavy >/dev/null
[ "$(called 'ditto_build_trt')" -eq 0 ] || fail "AVATAR_REBUILD=0 built the engines again"
AVATAR_REBUILD=1 heavy >/dev/null
grep -q 'ditto_build_trt.py .* --rebuild$' "$calls" || fail "AVATAR_REBUILD=1 did not build them again"
# A new TensorRT since they were built: said, and nothing is built unasked.
sed -i 's/tensorrt 11.5.0.63/tensorrt 12.0.0.1/' "$eopt/venv/bin/python"
: > "$calls"
out="$(heavy)"
grep -q 'were built with tensorrt 11.5.0.63, NVIDIA GeForce RTX 5060 Ti, and this is tensorrt 12.0.0.1' <<<"$out" \
    || fail "engines from another TensorRT were not remarked on: $out"
[ "$(called 'ditto_build_trt')" -eq 0 ] || fail "engines were rebuilt without being asked"
sed -i 's/tensorrt 12.0.0.1/tensorrt 11.5.0.63/' "$eopt/venv/bin/python"

# In every run so far: nothing was set to start at boot, and no package or
# package source was reached for.
[ "$(called 'systemctl enable')" -eq 0 ] || fail "the installer set something to start at boot"

# A checkout with changes of its own: the patch neither applies nor is what
# is there. It is left, and nothing is started.
echo "# somebody's own change" >> "$d/core/utils/tensorrt_utils.py"
: > "$calls"
out="$(heavy 2>&1)" && fail "a checkout with other changes was gone on with"
grep -q 'has other changes' <<<"$out" || fail "a checkout with other changes was not said to be one: $out"
[ "$(called 'systemctl restart douglas-avatar')" -eq 0 ] || fail "it was started from a checkout nobody vouches for"
tail -n1 "$d/core/utils/tensorrt_utils.py" | grep -q "somebody's own change" || fail "the owner's change to Ditto was undone"

# A commit upstream does not have: said. (With no note, the commit is the
# one Windows is on, which our stand-in for upstream has never heard of.)
unlink "$co/avatar/patches/ditto-upstream.txt"
out="$(DOUGLAS_SETUP_ROOT="$tmp/eng2" PATH="$py310:$PATH" AVATAR_DITTO_FROM="$up" "$setup" 2>&1)" && fail "a commit upstream does not have was gone on with"
grep -q 'Ditto has no commit c3e47eee2e626500017a0556b470d6d4182f85e8' <<<"$out" || fail "the commit it wanted was not said: $out"
write_patch

# Things that fail are said, and nothing is started: pip, the hub, the build.
for what in pip-fails no-hub no-build; do
    : > "$tmp/$what"; : > "$calls"
    out="$(DOUGLAS_SETUP_ROOT="$tmp/f-$what" PATH="$py310:$PATH" AVATAR_DITTO_FROM="$up" AVATAR_PORTRAIT_FROM="$tmp/portrait.png" "$setup" 2>&1)" \
        && fail "$what: it went on"
    grep -q 'Nothing was started' <<<"$out" || fail "$what: it did not say that nothing was started: $out"
    [ "$(called 'systemctl restart douglas-avatar')" -eq 0 ] || fail "$what: it was started all the same"
    unlink "$tmp/$what"
done
[ ! -e "$tmp/f-no-hub/opt/douglas-avatar/ditto-talkinghead/checkpoints/.douglas-revision" ] \
    || fail "checkpoints that were not fetched were written down as fetched"

# ═══ Python 3.10, where the system has none ══════════════════════════════
py_file="$(sed -n "s/^py_file='\(.*\)'$/\1/p" "$setup")"
py_sum="$(sed -n 's/^py_sum=//p' "$setup")"
grep -Eqx '[0-9a-f]{64}' <<<"$py_sum" || fail "the Python it fetches is not pinned to a sha256"
grep -q 'cpython-3\.10\.' <<<"$py_file" || fail "the Python it fetches is not a 3.10: $py_file"
if command -v python3.10 >/dev/null 2>&1; then
    echo "note: this machine has a python3.10 of its own, so the fetching of one was not tried"
else
    # A file that is not the one it was tried with is not unpacked.
    mkdir -p "$tmp/pyfrom"; echo "not a python" > "$tmp/pyfrom/$py_file"
    out="$(DOUGLAS_SETUP_ROOT="$tmp/py1" AVATAR_PYTHON_FROM="file://$tmp/pyfrom" AVATAR_DITTO_FROM="$up" "$setup" 2>&1)" \
        && fail "a Python that is not the pinned file was taken"
    grep -q 'is not the file this was tried with' <<<"$out" || fail "a wrong Python was not said to be one: $out"
    [ ! -e "$tmp/py1/opt/douglas-avatar/python" ] || fail "a wrong Python was unpacked"
    [ -z "$(find "$tmp/py1/opt/douglas-avatar" -name '*.part')" ] || fail "a wrong Python was left behind"
    out="$(DOUGLAS_SETUP_ROOT="$tmp/py2" AVATAR_PYTHON_FROM="file://$tmp/nowhere" AVATAR_DITTO_FROM="$up" "$setup" 2>&1)" \
        && fail "a Python that could not be fetched was gone on without"
    grep -q 'could not be fetched' <<<"$out" || fail "a Python that could not be fetched was not said: $out"
    if [ -n "${AVATAR_TEST_PYTHON:-}" ]; then
        # The real file: fetched, checked, unpacked, and an environment made
        # with it. Then pip, which is kept from the network and so fails:
        # that the packages install is not something this can show.
        out="$(DOUGLAS_SETUP_ROOT="$tmp/py3" AVATAR_PYTHON_FROM="file://$AVATAR_TEST_PYTHON" AVATAR_DITTO_FROM="$up" \
               PIP_NO_INDEX=1 "$setup" 2>&1)" && fail "pip installed gigabytes with no index to install them from"
        grep -q 'The packages could not be installed' <<<"$out" || fail "the real Python: it did not get as far as pip: $out"
        "$tmp/py3/opt/douglas-avatar/venv/bin/python" -c 'import sys; assert sys.version_info[:2] == (3, 10), sys.version' \
            || fail "the Python that was fetched is not a 3.10 that runs"
        [ -z "$(find "$tmp/py3/opt/douglas-avatar" -maxdepth 1 -name '*.part')" ] || fail "the fetch left a part behind"
        echo "the real Python 3.10 was fetched from $AVATAR_TEST_PYTHON, checked, unpacked and run"
    else
        echo "note: the real Python 3.10 was not fetched here (AVATAR_TEST_PYTHON=<folder that holds it> does)"
    fi
fi

# ═══ what was installed is whole ═════════════════════════════════════════
# Started from where it was put, it reads the avatar.env beside it: asked
# with that file's token it answers, and with another it does not.
facepy="${AVATAR_TEST_FACE_PYTHON:-python3}"
if "$facepy" -c 'import numpy, cv2' 2>/dev/null; then
    "$facepy" - "$opt" "$given" "$facepy" <<'PY' || fail "the installed face did not start and answer"
import json, os, socket, subprocess, sys, time, urllib.error, urllib.request
opt, token, py = sys.argv[1:4]
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
env = {k: v for k, v in os.environ.items() if not k.startswith("AVATAR_")}
# The process's own settings win over the file's: the card and Ditto are not here.
env.update(AVATAR_BIND="127.0.0.1", AVATAR_PORT=str(port), AVATAR_RENDERER="fake", AVATAR_SIZE="128",
           AVATAR_PORTRAIT="", AVATAR_CACHE=os.path.join(os.path.dirname(opt), "cache"))
p = subprocess.Popen([py, "-I", os.path.join(opt, "douglas-avatar.py")], env=env,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def ask(tok):
        req = urllib.request.Request(f"http://127.0.0.1:{port}/health", headers={"Authorization": "Bearer " + tok})
        return json.loads(opener.open(req, timeout=2).read())
    got = None
    for _ in range(150):
        try:
            got = ask(token)
            if got.get("ok"):
                break
        except urllib.error.HTTPError:
            raise
        except OSError:
            pass
        time.sleep(0.1)
    assert got and got["ok"] and got["renderer"] == "fake", got
    try:
        ask("not-the-token")
        raise AssertionError("it answered a token that is not in avatar.env")
    except urllib.error.HTTPError as e:
        assert e.code in (401, 403), e.code
finally:
    p.kill(); p.wait()
PY
    echo "the installed face was started from where it was put, and answered its own token"
else
    echo "note: the installed face was not started here: no numpy and OpenCV (AVATAR_TEST_FACE_PYTHON=<a python that has them> does)"
fi

# ═══ the unit, read as text ══════════════════════════════════════════════
unit="$repo_dir/avatar/douglas-avatar.service"
grep -qx 'User=douglas-avatar' "$unit" || fail "the unit does not run as the service's own user"
grep -qx 'ExecStart=/opt/douglas-avatar/venv/bin/python -I /opt/douglas-avatar/douglas-avatar.py' "$unit" \
    || fail "the unit does not start what the installer installs, with the Python it makes"
grep -qx 'ReadWritePaths=/var/lib/douglas-avatar' "$unit" || fail "the unit may write somewhere other than its own folder"
[ "$(grep -c '^ReadWritePaths=' "$unit")" -eq 1 ] || fail "the unit is given more than one place to write"
grep -qx 'ProtectSystem=strict' "$unit" && grep -qx 'NoNewPrivileges=yes' "$unit" && grep -qx 'ProtectHome=yes' "$unit" \
    || fail "the unit is not fenced in"
# Who reaches it: this machine and the tailnet.
grep -qx 'IPAddressDeny=any' "$unit" || fail "the unit answers every address"
grep -qx 'IPAddressAllow=localhost 100.64.0.0/10 fd7a:115c:a1e0::/48' "$unit" || fail "the unit does not let the tailnet in, or lets others in"
# It needs the card, and its libraries make code as they go.
grep -Eq '^(PrivateDevices|MemoryDenyWriteExecute)=(yes|true)' "$unit" && fail "the unit is kept from the card, or from compiling"
# The owner's to start: a crash is started again, a stop stays stopped.
grep -qx 'Restart=on-failure' "$unit" || fail "the unit comes back after it is stopped, or does not come back after a crash"
for p in /opt/douglas-gpu/gpu.env /var/lib/douglas-gpu /etc/dualboot; do
    grep -Eq "^InaccessiblePaths=.*-$p( |\$)" "$unit" || fail "the unit can see $p"
done
if command -v systemd-analyze >/dev/null 2>&1; then
    said="$(systemd-analyze verify --man=no "$unit" 2>&1 || true)"
    grep -Eq 'Unknown (key|section|lvalue)|Failed to parse|Invalid (section|argument)|Missing' <<<"$said" \
        && fail "systemd does not read douglas-avatar.service: $said"
fi

# ═══ every setting the installer writes is one a program reads ═══════════
python3 - "$repo_dir" <<'PY' || fail "the installer writes a setting its program does not read"
import pathlib, re, sys
root = pathlib.Path(sys.argv[1])
setup = (root / "avatar/setup-linux.sh").read_text()
face = (root / "avatar/douglas-avatar.py").read_text()
gpu = (root / "gpu/douglas-gpu.py").read_text()
conf = setup.split("<<CONF\n")[1].split("\nCONF\n")[0]
names = set(re.findall(r"^#?(AVATAR_[A-Z_]+)=", conf, re.M))
assert {"AVATAR_BIND", "AVATAR_PORT", "AVATAR_TOKEN", "AVATAR_DITTO_ROOT", "AVATAR_PORTRAIT", "AVATAR_CACHE"} <= names, names
for n in sorted(names):
    assert f'E("{n}"' in face, f"avatar.env has {n}, which douglas-avatar.py does not read"
for n in ("GPU_FACE_URL", "GPU_FACE_TOKEN"):
    assert n in setup and f'E("{n}"' in gpu, f"{n} is not both written and read"
# What it names is what the face looks for: the config the build writes.
build = (root / "avatar/bench/ditto_build_trt.py").read_text()
for name in ("v0.4_hubert_cfg_trt_online_local.pkl", "ditto_trt_custom"):
    assert name in setup and name in face and name in build, name
# The commit and the revision are the ones the README gives for Windows.
readme = (root / "avatar/README.md").read_text()
commit = re.search(r"^ditto_commit=([0-9a-f]{40})$", setup, re.M).group(1)
assert f"commit `{commit[:7]}`" in readme, commit
rev = re.search(r"^ck_rev=([0-9a-f]+)$", setup, re.M).group(1)
assert f"revision `{rev}`" in readme, rev
PY

echo "PASS: his face's installer for Linux puts it where it says, keeps what is the owner's, and starts nothing at boot"
