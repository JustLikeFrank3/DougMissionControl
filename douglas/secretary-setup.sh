#!/usr/bin/env bash
# douglas/secretary-setup.sh - install douglas-secretary on Douglas: meetings
# recorded when the owner asks, kept here, written down and summarized, and
# kept apart from Douglas's memory.
#
# Run ON DOUGLAS, from a checkout:   sudo ./douglas/secretary-setup.sh
#                                    sudo ./douglas/secretary-setup.sh off
#
# What it leaves behind:
#   user     douglas-secretary (the service)
#   groups   douglas-secretary-owner (who may open the owner's door:
#            douglas-agent's unit, for the owner's screens) and
#            douglas-secretary-capture (who may hand in sound from the
#            house's microphones: his voice pipeline, and only where
#            SECRETARY_HOUSE=1 is set in secretary.env)
#   code     /opt/douglas/douglas-secretary.py, douglas_secretary.py, and
#            douglas_pdf.py, which writes a meeting out as a document
#   units    douglas-secretary.service and its two doors; a drop-in for
#            douglas-agent that gives the unit the owner's group; and,
#            where douglas-compute is installed, a drop-in that gives this
#            service the group that may hand it work
#   config   /etc/douglas/secretary.env (written only if missing)
#   kept     /var/lib/douglas-secretary: the sound and the words, which
#            only the service can read. It is not encrypted
#   and      SECRETARY_OWNER_SOCKET in /etc/douglas/agent.env, where it has none
#
# Nothing is recorded by installing it. A recording is begun from the
# owner's screen, with the word that those present have agreed, and shown
# on every screen for as long as it goes on.
#
# It restarts douglas-agent (which holds nothing), and his voice pipeline
# only when it has just been given or lost the door for sound. Idempotent.
# `off` stops and disables it all; what was recorded stays where it is.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# For the tests: everything is put under this folder, and nobody need be root.
R="${DOUGLAS_SETUP_ROOT:-}"
[ -n "$R" ] || [ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }
units="douglas-secretary-owner.socket douglas-secretary-capture.socket douglas-secretary.service"
sysd="$R/etc/systemd/system"
agent="$R/etc/douglas/agent.env"
env="$R/etc/douglas/secretary.env"
opt="$R/opt/douglas"
var="$R/var/lib/douglas-secretary"
dropin="$sysd/douglas-agent.service.d/secretary.conf"
work="$sysd/douglas-secretary.service.d/compute.conf"
voice="$sysd/douglas-voice.service.d/secretary.conf"

# A drop-in taken away, and its folder with it if that leaves it empty.
without() {
    [ -n "${1:-}" ] || return 0
    [ ! -f "$1" ] || unlink "$1"
    rmdir --ignore-fail-on-non-empty "${1%/*}" 2>/dev/null || true
}

if [ "${1:-on}" = off ]; then
    systemctl disable --now $units 2>/dev/null || true
    had_voice=0; [ -f "$voice" ] && had_voice=1
    without "$dropin"; without "$work"; without "$voice"
    if [ -f "$agent" ] && grep -q '^SECRETARY_OWNER_SOCKET=' "$agent"; then
        sed -i '/^# douglas-secretary:/d; /^SECRETARY_OWNER_SOCKET=/d' "$agent"
    fi
    systemctl daemon-reload
    systemctl try-restart douglas-agent 2>/dev/null || true
    [ "$had_voice" = 0 ] || systemctl try-restart douglas-voice 2>/dev/null || true
    echo "douglas-secretary is off. What it recorded is still in /var/lib/douglas-secretary: every"
    echo "meeting, its sound and its words. Removing that folder, as root, removes them all."
    exit 0
fi
[ "${1:-on}" = on ] || { echo "usage: $0 [off]"; exit 1; }

getent passwd douglas >/dev/null || { echo "there is no douglas user yet: run provision.sh first"; exit 1; }

