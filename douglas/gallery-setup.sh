#!/usr/bin/env bash
# douglas/gallery-setup.sh — install the PhotoLab gallery on Douglas: every
# picture he makes, kept for good, with the record of how it was made.
#
# Run ON DOUGLAS, from a checkout:   sudo ./douglas/gallery-setup.sh
#                                    sudo ./douglas/gallery-setup.sh import [--dry-run] [--feature p-…]
#                                    sudo ./douglas/gallery-setup.sh off
#
# What it leaves behind:
#   user     douglas-gallery (the service: no network, a folder of pictures
#            and one database)
#   groups   douglas-gallery-assistant (who may open Douglas's own door:
#            the voice pipeline's unit) and douglas-gallery-owner (who may
#            open the owner's: douglas-agent's unit, for Mission Control and
#            for the owner's own conversation)
#   code     /opt/douglas/douglas-gallery.py, douglas_gallery_import.py
#   units    douglas-gallery.service and its two doors, a nightly backup
#            (douglas-gallery-backup.service and .timer), and a drop-in each
#            for douglas-voice and douglas-agent that gives the unit its
#            group, and the agent the address of its door
#   config   /etc/douglas/gallery.env (written only if missing), and
#            GALLERY_SOCKET in /etc/douglas/voice.env where it has none
# The pictures and their record are in /var/lib/douglas-gallery.
#
# It restarts douglas-agent (which holds nothing) and does not restart
# douglas-voice, which is how the house line comes to use the gallery: do
# that when nobody is talking to him (sudo systemctl restart douglas-voice).
#
# `import` takes stock of the pictures he has already made and hands them
# in. It reads where they are and changes nothing there, and can be run any
# number of times.
#
# Idempotent. `off` stops and disables it all and takes the settings and the
# drop-ins away again: he then makes and shows pictures exactly as he did
# before there was a gallery. The pictures and their record stay where they
# are. Nothing here ever deletes a picture.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# For the tests: everything is put under this folder, and nobody need be root.
R="${DOUGLAS_SETUP_ROOT:-}"
[ -n "$R" ] || [ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }
sysd="$R/etc/systemd/system"
opt="$R/opt/douglas"
voice="$R/etc/douglas/voice.env"
env="$R/etc/douglas/gallery.env"
units="douglas-gallery-assistant.socket douglas-gallery-owner.socket douglas-gallery.service"
extra="douglas-gallery-backup.service douglas-gallery-backup.timer"
dropin() { echo "$sysd/$1.service.d/gallery.conf"; }
backup_dropin="$sysd/douglas-gallery-backup.service.d/backup.conf"

case "${1:-on}" in
off)
    systemctl disable --now douglas-gallery-backup.timer douglas-gallery.service \
        douglas-gallery-assistant.socket douglas-gallery-owner.socket 2>/dev/null || true
    rm -f "$(dropin douglas-voice)" "$(dropin douglas-agent)" "$backup_dropin"
    rmdir "$sysd/douglas-voice.service.d" "$sysd/douglas-agent.service.d" \
        "$sysd/douglas-gallery-backup.service.d" 2>/dev/null || true      # their other drop-ins keep them
    systemctl daemon-reload
    systemctl try-restart douglas-agent 2>/dev/null || true
    if [ -f "$voice" ] && grep -q '^GALLERY_SOCKET=' "$voice"; then
        sed -i "/^# The gallery (douglas-gallery)/d; /^GALLERY_SOCKET=/d" "$voice"
        echo "GALLERY_SOCKET is out of $voice: restart douglas-voice when nobody is talking to him."
    fi
    echo "The gallery is off. Every picture and its record is still in /var/lib/douglas-gallery."
    exit 0 ;;
import)
    shift
    [ -S "$R/run/douglas-gallery/owner.sock" ] || { echo "the gallery is not running: sudo ./douglas/gallery-setup.sh first"; exit 1; }
    # As root, because what it reads belongs to three services; it writes
    # nowhere but through the gallery's own door.
    exec python3 -I "$here/douglas_gallery_import.py" "$@" ;;
on) ;;
*)  echo "usage: $0 [import [--dry-run] [--feature p-…] | off]"; exit 1 ;;
esac

if [ -z "$R" ]; then
    id douglas >/dev/null 2>&1 || { echo "there is no douglas user yet: run provision.sh first"; exit 1; }
    for g in douglas-gallery-assistant douglas-gallery-owner; do
        getent group "$g" >/dev/null || groupadd --system "$g"
    done
    id douglas-gallery >/dev/null 2>&1 \
        || useradd --system --user-group --home-dir /var/lib/douglas-gallery --shell /usr/sbin/nologin douglas-gallery
fi
python3 -I -c 'import PIL' 2>/dev/null \
    || echo "note: Pillow (python3-pil) is not installed: the gallery keeps every picture, and makes no smaller copies."
install -d -m 755 "$opt" "$R/etc/douglas" "$sysd"
install -m 755 "$here/douglas-gallery.py" "$opt/douglas-gallery.py"
install -m 644 "$here/douglas_gallery_import.py" "$opt/douglas_gallery_import.py"

