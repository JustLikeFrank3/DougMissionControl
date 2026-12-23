#!/usr/bin/env bash
# The installers of the GPU worker and of douglas-compute, run for real into
# a folder of their own with stand-ins for what changes a machine (systemctl,
# useradd, chown and the like): what they put where, what they keep across a
# second run, what they refuse, and that what they installed starts and
# answers. Then what can be said of the Windows installer without Windows:
# it is not run here, and nothing below pretends that it was.
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
pids=()
trap 'for p in "${pids[@]:-}"; do [ -n "$p" ] && kill "$p" 2>/dev/null || true; done; rm -rf "$tmp"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
gl="$repo_dir/gpu/setup-linux.sh"
gw="$repo_dir/gpu/setup-windows.ps1"
cs="$repo_dir/douglas/compute-setup.sh"
ps="$repo_dir/douglas/pictures-setup.sh"

for f in "$gl" "$cs" "$ps"; do bash -n "$f" || fail "$f does not parse"; done

# ── stand-ins ────────────────────────────────────────────────────────────
bin="$tmp/bin"; calls="$tmp/calls"; known="$tmp/known"
mkdir -p "$bin"; : > "$calls"; : > "$known"
for c in systemctl useradd groupadd usermod chown runuser apt-get; do
    printf '#!/bin/sh\necho "%s $*" >> "%s"\n' "$c" "$calls" > "$bin/$c"
done
# Who and what exists on this machine is what the file says.
printf '#!/bin/sh\ngrep -qx "$1 $2" "%s"\n' "$known" > "$bin/getent"
cat > "$bin/nvidia-smi" <<'SH'
#!/bin/sh
case "$*" in
    *uuid*) echo "GPU-5060-abcdef" ;;
    *name*) echo "NVIDIA GeForce RTX 5060 Ti, 576.02, 16311 MiB" ;;
    *) exit 1 ;;
