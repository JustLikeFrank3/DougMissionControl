#!/usr/bin/env bash
# douglas/retro-setup.sh — install Retro Lab on Douglas: the archive of old
# drives, floppies and cartridges, and the service that keeps it.
#
# Run ON DOUGLAS, from a checkout:   sudo ./douglas/retro-setup.sh
#                                    sudo ./douglas/retro-setup.sh off
#
# What it leaves behind:
#   user     douglas-retro (the service: no network; it may read drives and
#            write the archive, and the kernel holds it to reading drives)
#   groups   douglas-retro-assistant (who may open Douglas's own door: the
#            voice pipeline's unit) and douglas-retro-owner (who may open the
#            owner's: douglas-agent's unit, for Mission Control)
#   code     /opt/douglas/douglas-retro.py
#   units    douglas-retro.service and its two doors, and a drop-in each for
#            douglas-voice and douglas-agent that gives the unit its group
#   config   /etc/douglas/retro.env (written only if missing)
#   and      LibreOffice (headless), for converting old documents, if apt can
#            reach it; RETRO_NO_OFFICE=1 leaves it out
#   and      ImageMagick, FFmpeg and Tesseract, for old pictures, sound, film
#            and scanned pages; RETRO_NO_MEDIA=1 leaves them out
#   and      with RETRO_WITH_EMULATORS=1: QEMU, FS-UAE, RetroArch and its
#            cores, Basilisk II, and Xvfb, xdotool and PulseAudio for the
#            screen nobody sits at that they run on
#   archive  /srv/retro-lab (RETRO_DIR in retro.env, if it is to be elsewhere:
#            then the unit's ReadWritePaths wants a drop-in too)
#   and      RETRO_SOCKET in /etc/douglas/voice.env and RETRO_OWNER_SOCKET in
#            /etc/douglas/agent.env, where they have none
# GNU ddrescue is installed if apt can reach it; without it everything works
# but imaging a drive, and he says that it is not installed.
#
# Whoever ran sudo is put in the group douglas-retro, so that they can copy
# images into /srv/retro-lab/incoming (after logging in again).
#
# It restarts douglas-agent (which holds nothing) and does not restart
# douglas-voice, which is how he learns of the tool: do that when nobody is
# talking to him (sudo systemctl restart douglas-voice). A job that is under
# way is picked up again by the service when it starts, but this script will
# not restart it while a job is running (FORCE=1 to anyway). Idempotent. `off`
# stops and disables it all and takes the tool away from him; the archive
# stays where it is.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }

# Not while a job is running, unless told to (FORCE=1). A restart does pick a
# job up again, but from the start of the step it was on: the second read of a
# failing drive, hours in, began again from nothing on 2026-12-14 because a
# deploy (update.sh) ran this script. Nothing is installed or restarted here.
retro_db="$(sed -n 's/^RETRO_DIR=//p' /etc/douglas/retro.env 2>/dev/null | tail -n1 | sed 's/^"\(.*\)"$/\1/')"
retro_db="${retro_db:-/srv/retro-lab}/catalog/retro.db"
if [ "${FORCE:-0}" != 1 ] && [ -f "$retro_db" ] && systemctl is-active --quiet douglas-retro.service; then
    running="$(python3 -I - "$retro_db" <<'EOF' || true
import sqlite3, sys
c = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True, timeout=10)
for i, k, w in c.execute("SELECT id, kind, what FROM jobs WHERE state = 'running'"):
    print(f"  {k} {i}: {w}")
EOF
)"
    if [ -n "$running" ]; then
        echo "Retro Lab has a job running, and a restart would send it back to the start of its step:"
        echo "$running"
        echo "Retro Lab is left as it is (not updated, not restarted). Run again when it is done, or with FORCE=1."
        exit 1
    fi
fi
units="douglas-retro-assistant.socket douglas-retro-owner.socket douglas-retro.service"
voice=/etc/douglas/voice.env
agent=/etc/douglas/agent.env
envval() { sed -n "s/^$2=//p" "$1" 2>/dev/null | tail -n1 | sed 's/^"\(.*\)"$/\1/'; }
dropin() { echo "/etc/systemd/system/$1.service.d/retro.conf"; }
# needrestart (run by the nightly unattended upgrade) restarts any service using an
# updated library; a restart kills an imaging job mid-read. Leave this one alone.
nrconf=/etc/needrestart/conf.d/douglas-retro.conf

