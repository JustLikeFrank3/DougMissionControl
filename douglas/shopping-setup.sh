#!/usr/bin/env bash
# Install the loopback worker on Douglas, or install just the worker on a separate host.
set -euo pipefail
here="$(cd -- "$(dirname -- "$0")" && pwd)"
[ "$(id -u)" -eq 0 ] || { echo "Run as root."; exit 1; }
case "${1:-}" in ""|--worker-only) ;; *) echo "Usage: $0 [--worker-only]"; exit 2;; esac
umask 077
install -d -m 755 /opt/douglas /etc/douglas
for f in __init__.py contract.py mcp.py service.py research.py sources.py; do
    install -D -m 644 "$here/shopping/$f" "/opt/douglas/shopping/$f"
done
worker=/etc/douglas/shopping-worker.env
client=/etc/douglas/shopping-client.env
voice=/etc/douglas/voice.env
local_eyes() {
    if [ -r "$voice" ]; then
        sed -nE '/^EYES_URL=https?:\/\/(127\.0\.0\.1|localhost|\[::1\])(:[0-9]+)?\/?$/p' "$voice"
    fi
}
if [ ! -f "$worker" ]; then
    python3 -I -c 'import secrets; print("DOUG_SHOPPING_TOKEN=" + secrets.token_urlsafe(36))' > "$worker"
    if [ "${1:-}" != "--worker-only" ] && [ -r "$voice" ]; then
        sed -n '/^SEARCH_KEY=/p' "$voice" >> "$worker"
        local_eyes | sed 's/^EYES_URL=/DOUG_SHOPPING_VISION_URL=/' >> "$worker"
    fi
fi
if [ "${1:-}" != "--worker-only" ] && [ ! -f "$client" ]; then
    if ! grep -q '^DOUG_SHOPPING_TOKEN=' "$worker"; then
        echo "Set a worker token in $worker before creating the client configuration."
        exit 1
    fi
    {
        echo 'DOUG_SHOPPING_URL=http://127.0.0.1:9116/mcp'
        sed -n '/^DOUG_SHOPPING_TOKEN=/p' "$worker"
        local_eyes
    } > "$client"
fi
chmod 600 "$worker"
if [ -f "$client" ]; then chmod 600 "$client"; fi
install -m 644 "$here/doug-shopping.service" /etc/systemd/system/doug-shopping.service
systemctl daemon-reload
systemctl enable --now doug-shopping.service
systemctl restart doug-shopping.service
if [ "${1:-}" != "--worker-only" ] && [ -f /opt/douglas/douglas-agent.py ]; then
    install -m 644 "$here/douglas_shopping.py" /opt/douglas/douglas_shopping.py
    systemctl try-restart douglas-agent.service
fi
