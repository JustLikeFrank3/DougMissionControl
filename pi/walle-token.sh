#!/usr/bin/env bash
# pi/walle-token.sh — the token for Douglas's five WALL-E tools, made here on the Pi.
#
# Run ON THE PI:   sudo ./pi/walle-token.sh          make it, if there is none
#                  sudo ./pi/walle-token.sh lines    the two lines for Douglas, on stdout
#                  sudo ./pi/walle-token.sh off      take it away again
#
# DECK_WALLE_TOKEN goes into /etc/flightsim/boot.env beside the deck's other
# tokens, and deck-api is restarted. It opens POST /api/walle/mcp and nothing
# else: not the deck, not the fleet, not the owner's switches or his yes.
# WALL-E's gateway still decides every request, and the owner's switches in
# Mission Control still say whether Douglas may ask at all.
#
# `lines` writes WALLE_MCP_URL and WALLE_TOKEN for /etc/douglas/voice.env on
# Douglas. Pipe it there rather than printing it, so the token is on no
# screen and no command line:
#   ssh fvm3@node1 'sudo ~/dougmissioncontrol/pi/walle-token.sh lines' \
#     | ssh fvm3@douglas 'sudo sh -c "cat >> /etc/douglas/voice.env"'
# then restart douglas-voice there when nobody is talking to him.
# `off` removes the token here, which closes Douglas's route at once.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo)"; exit 1; }
env=/etc/flightsim/boot.env
[ -f "$env" ] || { echo "there is no $env yet: run pi/setup-deck.sh first"; exit 1; }
have() { grep -q '^DECK_WALLE_TOKEN=.' "$env"; }

case "${1:-on}" in
off)
    sed -i '/^# Lets Douglas ask WALL-E/d; /^DECK_WALLE_TOKEN=/d' "$env"
    systemctl restart deck-api
    echo "DECK_WALLE_TOKEN is out of $env: Douglas's route to WALL-E is closed."
    ;;
lines)
    have || { echo "there is no DECK_WALLE_TOKEN yet: run this without 'lines' first" >&2; exit 1; }
    port="$(sed -n 's/^DECK_PORT=//p' "$env" | tail -n1)"
    echo ""
    echo "# WALL-E, through Mission Control on the Pi (pi/walle-token.sh)."
    echo "WALLE_MCP_URL=http://$(hostname | tr 'A-Z' 'a-z'):${port:-8088}/api/walle/mcp"
    echo "WALLE_TOKEN=$(sed -n 's/^DECK_WALLE_TOKEN=//p' "$env" | tail -n1)"
    ;;
on)
    if have; then
        echo "DECK_WALLE_TOKEN is in $env already."
    else
        python3 -I - "$env" <<'PY'
import secrets, sys
with open(sys.argv[1], "a") as f:
    f.write("\n# Lets Douglas ask WALL-E's gateway through Mission Control (/api/walle/mcp) and nothing else.\n"
            f"DECK_WALLE_TOKEN={secrets.token_urlsafe(32)}\n")
PY
        systemctl restart deck-api
        echo "DECK_WALLE_TOKEN is in $env now, and deck-api has been restarted."
    fi
    ;;
*)
    echo "usage: $0 [lines|off]"; exit 1 ;;
esac
