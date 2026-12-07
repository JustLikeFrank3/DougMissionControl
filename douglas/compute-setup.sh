#!/usr/bin/env bash
# douglas/compute-setup.sh - install douglas-compute on Douglas: the ledger
# of work for the workstation's graphics card, and the engine that does the
# work here when the card is not to be had.
#
# Run ON DOUGLAS, from a checkout:   sudo ./douglas/compute-setup.sh
#                                    sudo ./douglas/compute-setup.sh off
#
# What it leaves behind:
#   user     douglas-compute (the service)
#   groups   douglas-compute-owner (who may open the owner's door:
#            douglas-agent's unit, for Mission Control) and
#            douglas-compute-consumer (who may hand work in: douglas-secretary's
#            unit, given it by secretary-setup.sh where that is installed)
#   code     /opt/douglas/douglas-compute.py, douglas_compute.py,
#            douglas_engine.py, engines/transcribe.py
#   units    douglas-compute.service and its two doors, and a drop-in for
#            douglas-agent that gives the unit its group
#   config   /etc/douglas/compute.env (written only if missing)
#   ledger   /var/lib/douglas-compute, which only the service can read
#   engine   the Python Douglas's own speech-to-text already has
#            (/opt/wyoming-whisper), and the model in
#            /var/lib/douglas-compute/models. COMPUTE_NO_MODEL=1 does not
#            fetch it; COMPUTE_MODEL names another
#   and      COMPUTE_OWNER_SOCKET in /etc/douglas/agent.env, where it has none
#
# The worker's token is not known here. It is printed by gpu/setup-linux.sh
# and gpu/setup-windows.ps1 on the workstation, and goes into compute.env by
# hand: until it does, the card is not used and everything is done here.
#
# It restarts douglas-agent (which holds nothing). Idempotent. `off` stops
# and disables it all; the ledger stays where it is.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# For the tests: everything is put under this folder, and nobody need be root.
R="${DOUGLAS_SETUP_ROOT:-}"
[ -n "$R" ] || [ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }
units="douglas-compute-consumer.socket douglas-compute-owner.socket douglas-compute.service"
sysd="$R/etc/systemd/system"
agent="$R/etc/douglas/agent.env"
env="$R/etc/douglas/compute.env"
opt="$R/opt/douglas"
var="$R/var/lib/douglas-compute"
dropin="$sysd/douglas-agent.service.d/compute.conf"
model="${COMPUTE_MODEL:-large-v3-turbo}"
whisper="${COMPUTE_WHISPER_PYTHON:-/opt/wyoming-whisper/bin/python3}"

if [ "${1:-on}" = off ]; then
    systemctl disable --now $units 2>/dev/null || true
    rm -f "$dropin"
    rmdir "$sysd/douglas-agent.service.d" 2>/dev/null || true
    if [ -f "$agent" ] && grep -q '^COMPUTE_OWNER_SOCKET=' "$agent"; then
        sed -i '/^# douglas-compute:/d; /^COMPUTE_OWNER_SOCKET=/d' "$agent"
    fi
    systemctl daemon-reload
    systemctl try-restart douglas-agent 2>/dev/null || true
    echo "douglas-compute is off. The ledger is still where it was."
    exit 0
fi
[ "${1:-on}" = on ] || { echo "usage: $0 [off]"; exit 1; }

getent passwd douglas >/dev/null || { echo "there is no douglas user yet: run provision.sh first"; exit 1; }
for f in douglas_engine.py engines/transcribe.py; do
    [ -f "$here/../gpu/$f" ] || { echo "gpu/$f is not in this checkout"; exit 1; }
done

for g in douglas-compute-consumer douglas-compute-owner; do
    getent group "$g" >/dev/null || groupadd --system "$g"
done
getent passwd douglas-compute >/dev/null \
    || useradd --system --user-group --home-dir /var/lib/douglas-compute --shell /usr/sbin/nologin douglas-compute

install -d -m 755 "$opt" "$opt/engines" "$R/etc/douglas" "$sysd"
install -m 755 "$here/douglas-compute.py" "$opt/douglas-compute.py"
install -m 644 "$here/douglas_compute.py" "$opt/douglas_compute.py"
# The engine is the worker's own: one program for the card and for here.
install -m 644 "$here/../gpu/douglas_engine.py" "$opt/douglas_engine.py"
install -m 644 "$here/../gpu/engines/transcribe.py" "$opt/engines/transcribe.py"

install -d -m 700 "$var" "$var/spool" "$var/models"
chown -R douglas-compute:douglas-compute "$var"

# The engine here runs in the Python that already has faster-whisper.
py=""
if [ -x "$whisper" ] && "$whisper" -c 'import faster_whisper' 2>/dev/null; then
    py="$whisper"
    if [ "${COMPUTE_NO_MODEL:-0}" != 1 ] && ! ls "$var/models" 2>/dev/null | grep -q -- "$model"; then
        echo "fetching the model $model (once; over a gigabyte)"
        runuser -u douglas-compute -- env HF_HOME="$var/models/.hf" "$py" -c \
            'import sys; from faster_whisper import download_model; download_model(sys.argv[1], cache_dir=sys.argv[2])' \
            "$model" "$var/models" >/dev/null \
            || echo "the model could not be fetched: work done here fails until it is (run this again)"
    fi
else
    echo "$whisper has no faster-whisper: there is no engine here, and work waits for the card"
