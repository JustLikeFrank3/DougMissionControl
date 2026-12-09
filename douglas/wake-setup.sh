#!/usr/bin/env bash
# douglas/wake-setup.sh - install the wake word on Douglas: a detector of
# its own (douglas-wake) that answers on loopback, and the switch in his
# voice pipeline's settings that has the house's microphone sent to it
# while nothing else has that microphone.
#
# Run ON DOUGLAS, from a checkout:   sudo ./douglas/wake-setup.sh
#                                    sudo ./douglas/wake-setup.sh off
#
# What it leaves behind:
#   user     douglas-wake (the service; it owns nothing and can write nowhere)
#   code     /opt/douglas/douglas-wake.py
#   engine   /opt/douglas-wake/venv: openWakeWord 0.6.0 on onnxruntime, and
#            the three models the stock word needs, fetched from
#            openWakeWord's own release on github.com and taken only if each
#            is, byte for byte, the file this checkout was tried with
#   unit     douglas-wake.service
#   config   /etc/douglas/wake.env (written only if missing)
#   and      WAKE=1 in /etc/douglas/voice.env, where there is no WAKE= line
#            already: one that is there is the owner's, and is left
#
# The word is a stock one, "hey jarvis": openWakeWord ships no "hey
# douglas", and a model for it has to be made (see docs/voice/secretary-wake-plan.md).
# A model of your own goes in wake.env as a path.
#
# What the wake word changes: nothing about where sound goes. DougVoice
# sends the house's microphone to Douglas already, and his voice pipeline
# drops it unless a button is held. With this, the pipeline also passes it
# to the detector, on this machine, while he is doing nothing else; when
# the word is heard he listens, as if the button were held, until whoever
# spoke stops. No sound is kept, by either program. Muted, or while a
# meeting is being recorded, nothing is sent to the detector at all.
#
# It restarts his voice pipeline only when that switch has just changed.
# Idempotent. `off` stops and disables the detector and takes the switch
# back out; the engine stays where it is.
#
#   WAKE_SKIP_ENGINE=1   the Python, the packages and the models are left
#                        as they are (for the tests, and for a second run
#                        with no network)
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# For the tests: everything is put under this folder, and nobody need be root.
R="${DOUGLAS_SETUP_ROOT:-}"
[ -n "$R" ] || [ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }
sysd="$R/etc/systemd/system"
env="$R/etc/douglas/wake.env"
voice="$R/etc/douglas/voice.env"
opt="$R/opt/douglas"
venv="$R/opt/douglas-wake/venv"
py="$venv/bin/python"
# Where the models come from, and what each has to be. These are the files
# of openWakeWord's release v0.5.1 that this was tried with: one that is
# anything else is not installed.
from="${WAKE_FETCH_FROM:-https://github.com/dscripka/openWakeWord/releases/download/v0.5.1}"
models="melspectrogram.onnx ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f
embedding_model.onnx 70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f
hey_jarvis_v0.1.onnx 94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb"

sum_of() { sha256sum "$1" 2>/dev/null | cut -d' ' -f1; }
# A value from a systemd EnvironmentFile, without sourcing it as shell.
envval() { sed -n "s/^$2=//p" "$1" 2>/dev/null | tail -n1 | sed 's/^"\(.*\)"$/\1/'; }

# The switch in his voice pipeline's settings. Ours is the one under our own
# line; any other WAKE= is the owner's and is not touched, on or off.
switch_on() {
    [ -f "$voice" ] || return 1
    grep -q '^WAKE=' "$voice" && return 1
    printf '\n# douglas-wake: the wake word is listened for (wake-setup.sh wrote this; wake-setup.sh off takes it out).\nWAKE=1\n' >> "$voice"
}
switch_off() {
    [ -f "$voice" ] && grep -q '^# douglas-wake:' "$voice" || return 1
    sed -i '/^# douglas-wake:/{N;/\nWAKE=/d}' "$voice"
}

if [ "${1:-on}" = off ]; then
    systemctl disable --now douglas-wake.service 2>/dev/null || true
    if switch_off; then
        systemctl try-restart douglas-voice 2>/dev/null || true
        echo "The wake word is off: the detector is stopped, and his voice pipeline no longer sends it anything."
    elif [ -f "$voice" ] && grep -Eq '^WAKE=(1|true|yes|on)[[:space:]]*$' "$voice"; then
        echo "The detector is stopped. /etc/douglas/voice.env still has a WAKE= line of your own that switches"
        echo "the wake word on: his voice pipeline will say the detector is not answering until that is 0."
    else
        echo "The wake word is off: the detector is stopped."
    fi
    echo "Its engine is still in /opt/douglas-wake."
    exit 0
fi
[ "${1:-on}" = on ] || { echo "usage: $0 [off]"; exit 1; }

getent passwd douglas >/dev/null || { echo "there is no douglas user yet: run provision.sh first"; exit 1; }
[ -f "$opt/douglas_audio.py" ] || {
    echo "His voice pipeline here is older than the wake word (there is no $opt/douglas_audio.py):"
    echo "sudo ./douglas/update.sh first, then this."
    exit 1
}

getent passwd douglas-wake >/dev/null \
    || useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin douglas-wake

install -d -m 755 "$opt" "$R/etc/douglas" "$sysd"
install -m 755 "$here/douglas-wake.py" "$opt/douglas-wake.py"