if [ "${1:-on}" = off ]; then
    systemctl disable --now $units douglas-retro-eval.path 2>/dev/null || true
    rm -rf /etc/systemd/system/douglas-retro-eval.service /etc/systemd/system/douglas-retro-eval.path \
           /etc/systemd/system/douglas-retro-eval.service.d /etc/systemd/system/douglas-retro-eval.path.d \
           /opt/douglas/retro-eval.py
    rm -f "$nrconf"
    rm -f "$(dropin douglas-voice)" "$(dropin douglas-agent)"
    rmdir /etc/systemd/system/douglas-voice.service.d /etc/systemd/system/douglas-agent.service.d 2>/dev/null || true
    if [ -f "$agent" ] && grep -q '^RETRO_OWNER_SOCKET=' "$agent"; then
        sed -i '/^# Retro Lab (douglas-retro)/d; /^RETRO_OWNER_SOCKET=/d' "$agent"
    fi
    systemctl daemon-reload
    systemctl try-restart douglas-agent 2>/dev/null || true
    if [ -f "$voice" ] && grep -q '^RETRO_SOCKET=' "$voice"; then
        sed -i '/^# Retro Lab (douglas-retro)/d; /^RETRO_SOCKET=/d' "$voice"
        echo "RETRO_SOCKET is out of $voice: restart douglas-voice when nobody is talking to him."
    fi
    echo "Retro Lab is off. The archive is still where it was."
    exit 0
fi

id douglas >/dev/null 2>&1 || { echo "there is no douglas user yet: run provision.sh first"; exit 1; }
command -v lsblk >/dev/null || { echo "lsblk is not installed (apt install util-linux)"; exit 1; }
if ! command -v ddrescue >/dev/null; then
    apt-get install -y gddrescue >/dev/null 2>&1 \
        && echo "GNU ddrescue is installed now" \
        || echo "GNU ddrescue could not be installed (apt install gddrescue): drives cannot be imaged until it is"
fi

# LibreOffice, without its windows: what old documents are converted with
# (Word, RTF, WordPerfect, and through libmwaw the Macintosh word processors).
# Some hundreds of megabytes. Without it everything works but conversion, and
# he says that it is not installed. RETRO_NO_OFFICE=1 leaves it out.
if ! command -v soffice >/dev/null && [ "${RETRO_NO_OFFICE:-0}" != 1 ]; then
    apt-get install -y --no-install-recommends libreoffice-writer-nogui libreoffice-calc-nogui \
        libreoffice-impress-nogui >/dev/null 2>&1 \
        && echo "LibreOffice is installed now, for converting old documents" \
        || echo "LibreOffice could not be installed: old documents cannot be converted until it is"
fi
# ImageMagick, FFmpeg and Tesseract: what old pictures, sound and film are
# made into something that opens today with, and a scanned page read. Without
# them everything works but that, and he says which is not installed.
# RETRO_NO_MEDIA=1 leaves them out.
if [ "${RETRO_NO_MEDIA:-0}" != 1 ]; then
    for p in imagemagick ffmpeg tesseract-ocr; do
        dpkg -s "$p" >/dev/null 2>&1 || apt-get install -y --no-install-recommends "$p" >/dev/null 2>&1 \
            || echo "$p could not be installed"
    done
fi
# What Mac OS X and macOS disks need beyond what is read here: lzfse, for
# files compressed with LZVN and LZFSE; libfsapfs, for APFS; libfvde, for a
# volume FileVault 2 locked. Small. Each is said to be missing by Retro Lab
# itself where it is.
for p in lzfse python3-fsapfs python3-libfvde; do
    dpkg -s "$p" >/dev/null 2>&1 || apt-get install -y --no-install-recommends "$p" >/dev/null 2>&1 \
        || echo "$p could not be installed"
done
# The Sleuth Kit: what DOS, Windows, Linux and CD volumes, and a cartridge in
# its reader, are read with. Small.
command -v fls >/dev/null || apt-get install -y --no-install-recommends sleuthkit >/dev/null 2>&1 \
    || echo "The Sleuth Kit could not be installed: PC and Linux volumes and cartridge readers cannot be read until it is"