fi

cpu_on=0; [ -n "$py" ] && cpu_on=1
if [ ! -f "$env" ]; then
    cat > "$env" <<CONF
# douglas-compute: work for the workstation's graphics card, and the engine
# that does it here when the card is not to be had.
# Restart after editing:  sudo systemctl restart douglas-compute
#
# The worker's token, as printed by gpu/setup-linux.sh and
# gpu/setup-windows.ps1 on the workstation. If each system was given its
# own, both, with a space between. Empty: the card is not used.
COMPUTE_GPU_TOKEN=
# Addresses to ask besides every machine the tailnet lists as online, with
# spaces between: http://100.x.y.z:9113
#COMPUTE_WORKERS=
# How long background work waits for a card that is away or given over to
# something else before it is done here, in seconds.
#COMPUTE_WAIT_S=180
# How many times a job is tried on the card, and here.
#COMPUTE_GPU_TRIES=3
#COMPUTE_CPU_TRIES=2
# The engine here. 0 for none: work then waits for the card however long.
COMPUTE_CPU=$cpu_on
${py:+COMPUTE_CPU_PYTHON=$py}
COMPUTE_CPU_MODEL=$model
COMPUTE_CPU_MODEL_DIR=/var/lib/douglas-compute/models
COMPUTE_CPU_COMPUTE=int8
# Processor threads it may use. The model and his voice live here too.
COMPUTE_CPU_THREADS=8
# A finished job, and what came back for it, is forgotten after this many
# hours if whoever asked has not taken it away sooner.
#COMPUTE_KEEP_H=72
# 0: background work does not stand aside while someone is talking to him.
#COMPUTE_YIELD=1
CONF
fi
chown root:douglas-compute "$env"
chmod 640 "$env"

for u in $units; do
    install -m 644 "$here/$u" "$sysd/$u"
done
# douglas-agent is given the owner's group, and only that one.
install -d -m 755 "$(dirname "$dropin")"
printf '# Written by compute-setup.sh: this unit may open the owner'"'"'s door to douglas-compute.\n[Service]\nSupplementaryGroups=douglas-compute-owner\n' \
    > "$dropin"
systemctl daemon-reload
systemctl enable $units >/dev/null 2>&1
# A door cannot be remade while the service behind it is up.
systemctl stop douglas-compute.service 2>/dev/null || true
systemctl restart douglas-compute-consumer.socket douglas-compute-owner.socket
systemctl start douglas-compute.service

if [ -f "$agent" ] && ! grep -q '^COMPUTE_OWNER_SOCKET=' "$agent"; then
    printf "\n# douglas-compute: the owner's door, for Mission Control.\nCOMPUTE_OWNER_SOCKET=/run/douglas-compute/owner.sock\n" >> "$agent"
fi
systemctl try-restart douglas-agent 2>/dev/null || true

if [ -z "$R" ]; then
    sleep 1
    systemctl is-active --quiet douglas-compute || { echo "douglas-compute is not running - journalctl -u douglas-compute"; exit 1; }
    # Asked the way Mission Control asks, and the way nobody else may.
    ask='
import json, socket, sys
s = socket.socket(socket.AF_UNIX); s.settimeout(10)
try:
    s.connect(sys.argv[1])
except PermissionError:
    print("refused"); raise SystemExit
s.sendall(json.dumps({"op": sys.argv[2]}).encode() + b"\n"); r = json.loads(s.makefile().readline())
print(r["text"] if r.get("ok") else "said no")'
    au="$(systemctl show douglas-agent -p User --value 2>/dev/null)"; au="${au:-douglas-agent}"; ag="$(id -gn "$au")"
    mine="$(runuser -u "$au" -g "$ag" -G douglas-compute-owner -- python3 -I -c "$ask" /run/douglas-compute/owner.sock overview 2>&1 || true)"
    plain="$(runuser -u "$au" -- python3 -I -c "$ask" /run/douglas-compute/owner.sock overview 2>&1 || true)"
    theirs="$(runuser -u "$au" -g "$ag" -G douglas-compute-owner -- python3 -I -c "$ask" /run/douglas-compute/consumer.sock capabilities 2>&1 || true)"
    case "$mine" in "The "*) ;; *) echo "douglas-compute did not answer douglas-agent ($mine) - journalctl -u douglas-compute"; exit 1 ;; esac
    [ "$plain" = refused ] || { echo "the owner's door opens to douglas-agent's user without its group ($plain): not right"; exit 1; }
    [ "$theirs" = refused ] || { echo "the door for work opens to douglas-agent ($theirs): not right"; exit 1; }
    echo "douglas-compute is up. $mine"
    if [ -f "$sysd/douglas-secretary.service.d/compute.conf" ]; then
        echo "The owner's door opens to douglas-agent only; the door for work, to douglas-secretary."
    else
        echo "The owner's door opens to douglas-agent only; nobody has been given the door for work yet."
    fi
fi
if ! grep -Eq '^COMPUTE_GPU_TOKEN=.+' "$env"; then
    echo
    echo "No worker token is set, so the card is not used and everything is done here. Put the token"
    echo "that gpu/setup-linux.sh or gpu/setup-windows.ps1 printed on the workstation into"
    echo "COMPUTE_GPU_TOKEN in /etc/douglas/compute.env, then:  sudo systemctl restart douglas-compute"
fi
