#!/usr/bin/env bash
# dougbeacon/setup.sh — install DougBeacon on node1 (the Pi): the service
# that keeps the lamp at what Douglas is doing.
#
# Run ON NODE1, from a copy of the repo:
#   sudo ./dougbeacon/setup.sh install dougbeacon.local   the lamp, by name or address
#   sudo ./dougbeacon/setup.sh                            again: same lamp, addresses looked up afresh
#   sudo ./dougbeacon/setup.sh status                     what it says of itself
#   sudo ./dougbeacon/setup.sh off                        stopped and removed; the lamp goes dark, settings kept
#
# What it leaves behind:
#   user     dougbeacon (no login, no home)
#   group    dougbeacon-api: who may open the private door (Mission Control)
#   code     /opt/dougbeacon/dougbeacon.py, wled.py
#   unit     dougbeacon.service, and dougbeacon.service.d/scope.conf: the lamp's
#            and Douglas's addresses, the only two it may talk to
#   state    /var/lib/dougbeacon: the owner's settings, and what was set by hand
#   secrets  /etc/dougbeacon/agent.env (0600 root): Douglas's agent token, copied
#            from Mission Control's own file and never shown
#   names    /etc/dougbeacon/lamp: the lamp as it was named here
#
# The addresses are looked up when this runs. The lamp should have a DHCP
# reservation on the router; if its address changes anyway, run this again.
# The same when Douglas's agent token is changed.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }
SOCK=/run/dougbeacon/api.sock
DECK_ENV=/etc/flightsim/boot.env
DROP=/etc/systemd/system/dougbeacon.service.d

said() {
    # What the service says of itself, in four lines. Nothing of Douglas's but a word.
    python3 -I - "$SOCK" <<'PY'
import json, socket, sys
s = socket.socket(socket.AF_UNIX)
s.settimeout(5)
try:
    s.connect(sys.argv[1])
    s.sendall(b"GET /status HTTP/1.0\r\nX-DougBeacon-Role: owner\r\n\r\n")
    raw = b""
    while (chunk := s.recv(65536)):
        raw += chunk
    v = json.loads(raw.partition(b"\r\n\r\n")[2])
except (OSError, ValueError) as e:
    sys.exit(f"dougbeacon did not answer: {type(e).__name__}")
lamp, d, shown = v["lamp"], v["douglas"], v.get("showing") or {}
print(f"lamp:     {'answering' if lamp['online'] else 'NOT ANSWERING (' + (lamp['last_error'] or 'not tried yet') + ')'}"
      + (f", WLED {lamp['firmware']}, {lamp['leds']} LEDs" if lamp.get("firmware") else ""))
print(f"douglas:  {'read: ' + d['word'] if d['reach'] == 'ok' else 'NOT ANSWERING' if d['reach'] == 'lost' else 'not read yet'}"
      + (f", recording ({d['recording']})" if d.get("recording") else ""))
print(f"mode:     {v['mode']}" + (f" (wanted: {v['wanted']['state']})" if v["wanted"]["state"] else ""))
print(f"showing:  {shown.get('state') or 'nothing yet'}")
PY
}

case "${1:-install}" in
status)
    systemctl is-active dougbeacon || true
    said
    exit 0 ;;
off)
    systemctl disable --now dougbeacon 2>/dev/null || true
    rm -rf /etc/systemd/system/dougbeacon.service "$DROP"
    systemctl daemon-reload
    echo "DougBeacon is stopped and removed; it turned the lamp off as it went."
    echo "Settings remain in /var/lib/dougbeacon, the token copy in /etc/dougbeacon, until removed by hand."
    exit 0 ;;
install) ;;
*) echo "usage: $0 [install [lamp] | status | off]"; exit 2 ;;
esac

# Which lamp: as given now, or as given last time.
install -d -m 700 -o root -g root /etc/dougbeacon
lamp="${2:-$(cat /etc/dougbeacon/lamp 2>/dev/null || true)}"
[ -n "$lamp" ] || { echo "which lamp? sudo $0 install <name or address>, like dougbeacon.local"; exit 2; }
case "$lamp" in *[!A-Za-z0-9.-]*|-*) echo "the lamp is one host name or address"; exit 2 ;; esac
lamp_ip="$(getent ahostsv4 "$lamp" | awk 'NR==1 {print $1}')"
[ -n "$lamp_ip" ] || { echo "$lamp does not resolve from here: is the lamp on, and on this network?"; exit 1; }
printf '%s\n' "$lamp" > /etc/dougbeacon/lamp

# Where Douglas is: Mission Control's own setting, or his name.
conf() { sed -n "s/^$1=//p" "$DECK_ENV" 2>/dev/null | tail -1 | tr -d "\"'"; }
douglas="$(conf DOUGLAS_HOST)"; douglas="${douglas:-douglas}"
port="$(conf DOUGLAS_AGENT_PORT)"; port="${port:-9111}"
douglas_ip="$(getent ahostsv4 "$douglas" | awk 'NR==1 {print $1}')"
[ -n "$douglas_ip" ] || { echo "$douglas does not resolve from here (pi/pin-fleet.sh pins his name)"; exit 1; }

# His agent token: one line out of root's file into another of root's files.
# sed writes it and nothing prints it.
grep -q '^DOUGLAS_AGENT_TOKEN=.' "$DECK_ENV" 2>/dev/null \
    || { echo "no DOUGLAS_AGENT_TOKEN in $DECK_ENV: Mission Control is not set up to read Douglas"; exit 1; }
( umask 077; sed -n '/^DOUGLAS_AGENT_TOKEN=/p' "$DECK_ENV" | tail -1 > /etc/dougbeacon/agent.env.new )
mv /etc/dougbeacon/agent.env.new /etc/dougbeacon/agent.env
chmod 600 /etc/dougbeacon/agent.env

getent group dougbeacon-api >/dev/null || groupadd --system dougbeacon-api
getent passwd dougbeacon >/dev/null \
    || useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin dougbeacon
# Mission Control (deck-api) is the one thing that opens the private door.
deck_user="$(systemctl show -p User --value deck-api 2>/dev/null || true)"
joined=""
if [ -n "$deck_user" ] && ! id -nG "$deck_user" | grep -qw dougbeacon-api; then
    usermod -a -G dougbeacon-api "$deck_user"
    joined=1
fi

install -d -m 755 /opt/dougbeacon
install -m 644 "$here/dougbeacon.py" "$here/wled.py" /opt/dougbeacon/
install -m 644 "$here/dougbeacon.service" /etc/systemd/system/dougbeacon.service
install -d -m 755 "$DROP"
cat > "$DROP/scope.conf" <<EOF
# Written by dougbeacon/setup.sh on $(date +%F): the lamp ($lamp) and Douglas
# ($douglas) as they resolved then, and nothing else may be spoken to.
[Service]
Environment=DOUGBEACON_LAMP=$lamp_ip DOUGBEACON_DOUGLAS=$douglas_ip:$port
IPAddressAllow=$lamp_ip $douglas_ip
EOF
chmod 644 "$DROP/scope.conf"
systemctl daemon-reload
systemctl enable dougbeacon >/dev/null 2>&1
systemctl restart dougbeacon
sleep 3
systemctl is-active dougbeacon
said || true
if [ -n "$joined" ]; then
    echo "deck-api's user ($deck_user) was added to dougbeacon-api: restart deck-api for it to take"
    echo "(sudo systemctl restart deck-api; the panel goes back to its first screen)."
fi