# QEMU, to run an old machine's image in. Some hundreds of megabytes, and only
# when asked for: sudo RETRO_WITH_EMULATORS=1 ./douglas/retro-setup.sh (after sudo, which does not
# pass on what is set in front of it).
if [ "${RETRO_WITH_EMULATORS:-0}" = 1 ] && ! command -v qemu-system-i386 >/dev/null; then
    apt-get install -y --no-install-recommends qemu-system-x86 qemu-system-ppc qemu-system-misc qemu-utils >/dev/null 2>&1 \
        && echo "QEMU is installed now, for running old machines" || echo "QEMU could not be installed"
fi
command -v qemu-system-i386 >/dev/null \
    || echo "QEMU is not installed: no old machine can be run (sudo RETRO_WITH_EMULATORS=1 ./douglas/retro-setup.sh)"
# The emulators that draw in a window, and the stage each is given: a screen
# in memory, a sound card that plays to nobody, a keyboard worked by xdotool.
# A package that is not to be had is said and passed over: each is asked for
# by itself, so that one missing core does not keep the rest out.
if [ "${RETRO_WITH_EMULATORS:-0}" = 1 ]; then
    for p in xvfb xdotool ffmpeg pulseaudio fs-uae retroarch basilisk2 libretro-nestopia libretro-snes9x \
             libretro-gambatte libretro-mgba libretro-genesisplusgx; do
        dpkg -s "$p" >/dev/null 2>&1 || apt-get install -y --no-install-recommends "$p" >/dev/null 2>&1 \
            || echo "$p could not be installed"
    done
fi
command -v Xvfb >/dev/null && command -v xdotool >/dev/null \
    || echo "Xvfb or xdotool is not installed: no Amiga can be run and no game played (sudo RETRO_WITH_EMULATORS=1 ./douglas/retro-setup.sh)"
[ -f /opt/douglas/douglas-work.py ] \
    || echo "The workshop is not installed (work-setup.sh): a converter runs with limits, and is not shut in by the kernel"

for g in douglas-retro-assistant douglas-retro-owner; do
    getent group "$g" >/dev/null || groupadd --system "$g"
done
id douglas-retro >/dev/null 2>&1 \
    || useradd --system --user-group --home-dir /srv/retro-lab --shell /usr/sbin/nologin douglas-retro
install -d -m 755 /opt/douglas /etc/douglas
install -m 755 "$here/douglas-retro.py" /opt/douglas/douglas-retro.py

env=/etc/douglas/retro.env
if [ ! -f "$env" ]; then
    cat > "$env" <<'CONF'
# douglas-retro: Retro Lab's archive and the service that keeps it.
# Restart after editing:  sudo systemctl restart douglas-retro
#
# Room always left free on the archive's disk, in GB: the model files and
# everything else on this machine live there too.
RETRO_RESERVE_GB=20
# The most the archive may hold, in GB. 0 for no limit but the disk.
#RETRO_QUOTA_GB=0
# A master is checked against its checksum again after this many days,
# one at a time, when nothing else is running. 0 for never.
#RETRO_VERIFY_DAYS=30
# After a drive is imaged without an error it is read a second time and
# compared. 0 to spare an old drive the second pass.
#RETRO_VERIFY_SOURCE=1
# The most megabytes a second a copy may move. 0: as fast as idle I/O
# priority lets it, which is already behind everything else.
#RETRO_MBPS=0
# Jobs at once.
#RETRO_WORKERS=1
# Where `backup` keeps a copy of the archive that restores by itself: another
# disk, or a NAS that is mounted. Run retro-setup.sh again after setting it.
# Brought back with:  sudo -u douglas-retro RETRO_DIR=/srv/retro-lab \
#     python3 -I /opt/douglas/douglas-retro.py restore /mnt/backup/retro-lab
#RETRO_BACKUP_DIR=/mnt/backup/retro-lab
# Drives never to be imaged, besides the system's, the archive's and the
# backup's own: names, serials or models, with commas between.
#RETRO_PROTECT=
# 0: a job does not stand aside while someone is talking to Douglas.
#RETRO_YIELD=1
# What ddrescue is run with, besides the drive, the image and the map.
#RETRO_DDRESCUE_ARGS=--idirect --retry-passes=1 --mapfile-interval=5
CONF
fi
chown root:douglas-retro "$env" && chmod 640 "$env"