if [ ! -f "$env" ]; then
    cat > "$env" <<'CONF'
# douglas-gallery: the pictures Douglas has made, kept for good.
# Restart after editing:  sudo systemctl restart douglas-gallery
#
# Where a backup is written every night: a mount of the archive machine, or
# another disk. Unset, no backup is made, and the gallery says so; making
# and showing pictures never waits on it. After setting it, run
# gallery-setup.sh again: the backup may write to that folder and no other.
#GALLERY_BACKUP_DIR=/mnt/silent-partner/photolab
# The long side of the smaller copy the screens show in a grid, in pixels.
#GALLERY_THUMB=512
CONF
fi
[ -n "$R" ] || { chown root:douglas-gallery "$env" && chmod 640 "$env"; }

for u in $units $extra; do
    install -m 644 "$here/$u" "$sysd/$u"
done
# Each caller is given its group, and only its group. The agent is told
# where its door is here too: the owner's own conversation runs inside it,
# and hands its pictures in at the same door Mission Control asks at.
install -d -m 755 "$(dirname "$(dropin douglas-voice)")" "$(dirname "$(dropin douglas-agent)")"
printf '# Written by gallery-setup.sh: this unit may open its door to douglas-gallery.\n[Service]\nSupplementaryGroups=douglas-gallery-assistant\n' \
    > "$(dropin douglas-voice)"
printf '# Written by gallery-setup.sh: this unit may open the owner'"'"'s door to douglas-gallery, and is told where it is.\n[Service]\nSupplementaryGroups=douglas-gallery-owner\nEnvironment=GALLERY_SOCKET=/run/douglas-gallery/owner.sock\n' \
    > "$(dropin douglas-agent)"
# The backup may write to the one folder the owner named, where it is there.
where="$(sed -n 's/^GALLERY_BACKUP_DIR=//p' "$env" | tail -n 1)"
if [ -n "$where" ] && [ "${where#/}" != "$where" ]; then
    install -d -m 755 "$(dirname "$backup_dropin")"
    printf '# Written by gallery-setup.sh from GALLERY_BACKUP_DIR: the one folder the backup may write to.\n[Service]\nReadWritePaths=-%s\n' \
        "$where" > "$backup_dropin"
else
    rm -f "$backup_dropin"
fi
systemctl daemon-reload
systemctl enable $units douglas-gallery-backup.timer >/dev/null 2>&1 || true
# A door cannot be remade while the service behind it is up.
systemctl stop douglas-gallery.service 2>/dev/null || true
systemctl restart douglas-gallery-assistant.socket douglas-gallery-owner.socket
systemctl start douglas-gallery.service
systemctl start douglas-gallery-backup.timer 2>/dev/null || true
systemctl try-restart douglas-agent 2>/dev/null || true
if [ -f "$voice" ] && ! grep -q '^GALLERY_SOCKET=' "$voice"; then
    printf "\n# The gallery (douglas-gallery): where a picture he makes is kept for good.\nGALLERY_SOCKET=/run/douglas-gallery/assistant.sock\n" >> "$voice"
    echo "GALLERY_SOCKET is in $voice now: restart douglas-voice when nobody is talking to him."
fi
[ -z "$R" ] || { echo "douglas-gallery is set up under $R."; exit 0; }

sleep 1
systemctl is-active --quiet douglas-gallery || { echo "douglas-gallery is not running - journalctl -u douglas-gallery"; exit 1; }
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
s.sendall(b"{\"op\": \"stats\"}\n"); r = json.loads(s.makefile().readline())
print("%d artworks kept" % r["stats"]["count"] if r.get("ok") else "said no")'
vu="$(systemctl show douglas-voice -p User --value 2>/dev/null)"; vu="${vu:-douglas}"; vg="$(id -gn "$vu")"
mine="$(runuser -u "$vu" -g "$vg" -G douglas-gallery-assistant -- python3 -I -c "$ask" /run/douglas-gallery/assistant.sock 2>&1 || true)"
plain="$(runuser -u "$vu" -- python3 -I -c "$ask" /run/douglas-gallery/assistant.sock 2>&1 || true)"
theirs="$(runuser -u "$vu" -g "$vg" -G douglas-gallery-assistant -- python3 -I -c "$ask" /run/douglas-gallery/owner.sock 2>&1 || true)"
case "$mine" in *"artworks kept") ;; *) echo "douglas-gallery did not answer the voice pipeline ($mine) - journalctl -u douglas-gallery"; exit 1 ;; esac
[ "$plain" = refused ] || { echo "Douglas's door opens to the pipeline's user without its group ($plain): not right"; exit 1; }
[ "$theirs" = refused ] || { echo "the owner's door opens to the voice pipeline ($theirs): not right"; exit 1; }
echo "douglas-gallery is up: $mine. Douglas's door opens to the voice pipeline only, the owner's to douglas-agent only."
echo "To hand in the pictures he has already made:  sudo ./douglas/gallery-setup.sh import --dry-run"
