#!/usr/bin/env bash
# walle/setup.sh — install WALL-E's services on node1 (the Pi), the house's
# execution authority. Nothing here moves him: every command switch starts
# off, and stays off until the owner switches it on in Mission Control.
#
# Run ON NODE1, from a copy of the repo, and only on the owner's yes:
#   sudo ./walle/setup.sh            install, or bring up to this copy
#   sudo ./walle/setup.sh check      prove the broker's topic lists and the fence again
#   sudo ./walle/setup.sh token      put the owner's sign-in in place (read from standard input)
#   sudo ./walle/setup.sh status     what is running, in a few lines
#   sudo ./walle/setup.sh off        stop all of it (the sign-in and the journal are kept)
#
# What it leaves behind:
#   package  mosquitto (Debian's), on loopback only, two accounts, a topic list each
#   users    shark2mqtt (holds the sign-in), walle (the gateway), walle-egress (the proxy)
#   group    walle-api: who may open the gateway's door (Mission Control)
#   code     /opt/walle/{walle,egress,helper}.py and this script; /opt/shark2mqtt/{bridge.py,upstream/,venv/}
#   units    walle-fence, mosquitto (a drop-in), walle-egress, walle, shark2mqtt
#   secrets  /etc/walle/broker-* (0600 root, made here); the sign-in in
#            /var/lib/shark2mqtt (0600 shark2mqtt), sent by walle/install-token.py
#   state    /var/lib/walle/state.json (switches and journal, 0600 walle)
#
# From the internet it fetches Debian's mosquitto package and, from PyPI, the
# nineteen files named by hash in walle/upstream/requirements.lock. A file
# that is not exactly one of those is refused.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }
units="walle-fence mosquitto walle-egress walle shark2mqtt"
deck_port="$(sed -n 's/^DECK_PORT=//p' /etc/flightsim/boot.env 2>/dev/null | tail -n1)"
deck_port="${deck_port:-8088}"
helper() { python3 -I /opt/walle/helper.py "$@"; }

check() {
    local bad=0 was_running=0
    # With the bridge stopped: the check writes on the gateway's command topic.
    systemctl is-active --quiet shark2mqtt && was_running=1
    systemctl stop shark2mqtt 2>/dev/null || true
    echo "-- the broker"
    helper broker-check || bad=1
    echo "-- the fence (what each service may open on this machine)"
    helper fence-check "$deck_port" || bad=1
    [ "$was_running" = 1 ] && [ "$bad" = 0 ] && systemctl start shark2mqtt
    return "$bad"
}

case "${1:-install}" in
off)
    systemctl disable --now shark2mqtt walle walle-egress mosquitto walle-fence 2>/dev/null || true
    nft delete table inet walle 2>/dev/null || true      # last, with nothing of his left running behind it
    echo "WALL-E's services are stopped and will not start again by themselves."
    echo "Kept: the sign-in in /var/lib/shark2mqtt, the journal in /var/lib/walle, the passwords in /etc/walle."
    echo "The SharkClean app and WALL-E are as they were."
    exit 0 ;;
status)
    for u in $units; do printf '%-14s %s\n' "$u" "$(systemctl is-active "$u" 2>/dev/null || true)"; done
    if [ -s /var/lib/shark2mqtt/shark2mqtt_tokens.json ]; then echo "sign-in        in place"; else echo "sign-in        none yet"; fi
    journalctl -u shark2mqtt -n 3 --no-pager -o cat 2>/dev/null || true
    exit 0 ;;
check)
    check && echo "all of it holds" || { echo "something does not hold: see above"; exit 1; }
    exit 0 ;;
token)
    [ -f /opt/walle/helper.py ] || { echo "install first (sudo ./walle/setup.sh)"; exit 1; }
    # With the bridge stopped: nothing of its own is running in the directory the sign-in goes into.
    systemctl stop shark2mqtt 2>/dev/null || true
    helper token
    if systemctl is-enabled --quiet shark2mqtt 2>/dev/null; then
        systemctl start shark2mqtt
        echo "the bridge has been started with it"
    else
        echo "the bridge is not installed to run (its checks have not passed): it was not started"
    fi
    exit 0 ;;
install) ;;
*) echo "usage: $0 [install|check|token|status|off]"; exit 2 ;;
esac

# --- packages -----------------------------------------------------------
if ! command -v mosquitto >/dev/null || ! command -v mosquitto_passwd >/dev/null; then
    apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends mosquitto
fi
python3 -c 'import venv, ensurepip' 2>/dev/null \
    || DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends python3-venv
command -v nft >/dev/null || { echo "nft is not here: this machine cannot be fenced, so nothing is installed"; exit 1; }

# --- users --------------------------------------------------------------
getent group walle-api >/dev/null || groupadd --system walle-api
for u in shark2mqtt walle walle-egress; do
    getent passwd "$u" >/dev/null \
        || useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin "$u"
done
# Mission Control (deck-api) is the one thing that opens the gateway's door.
deck_user="$(systemctl show -p User --value deck-api 2>/dev/null || true)"
restart_deck=0
if [ -n "$deck_user" ] && ! id -nG "$deck_user" | grep -qw walle-api; then
    usermod -a -G walle-api "$deck_user"
    restart_deck=1
fi

