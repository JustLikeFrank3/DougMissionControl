#!/usr/bin/env bash
# douglas/update.sh — bring Douglas's own programs up to this checkout.
#
# Run ON DOUGLAS, from a checkout, after a `git pull`:
#
#     sudo ./douglas/update.sh
#     sudo FORCE=1 ./douglas/update.sh        # though a job is under way, or he is mid-turn
#     ./douglas/update.sh --settings FILE     # only bring a settings file up to date, and say what changed
#     ./douglas/update.sh --stamp FILE        # only write down which checkout this is (see build_stamp)
#
# For a machine that provision.sh has already set up. provision.sh is the
# whole build: run again it also fetches llama.cpp's newest commit and
# rebuilds it, and upgrades Open WebUI and the speech packages. That is not
# what "I pulled a fix" asks for. This does the small part:
#
#   * the voice pipeline and his voice: douglas-voice.py and douglas-tts.py
#     into /opt/douglas, and douglas-voice's unit; with them
#     douglas_capabilities.py, which keeps the list of what he can do, and
#     douglas_audio.py, which keeps what the house's microphone may be
#     used for at any moment
#   * /opt/douglas/BUILD: which commit this was installed from, and whether
#     the checkout had changes of its own. He reads it, so that he can say
#     what build he is and tell when it changed
#   * the workshop, the agent, his memory, the switches, Retro Lab,
#     douglas-compute, douglas-secretary and the wake word's detector, each
#     by its own installer, and only those that are installed here already
#   * settings in /etc/douglas/voice.env that an older version wrote and a
#     newer one reads differently (see settings_up below): only a value that
#     is still the old default is changed, and each change is said
#   * douglas-voice restarted, once, at the end
#
# It does not touch the model server, Open WebUI, the speech services, the
# eyes or the image server, and it installs nothing that was not here. What
# answers on the network with a token of its own (douglas-mcp, ChatGPT's
# line) is left as it is: their own scripts are the way to change those.
#
# The Pi is a machine of its own: there, `sudo ./pi/setup-deck.sh`.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
step() { printf '\n== %s\n' "$*"; }
warn() { printf '!! %s\n' "$*" >&2; }
# A value from a systemd EnvironmentFile, without sourcing it as shell.
envval() { sed -n "s/^$2=//p" "$1" 2>/dev/null | tail -n1 | sed 's/^"\(.*\)"$/\1/'; }

# Settings an older version wrote that a newer one reads differently. Only a
# value that is still what the older version wrote is changed: one the owner
# set is the owner's. Says each change; says nothing where there is none.
settings_up() {
    local f="$1" v
    [ -f "$f" ] || { echo "no settings file at $f"; return 1; }
    # He kept six exchanges. He keeps what fits the model's window now, and
    # the count is not read any more.
    if grep -q '^VOICE_HISTORY_TURNS=' "$f"; then
        if grep -q '^VOICE_HISTORY_CHARS=' "$f"; then
            sed -i '/^VOICE_HISTORY_TURNS=/d' "$f"
        else
            sed -i 's/^VOICE_HISTORY_TURNS=.*/VOICE_HISTORY_CHARS=24000/' "$f"
        fi
        echo "  VOICE_HISTORY_TURNS is no longer read: VOICE_HISTORY_CHARS=24000 is in its place"
    fi
    # A conversation ended after five minutes of quiet, then an hour. It goes
    # on until a new one is begun now, and is kept.
    v="$(envval "$f" VOICE_HISTORY_IDLE_S)"
    if [ "$v" = 300 ] || [ "$v" = 3600 ]; then
        sed -i 's/^VOICE_HISTORY_IDLE_S=.*/VOICE_HISTORY_IDLE_S=0/' "$f"
        echo "  VOICE_HISTORY_IDLE_S was $v: it is 0 now (a conversation does not end for having gone quiet)"
    fi
    # A reply stopped at 400 tokens, in the middle of a sentence; then at 1500.
    v="$(envval "$f" LLM_MAX_TOKENS)"
    if [ "$v" = 400 ] || [ "$v" = 1500 ]; then
        sed -i 's/^LLM_MAX_TOKENS=.*/LLM_MAX_TOKENS=4096/' "$f"
        echo "  LLM_MAX_TOKENS was $v: it is 4096 now (room for a long answer)"
    fi
}

