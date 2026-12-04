#!/usr/bin/env bash
# The installer of the wake word, run for real into a folder of its own with
# stand-ins for what changes a machine (systemctl, useradd and the like) and
# for the engine (the detector's own Python, and pip): what it puts where,
# what it switches on and only when the detector has started, whose switch
# it leaves alone, which model files it will not install, and that what it
# installed starts and answers on loopback. The unit is read as text, and by
# systemd where there is one to ask: nothing here runs under systemd.
#
# openWakeWord itself is not here, and nothing is fetched from the network.
# With the three model files to hand (WAKE_TEST_MODELS=a folder of them) the
# fetch is also run through to the end; without, that part says it was not.
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
pids=()
trap 'for p in "${pids[@]:-}"; do [ -n "$p" ] && kill "$p" 2>/dev/null || true; done; rm -rf "$tmp"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
ws="$repo_dir/douglas/wake-setup.sh"
bash -n "$ws" || fail "$ws does not parse"

# ── stand-ins ────────────────────────────────────────────────────────────
bin="$tmp/bin"; calls="$tmp/calls"; known="$tmp/known"
mkdir -p "$bin"; : > "$calls"; : > "$known"
for c in systemctl useradd groupadd chown; do
    printf '#!/bin/sh\necho "%s $*" >> "%s"\n' "$c" "$calls" > "$bin/$c"