if [ "${WAKE_SKIP_ENGINE:-0}" != 1 ]; then
    [ -x "$py" ] || python3 -m venv "$venv" \
        || { echo "a Python environment could not be made (apt install python3-venv)"; exit 1; }
    # openWakeWord asks for tflite-runtime, which there is no build of for
    # this Python and which is not used here (the models are run by
    # onnxruntime): so what it needs is named, and it is installed alone.
    "$venv/bin/pip" install -q --upgrade 'onnxruntime>=1.17,<2' numpy 'scipy<2' 'scikit-learn<2' 'tqdm<5' 'requests<3' \
        && "$venv/bin/pip" install -q --no-deps 'openwakeword==0.6.0' \
        || { echo "openWakeWord could not be installed: nothing was switched on"; exit 1; }
    dir="$("$py" -I -c 'import os, openwakeword
print(os.path.join(os.path.dirname(openwakeword.__file__), "resources", "models"))')" \
        || { echo "openWakeWord is installed and does not load: nothing was switched on"; exit 1; }
    install -d -m 755 "$dir"
    while read -r name want; do
        [ "$(sum_of "$dir/$name")" = "$want" ] && continue
        echo "fetching $name"
        got="$dir/.$name.part"
        curl -fsSL --max-time 300 -o "$got" "$from/$name" \
            || { unlink "$got" 2>/dev/null || true; echo "$name could not be fetched from $from: nothing was switched on"; exit 1; }
        if [ "$(sum_of "$got")" != "$want" ]; then
            unlink "$got"
            echo "$name, as fetched from $from, is not the file this was tried with: it was not"
            echo "installed, and nothing was switched on."
            exit 1
        fi
        chmod 644 "$got"
        mv -f "$got" "$dir/$name"
    done <<<"$models"
fi

if [ ! -f "$env" ]; then
    cat > "$env" <<'CONF'
# douglas-wake: the wake word's detector. It answers on this machine only,
# is sent the house's microphone by his voice pipeline while nothing else
# has it, and keeps no sound.
# Restart after editing:  sudo systemctl restart douglas-wake
#
# The word: a name openWakeWord ships, or the path of a model of your own
# (an .onnx file this service's user can read). "hey jarvis" is a stock
# word standing in: there is no "hey douglas" until a model is made for it.
# A name changed here is changed in /etc/douglas/voice.env as well (WAKE_WORD),
# and a word other than hey_jarvis needs its model put where openWakeWord
# looks, which this installer does only for that one.
#WAKE_WORD=hey_jarvis
# How sure it has to be, 0 to 1. Higher: woken less by what was not the
# word, and missing it more. Try yours before changing it:
#   sudo -u douglas-wake /opt/douglas-wake/venv/bin/python -I /opt/douglas/douglas-wake.py score one.wav two.wav
#WAKE_THRESHOLD=0.5
# After the word is heard, it is not heard again for this many seconds.
#WAKE_REFRACTORY_S=2
# Where it answers. Loopback, always; a port changed here is changed in
# voice.env as well (WAKE_PORT).
#WAKE_PORT=10400
CONF
fi
chmod 644 "$env"

install -m 644 "$here/douglas-wake.service" "$sysd/douglas-wake.service"

# Before anything is switched on: the detector, as installed, can be made
# ready, and hears nothing in silence.
if [ "${WAKE_SKIP_ENGINE:-0}" != 1 ] || [ -x "$py" ]; then
    as=(WAKE_WORD="$(envval "$env" WAKE_WORD)" WAKE_BACKEND="$(envval "$env" WAKE_BACKEND)")
    [ -n "${as[0]#*=}" ] || as[0]="WAKE_WORD=hey_jarvis"
    [ -n "${as[1]#*=}" ] || as[1]="WAKE_BACKEND=openwakeword"
    ready="$(env "${as[@]}" "$py" -I "$opt/douglas-wake.py" check 2>&1)" \
        || { echo "The detector does not start: $ready"; echo "Nothing was switched on."; exit 1; }
    echo "The detector is $ready"
fi

systemctl daemon-reload
systemctl enable douglas-wake.service >/dev/null 2>&1
systemctl restart douglas-wake.service

switched=0
if switch_on; then
    switched=1
    # Only when the switch has just changed: restarting him ends whatever he was saying.
    systemctl try-restart douglas-voice 2>/dev/null || true
fi

if [ -z "$R" ]; then
    sleep 2
    systemctl is-active --quiet douglas-wake || { echo "douglas-wake is not running - journalctl -u douglas-wake"; exit 1; }
fi
echo
if [ "$switched" = 1 ] || { [ -f "$voice" ] && grep -Eq '^WAKE=(1|true|yes|on)[[:space:]]*$' "$voice"; }; then
    echo "The wake word is on. Say \"hey jarvis\" where DougVoice can hear it: he listens until you stop."
    echo "Every screen says where the microphone stands, and MEETINGS has its mute."
elif [ ! -f "$voice" ]; then
    echo "The detector is installed. There is no /etc/douglas/voice.env here, so nothing sends it sound."
else
    echo "The detector is installed, and /etc/douglas/voice.env has a WAKE= line of your own that leaves the"
    echo "wake word off: WAKE=1 there, then  sudo systemctl restart douglas-voice"
fi
echo "No sound is kept by it or for it. To try the word with your own voice, and the threshold with it:"
echo "  sudo -u douglas-wake /opt/douglas-wake/venv/bin/python -I /opt/douglas/douglas-wake.py score a-recording.wav"
echo "Off again:  sudo ./douglas/wake-setup.sh off"
