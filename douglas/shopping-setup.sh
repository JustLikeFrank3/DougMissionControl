#!/usr/bin/env bash
# Install the research worker on its own host.
set -euo pipefail
here="$(cd -- "$(dirname -- "$0")" && pwd)"
case "${1:-}" in ""|--worker-only) ;; *) echo "Usage: $0 [--worker-only]"; exit 2;; esac

fail() { echo "$*" >&2; exit 1; }
umask 077

install_worker() {
    local lib="$1" config="$2" python="$3"
    "$python" -c 'import sys; sys.exit(sys.version_info < (3, 10))' || fail "Doug Shopping needs Python 3.10 or newer."
    install -d -m 755 "$lib/shopping"
    for f in __init__.py contract.py policy.py methods.py mcp.py service.py research.py sources.py bestbuy.py; do
        install -m 644 "$here/shopping/$f" "$lib/shopping/$f"
    done
    if [ ! -e "$config" ]; then
        (set -C; "$python" -I -c 'import secrets; print("DOUG_SHOPPING_TOKEN=" + secrets.token_urlsafe(36))' > "$config")
    fi
    chmod 600 "$config"
}

case "$(uname -s)" in
    Darwin)
        [ "$(id -u)" -ne 0 ] || fail "Run this as the Mac user who will run the worker, without sudo."
        python="$(command -v python3)" || fail "Install Python 3.10 or newer and make python3 available."
        label=org.douglas.shopping
        state="$HOME/Library/Application Support/doug-shopping"
        config="$state/worker.env"
        agents="$HOME/Library/LaunchAgents"
        plist="$agents/$label.plist"
        domain="gui/$(id -u)"
        launchctl print "$domain" >/dev/null 2>&1 || fail "Sign in to the Mac with the worker account and run this again."
        install -d -m 700 "$state"
        mkdir -p "$agents"
        install_worker "$state/app" "$config" "$python"
        "$python" -I - "$plist" "$label" "$python" "$state" "$config" <<'PY'
import plistlib
import sys
from pathlib import Path

target, label, python, root, config = sys.argv[1:]
state = Path(root)
spec = {
    "Label": label,
    "WorkingDirectory": str(state / "app"),
    "ProgramArguments": [python, "-m", "shopping.mcp", "--env-file", config],
    "EnvironmentVariables": {
        "DOUG_SHOPPING_STATE": root,
        "PATH": "/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
    },
    "RunAtLoad": True,
    "KeepAlive": {"SuccessfulExit": False},
    "StandardErrorPath": str(state / "worker.log"),
    "StandardOutPath": str(state / "worker.log"),
}
output = Path(target)
temporary = output.with_suffix(".tmp")
temporary.write_bytes(plistlib.dumps(spec))
temporary.replace(output)
PY
        if launchctl print "$domain/$label" >/dev/null 2>&1; then
            launchctl bootout "$domain/$label"
        fi
        launchctl bootstrap "$domain" "$plist"
        ;;
    Linux)
        [ "$(id -u)" -eq 0 ] || fail "Run as root on Linux."
        install -d -m 755 /etc/doug-shopping
        config=/etc/doug-shopping/worker.env
        install_worker /opt/doug-shopping "$config" /usr/bin/python3
        install -m 644 "$here/doug-shopping.service" /etc/systemd/system/doug-shopping.service
        systemctl daemon-reload
        systemctl enable doug-shopping.service
        systemctl restart doug-shopping.service
        ;;
    *) fail "Run this installer on macOS or systemd Linux." ;;
esac
echo "Doug Shopping config: $config"
echo "Worker health: http://127.0.0.1:9116/health"