# --- code ---------------------------------------------------------------
install -d -m 755 /opt/walle /opt/shark2mqtt
install -m 644 "$here/walle.py" "$here/egress.py" "$here/helper.py" /opt/walle/
# This script too, so that check, token, status and off need no checkout here.
install -m 755 "$here/setup.sh" /opt/walle/setup.sh
install -m 644 "$here/bridge.py" /opt/shark2mqtt/bridge.py
rm -rf /opt/shark2mqtt/upstream
install -d -m 755 /opt/shark2mqtt/upstream/src
install -m 644 "$here"/upstream/src/*.py /opt/shark2mqtt/upstream/src/
install -m 644 "$here/upstream/LICENSE" "$here/upstream/SHA256SUMS" "$here/upstream/UPSTREAM" /opt/shark2mqtt/upstream/
lock="$here/upstream/requirements.lock"
py=/opt/shark2mqtt/venv/bin/python
if ! cmp -s "$lock" /opt/shark2mqtt/requirements.lock \
   || ! "$py" -I -c 'import aiohttp, aiomqtt, pydantic, pydantic_settings, tenacity' 2>/dev/null; then
    rm -rf /opt/shark2mqtt/venv
    python3 -m venv /opt/shark2mqtt/venv
    "$py" -m pip install --quiet --disable-pip-version-check --no-input \
        --require-hashes --only-binary=:all: --no-deps -r "$lock"
    install -m 644 "$lock" /opt/shark2mqtt/requirements.lock
fi
if "$py" -I -c 'import patchright' 2>/dev/null || "$py" -I -c 'import playwright' 2>/dev/null; then
    echo "an automated browser is installed beside the bridge: that is not this design. Nothing is started."; exit 1
fi
echo "upstream: $("$py" -I -c 'import sys; sys.path.insert(0, "/opt/shark2mqtt"); import bridge; print(bridge.verify("/opt/shark2mqtt/upstream")[:12])') (every file as it was read)"

# --- secrets (made here, never on a command line) -------------------------
install -d -m 700 -o root -g root /etc/walle
python3 -I - <<'PY'
import os, secrets
for name in ("broker-shark2mqtt", "broker-walle"):
    path = f"/etc/walle/{name}"
    if not os.path.exists(path) or not open(path).read().strip():
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(32) + "\n")
# The broker keeps hashes only. mosquitto_passwd -U turns this file into them in place.
fd = os.open("/etc/mosquitto/walle.passwd.new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as f:
    for user in ("shark2mqtt", "walle"):
        f.write(f"{user}:{open(f'/etc/walle/broker-{user}').read().strip()}\n")
PY
mosquitto_passwd -U /etc/mosquitto/walle.passwd.new
chown root:mosquitto /etc/mosquitto/walle.passwd.new
chmod 640 /etc/mosquitto/walle.passwd.new
mv /etc/mosquitto/walle.passwd.new /etc/mosquitto/walle.passwd

# --- the broker, the fence, the units -------------------------------------
install -m 644 "$here/mosquitto-walle.conf" /etc/mosquitto/conf.d/walle.conf
install -m 640 -o root -g mosquitto "$here/mosquitto-walle.acl" /etc/mosquitto/walle.acl
install -d -m 755 /etc/systemd/system/mosquitto.service.d /etc/systemd/system/walle-egress.service.d
cat > /etc/systemd/system/mosquitto.service.d/walle.conf <<'UNIT'
# The broker is for two programs on this machine. It reaches nothing else,
# and it does not run without the fence.
[Unit]
After=walle-fence.service
Requires=walle-fence.service
BindsTo=walle-fence.service
[Service]
ExecStartPre=+/bin/sh -c '/usr/sbin/nft list table inet walle | cmp -s - /run/walle-fence/loaded'
IPAddressDeny=any
IPAddressAllow=localhost
UNIT
install -m 644 "$here/fence.nft" /etc/walle/fence.nft
nft -c -f /etc/walle/fence.nft
for u in walle-fence walle-egress walle shark2mqtt; do
    install -m 644 "$here/$u.service" "/etc/systemd/system/$u.service"
done
# If this machine looks names up at an address on the home network, the
# proxy may reach that one address (it is closed to the rest of it).
private="$(helper resolvers | tr '\n' ' ')"
if [ -n "${private// /}" ]; then
    printf '[Service]\nIPAddressAllow=%s\n' "$private" > /etc/systemd/system/walle-egress.service.d/resolver.conf
    echo "the proxy may look names up at: $private"
else
    rm -f /etc/systemd/system/walle-egress.service.d/resolver.conf
fi
systemctl daemon-reload
# Started for the proof, and installed to start by themselves only once it
# has passed: a machine that restarts after a failed proof starts none of it.
systemctl disable shark2mqtt walle walle-egress >/dev/null 2>&1 || true
systemctl stop shark2mqtt 2>/dev/null || true
systemctl restart walle-fence
systemctl restart mosquitto
systemctl restart walle-egress walle
sleep 2

# --- proved by trying, before the bridge runs -----------------------------
if ! check; then
    systemctl disable --now shark2mqtt walle walle-egress >/dev/null 2>&1 || true
    echo "The broker's topic lists or the fence do not hold: the bridge, the gateway and the proxy are"
    echo "stopped and will not start by themselves. Nothing was sent to WALL-E."
    exit 1
fi
systemctl enable $units >/dev/null 2>&1
systemctl restart shark2mqtt
[ "$restart_deck" = 1 ] && systemctl try-restart deck-api || true
sleep 2
for u in $units; do printf '%-14s %s\n' "$u" "$(systemctl is-active "$u" 2>/dev/null || true)"; done
if [ ! -s /var/lib/shark2mqtt/shark2mqtt_tokens.json ]; then
    echo "No sign-in here yet: run walle/install-token.py on the workstation."
fi
if systemctl is-enabled --quiet nftables 2>/dev/null; then
    echo "Note: this machine loads its own firewall rules (nftables.service). A reload of those empties the"
    echo "firewall; walle-fence puts WALL-E's table back within twenty seconds and says so in its journal."
fi
helper switches
