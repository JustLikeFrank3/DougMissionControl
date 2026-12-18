#!/usr/bin/env bash
# pictures-setup.sh - let Douglas's pictures be made on the workstation's
# graphics card when it is to be had, and here, as ever, when it is not.
#
# Run ON DOUGLAS, from a checkout:   sudo ./douglas/pictures-setup.sh
#                                    sudo ./douglas/pictures-setup.sh off
#
# What it leaves behind:
#   group    his voice pipeline's unit is given douglas-compute-consumer, the
#            group that may hand douglas-compute work (a drop-in for
#            douglas-voice.service, and nothing else of the unit is touched)
#   config   IMAGE_CARD=/run/douglas-compute/consumer.sock in
#            /etc/douglas/voice.env, where there is no such line yet
#
# It installs no program and no model. The pipeline has to be one that knows
# IMAGE_CARD (douglas-voice.py from this checkout or later): an older one
# ignores the line and draws here. The card draws only once the worker on
# the workstation offers pictures (gpu/setup-linux.sh with GPU_IMAGE_MODELS)
# and douglas-compute has that worker's token (COMPUTE_GPU_TOKEN in
# /etc/douglas/compute.env); until then every picture is made here and
# nothing is different.
#
# It restarts douglas-voice. Idempotent. `off` takes both away again.
set -euo pipefail

# For the tests: everything is put under this folder, and nobody need be root.
R="${DOUGLAS_SETUP_ROOT:-}"
[ -n "$R" ] || [ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }
sysd="$R/etc/systemd/system"
voice="$R/etc/douglas/voice.env"
compute="$R/etc/douglas/compute.env"
dropin="$sysd/douglas-voice.service.d/pictures.conf"
door=/run/douglas-compute/consumer.sock

if [ "${1:-on}" = off ]; then
    rm -f "$dropin"
    rmdir "$sysd/douglas-voice.service.d" 2>/dev/null || true
    if [ -f "$voice" ] && grep -q '^IMAGE_CARD=' "$voice"; then
        sed -i "/^# The workstation's card, for pictures/d; /^IMAGE_CARD=/d" "$voice"
    fi
    systemctl daemon-reload
    systemctl try-restart douglas-voice 2>/dev/null || true
    echo "Pictures are made on Douglas only."
    exit 0
fi
[ "${1:-on}" = on ] || { echo "usage: $0 [off]"; exit 1; }

[ -f "$voice" ] || { echo "there is no /etc/douglas/voice.env: run provision.sh first"; exit 1; }
getent group douglas-compute-consumer >/dev/null \
    || { echo "douglas-compute is not installed here (no douglas-compute-consumer group): run compute-setup.sh first"; exit 1; }
grep -Eq '^IMAGE_URL=.+' "$voice" \
    || { echo "he has no image model of his own (IMAGE_URL in voice.env): the card is a faster hand, not his only one"; exit 1; }

install -d -m 755 "$(dirname "$dropin")"
printf '# Written by pictures-setup.sh: this unit may hand douglas-compute work, so that a picture can be made on the workstation'"'"'s card.\n[Service]\nSupplementaryGroups=douglas-compute-consumer\n' \
    > "$dropin"
if ! grep -q '^IMAGE_CARD=' "$voice"; then
    printf "\n# The workstation's card, for pictures: asked first, and the picture made here whenever it says no.\nIMAGE_CARD=%s\n" "$door" >> "$voice"
fi
systemctl daemon-reload
systemctl try-restart douglas-voice 2>/dev/null || true

echo "Douglas asks the workstation's card for a picture first, and draws it himself when the card is away or busy."
if [ ! -f "$compute" ] || ! grep -Eq '^COMPUTE_GPU_TOKEN=.+' "$compute"; then
    echo
    echo "douglas-compute has no token for the worker yet, so the card is not used and every picture is still"
    echo "made here. Put the token the workstation's installer printed after COMPUTE_GPU_TOKEN= in"
    echo "/etc/douglas/compute.env (sudoedit; never on a command line), then: sudo systemctl restart douglas-compute"
fi
