#!/usr/bin/env bash
# The installer of douglas-gallery, run for real into a folder of its own
# with stand-ins for what changes a machine (systemctl): what it puts
# where, what it keeps across a second run, who is given which door, and
# that `off` takes it all away and leaves every picture. Its units are read
# as text: nothing here runs under systemd, and nothing below pretends that
# it did. Then the program it installed is started by hand, and answers.
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
pid=""
trap '[ -n "$pid" ] && kill "$pid" 2>/dev/null || true; rm -rf "$tmp"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
gs="$repo_dir/douglas/gallery-setup.sh"
bash -n "$gs" || fail "$gs does not parse"

bin="$tmp/bin"; calls="$tmp/calls"
mkdir -p "$bin"; : > "$calls"
printf '#!/bin/sh\necho "systemctl $*" >> "%s"\n' "$calls" > "$bin/systemctl"
chmod +x "$bin"/*
export PATH="$bin:$PATH"
called() { grep -c -- "$1" "$calls" || true; }

D="$tmp/douglas"
run_gs() { DOUGLAS_SETUP_ROOT="$D" "$gs" "$@"; }
sysd="$D/etc/systemd/system"
e="$D/etc/douglas/gallery.env"
v="$D/etc/douglas/voice.env"
vd="$sysd/douglas-voice.service.d/gallery.conf"
ad="$sysd/douglas-agent.service.d/gallery.conf"
bd="$sysd/douglas-gallery-backup.service.d/backup.conf"

run_gs sideways >/dev/null 2>&1 && fail "an argument it does not know was taken"

# ═══ a first run ═════════════════════════════════════════════════════════
mkdir -p "$D/etc/douglas" "$sysd/douglas-agent.service.d"
printf 'IMAGE_URL=http://127.0.0.1:8083\n' > "$v"
printf '[Service]\nEnvironment=KEPT=1\n' > "$sysd/douglas-agent.service.d/memory.conf"
out="$(run_gs)"
for f in douglas-gallery.py douglas_gallery_import.py; do
    cmp -s "$repo_dir/douglas/$f" "$D/opt/douglas/$f" || fail "$f was not installed as it is in the checkout"
done
for u in douglas-gallery.service douglas-gallery-assistant.socket douglas-gallery-owner.socket \
         douglas-gallery-backup.service douglas-gallery-backup.timer; do
    cmp -s "$repo_dir/douglas/$u" "$sysd/$u" || fail "$u was not installed"
done
grep -qx 'SupplementaryGroups=douglas-gallery-assistant' "$vd" || fail "the pipeline was not given Douglas's door"
grep -q 'owner' "$vd" && fail "the pipeline was given the owner's door"
grep -qx 'SupplementaryGroups=douglas-gallery-owner' "$ad" || fail "the agent was not given the owner's door"
grep -qx 'Environment=GALLERY_SOCKET=/run/douglas-gallery/owner.sock' "$ad" || fail "the agent is not told where its door is"
grep -qx 'GALLERY_SOCKET=/run/douglas-gallery/assistant.sock' "$v" || fail "the pipeline is not told where its door is"
grep -q 'restart douglas-voice' <<<"$out" || fail "it did not say the pipeline has to be restarted: $out"
[ "$(called 'restart douglas-voice')" -eq 0 ] || fail "it restarted the pipeline itself, in the middle of whatever he was saying"
[ "$(called 'try-restart douglas-agent')" -eq 1 ] || fail "the agent was not restarted"
[ -f "$e" ] || fail "no settings file was written"
grep -q '^GALLERY_BACKUP_DIR=' "$e" && fail "a backup place was set that nobody chose"
[ ! -e "$bd" ] || fail "the backup was given somewhere to write with no place set"
grep -q 'E("GALLERY_SOCKET"' "$repo_dir/douglas/douglas-voice.py" || fail "the pipeline does not read GALLERY_SOCKET"
grep -q 'environ.get("GALLERY_SOCKET"' "$repo_dir/douglas/douglas-agent.py" || fail "the agent does not read GALLERY_SOCKET"

# The units, as text: no network, its own folder, each door to its own group.
u="$repo_dir/douglas/douglas-gallery.service"
for line in 'PrivateNetwork=yes' 'RestrictAddressFamilies=AF_UNIX' 'User=douglas-gallery' 'StateDirectoryMode=0700' \
            'NoNewPrivileges=yes' 'ProtectSystem=strict' 'CapabilityBoundingSet='; do
    grep -qx "$line" "$u" || fail "douglas-gallery.service lacks $line"
done
grep -q 'InaccessiblePaths=.*/var/lib/douglas-owner-chat' "$u" || fail "the service can read the owner's conversations"
for d in assistant owner; do
    s="$repo_dir/douglas/douglas-gallery-$d.socket"
    grep -qx "SocketGroup=douglas-gallery-$d" "$s" || fail "the $d door is not its group's"
    grep -qx 'SocketMode=0660' "$s" || fail "the $d door is open to others"
    grep -qx "FileDescriptorName=$d" "$s" || fail "the $d door has no name the program knows"