# The archive. The service's own, and its group's to read; incoming is the
# one place the group may write, and what is put there keeps the group.
dir="$(envval "$env" RETRO_DIR)"; dir="${dir:-/srv/retro-lab}"
install -d -o douglas-retro -g douglas-retro -m 750 "$dir"
install -d -o douglas-retro -g douglas-retro -m 2770 "$dir/incoming"
if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ] && ! id -nG "$SUDO_USER" | grep -qw douglas-retro; then
    usermod -aG douglas-retro "$SUDO_USER"
    echo "$SUDO_USER is in the group douglas-retro now: after logging in again, images can be copied to $dir/incoming"
fi

for u in $units; do
    install -m 644 "$here/$u" "/etc/systemd/system/$u"
done
if [ "$dir" != /srv/retro-lab ]; then
    install -d -m 755 /etc/systemd/system/douglas-retro.service.d
    printf '# Written by retro-setup.sh: the archive is not where the unit expects it.\n[Service]\nReadWritePaths=%s\n' \
        "$dir" > /etc/systemd/system/douglas-retro.service.d/archive.conf
fi
# Where the archive is backed up to, if that is set: the one other place the
# unit may write. The drive it is on is never offered for imaging.
backup="$(envval "$env" RETRO_BACKUP_DIR)"
if [ -n "$backup" ]; then
    install -d -o douglas-retro -g douglas-retro -m 750 "$backup" 2>/dev/null \
        || echo "$backup could not be made: mount the backup disk first, then run this again"
    install -d -m 755 /etc/systemd/system/douglas-retro.service.d
    printf '# Written by retro-setup.sh: where the archive is backed up to.\n[Service]\nReadWritePaths=-%s\n' \
        "$backup" > /etc/systemd/system/douglas-retro.service.d/backup.conf
else
    rm -f /etc/systemd/system/douglas-retro.service.d/backup.conf
fi
# The embedding model the memory finds things by their sense with, if it is
# installed (embed-setup.sh): Retro Lab asks it too, for recovered files.
if [ -f /etc/systemd/system/douglas-embed.service ] && getent group douglas-embed >/dev/null; then
    install -d -m 755 /etc/systemd/system/douglas-retro.service.d
    printf '# Written by retro-setup.sh: this unit may ask douglas-embed for vectors.\n[Service]\nSupplementaryGroups=douglas-embed\n' \
        > /etc/systemd/system/douglas-retro.service.d/embed.conf
    grep -q '^RETRO_EMBED_SOCKET=' "$env" \
        || printf '\n# Finding recovered files by their sense (douglas-embed).\nRETRO_EMBED_SOCKET=/run/douglas-embed/embed.sock\n' >> "$env"
else
    rm -f /etc/systemd/system/douglas-retro.service.d/embed.conf
fi
# Each of the two callers is given its group, and only its group.
for pair in douglas-voice:douglas-retro-assistant douglas-agent:douglas-retro-owner; do
    install -d -m 755 "$(dirname "$(dropin "${pair%%:*}")")"
    printf '# Written by retro-setup.sh: this unit may open its door to douglas-retro.\n[Service]\nSupplementaryGroups=%s\n' \
        "${pair##*:}" > "$(dropin "${pair%%:*}")"
done
if [ -d /etc/needrestart ]; then
    install -d -m 755 "$(dirname "$nrconf")"
    printf '%s\n' '# Written by retro-setup.sh: never restart Retro Lab for a library update, it' \
        '# would kill an imaging job. It takes new libraries at its next manual restart.' \
        '$nrconf{override_rc}{qr(^douglas-retro\.service$)} = 0;' > "$nrconf"
fi
systemctl daemon-reload
systemctl enable $units >/dev/null 2>&1
# A door cannot be remade while the service behind it is up.
systemctl stop douglas-retro.service 2>/dev/null || true
systemctl restart douglas-retro-assistant.socket douglas-retro-owner.socket
systemctl start douglas-retro.service

if [ -f "$agent" ] && ! grep -q '^RETRO_OWNER_SOCKET=' "$agent"; then
    printf "\n# Retro Lab (douglas-retro): the owner's door, for Mission Control.\nRETRO_OWNER_SOCKET=/run/douglas-retro/owner.sock\n" >> "$agent"