# Which checkout this is, written down for him to read: the commit, whether
# anything under douglas/ differs from it, the branch, and when. A checkout
# that git cannot read (no git, or not a checkout) writes nothing, and he
# says the build is not known. It is run by root from somebody else's
# checkout, which git has to be told is all right.
build_stamp() {
    local to="$1" top commit clean branch
    top="$(cd "$here/.." && pwd)"
    commit="$(git -c safe.directory="$top" -C "$here" rev-parse HEAD 2>/dev/null || true)"
    case "$commit" in *[!0-9a-f]*|"") echo "  no build written down: this is not a checkout git can read"; return 0 ;; esac
    if [ -z "$(git -c safe.directory="$top" -C "$here" status --porcelain -- . 2>/dev/null)" ]; then clean=true; else clean=false; fi
    branch="$(git -c safe.directory="$top" -C "$here" rev-parse --abbrev-ref HEAD 2>/dev/null | tr -cd 'A-Za-z0-9._/-' | cut -c1-80)"
    printf '{"commit": "%s", "clean": %s, "branch": "%s", "at": %s}\n' "$commit" "$clean" "$branch" "$(date +%s)" > "$to"
    chmod 644 "$to"
    echo "  build ${commit:0:12}$([ "$clean" = true ] || echo ', with changes of its own') written to $to"
}

if [ "${1:-}" = "--stamp" ]; then
    [ -n "${2:-}" ] || { echo "usage: $0 --stamp FILE"; exit 2; }
    build_stamp "$2"
    exit
fi
if [ "${1:-}" = "--settings" ]; then
    [ -n "${2:-}" ] || { echo "usage: $0 --settings FILE"; exit 2; }
    settings_up "$2"
    exit
fi
[ $# -eq 0 ] || { echo "usage: sudo $0   (or: $0 --settings FILE, or: $0 --stamp FILE)"; exit 2; }
[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }

voice=/etc/douglas/voice.env
if [ ! -f "$voice" ] || [ ! -f /opt/douglas/douglas-voice.py ]; then
    echo "Douglas is not set up on this machine yet (no $voice, or no /opt/douglas/douglas-voice.py)."
    echo "That is ./douglas/provision.sh, once. This script only brings what is installed up to date."
    exit 1
fi

# Not in the middle of something, unless told to. A job's work so far is
# kept on its branch when the workshop is restarted, but the job is over.
jobs_dir="$(sed -n 's/.*WORK_JOBS=\([^ ]*\).*/\1/p' /etc/systemd/system/douglas-work.service 2>/dev/null | head -n1)"
jobs_dir="${jobs_dir:-/var/lib/douglas-spool}"
if [ "${FORCE:-0}" != 1 ]; then
    if compgen -G "$jobs_dir/*/job.json" >/dev/null 2>&1; then
        echo "A job is under way in the workshop. Updating restarts the workshop and ends it."
        echo "Wait for it, have him stop it, or run again with FORCE=1."
        exit 1
    fi
    state_file="$(envval "$voice" VOICE_STATE_FILE)"; state_file="${state_file:-/run/douglas/voice.json}"
    for _ in $(seq 30); do
        state="$(python3 -I -c 'import json,sys
try: print(json.load(open(sys.argv[1])).get("state") or "")
except Exception: print("")' "$state_file")"
        case "$state" in listening|thinking|speaking) sleep 2 ;; *) state=""; break ;; esac
    done
    if [ -n "$state" ]; then
        echo "Someone is talking to him ($state), and has been for a minute. Run again when he is idle, or with FORCE=1."
        exit 1
    fi
fi

at="$(git -C "$here" log -1 --format='%h %s' 2>/dev/null || true)"
step "updating to ${at:-this checkout}"

