#!/usr/bin/env bash
# douglas/studio-setup.sh - install the card studio on Douglas: cards made
# from a photograph, with the people and animals in it kept as they are.
#
# Run ON DOUGLAS, from a checkout:   sudo ./douglas/studio-setup.sh
#                                    sudo ./douglas/studio-setup.sh off
#
# What it leaves behind:
#   user     douglas-studio (the service: no network, a folder of projects)
#   groups   douglas-studio-assistant (who may open Douglas's own door: the
#            voice pipeline's unit) and douglas-studio-owner (who may open
#            the owner's: douglas-agent's unit, for the owner's own
#            conversation). The service itself is given
#            douglas-compute-consumer: it hands work for the workstation's
#            card in at douglas-compute's door, and asks nobody else
#   packages python3-numpy, python3-pil, fonts-lato, fonts-urw-base35, from
#            Ubuntu's own archive, each only if it is missing: what a card
#            is finished and lettered with
#   code     /opt/douglas/douglas-studio.py, douglas_card.py
#   units    douglas-studio.service and its two doors, and a drop-in each
#            for douglas-voice and douglas-agent that gives the unit its
#            group, and the agent the address of its door
#   config   /etc/douglas/studio.env (written only if missing), and
#            STUDIO_SOCKET in /etc/douglas/voice.env where it has none
# The projects (the photographs handed in, the outlines, every card and how
# it was made) are in /var/lib/douglas-studio.
#
# It does not install the pipeline (douglas-voice.py): that is update.sh's,
# or a patch by hand where the installed file is not this checkout's. It
# restarts douglas-agent (which holds nothing) and does not restart
# douglas-voice, which is how the house line comes to have the studio: do
# that when nobody is talking to him (sudo systemctl restart douglas-voice).
#
# The workstation's side (the model that paints, the outliner) is
# gpu/studio-setup.sh there. Without it this installs and says, of every
# card asked for, that the card is not to be had.
#
# Idempotent. `off` stops and disables it and takes the settings and the
# drop-ins away again: he then has no studio tool, and everything else is as
# it was. The projects stay where they are. Nothing here deletes one.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# For the tests: everything is put under this folder, and nobody need be root.
R="${DOUGLAS_SETUP_ROOT:-}"
[ -n "$R" ] || [ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }
sysd="$R/etc/systemd/system"
opt="$R/opt/douglas"
voice="$R/etc/douglas/voice.env"
env="$R/etc/douglas/studio.env"
units="douglas-studio-assistant.socket douglas-studio-owner.socket douglas-studio.service"
dropin() { echo "$sysd/$1.service.d/studio.conf"; }

case "${1:-on}" in
off)
    systemctl disable --now douglas-studio.service douglas-studio-assistant.socket douglas-studio-owner.socket \
        2>/dev/null || true
    rm -f "$(dropin douglas-voice)" "$(dropin douglas-agent)"
    rmdir "$sysd/douglas-voice.service.d" "$sysd/douglas-agent.service.d" 2>/dev/null || true   # their other drop-ins keep them
    systemctl daemon-reload
    systemctl try-restart douglas-agent 2>/dev/null || true
    if [ -f "$voice" ] && grep -q '^STUDIO_SOCKET=' "$voice"; then
        sed -i "/^# The studio (douglas-studio)/d; /^STUDIO_SOCKET=/d" "$voice"
        echo "STUDIO_SOCKET is out of $voice: restart douglas-voice and douglas-agent when nobody is talking to him."
    fi
    echo "The studio is off. Every project and its cards are still in /var/lib/douglas-studio."
    exit 0 ;;
on) ;;
*)  echo "usage: $0 [off]"; exit 1 ;;
esac

if [ -z "$R" ]; then
    id douglas >/dev/null 2>&1 || { echo "there is no douglas user yet: run provision.sh first"; exit 1; }
    getent group douglas-compute-consumer >/dev/null \
        || { echo "douglas-compute is not installed here (no douglas-compute-consumer group): run compute-setup.sh first"; exit 1; }
    for g in douglas-studio-assistant douglas-studio-owner; do
        getent group "$g" >/dev/null || groupadd --system "$g"
    done
    id douglas-studio >/dev/null 2>&1 \
        || useradd --system --user-group --home-dir /var/lib/douglas-studio --shell /usr/sbin/nologin douglas-studio
    # What a card is finished and lettered with: from Ubuntu's own archive,
    # and only what is not here already.
    want=""
    python3 -I -c 'import numpy' 2>/dev/null || want="$want python3-numpy"
    python3 -I -c 'import PIL' 2>/dev/null || want="$want python3-pil"
    [ -n "$(find /usr/share/fonts -name 'Lato-BlackItalic.ttf' -print -quit 2>/dev/null)" ] || want="$want fonts-lato"
    [ -n "$(find /usr/share/fonts -name 'URWBookman-LightItalic.*' -print -quit 2>/dev/null)" ] || want="$want fonts-urw-base35"
    if [ -n "$want" ]; then
        echo "installing:$want"
        # NEEDRESTART_SUSPEND: left to itself, apt's needrestart restarts
        # douglas-voice there and then, whoever is talking to him (it did,
        # on 2026-12-21).
        # shellcheck disable=SC2086
        NEEDRESTART_SUSPEND=1 DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends $want >/dev/null \
            || { echo "could not install:$want  (apt-get update first?)"; exit 1; }
    fi
