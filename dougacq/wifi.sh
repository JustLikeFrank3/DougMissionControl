#!/bin/bash
# dougacq-wifi: join a Wi-Fi network. The password is asked for, never given on
# the command line, and kept only in /etc/netplan/02-wifi.yaml (root, 600).
set -euo pipefail
[ "$(id -u)" = 0 ] || exec sudo "$0" "$@"
read -r -p "Network name: " ssid
read -r -s -p "Password for $ssid: " psk; echo
umask 077
python3 - "$ssid" "$psk" > /etc/netplan/02-wifi.yaml <<'PY'
import json, sys
ssid, psk = sys.argv[1], sys.argv[2]
print(f"""network:
  version: 2
  renderer: networkd
  wifis:
    wifi:
      match: {{name: "wl*"}}
      optional: true
      dhcp4: true
      dhcp4-overrides: {{route-metric: 100}}
      access-points:
        {json.dumps(ssid)}: {{password: {json.dumps(psk)}}}""")
PY
netplan apply
sleep 8
ip -br addr show | grep -E '^wl' || echo "No Wi-Fi interface: is the b43 firmware installed? (lsmod | grep b43)"