esac
SH
printf '#!/bin/sh\nexit 0\n' > "$bin/tailscale"
# A Python that has faster-whisper, as far as the installer can tell.
printf '#!/bin/sh\nexit 0\n' > "$bin/whisper-python"
chmod +x "$bin"/*
export PATH="$bin:$PATH"
called() { grep -c -- "$1" "$calls" || true; }

# ═══ the worker, under Linux ═════════════════════════════════════════════
R="$tmp/ws"
run_gl() { DOUGLAS_SETUP_ROOT="$R" GPU_SKIP_ENGINE=1 "$gl" "$@"; }
out="$(run_gl)"
opt="$R/opt/douglas-gpu"

for f in douglas-gpu.py douglas_engine.py engines/transcribe.py; do
    cmp -s "$repo_dir/gpu/$f" "$opt/$f" || fail "gpu/$f was not installed as it is in the checkout"
done
cmp -s "$repo_dir/gpu/douglas-gpu.service" "$R/etc/systemd/system/douglas-gpu.service" || fail "the unit was not installed"
token="$(cat "$R/etc/dualboot/gpu.token")"
grep -Eqx '[0-9a-f]{48}' <<<"$token" || fail "the token is not 48 hex digits: $token"
[ "$(stat -c %a "$R/etc/dualboot/gpu.token")" = 600 ] || fail "the token file can be read by others"
[ "$(stat -c %a "$opt/gpu.env")" = 640 ] || fail "gpu.env can be read by everyone"
grep -qx "GPU_TOKEN=$token" "$opt/gpu.env" || fail "gpu.env does not have the token"
grep -qx 'GPU_MACHINE=GPU-5060-abcdef' "$opt/gpu.env" || fail "the machine is not named after its card"
grep -qx 'GPU_BIND=0.0.0.0' "$opt/gpu.env" || fail "it would not listen on the tailnet"
grep -qx 'GPU_TRANSCRIBE_DEVICE=cuda' "$opt/gpu.env" || fail "the engine is not told to use the card"
# No threshold is set by an installer: nobody has measured them.
grep -Eq '^GPU_(RESERVE|BASELINE|FOREIGN|FACE|BUSY|QUIET|LISTEN|ENGINE_TRANSCRIBE_NEEDS)' "$opt/gpu.env" \
    && fail "the installer set a threshold nobody has measured"
[ "$(grep -c "$token" <<<"$out")" -eq 1 ] || fail "the token is to be printed once, for Douglas: $out"
[ "$(called 'useradd .*douglas-gpu')" -eq 1 ] || fail "the service's user was not made"
[ "$(called 'systemctl enable douglas-gpu.service')" -eq 1 ] || fail "it was not set to start at boot"
[ "$(called 'systemctl restart douglas-gpu.service')" -eq 1 ] || fail "it was not started"
grep -q 'chown root:douglas-gpu .*gpu.env' "$calls" || fail "gpu.env was not given to the service's group"

# A second run: the same token, and what the owner wrote in gpu.env is kept.
echo "passwd douglas-gpu" >> "$known"
echo "GPU_YIELD_TO=mygame.exe" >> "$opt/gpu.env"
run_gl >/dev/null
[ "$(cat "$R/etc/dualboot/gpu.token")" = "$token" ] || fail "a second run made a new token"
grep -qx 'GPU_YIELD_TO=mygame.exe' "$opt/gpu.env" || fail "a second run wrote over the owner's settings"
[ "$(called 'useradd .*douglas-gpu')" -eq 1 ] || fail "a second run made the user again"

# The other system's token, given: it replaces this one everywhere, once.
given="token-from-windows-0123456789"
out="$(DOUGLAS_SETUP_ROOT="$R" GPU_SKIP_ENGINE=1 GPU_TOKEN="$given" "$gl")"
[ "$(cat "$R/etc/dualboot/gpu.token")" = "$given" ] || fail "the token given was not kept"
[ "$(grep -c '^GPU_TOKEN=' "$opt/gpu.env")" -eq 1 ] || fail "gpu.env has more than one token line"
grep -qx "GPU_TOKEN=$given" "$opt/gpu.env" || fail "gpu.env still has the old token"
grep -qx 'GPU_YIELD_TO=mygame.exe' "$opt/gpu.env" || fail "giving a token wrote over the owner's settings"
DOUGLAS_SETUP_ROOT="$R" GPU_SKIP_ENGINE=1 GPU_TOKEN='short' "$gl" >/dev/null 2>&1 && fail "a token of five letters was taken"
DOUGLAS_SETUP_ROOT="$R" GPU_SKIP_ENGINE=1 GPU_TOKEN='has a space and & in it' "$gl" >/dev/null 2>&1 \
    && fail "a token with a space and an ampersand was taken"
run_gl sideways >/dev/null 2>&1 && fail "an argument it does not know was taken"

# What was installed is whole: started from where it was put, it reads the
# gpu.env beside it, says who it is, and does a job.
python3 - "$opt" "$given" <<'PY' || fail "the installed worker did not start and do a job"
import array, io, json, os, socket, subprocess, sys, time, urllib.request, wave
opt, token = sys.argv[1], sys.argv[2]
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
env = {k: v for k, v in os.environ.items() if not k.startswith("GPU_")}
# The process's own settings win over the file's: the card and the model are not here.
env.update(GPU_BIND="127.0.0.1", GPU_PORT=str(port), GPU_CARD="none", GPU_TRANSCRIBE_BACKEND="fake",
           GPU_TRANSCRIBE_DEVICE="cpu", GPU_TRANSCRIBE_PYTHON=sys.executable,
           GPU_STATE=os.path.join(os.path.dirname(opt), "state.json"))
p = subprocess.Popen([sys.executable, "-I", os.path.join(opt, "douglas-gpu.py")], env=env,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    who = None
    for _ in range(100):
        try:
            who = json.loads(opener.open(f"http://127.0.0.1:{port}/hello", timeout=2).read())
            break
        except OSError:
            time.sleep(0.1)
    assert who and who["worker"] == "douglas-gpu", who
    # With no card answering, it is still the machine the installer wrote down.
    assert who["machine"] == "GPU-5060-abcdef", who
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(array.array("h", [0] * 64000).tobytes())
    req = urllib.request.Request(f"http://127.0.0.1:{port}/jobs", data=buf.getvalue(), method="POST", headers={
        "Authorization": "Bearer " + token, "X-Job": "setup-1", "X-Kind": "transcribe"})
    lines = [json.loads(ln) for ln in opener.open(req, timeout=30).read().splitlines()]
    assert lines[0]["t"] == "accepted" and lines[-1]["t"] == "done", lines
    assert [ln["t"] for ln in lines].count("segment") == 2, lines
finally:
    p.kill(); p.wait()
PY

# Pictures: the engine is always installed, and offered only where the
# installer is told the models are.
cmp -s "$repo_dir/gpu/engines/image.py" "$opt/engines/image.py" || fail "the image engine was not installed"
[ ! -e "$opt/bin/sd-server" ] || fail "an image server was installed with no models to draw from"
grep -Eq '^GPU_(IMAGE_|ENGINES=)' "$opt/gpu.env" && fail "gpu.env has picture lines though nobody gave it models"
[ ! -e "$R/srv" ] || fail "a models folder was made though nobody gave it models"
models="$tmp/models"
mkdir -p "$models/diffusion_models" "$models/text_encoders" "$models/vae"
echo krea > "$models/diffusion_models/flux1-krea-dev-Q8_0.gguf"
echo kontext > "$models/diffusion_models/flux1-kontext-dev-Q8_0.gguf"
echo t5 > "$models/text_encoders/t5xxl-Q8_0.gguf"
echo vae > "$models/vae/ae.safetensors"
printf '#!/bin/sh\necho "a stand-in for sd-server"\n' > "$tmp/sd-server-built"
chmod +x "$tmp/sd-server-built"
# With an image server already built given, nothing is fetched and nothing is compiled.
printf '#!/bin/sh\necho "%s $*" >> "%s"\nexit 1\n' git "$calls" > "$bin/git"
printf '#!/bin/sh\necho "%s $*" >> "%s"\nexit 1\n' cmake "$calls" > "$bin/cmake"
chmod +x "$bin/git" "$bin/cmake"
run_pictures() {
    DOUGLAS_SETUP_ROOT="$R" GPU_SKIP_ENGINE=1 GPU_IMAGE_MODELS="$models" GPU_IMAGE_SD_SERVER="$tmp/sd-server-built" "$gl" "$@"
}
out="$(GPU_IMAGE_NEEDS_MIB=12000 run_pictures)"
grep -q '^pictures: ' <<<"$out" || fail "it did not say that the card now draws: $out"
cmp -s "$tmp/sd-server-built" "$opt/bin/sd-server" || fail "the image server given was not installed"
[ "$(stat -c %a "$opt/bin/sd-server")" = 755 ] || fail "the image server cannot be run by the service"
[ "$(called '^git ')" -eq 0 ] && [ "$(called '^cmake ')" -eq 0 ] || fail "it fetched or compiled though an image server was given"
d="$R/srv/models/draw"
for f in diffusion_models/flux1-krea-dev-Q8_0.gguf diffusion_models/flux1-kontext-dev-Q8_0.gguf \
         text_encoders/t5xxl-Q8_0.gguf vae/ae.safetensors; do
    [ "$d/$f" -ef "$models/$f" ] || fail "$f is not the same file under a second name (a second copy on one disk)"
    [ ! -L "$d/$f" ] || fail "$f is a link that leads out of the folder: the image server does not follow those"
done
grep -qx 'GPU_IMAGE_SERVER=/opt/douglas-gpu/bin/sd-server' "$opt/gpu.env" || fail "gpu.env does not say where the image server is"
grep -qx 'GPU_IMAGE_MODEL_DIR=/srv/models/draw' "$opt/gpu.env" || fail "gpu.env does not say where the image models are"
grep -qx 'GPU_ENGINES=transcribe image' "$opt/gpu.env" || fail "the image engine is not among the engines offered"
grep -qx 'GPU_ENGINE_IMAGE_NEEDS_MIB=12000' "$opt/gpu.env" || fail "the number given for the card's room was not written"
grep -qx 'GPU_YIELD_TO=mygame.exe' "$opt/gpu.env" || fail "setting up pictures wrote over the owner's settings"
grep -qx "GPU_TOKEN=$given" "$opt/gpu.env" || fail "setting up pictures lost the token"
[ "$(stat -c %a "$opt/gpu.env")" = 640 ] || fail "gpu.env can be read by everyone after pictures were set up"
# Again: nothing twice. And what the owner then takes out stays out.
run_pictures >/dev/null
[ "$(grep -c '^GPU_IMAGE_SERVER=' "$opt/gpu.env")" -eq 1 ] || fail "a second run wrote the picture lines again"
[ "$(grep -c '^GPU_ENGINES=' "$opt/gpu.env")" -eq 1 ] || fail "a second run named the engines again"
sed -i 's/^GPU_ENGINES=.*/GPU_ENGINES=transcribe/' "$opt/gpu.env"
run_gl >/dev/null
grep -qx 'GPU_ENGINES=transcribe' "$opt/gpu.env" || fail "a later run put back an engine the owner took out"
sed -i 's/^GPU_ENGINES=.*/GPU_ENGINES=transcribe image/' "$opt/gpu.env"
DOUGLAS_SETUP_ROOT="$R" GPU_SKIP_ENGINE=1 GPU_IMAGE_MODELS="$tmp/nowhere" "$gl" >/dev/null 2>&1 \
    && fail "a models folder that is not there was taken"