done
grep -q 'Wants=\|Requires=\|Before=' "$repo_dir/douglas/douglas-gallery-backup.service" \
    && fail "something is made to wait on the backup"
grep -q 'douglas-gallery-backup\|backup' "$repo_dir/douglas/douglas-voice.service" "$repo_dir/douglas/douglas-agent.service" \
    && fail "making a picture depends on the backup"

# ═══ again: nothing twice, and the owner's own lines are kept ════════════
sed -i.bak 's|^GALLERY_SOCKET=.*|GALLERY_SOCKET=/somewhere/else.sock|' "$v" && rm -f "$v.bak"
printf 'GALLERY_BACKUP_DIR=/mnt/silent-partner/photolab\n' >> "$e"
before="$(cat "$e")"
run_gs >/dev/null
[ "$(grep -c '^GALLERY_SOCKET=' "$v")" -eq 1 ] || fail "a second run wrote the line again"
grep -qx 'GALLERY_SOCKET=/somewhere/else.sock' "$v" || fail "a second run wrote over the owner's line"
[ "$(cat "$e")" = "$before" ] || fail "a second run changed the settings file"
grep -qx 'ReadWritePaths=-/mnt/silent-partner/photolab' "$bd" || fail "the backup may not write where the owner said"
[ "$(grep -c '^ReadWritePaths=' "$bd")" -eq 1 ] || fail "the backup may write to more than the one folder"
printf 'GALLERY_BACKUP_DIR=relative/path\n' >> "$e"
run_gs >/dev/null
[ ! -e "$bd" ] || fail "a backup place that is not a full path was taken"

# ═══ the import asks for a gallery that is running ═══════════════════════
out="$(run_gs import --dry-run 2>&1)" && fail "the import ran with no gallery"
grep -q 'not running' <<<"$out" || fail "it did not say why: $out"

# ═══ what it installed starts, and answers at each door as that door ═════
mkdir -p "$tmp/run"
GALLERY_DIR="$tmp/data" GALLERY_RUN="$tmp/run" python3 "$D/opt/douglas/douglas-gallery.py" serve > "$tmp/log" 2>&1 &
pid=$!
for _ in $(seq 50); do [ -S "$tmp/run/owner.sock" ] && [ -S "$tmp/run/assistant.sock" ] && break; sleep 0.1; done
ask() { python3 - "$1" "$2" <<'PY'
import json, socket, sys
s = socket.socket(socket.AF_UNIX); s.settimeout(10); s.connect(sys.argv[1])
s.sendall(json.dumps({"op": sys.argv[2]}).encode() + b"\n")
print(json.loads(s.makefile().readline()).get("ok"))
PY
}
[ "$(ask "$tmp/run/owner.sock" list)" = True ] || fail "the owner's door did not answer: $(cat "$tmp/log")"
[ "$(ask "$tmp/run/assistant.sock" stats)" = True ] || fail "Douglas's door did not answer"
[ "$(ask "$tmp/run/assistant.sock" list)" = False ] || fail "Douglas's door did what only the owner's may"
[ "$(stat -c %a "$tmp/data" 2>/dev/null || stat -f %Lp "$tmp/data")" = 700 ] || fail "the gallery's folder can be read by others"
grep -q 'database is now at version' "$tmp/log" || fail "it did not say what version its database is at"
touch "$tmp/data/originals/kept-picture"

# ═══ off: all of it gone, the pictures not ═══════════════════════════════
: > "$calls"
out="$(run_gs off)"
[ ! -e "$vd" ] && [ ! -e "$ad" ] && [ ! -e "$bd" ] || fail "off left a drop-in"
grep -qx 'Environment=KEPT=1' "$sysd/douglas-agent.service.d/memory.conf" || fail "off took one of the agent's other drop-ins"
grep -q 'GALLERY_SOCKET\|The gallery' "$v" && fail "off left the line in voice.env"
grep -qx 'IMAGE_URL=http://127.0.0.1:8083' "$v" || fail "off took something else out of voice.env"
[ "$(called 'disable --now')" -eq 1 ] || fail "off did not stop it"
[ -f "$e" ] || fail "off took the settings file"
[ -f "$tmp/data/originals/kept-picture" ] || fail "off touched the pictures"
grep -q 'still in /var/lib/douglas-gallery' <<<"$out" || fail "off did not say the pictures are kept: $out"
grep -rq 'rm -rf\|rm -r ' "$gs" && fail "the installer can remove a folder"
run_gs off >/dev/null || fail "off twice is an error"

# ═══ an update brings it along, before the pipeline is restarted ═════════
grep -q 'part "douglas-gallery" /opt/douglas/douglas-gallery.py gallery-setup.sh' "$repo_dir/douglas/update.sh" \
    || fail "update.sh does not update the gallery"

echo "gallery setup tests passed"