for g in douglas-secretary-owner douglas-secretary-capture; do
    getent group "$g" >/dev/null || groupadd --system "$g"
done
getent passwd douglas-secretary >/dev/null \
    || useradd --system --user-group --home-dir /var/lib/douglas-secretary --shell /usr/sbin/nologin douglas-secretary

install -d -m 755 "$opt" "$R/etc/douglas" "$sysd"
install -m 755 "$here/douglas-secretary.py" "$opt/douglas-secretary.py"
install -m 644 "$here/douglas_report.py" "$opt/douglas_report.py"
install -m 644 "$here/douglas_secretary.py" "$opt/douglas_secretary.py"
install -m 644 "$here/douglas_pdf.py" "$opt/douglas_pdf.py"

install -d -m 700 "$var"
chown -R douglas-secretary:douglas-secretary "$var"

if [ ! -f "$env" ]; then
    cat > "$env" <<'CONF'
# douglas-secretary: meetings recorded when the owner asks, kept on Douglas,
# written down and summarized. Apart from his memory: nothing of a meeting
# is put there except by a yes on the owner's screen.
# Restart after editing:  sudo systemctl restart douglas-secretary
#
# 1: a meeting may be recorded with the house's microphones as well as with
# the phone that asked. Run secretary-setup.sh again after changing it: that
# is what gives, or takes from, his voice pipeline the door for sound.
SECRETARY_HOUSE=0
# How long things are kept. The sound, in days after it has been written
# down (SECRETARY_DROP_AUDIO=1: not at all); the meeting itself, in days
# after it stopped. A meeting marked private is kept for the shorter.
#SECRETARY_KEEP_AUDIO_D=7
#SECRETARY_KEEP_D=90
#SECRETARY_DROP_AUDIO=0
# The most sound kept at once, in megabytes: past it no recording is begun.
#SECRETARY_QUOTA_MB=4096
# A recording is asked about after this many hours, and stops by itself
# after this many.
#SECRETARY_ASK_H=2
#SECRETARY_MOST_H=4
# The model that writes the summary: the one on this machine, by the name
# its server answers to. Set to nothing, meetings are written down and not
# summarized.
#SECRETARY_LLM_URL=http://127.0.0.1:8081
#SECRETARY_LLM_MODEL=douglas
# A language to tell the recogniser; left out, it finds out.
#SECRETARY_LANGUAGE=
# douglas-compute's door for work, which is what writes a meeting down.
# Set to nothing, meetings are recorded and kept and not written down.
#SECRETARY_COMPUTE=/run/douglas-compute/consumer.sock
CONF
fi
chown root:douglas-secretary "$env"
chmod 640 "$env"

for u in $units; do
    install -m 644 "$here/$u" "$sysd/$u"
done
# douglas-agent is given the owner's group, and only that one.
install -d -m 755 "${dropin%/*}"
printf '# Written by secretary-setup.sh: this unit may open the owner'"'"'s door to douglas-secretary.\n[Service]\nSupplementaryGroups=douglas-secretary-owner\n' \
    > "$dropin"
# Where douglas-compute is installed, this service may hand it work. A unit
# cannot be given a group that is not there, so only where it is.
computed=0
if getent group douglas-compute-consumer >/dev/null; then
    computed=1
    install -d -m 755 "${work%/*}"
    printf '# Written by secretary-setup.sh: this unit may hand work to douglas-compute, and so have a meeting written down.\n[Unit]\nAfter=douglas-compute.service\n[Service]\nSupplementaryGroups=douglas-compute-consumer\n' \
        > "$work"
else
    without "$work"
fi
# His voice pipeline is given the door for sound where the house's
# microphones are switched on for meetings, and loses it where they are not.
voiced=0; [ -f "$voice" ] && voiced=1
house=0; grep -Eq '^SECRETARY_HOUSE=1[[:space:]]*$' "$env" && house=1
if [ "$house" = 1 ]; then
    install -d -m 755 "${voice%/*}"
    printf '# Written by secretary-setup.sh: this unit may hand douglas-secretary sound from the house'"'"'s microphones, for a recording the owner began.\n[Service]\nSupplementaryGroups=douglas-secretary-capture\n' \
        > "$voice"