fi
python3 -I -c 'import numpy, PIL' 2>/dev/null \
    || echo "note: numpy and Pillow are not both installed here: the studio will not start without them."
install -d -m 755 "$opt" "$R/etc/douglas" "$sysd"
install -m 755 "$here/douglas-studio.py" "$opt/douglas-studio.py"
install -m 644 "$here/douglas_card.py" "$opt/douglas_card.py"

if [ ! -f "$env" ]; then
    cat > "$env" <<'CONF'
# douglas-studio: cards made from a photograph.
# Restart after editing:  sudo systemctl restart douglas-studio
#
# How long a card that was asked for waits for the workstation's graphics
# card when a game has it, or the machine is off, before it is said to have
# failed, in seconds.
#STUDIO_CARD_WAIT_S=600
# The faces the lettering is set in, if not the ones found under
# /usr/share/fonts (Lato Black Italic, URW Bookman Light Italic).
#STUDIO_FONT_DISPLAY=
#STUDIO_FONT_SERIF=
CONF
fi
[ -n "$R" ] || { chown root:douglas-studio "$env" && chmod 640 "$env"; }

for u in $units; do
    install -m 644 "$here/$u" "$sysd/$u"
done
# Each caller is given its group, and only its group. The agent is told
# where its door is here too: the owner's own conversation runs inside it.
install -d -m 755 "$(dirname "$(dropin douglas-voice)")" "$(dirname "$(dropin douglas-agent)")"
printf '# Written by studio-setup.sh: this unit may open its door to douglas-studio.\n[Service]\nSupplementaryGroups=douglas-studio-assistant\n' \
    > "$(dropin douglas-voice)"
printf '# Written by studio-setup.sh: this unit may open the owner'"'"'s door to douglas-studio, and is told where it is.\n[Service]\nSupplementaryGroups=douglas-studio-owner\nEnvironment=STUDIO_SOCKET=/run/douglas-studio/owner.sock\n' \
    > "$(dropin douglas-agent)"
if [ -f "$voice" ] && ! grep -q '^STUDIO_SOCKET=' "$voice"; then
    printf "\n# The studio (douglas-studio): where a card is made from a photograph.\nSTUDIO_SOCKET=/run/douglas-studio/assistant.sock\n" >> "$voice"
    echo "STUDIO_SOCKET is in $voice now: restart douglas-voice and douglas-agent when nobody is talking to him (neither has the studio until then)."
fi
[ -z "$R" ] || { echo "douglas-studio is set up under $R."; exit 0; }

systemctl daemon-reload
systemctl enable $units >/dev/null 2>&1 || true
# A door cannot be remade while the service behind it is up.
systemctl stop douglas-studio.service 2>/dev/null || true
systemctl restart douglas-studio-assistant.socket douglas-studio-owner.socket
systemctl start douglas-studio.service
systemctl try-restart douglas-agent 2>/dev/null || true

sleep 2
systemctl is-active --quiet douglas-studio || { echo "douglas-studio is not running - journalctl -u douglas-studio"; exit 1; }
# Asked the way each caller asks, and the way neither may: as the pipeline's
# user with its group (Douglas's door answers), without it (it does not),
# and at the owner's door (never).
ask='
import json, socket, sys
s = socket.socket(socket.AF_UNIX); s.settimeout(10)
try:
    s.connect(sys.argv[1])
except PermissionError:
    print("refused"); raise SystemExit
s.sendall(b"{\"op\": \"status\"}\n"); r = json.loads(s.makefile().readline())
print("answered" if isinstance(r, dict) and "ok" in r else "said nothing")'
vu="$(systemctl show douglas-voice -p User --value 2>/dev/null)"; vu="${vu:-douglas}"; vg="$(id -gn "$vu")"
mine="$(runuser -u "$vu" -g "$vg" -G douglas-studio-assistant -- python3 -I -c "$ask" /run/douglas-studio/assistant.sock 2>&1 || true)"
plain="$(runuser -u "$vu" -- python3 -I -c "$ask" /run/douglas-studio/assistant.sock 2>&1 || true)"
theirs="$(runuser -u "$vu" -g "$vg" -G douglas-studio-assistant -- python3 -I -c "$ask" /run/douglas-studio/owner.sock 2>&1 || true)"
[ "$mine" = answered ] || { echo "douglas-studio did not answer the voice pipeline ($mine) - journalctl -u douglas-studio"; exit 1; }
[ "$plain" = refused ] || { echo "Douglas's door opens to the pipeline's user without its group ($plain): not right"; exit 1; }
[ "$theirs" = refused ] || { echo "the owner's door opens to the voice pipeline ($theirs): not right"; exit 1; }
echo "douglas-studio is up. Douglas's door opens to the voice pipeline only, the owner's to douglas-agent only."
# What it runs with, as the service itself sees it: the fonts, and what the
# workstation's card offers just now.
runuser -u douglas-studio -g douglas-studio -G douglas-compute-consumer -- python3 -I "$opt/douglas-studio.py" check 2>&1 | sed 's/^/    /' || true