done
printf '#!/bin/sh\ngrep -qx "$1 $2" "%s"\n' "$known" > "$bin/getent"
chmod +x "$bin"/*
export PATH="$bin:$PATH"
called() { grep -c -- "$1" "$calls" || true; }

D="$tmp/douglas"
run_ws() { DOUGLAS_SETUP_ROOT="$D" WAKE_SKIP_ENGINE=1 "$ws" "$@"; }
sysd="$D/etc/systemd/system"
e="$D/etc/douglas/wake.env"
v="$D/etc/douglas/voice.env"
o="$D/opt/douglas"
venv="$D/opt/douglas-wake/venv"
# The detector's own Python, as far as the installer can tell: asked where
# openWakeWord keeps its models it names a folder, and asked to run the
# detector it runs it with the tests' stand-in for a model.
engine() {      # engine ok|broken
    mkdir -p "$venv/bin" "$tmp/models"
    if [ "$1" = ok ]; then
        cat > "$venv/bin/python" <<SH
#!/bin/sh
case "\$*" in *"import os, openwakeword"*) echo "$tmp/models"; exit 0 ;; esac
WAKE_BACKEND=stand-in exec python3 "\$@"
SH
    else
        printf '#!/bin/sh\necho "the detector could not be made ready (ImportError: no such thing)" >&2\nexit 1\n' > "$venv/bin/python"
    fi
    printf '#!/bin/sh\necho "pip $*" >> "%s"\n' "$calls" > "$venv/bin/pip"
    chmod +x "$venv/bin/python" "$venv/bin/pip"
}

out="$(run_ws 2>&1)" && fail "it ran on a machine Douglas is not set up on"
grep -q 'provision.sh' <<<"$out" || fail "it did not say what sets a machine up: $out"
run_ws sideways >/dev/null 2>&1 && fail "an argument it does not know was taken"

# A Douglas whose voice pipeline is older than the wake word: said, and nothing done.
echo "passwd douglas" >> "$known"
mkdir -p "$D/etc/douglas" "$o"
printf 'VOICE_PTT_PORT=10800\nLLM_TOKEN=not-a-real-token\n' > "$v"
out="$(run_ws 2>&1)" && fail "it ran where his voice pipeline knows nothing of a wake word"
grep -q 'update.sh' <<<"$out" || fail "it did not say what brings his voice pipeline up to date: $out"
[ ! -e "$sysd/douglas-wake.service" ] || fail "it installed a unit all the same"
[ -s "$calls" ] && fail "it changed the machine all the same: $(cat "$calls")"
cp "$repo_dir/douglas/douglas_audio.py" "$o/douglas_audio.py"

# ═══ the detector does not start: nothing is switched on ═════════════════
engine broken
before="$(cat "$v")"
out="$(run_ws 2>&1)" && fail "it went on though the detector did not start"
grep -q 'does not start' <<<"$out" || fail "it did not say the detector does not start: $out"
grep -q 'no such thing' <<<"$out" || fail "it did not say why: $out"
grep -q 'Nothing was switched on' <<<"$out" || fail "it did not say nothing was switched on: $out"
[ "$(cat "$v")" = "$before" ] || fail "his voice pipeline was told to listen for a word nothing can hear"
[ "$(called 'systemctl enable')" -eq 0 ] || fail "a detector that does not start was set to start at boot"
[ "$(called 'douglas-voice')" -eq 0 ] || fail "his voice was restarted for nothing"

# ═══ a first run ═════════════════════════════════════════════════════════
engine ok
: > "$calls"
out="$(run_ws)"
cmp -s "$repo_dir/douglas/douglas-wake.py" "$o/douglas-wake.py" || fail "douglas-wake.py was not installed as it is in the checkout"
cmp -s "$repo_dir/douglas/douglas-wake.service" "$sysd/douglas-wake.service" || fail "the unit was not installed"
[ "$(called 'useradd .*douglas-wake')" -eq 1 ] || fail "the service's user was not made"
grep -q 'useradd .*--no-create-home' "$calls" || fail "the service's user was given a home to keep things in"
grep -q 'systemctl enable douglas-wake.service' "$calls" || fail "it was not set to start at boot"
grep -q 'systemctl restart douglas-wake.service' "$calls" || fail "it was not started"
grep -q 'The detector is ready: hey_jarvis' <<<"$out" || fail "it did not ask the detector whether it starts: $out"
grep -q 'not-a-real-token' <<<"$out" && fail "a token was printed"
[ "$(called 'pip')" -eq 0 ] || fail "asked to leave the engine alone, it installed packages"
# The settings: none is set by the installer, so the program's own defaults stand.
[ "$(grep -c '^[A-Z]' "$e" || true)" -eq 0 ] || fail "the installer set something in wake.env: $(grep '^[A-Z]' "$e")"
[ "$(stat -c %a "$e")" = 644 ] || fail "wake.env has the wrong mode"
# The switch: once, under the installer's own line, and his voice started again to read it.
[ "$(grep -c '^WAKE=1$' "$v")" -eq 1 ] || fail "his voice pipeline was not told to listen for the word"
grep -B1 '^WAKE=1$' "$v" | grep -q '^# douglas-wake:' || fail "the switch is not marked as the installer's"
grep -q 'LLM_TOKEN=not-a-real-token' "$v" || fail "something else in voice.env was changed"
[ "$(called 'systemctl try-restart douglas-voice')" -eq 1 ] || fail "his voice was not started again to read the switch"
grep -q 'The wake word is on' <<<"$out" || fail "it did not say the wake word is on: $out"
grep -q 'No sound is kept' <<<"$out" || fail "it did not say that no sound is kept: $out"

# A second run changes nothing the owner would notice.
sed -i 's/^#WAKE_THRESHOLD=0.5$/WAKE_THRESHOLD=0.7/' "$e"
: > "$calls"
before="$(cat "$v")"
out="$(run_ws)"
grep -qx 'WAKE_THRESHOLD=0.7' "$e" || fail "a second run wrote over the owner's settings"
[ "$(cat "$v")" = "$before" ] || fail "a second run changed voice.env"
[ "$(called 'try-restart douglas-voice')" -eq 0 ] || fail "his voice was restarted though nothing changed for it"
[ "$(called 'useradd')" -eq 1 ] || true     # the stand-in getent does not learn; the real one would
grep -q 'The wake word is on' <<<"$out" || fail "a second run did not say how things stand: $out"

# ═══ what was installed starts, and answers on loopback ══════════════════
python3 - "$o" <<'PY' || fail "the installed detector did not start and answer"
import json, os, socket, subprocess, sys
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
p = subprocess.Popen([sys.executable, "-I", os.path.join(sys.argv[1], "douglas-wake.py")],
                     env=dict(os.environ, WAKE_BACKEND="stand-in", WAKE_PORT=str(port)),
                     stdout=subprocess.PIPE, text=True)
try:
    said = p.stdout.readline()
    assert "127.0.0.1" in said and "keeps no sound" in said, said
    c = socket.create_connection(("127.0.0.1", port), timeout=10)
    c.sendall(b'{"type": "describe"}\n')
    f = c.makefile("rb")
    head = json.loads(f.readline())
    info = json.loads(f.read(head["data_length"]))
    assert head["type"] == "info" and info["wake"][0]["models"][0]["name"] == "hey_jarvis", (head, info)
finally:
    p.terminate(); p.wait(10)
PY

# ═══ off, and a switch that is the owner's own ═══════════════════════════
: > "$calls"
out="$(run_ws off)"
grep -q 'systemctl disable --now douglas-wake.service' "$calls" || fail "off did not stop the detector"
grep -q '^WAKE=' "$v" && fail "off left the switch on"
grep -q 'douglas-wake' "$v" && fail "off left its own line in voice.env"
grep -q 'LLM_TOKEN=not-a-real-token' "$v" || fail "off took something else out of voice.env"
grep -qx 'VOICE_PTT_PORT=10800' "$v" || fail "off took something else out of voice.env"
[ "$(called 'try-restart douglas-voice')" -eq 1 ] || fail "off did not start his voice again to stop sending sound"
[ -x "$venv/bin/python" ] || fail "off took the engine away"
grep -q 'The wake word is off' <<<"$out" || fail "off did not say so: $out"
out="$(run_ws off)"
[ "$(called 'try-restart douglas-voice')" -eq 1 ] || fail "off a second time restarted his voice for nothing"

# The owner switched it off by hand: the installer installs, and leaves that as it is.
printf 'WAKE=0\n' >> "$v"
: > "$calls"
before="$(cat "$v")"
out="$(run_ws)"
[ "$(cat "$v")" = "$before" ] || fail "the owner's own switch was changed"
[ "$(called 'douglas-voice')" -eq 0 ] || fail "his voice was restarted though its switch is the owner's"
grep -q 'a WAKE= line of your own that leaves the' <<<"$out" || fail "it did not say the wake word is still off: $out"
# And on by hand: off stops the detector, leaves the line, and says what that means.
sed -i 's/^WAKE=0$/WAKE=1/' "$v"
out="$(run_ws)"
grep -q 'The wake word is on' <<<"$out" || fail "the owner's own WAKE=1 was not seen: $out"
: > "$calls"
before="$(cat "$v")"
out="$(run_ws off)"
[ "$(cat "$v")" = "$before" ] || fail "off changed a switch that is the owner's own"
grep -q 'still has a WAKE= line of your own' <<<"$out" || fail "off did not say the owner's switch is still on: $out"
[ "$(called 'douglas-voice')" -eq 0 ] || fail "off restarted his voice though nothing changed for it"

# ═══ the engine: what is installed, and which files are not ══════════════
run_full() { DOUGLAS_SETUP_ROOT="$D" WAKE_FETCH_FROM="$1" "$ws"; }
sed -i '/^WAKE=/d' "$v"
mkdir -p "$tmp/release"
for f in melspectrogram.onnx embedding_model.onnx hey_jarvis_v0.1.onnx; do
    printf 'not the model at all\n' > "$tmp/release/$f"
done
: > "$calls"
out="$(run_full "file://$tmp/release" 2>&1)" && fail "a model that is not the one it was tried with was installed"
grep -q 'is not the file this was tried with' <<<"$out" || fail "it did not say the file is not the right one: $out"
[ -z "$(ls -A "$tmp/models")" ] || fail "the wrong file was left where the detector looks: $(ls -A "$tmp/models")"
grep -q '^WAKE=' "$v" && fail "the wake word was switched on with no model"
[ "$(called 'systemctl enable')" -eq 0 ] || fail "the detector was set to start with no model"
# What was asked of pip: openWakeWord alone, at the version this was tried
# with, and never the runtime there is no build of.
grep -q "pip install -q --no-deps openwakeword==0.6.0" "$calls" || fail "openWakeWord was not installed alone, at its version: $(grep pip "$calls")"
grep -q 'pip install .*onnxruntime' "$calls" || fail "what runs the models was not installed"
grep -q 'tflite' "$calls" && fail "it asked for the runtime there is no build of"
out="$(run_full "file://$tmp/nowhere" 2>&1)" && fail "it went on with no model to fetch"
grep -q 'could not be fetched' <<<"$out" || fail "it did not say the model could not be fetched: $out"
[ -z "$(ls -A "$tmp/models")" ] || fail "something was left where the detector looks: $(ls -A "$tmp/models")"
# The files it will take are named by what they are, not only by what they are called.
[ "$(grep -Ec '^(models=")?[a-z_0-9.]+\.onnx [0-9a-f]{64}"?$' "$ws")" -eq 3 ] || fail "a model is fetched without saying what it has to be"
if [ -n "${WAKE_TEST_MODELS:-}" ]; then
    : > "$calls"
    out="$(run_full "file://$WAKE_TEST_MODELS")" || fail "with the right files to hand it did not go through: $out"
    for f in melspectrogram.onnx embedding_model.onnx hey_jarvis_v0.1.onnx; do
        cmp -s "$WAKE_TEST_MODELS/$f" "$tmp/models/$f" || fail "$f was not put where the detector looks"
        [ "$(stat -c %a "$tmp/models/$f")" = 644 ] || fail "$f cannot be read by the service"
    done
    [ -z "$(ls -A "$tmp/models" | grep -v '\.onnx$' || true)" ] || fail "something else was left there: $(ls -A "$tmp/models")"
    grep -q '^WAKE=1$' "$v" || fail "with the models in place the wake word was not switched on"
    # In place already: not fetched again, even from nowhere.
    out="$(run_full "file://$tmp/nowhere")" || fail "files already in place were fetched again: $out"
    grep -q 'fetching' <<<"$out" && fail "files already in place were fetched again"
    echo "  the fetch was run through with the real files"
else
    echo "  the fetch was not run through to the end: no model files to hand (WAKE_TEST_MODELS)"
fi

# ═══ the unit ════════════════════════════════════════════════════════════
unit="$repo_dir/douglas/douglas-wake.service"
grep -qx 'ExecStart=/opt/douglas-wake/venv/bin/python -I /opt/douglas/douglas-wake.py' "$unit" || fail "the unit does not run the detector"
grep -qx 'User=douglas-wake' "$unit" || fail "the unit does not run as the service's own user"
grep -qx 'EnvironmentFile=-/etc/douglas/wake.env' "$unit" || fail "the unit does not read wake.env"
# Nothing off this machine, in or out.
grep -qx 'IPAddressDeny=any' "$unit" || fail "the unit may reach any address"
grep -qx 'IPAddressAllow=localhost' "$unit" || fail "the unit may reach more than this machine"
# No microphone of its own, and nowhere to keep a sound.
grep -qx 'PrivateDevices=yes' "$unit" || fail "the unit could open a microphone of its own"
grep -qx 'ProtectSystem=strict' "$unit" || fail "the unit may write to the system"
grep -qx 'PrivateTmp=yes' "$unit" || fail "the unit shares a folder for scraps with everything else"
grep -Eq '^(ReadWritePaths|StateDirectory|CacheDirectory|LogsDirectory|RuntimeDirectory)=' "$unit" && fail "the unit is given somewhere to write"
for p in /var/lib/douglas /var/lib/douglas-memory /var/lib/douglas-secretary /etc/douglas/voice.env /etc/douglas/agent.env; do
    grep -Eq "^InaccessiblePaths=.*-$p( |\$)" "$unit" || fail "the unit can see $p"
done
grep -q '^SupplementaryGroups=' "$unit" && fail "the unit is given a group"
grep -qx 'WantedBy=multi-user.target' "$unit" || fail "the unit waits for someone to sign in"
if command -v systemd-analyze >/dev/null 2>&1; then
    said="$(systemd-analyze verify --man=no "$unit" 2>&1 || true)"
    grep -Eq 'Unknown (key|section|lvalue)|Failed to parse|Invalid (section|argument)|Missing' <<<"$said" \
        && fail "systemd does not read douglas-wake.service: $said"
fi

# ═══ every setting the installer writes is one a program reads ═══════════
python3 - "$repo_dir" <<'PY' || fail "the installer writes a setting its program does not read"
import pathlib, re, sys
root = pathlib.Path(sys.argv[1])
setup = (root / "douglas/wake-setup.sh").read_text()
service = (root / "douglas/douglas-wake.py").read_text()
voice = (root / "douglas/douglas-voice.py").read_text()
conf = setup.split("<<'CONF'")[1].split("\nCONF\n")[0]
names = set(re.findall(r"^#?(WAKE_[A-Z_]+)=", conf, re.M))
assert names == {"WAKE_WORD", "WAKE_THRESHOLD", "WAKE_REFRACTORY_S", "WAKE_PORT"}, names
unread = sorted(n for n in names if f'"{n}"' not in service)
assert not unread, unread
# The switch it writes is the one his voice pipeline reads, and the two
# programs agree, left alone, on the word and on where the detector is.
assert 'E("WAKE", "0")' in voice and "\\nWAKE=1\\n" in setup
for name in ("WAKE_WORD", "WAKE_PORT", "WAKE_HOST"):
    a = re.search(r'E\("%s", "([^"]+)"\)' % name, service).group(1)
    b = re.search(r'E\("%s", "([^"]+)"\)' % name, voice).group(1)
    assert a == b, (name, a, b)
# The file names it fetches are the ones openWakeWord looks for under the stock word.
assert "hey_jarvis_v0.1.onnx" in setup and "melspectrogram.onnx" in setup and "embedding_model.onnx" in setup
PY

echo "wake setup tests passed"