step "douglas-voice"
install -m 644 "$here/douglas_attribution.py" /opt/douglas/douglas_attribution.py
install -m 644 "$here/douglas_knowledge.py" /opt/douglas/douglas_knowledge.py
install -m 755 "$here/douglas-voice.py" /opt/douglas/douglas-voice.py
install -m 755 "$here/douglas-tts.py" /opt/douglas/douglas-tts.py
install -m 644 "$here/douglas_capabilities.py" /opt/douglas/douglas_capabilities.py
install -m 644 "$here/douglas_audio.py" /opt/douglas/douglas_audio.py
# His record of the external line, which he now also hands to his memory as
# episodes of his own life: the pipeline reads it from beside itself.
install -m 644 "$here/douglas_papers.py" /opt/douglas/douglas_papers.py
install -m 644 "$here/douglas-voice.service" /etc/systemd/system/douglas-voice.service
build_stamp /opt/douglas/BUILD
systemctl daemon-reload
settings_up "$voice"
chown root:root "$voice" && chmod 600 "$voice"

failed=""
# Each by its own installer, as provision.sh runs them and in its order, and
# only where it is here already: an update installs nothing new.
part() {    # part NAME FILE-THAT-SAYS-IT-IS-INSTALLED SCRIPT
    if [ -f "$2" ]; then
        step "$1"
        "$here/$3" || { warn "$1 was not updated ($3 says why)"; failed="$failed $1"; }
    else
        echo
        echo "-- $1 is not installed here: left alone (./douglas/$3 installs it)"
    fi
}
part "douglas-work" /opt/douglas/douglas-work.py work-setup.sh
if [ -f /opt/douglas/douglas-agent.py ]; then
    install -m 644 "$here/douglas_private_chat.py" /opt/douglas/douglas_private_chat.py
fi
part "douglas-agent" /opt/douglas/douglas-agent.py setup.sh
part "douglas-memory" /opt/douglas/douglas-memory.py memory-setup.sh
part "douglas-switch" /opt/douglas/douglas-switch.py switch-setup.sh
# After the agent, which it restarts. A job that is under way in Retro Lab is
# picked up again when its service starts: an acquisition goes on from its map.
part "douglas-retro" /opt/douglas/douglas-retro.py retro-setup.sh
# After the agent too. It keeps its ledger: a job that was under way is picked
# up from what had come back for it.
part "douglas-compute" /opt/douglas/douglas-compute.py compute-setup.sh
# After douglas-compute, whose door for work it is given. A recording that is
# under way goes on: its pieces are kept by whatever is recording it and
# handed over when the service is back, and a meeting being written down is
# picked up from the spans that are done.
part "douglas-secretary" /opt/douglas/douglas-secretary.py secretary-setup.sh
# The gallery before the pipeline is restarted, so that the first picture
# after an update has somewhere to be kept.
part "douglas-gallery" /opt/douglas/douglas-gallery.py gallery-setup.sh
# The wake word's detector: its program and its unit, and the engine left as
# it is (its packages and models are wake-setup.sh's own business, by hand).
# It is asked whether it still starts before it is put back.
WAKE_SKIP_ENGINE=1 part "douglas-wake" /opt/douglas/douglas-wake.py wake-setup.sh
# douglas-mcp is left as it is (see the top of this file), but it loads the
# list's module from beside itself, which was just brought up to date: it is
# started again where it is running, so that the two do not disagree.
systemctl is-active --quiet douglas-mcp 2>/dev/null && { systemctl restart douglas-mcp || warn "douglas-mcp did not restart"; }
# The external line's connector, where it is set up (chatgpt-line.sh sets it
# up and keeps its secrets): brought up to date and started again, so that
# who is on the line is told to the pipeline as the pipeline now expects.
if [ -f /opt/douglas/douglas-chatgpt.py ]; then
    step "douglas-chatgpt"
    install -m 755 "$here/douglas-chatgpt.py" /opt/douglas/douglas-chatgpt.py
    # A connector that was down is started too: leaving one that failed as it
    # was would leave the line without an answer, and the status below says so.
    if systemctl cat douglas-chatgpt >/dev/null 2>&1; then
        systemctl restart douglas-chatgpt || warn "douglas-chatgpt did not restart - journalctl -u douglas-chatgpt"
    fi