else
    without "$voice"
fi
systemctl daemon-reload
systemctl enable $units >/dev/null 2>&1
# A door cannot be remade while the service behind it is up.
systemctl stop douglas-secretary.service 2>/dev/null || true
systemctl restart douglas-secretary-owner.socket douglas-secretary-capture.socket
systemctl start douglas-secretary.service

if [ -f "$agent" ] && ! grep -q '^SECRETARY_OWNER_SOCKET=' "$agent"; then
    printf "\n# douglas-secretary: the owner's door, for his screens.\nSECRETARY_OWNER_SOCKET=/run/douglas-secretary/owner.sock\n" >> "$agent"
fi
systemctl try-restart douglas-agent 2>/dev/null || true
# Only when what it may open has just changed: restarting him ends whatever he was saying.
[ "$house" = "$voiced" ] || systemctl try-restart douglas-voice 2>/dev/null || true

if [ -z "$R" ]; then
    sleep 1
    systemctl is-active --quiet douglas-secretary || { echo "douglas-secretary is not running - journalctl -u douglas-secretary"; exit 1; }
    # Asked the way the owner's screens ask, and the way nobody else may.
    ask='
import json, socket, sys
s = socket.socket(socket.AF_UNIX); s.settimeout(10)
try:
    s.connect(sys.argv[1])
except PermissionError:
    print("refused"); raise SystemExit
s.sendall(json.dumps({"op": sys.argv[2]}).encode() + b"\n"); r = json.loads(s.makefile().readline())
print("answered: " + str(r.get("text") or "") if r.get("ok") else "said no")'
    au="$(systemctl show douglas-agent -p User --value 2>/dev/null)"; au="${au:-douglas-agent}"; ag="$(id -gn "$au")"
    mine="$(runuser -u "$au" -g "$ag" -G douglas-secretary-owner -- python3 -I -c "$ask" /run/douglas-secretary/owner.sock overview 2>&1 || true)"
    plain="$(runuser -u "$au" -- python3 -I -c "$ask" /run/douglas-secretary/owner.sock overview 2>&1 || true)"
    theirs="$(runuser -u "$au" -g "$ag" -G douglas-secretary-owner -- python3 -I -c "$ask" /run/douglas-secretary/capture.sock state 2>&1 || true)"
    case "$mine" in "answered: "*) ;; *) echo "douglas-secretary did not answer douglas-agent ($mine) - journalctl -u douglas-secretary"; exit 1 ;; esac
    [ "$plain" = refused ] || { echo "the owner's door opens to douglas-agent's user without its group ($plain): not right"; exit 1; }
    [ "$theirs" = refused ] || { echo "the door for sound opens to douglas-agent ($theirs): not right"; exit 1; }
    [ -r /run/douglas-secretary-state/state.json ] \
        || { echo "it has not said whether a recording is under way (/run/douglas-secretary-state/state.json)"; exit 1; }
    echo "douglas-secretary is up. ${mine#answered: }"
    echo "The owner's door opens to douglas-agent only."
fi
echo
if [ "$computed" = 1 ]; then
    echo "Meetings are written down by douglas-compute: on the workstation's card where it is to be had,"
    echo "and here where it is not, or where a meeting is marked private."
else
    echo "douglas-compute is not installed here, so a meeting is recorded and kept and not written down."
    echo "Install it (sudo ./douglas/compute-setup.sh), then run this again."
fi
if [ "$house" = 1 ]; then
    echo "The house's microphones may be used for a meeting: his voice pipeline has the door for sound."
else
    echo "Only the phone that asks records a meeting: the house's microphones are not used"
    echo "(SECRETARY_HOUSE=1 in /etc/douglas/secretary.env, then this again, to allow them)."
fi