fi
systemctl try-restart douglas-agent 2>/dev/null || true
if [ -f "$voice" ] && ! grep -q '^RETRO_SOCKET=' "$voice"; then
    printf "\n# Retro Lab (douglas-retro): the archive of old drives, and what is on them.\nRETRO_SOCKET=/run/douglas-retro/assistant.sock\n" >> "$voice"
    echo "RETRO_SOCKET is in $voice now: restart douglas-voice when nobody is talking to him."
fi

sleep 1
systemctl is-active --quiet douglas-retro || { echo "douglas-retro is not running - journalctl -u douglas-retro"; exit 1; }
# Asked the way each caller asks, and the way neither may.
ask='
import json, socket, sys
s = socket.socket(socket.AF_UNIX); s.settimeout(10)
try:
    s.connect(sys.argv[1])
except PermissionError:
    print("refused"); raise SystemExit
s.sendall(b"{\"op\": \"storage\"}\n"); r = json.loads(s.makefile().readline())
print(r["text"] if r.get("ok") else "said no")'
vu="$(systemctl show douglas-voice -p User --value 2>/dev/null)"; vu="${vu:-douglas}"; vg="$(id -gn "$vu")"
mine="$(runuser -u "$vu" -g "$vg" -G douglas-retro-assistant -- python3 -I -c "$ask" /run/douglas-retro/assistant.sock 2>&1 || true)"
plain="$(runuser -u "$vu" -- python3 -I -c "$ask" /run/douglas-retro/assistant.sock 2>&1 || true)"
theirs="$(runuser -u "$vu" -g "$vg" -G douglas-retro-assistant -- python3 -I -c "$ask" /run/douglas-retro/owner.sock 2>&1 || true)"
case "$mine" in "The archive holds"*) ;; *) echo "douglas-retro did not answer the voice pipeline ($mine) - journalctl -u douglas-retro"; exit 1 ;; esac
[ "$plain" = refused ] || { echo "Douglas's door opens to the pipeline's user without its group ($plain): not right"; exit 1; }
[ "$theirs" = refused ] || { echo "the owner's door opens to the voice pipeline ($theirs): not right"; exit 1; }
# Measuring how his own model does with it (MEASURE DOUGLAS in Mission Control): the program, the two reference
# volumes it searches, and a unit that is run as his voice pipeline is run, with the user and the groups systemd
# reports for that unit on this machine; of Retro Lab's own groups, the one for the embedding service and no other.
install -m 755 "$here/../tools/retro-eval.py" /opt/douglas/retro-eval.py
install -d -m 755 /opt/douglas/fixtures
for f in performa.hfs.gz macintosh-hd.hfsplus.gz; do install -m 644 "$here/fixtures/$f" "/opt/douglas/fixtures/$f"; done
install -m 644 "$here/douglas-retro-eval.service" /etc/systemd/system/douglas-retro-eval.service
install -m 644 "$here/douglas-retro-eval.path" /etc/systemd/system/douglas-retro-eval.path
vgroups="$(systemctl show douglas-voice -p SupplementaryGroups --value 2>/dev/null)"
egroups="$(systemctl show douglas-retro -p SupplementaryGroups --value 2>/dev/null | tr ' ' '\n' | grep embed | tr '\n' ' ')"
install -d -m 755 /etc/systemd/system/douglas-retro-eval.service.d /etc/systemd/system/douglas-retro-eval.path.d
printf '[Service]\nUser=%s\nSupplementaryGroups=%s %s\n' "$vu" "$vgroups" "$egroups" \
    > /etc/systemd/system/douglas-retro-eval.service.d/unit.conf
printf '[Path]\nPathChanged=\nPathChanged=%s/reports/eval.request\n' "$dir" \
    > /etc/systemd/system/douglas-retro-eval.path.d/archive.conf
install -d -m 755 -o "$vu" /var/lib/douglas-retro-eval
systemctl daemon-reload
systemctl enable --now douglas-retro-eval.path >/dev/null 2>&1 \
    || echo "the watch that starts a measuring of Douglas's model could not be started - journalctl -u douglas-retro-eval.path"
echo "douglas-retro is up. $mine"
echo "Douglas's door opens to the voice pipeline only, the owner's to douglas-agent only."