fi

step "restarting douglas-voice"
systemctl restart douglas-voice || { warn "douglas-voice did not start - journalctl -u douglas-voice"; failed="$failed douglas-voice"; }
systemctl is-active --quiet douglas-tts 2>/dev/null && { systemctl restart douglas-tts || warn "douglas-tts did not restart"; }

# Several of the installers above each restart douglas-agent (and a few other
# units), and systemd refuses a unit that is started more than five times in ten
# seconds: the last start is refused ("start-limit-hit") and the unit is left
# stopped though nothing is wrong with it. Whatever is in that state is cleared
# and started once more, here, after the last restart, before its state is read.
for u in douglas-agent douglas-memory douglas-retro douglas-compute douglas-secretary douglas-switch douglas-work \
         douglas-job douglas-chatgpt; do
    if systemctl is-failed --quiet "$u" 2>/dev/null; then
        echo "  $u was left failed by the restarts above: cleared and started again"
        systemctl reset-failed "$u" 2>/dev/null
        systemctl start "$u" 2>/dev/null || true
    fi
done

step "status"
sleep 3
port="$(envval "$voice" VOICE_PTT_PORT)"; port="${port:-10800}"
for u in douglas-voice douglas-work douglas-job douglas-agent douglas-memory douglas-switch douglas-retro douglas-compute \
         douglas-secretary douglas-wake douglas-chatgpt; do
    systemctl cat "$u" >/dev/null 2>&1 || continue
    if systemctl is-active --quiet "$u"; then
        printf '  up    %s\n' "$u"
    else
        printf '  down  %s   (journalctl -u %s)\n' "$u" "$u"
        failed="$failed $u"
    fi
done
if curl -fsS -m 5 "http://127.0.0.1:${port}/health" >/dev/null 2>&1; then
    echo "  the voice pipeline answers on :$port"
else
    warn "the voice pipeline does not answer on :$port yet - journalctl -u douglas-voice -n 40"
    failed="$failed douglas-voice:$port"
fi
# The external line's connector, where it is set up: it is up, it takes a
# connection on its own port, and the pipeline it forwards to answers (the
# check above). Nothing is sent to it: its addresses are its secrets.
if [ -f /opt/douglas/douglas-chatgpt.py ]; then
    cport="$(envval /etc/douglas/chatgpt.env CHATGPT_PORT)"; cport="${cport:-9120}"
    if (exec 3<>"/dev/tcp/127.0.0.1/$cport") 2>/dev/null; then
        echo "  the external line's connector answers on :$cport"
    else
        warn "the external line's connector does not answer on :$cport - journalctl -u douglas-chatgpt -n 40"
        failed="$failed douglas-chatgpt:$cport"
    fi
fi
# The memory takes his exchanges on the external line as episodes, and the
# pipeline's place in the record is kept there: asked once, which says that
# the memory now running is the one that knows how.
if [ -S /run/douglas-memory/assistant.sock ] && command -v python3 >/dev/null 2>&1; then
    if python3 - <<'PY' 2>/dev/null
import json, socket
s = socket.socket(socket.AF_UNIX); s.settimeout(5); s.connect("/run/douglas-memory/assistant.sock")
s.sendall(b'{"op": "cursor", "name": "papers-episodes"}\n')
raise SystemExit(0 if json.loads(s.makefile("rb").readline()).get("ok") else 1)
PY
    then
        echo "  the memory keeps his exchanges on the external line"
    else
        warn "the memory does not answer for his exchanges on the external line - journalctl -u douglas-memory -n 40"
        failed="$failed douglas-memory:episodes"
    fi
fi
journalctl -u douglas-voice -n 60 --no-pager 2>/dev/null | grep -m1 'conversations kept' | sed 's/^/  /' || true

echo
if [ -n "$failed" ]; then
    echo "Not all of it went through:$failed"
    exit 1
fi
echo "Douglas is up to date. The panel and the phone page are the Pi's: there, sudo ./pi/setup-deck.sh"