DOUGLAS_SETUP_ROOT="$R" GPU_SKIP_ENGINE=1 GPU_IMAGE_MODELS="$models" GPU_IMAGE_SD_SERVER="$tmp/not-built" "$gl" >/dev/null 2>&1 \
    && fail "an image server that is not there was taken"
# No number given, no number written; and engines the owner had named are added to, not replaced.
P="$tmp/ws-pictures"
DOUGLAS_SETUP_ROOT="$P" GPU_SKIP_ENGINE=1 "$gl" >/dev/null
echo "GPU_ENGINES=transcribe other" >> "$P/opt/douglas-gpu/gpu.env"
DOUGLAS_SETUP_ROOT="$P" GPU_SKIP_ENGINE=1 GPU_IMAGE_MODELS="$models" GPU_IMAGE_SD_SERVER="$tmp/sd-server-built" "$gl" >/dev/null
grep -q '^GPU_ENGINE_IMAGE_NEEDS_MIB' "$P/opt/douglas-gpu/gpu.env" && fail "the installer set a threshold nobody gave it"
grep -qx 'GPU_ENGINES=transcribe other image' "$P/opt/douglas-gpu/gpu.env" || fail "the owner's engines were not kept when image was added"

# The installed worker, from its own gpu.env, offers pictures and makes one
# (with the engine's stand-in: there is no card and no model here).
python3 - "$opt" "$given" <<'PY' || fail "the installed worker did not offer and make a picture"
import base64, json, os, socket, subprocess, sys, time, urllib.request
opt, token = sys.argv[1], sys.argv[2]
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
env = {k: v for k, v in os.environ.items() if not k.startswith("GPU_")}
env.update(GPU_BIND="127.0.0.1", GPU_PORT=str(port), GPU_CARD="none", GPU_TRANSCRIBE_BACKEND="fake",
           GPU_TRANSCRIBE_DEVICE="cpu", GPU_TRANSCRIBE_PYTHON=sys.executable, GPU_IMAGE_BACKEND="fake",
           GPU_STATE=os.path.join(os.path.dirname(opt), "state.json"))
p = subprocess.Popen([sys.executable, "-I", os.path.join(opt, "douglas-gpu.py")], env=env,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    head = {"Authorization": "Bearer " + token}
    caps = None
    for _ in range(100):
        try:
            caps = json.loads(opener.open(urllib.request.Request(f"http://127.0.0.1:{port}/capabilities", headers=head),
                                          timeout=2).read())
            break
        except OSError:
            time.sleep(0.1)
    assert caps and sorted(caps["kinds"]) == ["draw", "edit", "transcribe"], caps
    assert caps["kinds"]["draw"]["needs_mib"] == 12000, caps
    body = json.dumps({"prompt": "a lighthouse", "image": 0}).encode() + b"\n"
    req = urllib.request.Request(f"http://127.0.0.1:{port}/jobs", data=body, method="POST", headers=dict(
        head, **{"X-Job": "setup-pic", "X-Kind": "draw", "X-Priority": "interactive",
                 "X-Params": json.dumps({"size": "256x256"})}))
    lines = [json.loads(ln) for ln in opener.open(req, timeout=30).read().splitlines()]
    assert lines[0]["t"] == "accepted" and lines[-1]["t"] == "done", lines
    pic = [base64.b64decode(ln["picture"]) for ln in lines if ln["t"] == "segment"]
    assert len(pic) == 1 and pic[0].startswith(b"\x89PNG"), lines
finally:
    p.kill(); p.wait()
PY

# off: stopped and disabled; its settings and its token stay.
run_gl off >/dev/null
[ ! -e "$R/etc/systemd/system/douglas-gpu.service" ] || fail "off left the unit"
[ "$(called 'systemctl disable --now douglas-gpu.service')" -eq 1 ] || fail "off did not stop it"
[ -f "$opt/gpu.env" ] && [ -f "$R/etc/dualboot/gpu.token" ] || fail "off took its settings or its token away"

# A machine with no card, or no driver: installed all the same, and said.
printf '#!/bin/sh\nexit 9\n' > "$bin/nvidia-smi"
out="$(DOUGLAS_SETUP_ROOT="$tmp/nocard" GPU_SKIP_ENGINE=1 "$gl")"
grep -q 'nvidia-smi does not answer' <<<"$out" || fail "a machine with no card was not said to be one"
grep -q '^GPU_MACHINE=' "$tmp/nocard/opt/douglas-gpu/gpu.env" && fail "a machine with no card was named after one"
grep -Eq 'apt-get|ubuntu-drivers install [^)]' "$calls" && fail "the installer reached for a driver by itself"

if [ "$(id -u)" -ne 0 ]; then
    "$gl" >/dev/null 2>&1 && fail "it ran without being root"
    "$cs" >/dev/null 2>&1 && fail "compute-setup ran without being root"
fi

# The unit: it runs what was installed where it was installed, as its own
# user, and can see the card's devices.
unit="$repo_dir/gpu/douglas-gpu.service"
grep -qx 'ExecStart=/usr/bin/python3 -I /opt/douglas-gpu/douglas-gpu.py' "$unit" || fail "the unit does not run the worker"
grep -qx 'User=douglas-gpu' "$unit" || fail "the unit does not run as the worker's own user"
grep -qx 'ReadWritePaths=/var/lib/douglas-gpu' "$unit" || fail "the unit may write somewhere else"
grep -q '^PrivateDevices=yes' "$unit" && fail "the unit hides the card's devices from the worker"
grep -qx 'WantedBy=multi-user.target' "$unit" || fail "the unit waits for someone to sign in"

# ═══ douglas-compute, on Douglas ═════════════════════════════════════════
: > "$calls"; : > "$known"
D="$tmp/douglas"
run_cs() { DOUGLAS_SETUP_ROOT="$D" COMPUTE_WHISPER_PYTHON="$bin/whisper-python" COMPUTE_NO_MODEL=1 "$cs" "$@"; }
out="$(run_cs 2>&1)" && fail "it ran on a machine Douglas is not set up on"
grep -q 'provision.sh' <<<"$out" || fail "it did not say what sets a machine up: $out"
echo "passwd douglas" >> "$known"
mkdir -p "$D/etc/douglas"
printf 'AGENT_TOKEN=not-a-real-token\n' > "$D/etc/douglas/agent.env"
out="$(run_cs)"
o="$D/opt/douglas"
cmp -s "$repo_dir/douglas/douglas-compute.py" "$o/douglas-compute.py" || fail "douglas-compute.py was not installed"
cmp -s "$repo_dir/douglas/douglas_compute.py" "$o/douglas_compute.py" || fail "douglas_compute.py was not installed"
# The engine here is the worker's own: one program for the card and for Douglas.
cmp -s "$repo_dir/gpu/douglas_engine.py" "$o/douglas_engine.py" || fail "the engine host is not the worker's"
cmp -s "$repo_dir/gpu/engines/transcribe.py" "$o/engines/transcribe.py" || fail "the engine is not the worker's"
for u in douglas-compute.service douglas-compute-consumer.socket douglas-compute-owner.socket; do
    cmp -s "$repo_dir/douglas/$u" "$D/etc/systemd/system/$u" || fail "$u was not installed"
done
e="$D/etc/douglas/compute.env"
[ "$(stat -c %a "$e")" = 640 ] || fail "compute.env can be read by everyone"
grep -qx 'COMPUTE_GPU_TOKEN=' "$e" || fail "compute.env was given a token nobody gave it"
grep -qx 'COMPUTE_CPU=1' "$e" || fail "the engine here is not switched on: $(grep COMPUTE_CPU= "$e")"
grep -qx "COMPUTE_CPU_PYTHON=$bin/whisper-python" "$e" || fail "the engine here is not given its Python"
grep -q 'No worker token is set' <<<"$out" || fail "it did not say that the card is not used yet"
grep -q 'not-a-real-token' <<<"$out" && fail "a token was printed"
[ "$(stat -c %a "$D/var/lib/douglas-compute")" = 700 ] || fail "the ledger's folder can be read by others"
[ "$(called 'groupadd --system douglas-compute-')" -eq 2 ] || fail "the two groups were not made"
[ "$(called 'useradd .*douglas-compute')" -eq 1 ] || fail "the service's user was not made"
# douglas-agent is given the owner's door and no other; nobody is given the door for work.
drop="$D/etc/systemd/system/douglas-agent.service.d/compute.conf"
grep -qx 'SupplementaryGroups=douglas-compute-owner' "$drop" || fail "douglas-agent was not given the owner's group"
grep -rq 'douglas-compute-consumer' "$D/etc/systemd/system"/*.d 2>/dev/null && fail "somebody was given the door for work"
[ "$(grep -c '^COMPUTE_OWNER_SOCKET=/run/douglas-compute/owner.sock$' "$D/etc/douglas/agent.env")" -eq 1 ] \
    || fail "douglas-agent was not told where the owner's door is"

# A second run: nothing twice, and the owner's settings kept.
echo "passwd douglas-compute" >> "$known"
printf 'group douglas-compute-consumer\ngroup douglas-compute-owner\n' >> "$known"
sed -i 's/^COMPUTE_GPU_TOKEN=$/COMPUTE_GPU_TOKEN=the-owner-put-this-here/' "$e"
out="$(run_cs)"
grep -qx 'COMPUTE_GPU_TOKEN=the-owner-put-this-here' "$e" || fail "a second run wrote over the token the owner set"
grep -q 'the-owner-put-this-here' <<<"$out" && fail "the token was printed"
grep -q 'No worker token is set' <<<"$out" && fail "it said no token is set when one is"
[ "$(grep -c '^COMPUTE_OWNER_SOCKET=' "$D/etc/douglas/agent.env")" -eq 1 ] || fail "a second run told douglas-agent twice"
[ "$(called 'useradd .*douglas-compute')" -eq 1 ] || fail "a second run made the user again"
[ "$(called 'groupadd')" -eq 2 ] || fail "a second run made the groups again"

# What was installed is whole: asked what it would run with, from where it
# was put, its engine starts.
python3 - "$o" "$tmp" <<'PY' || fail "the installed douglas-compute could not start its engine"
import json, os, subprocess, sys
o, tmp = sys.argv[1], sys.argv[2]
env = {k: v for k, v in os.environ.items() if not k.startswith("COMPUTE_")}
env.update(COMPUTE_DIR=os.path.join(tmp, "ledger"), COMPUTE_TAILSCALE="none", COMPUTE_CPU_BACKEND="fake",
           COMPUTE_CPU_PYTHON=sys.executable)
out = subprocess.run([sys.executable, "-I", os.path.join(o, "douglas-compute.py"), "check"], env=env,
                     capture_output=True, text=True, timeout=60)
got = json.loads(out.stdout)
assert got["engine_here"]["starts"] is True, got
assert got["engine_here"]["argv"][1] == os.path.join(o, "engines", "transcribe.py"), got
PY

# No Python with faster-whisper: no engine here, and that is said.
out="$(DOUGLAS_SETUP_ROOT="$tmp/plain" COMPUTE_WHISPER_PYTHON="$tmp/nothing" "$cs")"
grep -q 'there is no engine here' <<<"$out" || fail "a machine with no engine was not said to have none"
grep -qx 'COMPUTE_CPU=0' "$tmp/plain/etc/douglas/compute.env" || fail "the engine here was switched on with nothing to run"
grep -q 'runuser' "$calls" && fail "a model was fetched when told not to, or with nothing to fetch it"

# off: stopped, and douglas-agent no longer sent to a door that is shut.
run_cs off >/dev/null
[ ! -e "$drop" ] || fail "off left douglas-agent its group"
grep -q '^COMPUTE_OWNER_SOCKET=' "$D/etc/douglas/agent.env" && fail "off left douglas-agent the door's address"
grep -q 'AGENT_TOKEN=not-a-real-token' "$D/etc/douglas/agent.env" || fail "off took something else out of agent.env"
[ -d "$D/var/lib/douglas-compute" ] || fail "off took the ledger away"
grep -q 'systemctl disable --now douglas-compute-consumer.socket douglas-compute-owner.socket douglas-compute.service' "$calls" \
    || fail "off did not stop it"

# The units: the doors are the two the service answers at, each with its own group.
u="$repo_dir/douglas"
grep -qx 'ExecStart=/usr/bin/python3 -I /opt/douglas/douglas-compute.py serve' "$u/douglas-compute.service" \
    || fail "the unit does not run the service"
grep -qx 'EnvironmentFile=-/etc/douglas/compute.env' "$u/douglas-compute.service" || fail "the unit does not read compute.env"
grep -qx 'ReadWritePaths=/var/lib/douglas-compute' "$u/douglas-compute.service" || fail "the unit may write somewhere else"
for door in consumer owner; do
    s="$u/douglas-compute-$door.socket"
    grep -qx "ListenStream=/run/douglas-compute/$door.sock" "$s" || fail "the $door door is somewhere else"
    grep -qx "FileDescriptorName=$door" "$s" || fail "the service would not know the $door door"
    grep -qx "SocketGroup=douglas-compute-$door" "$s" || fail "the $door door has the wrong group"
    grep -qx 'SocketMode=0660' "$s" || fail "the $door door is open to everyone"
done
if command -v systemd-analyze >/dev/null 2>&1; then
    for f in "$repo_dir/gpu/douglas-gpu.service" "$u/douglas-compute.service" "$u/douglas-compute-consumer.socket" \
             "$u/douglas-compute-owner.socket"; do
        said="$(systemd-analyze verify --man=no "$f" 2>&1 || true)"
        grep -Eq 'Unknown (key|section|lvalue)|Failed to parse|Invalid (section|argument)|Missing' <<<"$said" \
            && fail "systemd does not read $(basename "$f"): $said"
    done
fi

# ═══ pictures on the card, on Douglas ════════════════════════════════════
: > "$calls"; : > "$known"
V="$tmp/pictures"
run_ps() { DOUGLAS_SETUP_ROOT="$V" "$ps" "$@"; }
mkdir -p "$V/etc/douglas"
vd="$V/etc/systemd/system/douglas-voice.service.d/pictures.conf"
out="$(run_ps 2>&1)" && fail "pictures-setup ran on a machine with no voice.env"
printf 'VOICE_PTT_TOKEN=not-a-real-token\n' > "$V/etc/douglas/voice.env"
out="$(run_ps 2>&1)" && fail "pictures-setup ran where douglas-compute is not installed"
grep -q 'compute-setup.sh' <<<"$out" || fail "it did not say what installs douglas-compute: $out"
echo "group douglas-compute-consumer" >> "$known"
out="$(run_ps 2>&1)" && fail "pictures-setup ran for a Douglas with no image model of his own"
[ ! -e "$vd" ] || fail "a refusal left the pipeline with the door for work"
printf 'IMAGE_URL=http://127.0.0.1:8083\n' >> "$V/etc/douglas/voice.env"
out="$(run_ps)"
grep -qx 'SupplementaryGroups=douglas-compute-consumer' "$vd" || fail "the pipeline was not given the door for work"
[ "$(grep -c '^SupplementaryGroups=' "$vd")" -eq 1 ] || fail "the pipeline was given more than the one group"
grep -qx 'IMAGE_CARD=/run/douglas-compute/consumer.sock' "$V/etc/douglas/voice.env" || fail "voice.env does not name the door"
grep -qx 'VOICE_PTT_TOKEN=not-a-real-token' "$V/etc/douglas/voice.env" || fail "voice.env lost a line of the owner's"
[ "$(called 'systemctl try-restart douglas-voice')" -eq 1 ] || fail "the pipeline was not restarted"
[ "$(called 'systemctl daemon-reload')" -eq 1 ] || fail "systemd was not told of the drop-in"
grep -q 'no token for the worker yet' <<<"$out" || fail "it did not say that the card is not used until the token is there: $out"
# The owner's chat is a second program that draws: with no image model of its own it is left alone.
ad="$V/etc/systemd/system/douglas-agent.service.d"
[ ! -e "$ad/pictures.conf" ] || fail "a chat that cannot draw was given the door for work"
[ "$(called 'systemctl try-restart douglas-agent')" -eq 0 ] || fail "a chat that was not touched was restarted"
grep -q 'not-a-real-token' <<<"$out" && fail "it printed a secret from voice.env"
# The program reads what the installer writes.
grep -q 'E("IMAGE_CARD"' "$repo_dir/douglas/douglas-voice.py" || fail "the pipeline does not read IMAGE_CARD"
# Again: nothing twice; the owner's own line is kept; and with a token, nothing is said of one.
sed -i 's|^IMAGE_CARD=.*|IMAGE_CARD=/somewhere/else.sock|' "$V/etc/douglas/voice.env"
printf 'COMPUTE_GPU_TOKEN=a-worker-token-0123456789\n' > "$V/etc/douglas/compute.env"
out="$(run_ps)"
[ "$(grep -c '^IMAGE_CARD=' "$V/etc/douglas/voice.env")" -eq 1 ] || fail "a second run wrote the line again"
grep -qx 'IMAGE_CARD=/somewhere/else.sock' "$V/etc/douglas/voice.env" || fail "a second run wrote over the owner's line"
grep -Eq 'token|a-worker-token' <<<"$out" && fail "with a token set it still spoke of one, or printed it: $out"
# With an image model of its own, the chat gets the same group and the same door, in a drop-in of its own
# beside the ones it has. (Without it, a picture asked for on the phone was made on Douglas: 2026-12-17.)
mkdir -p "$ad"; printf '[Service]\nEnvironment=KEPT=1\n' > "$ad/memory.conf"
printf 'IMAGE_URL=http://127.0.0.1:8083\n' > "$V/etc/douglas/owner-capabilities.env"
: > "$calls"
out="$(run_ps)"
grep -qx 'SupplementaryGroups=douglas-compute-consumer' "$ad/pictures.conf" || fail "the owner's chat was not given the door for work"
grep -qx 'Environment=IMAGE_CARD=/run/douglas-compute/consumer.sock' "$ad/pictures.conf" || fail "the owner's chat is not told where the door is"
[ "$(grep -c '^SupplementaryGroups=' "$ad/pictures.conf")" -eq 1 ] || fail "the owner's chat was given more than the one group"
[ "$(called 'systemctl try-restart douglas-agent')" -eq 1 ] || fail "the owner's chat was not restarted"
grep -q 'douglas-agent' <<<"$out" || fail "it did not say that the owner's chat was given the door: $out"
grep -q 'def card_picture' "$repo_dir/douglas/douglas-voice.py" || fail "the pipeline the chat runs has no way to the card"
# A line of the owner's own in the chat's settings is the one that counts: none is written beside it.
printf 'IMAGE_CARD=/somewhere/else.sock\n' >> "$V/etc/douglas/owner-capabilities.env"
run_ps >/dev/null
grep -q '^Environment=IMAGE_CARD=' "$ad/pictures.conf" && fail "a second door was written beside the owner's own line"
grep -qx 'SupplementaryGroups=douglas-compute-consumer' "$ad/pictures.conf" || fail "the group went with the line"
# off: all of it gone, and nothing else.
: > "$calls"
run_ps off >/dev/null
[ ! -e "$ad/pictures.conf" ] || fail "off left the chat's drop-in"
grep -qx 'Environment=KEPT=1' "$ad/memory.conf" || fail "off took one of the chat's other drop-ins"
[ "$(called 'systemctl try-restart douglas-agent')" -eq 1 ] || fail "off did not restart the chat it had changed"
grep -qx 'IMAGE_URL=http://127.0.0.1:8083' "$V/etc/douglas/owner-capabilities.env" || fail "off changed the chat's settings file"
[ ! -e "$vd" ] && [ ! -d "$(dirname "$vd")" ] || fail "off left the drop-in"
grep -q 'IMAGE_CARD\|for pictures' "$V/etc/douglas/voice.env" && fail "off left the line in voice.env"
grep -qx 'IMAGE_URL=http://127.0.0.1:8083' "$V/etc/douglas/voice.env" || fail "off took his own image model away"
run_ps sideways >/dev/null 2>&1 && fail "pictures-setup took an argument it does not know"
if [ "$(id -u)" -ne 0 ]; then
    "$ps" >/dev/null 2>&1 && fail "pictures-setup ran without being root"
fi

# ═══ every setting an installer writes is one the program reads ══════════
python3 - "$repo_dir" <<'PY' || fail "an installer writes a setting its program does not read"
import pathlib, re, sys
root = pathlib.Path(sys.argv[1])
worker = (root / "gpu/douglas-gpu.py").read_text()
compute = (root / "douglas/douglas-compute.py").read_text()
bad = []


def keys(text, prefix, start, end):
    """The settings in the part of an installer that writes the settings file."""
    block = text[text.index(start):]
    return set(re.findall(rf"\b({prefix}_[A-Z_]+)=", block[:block.index(end)]))


def reads(src, key):
    if f'"{key}"' in src:
        return True
    # GPU_ENGINE_<NAME>_NEEDS_MIB and its like are made from the engine's name.
    m = re.fullmatch(r"GPU_ENGINE_[A-Z]+_(CMD|KINDS|NEEDS_MIB|NEEDS_RAM_MIB|APART|IDLE_S)", key)
    return bool(m) and f"GPU_ENGINE_{{key}}_{m.group(1)}" in src


linux = keys((root / "gpu/setup-linux.sh").read_text(), "GPU", '<<CONF', "\nCONF\n")
windows = keys((root / "gpu/setup-windows.ps1").read_text(), "GPU", "$lines = @(", "Set-Content $envFile $lines")
assert len(linux) > 15 and len(windows) > 15, (linux, windows)
for k in sorted(linux | windows):
    if not reads(worker, k):
        bad.append(f"the worker does not read {k}")
# Both systems are given the same settings: it is one worker.
if linux != windows:
    bad.append(f"the two installers differ: {sorted(linux ^ windows)}")
# The lines for pictures, written under Linux where it is given the models.
pictures = keys((root / "gpu/setup-linux.sh").read_text(), "GPU", '<<PICTURES', "\nPICTURES\n")
assert len(pictures) >= 8, pictures
for k in sorted(pictures):
    if not reads(worker, k):
        bad.append(f"the worker does not read {k}")
# And under Windows: the same lines, and the same image server.
ps1 = (root / "gpu/setup-windows.ps1").read_text()
wpictures = keys(ps1, "GPU", "$picLines = @(", "Set-Content $envFile (@($cur) + $picLines)")
if wpictures != pictures:
    bad.append(f"the two installers' lines for pictures differ: {sorted(wpictures ^ pictures)}")
ref = re.search(r'^SD_REF="\$\{SD_REF:-([^}]+)\}"', (root / "gpu/setup-linux.sh").read_text(), re.M).group(1)
if f"/releases/download/{ref}'" not in ps1:
    bad.append(f"Windows is not given the image server Linux builds ({ref})")
if ref.rsplit("-", 1)[-1] not in "".join(re.findall(r"Name = '(sd-[^']+)'", ps1)):
    bad.append("the archive Windows fetches is not of that commit")
if len(re.findall(r"Sha = '[0-9a-f]{64}'", ps1)) != 2:
    bad.append("each archive Windows fetches has its SHA-256 beside it")
# A token file that was put there by somebody else is anybody's to read until
# what it came with is taken away: /inheritance:r and /grant:r leave it.
if not re.search(r"icacls \$tokenFile /reset[^\n]*\n& icacls \$tokenFile /inheritance:r", ps1):
    bad.append("the token's file keeps the permissions it came with")
if "New-Item -Path $hide -Force | Out-Null" in ps1 and "if (-not (Test-Path $hide))" not in ps1:
    bad.append("the list of accounts hidden at sign-in would be emptied")
if 'Copy-Item "$here\\engines\\image.py"' not in ps1:
    bad.append("the Windows installer does not install the image engine")
# The studio (cards from a photograph): the same lines under both systems,
# each one read by the worker, and under Windows nothing fetched for it.
studio = keys((root / "gpu/studio-setup.sh").read_text(), "GPU", "\nlines=(\n", "\n)\n")
wstudio = keys(ps1, "GPU", "$studioLines = @(", "$add = @()")
assert len(studio) >= 6, studio
if wstudio != studio:
    bad.append(f"the two installers' lines for the studio differ: {sorted(wstudio ^ studio)}")
for k in sorted(studio):
    if not reads(worker, k):
        bad.append(f"the worker does not read {k}")
if 'Copy-Item "$here\\engines\\outline.py"' not in ps1:
    bad.append("the Windows installer does not install the outline engine")
part = ps1[ps1.index("# -- the studio --"):ps1.index("# -- its settings, written once")]
if "--no-index" not in part or "--require-hashes" not in part:
    bad.append("the outliner's packages are not taken from the folder alone, each checked against its SHA-256")
if re.search(r"Invoke-WebRequest|https?://", part):
    bad.append("the studio's part of the Windows installer fetches something")
# Python given a line with a double quote in it: PowerShell 5.1 drops the quote.
for line in re.findall(r"-c '([^'\n]*)'", ps1):
    if '"' in line:
        bad.append(f"PowerShell 5.1 would drop the double quotes in: {line[:60]}")
for k in sorted(keys((root / "douglas/compute-setup.sh").read_text(), "COMPUTE", '<<CONF', "\nCONF\n")):
    if f'"{k}"' not in compute:
        bad.append(f"douglas-compute does not read {k}")
for b in bad:
    print("  - " + b, file=sys.stderr)
sys.exit(1 if bad else 0)
PY

# ═══ the Windows installer, as far as it can be read from here ═══════════
# It has not been run, or even parsed: there is no PowerShell on this side.
grep -Eqi 'AutoAdminLogon|DefaultPassword|netplwiz' "$gw" && fail "the Windows installer sets up automatic sign-in"
grep -q 'New-ScheduledTaskTrigger -AtStartup' "$gw" || fail "the worker's task does not start with Windows"
grep -q 'AtLogOn' "$gw" && fail "the worker's task waits for someone to sign in"
grep -Eq "Register-ScheduledTask .*|-User \\\$account -Password" "$gw" || fail "the task is not registered"
grep -q -- '-User $account -Password $plain' "$gw" || fail "the task does not run as the worker's own account"
grep -Eq "UserId 'SYSTEM'|-User 'SYSTEM'|NT AUTHORITY" "$gw" && fail "the worker would run as SYSTEM"
grep -q -- "-RemoteAddress '100.64.0.0/10', 'fd7a:115c:a1e0::/48'" "$gw" || fail "the firewall rule lets in more than the tailnet"
grep -q 'ExecutionTimeLimit (\[TimeSpan\]::Zero)' "$gw" || fail "the task would be stopped after three days"
for f in 'douglas-gpu.py' 'douglas_engine.py' 'engines\\transcribe.py'; do
    grep -q "Copy-Item \"\$here\\\\$f\"" "$gw" || fail "the Windows installer does not install $f"
done
grep -Eqi 'douglas-avatar\.py|start-at-login|Start-Process' "$gw" && fail "the Windows installer starts his face"
# (Say prints a line and keeps it for the report: it runs nothing.)
grep -E 'tailscale (up|set|login)' "$gw" | grep -Evq "Write-Host|^ *Say '" && fail "it changes Tailscale's settings"
grep -q 'engines\\image.py' "$gw" || fail "the Windows installer does not install engines\\image.py"
bash "$repo_dir/tests/test_ps1_encoding.sh" >/dev/null || fail "a PowerShell file is not ASCII"

echo "the GPU worker's, douglas-compute's and the pictures' installers: ok (the Windows one read, not run)"
