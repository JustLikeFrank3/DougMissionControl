#!/usr/bin/env bash
# The installer of douglas-secretary, run for real into a folder of its own
# with stand-ins for what changes a machine (systemctl, useradd, chown and
# the like): what it puts where, what it keeps across a second run, who is
# given which door and when, what it refuses, and that what it installed
# starts, answers and says a recording is under way. Its units are read as
# text, and by systemd where there is one to ask: nothing here runs under
# systemd, and nothing below pretends that it did.
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
pids=()
trap 'for p in "${pids[@]:-}"; do [ -n "$p" ] && kill "$p" 2>/dev/null || true; done; rm -rf "$tmp"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }
ss="$repo_dir/douglas/secretary-setup.sh"
bash -n "$ss" || fail "$ss does not parse"

# ── stand-ins ────────────────────────────────────────────────────────────
bin="$tmp/bin"; calls="$tmp/calls"; known="$tmp/known"
mkdir -p "$bin"; : > "$calls"; : > "$known"
for c in systemctl useradd groupadd usermod chown runuser; do
    printf '#!/bin/sh\necho "%s $*" >> "%s"\n' "$c" "$calls" > "$bin/$c"
done
# Who and what exists on this machine is what the file says.
printf '#!/bin/sh\ngrep -qx "$1 $2" "%s"\n' "$known" > "$bin/getent"
chmod +x "$bin"/*
export PATH="$bin:$PATH"
called() { grep -c -- "$1" "$calls" || true; }

D="$tmp/douglas"
run_ss() { DOUGLAS_SETUP_ROOT="$D" "$ss" "$@"; }
sysd="$D/etc/systemd/system"
e="$D/etc/douglas/secretary.env"
o="$D/opt/douglas"
agent_drop="$sysd/douglas-agent.service.d/secretary.conf"
work_drop="$sysd/douglas-secretary.service.d/compute.conf"
voice_drop="$sysd/douglas-voice.service.d/secretary.conf"

out="$(run_ss 2>&1)" && fail "it ran on a machine Douglas is not set up on"
grep -q 'provision.sh' <<<"$out" || fail "it did not say what sets a machine up: $out"
run_ss sideways >/dev/null 2>&1 && fail "an argument it does not know was taken"

# ═══ a first run, on a Douglas with no douglas-compute ═══════════════════
echo "passwd douglas" >> "$known"
mkdir -p "$D/etc/douglas"
printf 'AGENT_TOKEN=not-a-real-token\n' > "$D/etc/douglas/agent.env"
out="$(run_ss)"
for f in douglas-secretary.py douglas_secretary.py douglas_pdf.py douglas_report.py; do
    cmp -s "$repo_dir/douglas/$f" "$o/$f" || fail "$f was not installed as it is in the checkout"
done
for u in douglas-secretary.service douglas-secretary-owner.socket douglas-secretary-capture.socket; do
    cmp -s "$repo_dir/douglas/$u" "$sysd/$u" || fail "$u was not installed"
done
[ "$(stat -c %a "$e")" = 640 ] || fail "secretary.env can be read by everyone"
[ "$(stat -c %a "$D/var/lib/douglas-secretary")" = 700 ] || fail "the folder of meetings can be read by others"
grep -q 'chown -R douglas-secretary:douglas-secretary .*var/lib/douglas-secretary' "$calls" \
    || fail "the folder of meetings was not given to the service"
[ "$(called 'groupadd --system douglas-secretary-')" -eq 2 ] || fail "the two groups were not made"
[ "$(called 'useradd .*douglas-secretary')" -eq 1 ] || fail "the service's user was not made"
grep -q 'systemctl enable douglas-secretary-owner.socket douglas-secretary-capture.socket douglas-secretary.service' "$calls" \
    || fail "it was not set to start at boot"
grep -q 'systemctl start douglas-secretary.service' "$calls" || fail "it was not started"
grep -q 'not-a-real-token' <<<"$out" && fail "a token was printed"

# Nothing is switched on that the owner did not switch on: the house's
# microphones are not used, and no setting but that one is written as set.
grep -qx 'SECRETARY_HOUSE=0' "$e" || fail "the house's microphones were switched on by an installer"
[ "$(grep -c '^[A-Z]' "$e")" -eq 1 ] || fail "the installer set more than the one switch: $(grep '^[A-Z]' "$e")"
grep -q 'Only the phone that asks records a meeting' <<<"$out" || fail "it did not say the house's microphones are not used: $out"

# douglas-agent is given the owner's door and no other.
grep -qx 'SupplementaryGroups=douglas-secretary-owner' "$agent_drop" || fail "douglas-agent was not given the owner's group"
grep -rq 'douglas-secretary-capture' "$sysd"/*.d 2>/dev/null && fail "somebody was given the door for sound"
[ "$(grep -c '^SECRETARY_OWNER_SOCKET=/run/douglas-secretary/owner.sock$' "$D/etc/douglas/agent.env")" -eq 1 ] \
    || fail "douglas-agent was not told where the owner's door is"
[ "$(called 'systemctl try-restart douglas-agent')" -eq 1 ] || fail "douglas-agent was not started again to read it"
[ "$(called 'try-restart douglas-voice')" -eq 0 ] || fail "his voice was restarted for nothing"

# No douglas-compute: the service is not given a group that is not there
# (a unit so written does not start), and what that means is said.
[ ! -e "$work_drop" ] || fail "the service was given a group this machine does not have"
grep -q 'douglas-compute is not installed here, so a meeting is recorded and kept and not written down' <<<"$out" \
    || fail "it did not say that meetings are not written down yet: $out"

# ═══ a second run, with douglas-compute there now ════════════════════════
echo "passwd douglas-secretary" >> "$known"
printf 'group douglas-secretary-owner\ngroup douglas-secretary-capture\ngroup douglas-compute-consumer\n' >> "$known"
echo "SECRETARY_KEEP_D=30" >> "$e"
out="$(run_ss)"
grep -qx 'SECRETARY_KEEP_D=30' "$e" || fail "a second run wrote over the owner's settings"
[ "$(grep -c '^SECRETARY_OWNER_SOCKET=' "$D/etc/douglas/agent.env")" -eq 1 ] || fail "a second run told douglas-agent twice"
[ "$(called 'useradd .*douglas-secretary')" -eq 1 ] || fail "a second run made the user again"
[ "$(called 'groupadd')" -eq 2 ] || fail "a second run made the groups again"
grep -qx 'SupplementaryGroups=douglas-compute-consumer' "$work_drop" || fail "the service was not given the door for work"
grep -qx 'After=douglas-compute.service' "$work_drop" || fail "the service does not wait for douglas-compute"
grep -q 'Meetings are written down by douglas-compute' <<<"$out" || fail "it did not say who writes meetings down: $out"
grep -q 'marked private' <<<"$out" || fail "it did not say where a private meeting is written down: $out"

# ═══ the house's microphones, switched on by the owner and off again ═════
sed -i 's/^SECRETARY_HOUSE=0$/SECRETARY_HOUSE=1/' "$e"
out="$(run_ss)"
grep -qx 'SupplementaryGroups=douglas-secretary-capture' "$voice_drop" || fail "his voice was not given the door for sound"
[ "$(called 'try-restart douglas-voice')" -eq 1 ] || fail "his voice was not started again to be given it"
grep -q "The house's microphones may be used" <<<"$out" || fail "it did not say the house's microphones may be used: $out"
run_ss >/dev/null
[ "$(called 'try-restart douglas-voice')" -eq 1 ] || fail "his voice was restarted when nothing had changed"
sed -i 's/^SECRETARY_HOUSE=1$/SECRETARY_HOUSE=0/' "$e"
run_ss >/dev/null
[ ! -e "$voice_drop" ] || fail "his voice kept the door for sound after it was switched off"
[ ! -d "$sysd/douglas-voice.service.d" ] || fail "an empty folder was left among his voice's units"
[ "$(called 'try-restart douglas-voice')" -eq 2 ] || fail "his voice was not started again to lose it"
# Anything else in that folder is somebody else's and stays.
sed -i 's/^SECRETARY_HOUSE=0$/SECRETARY_HOUSE=1/' "$e"
run_ss >/dev/null
echo '[Service]' > "$sysd/douglas-voice.service.d/other.conf"
sed -i 's/^SECRETARY_HOUSE=1$/SECRETARY_HOUSE=0/' "$e"
run_ss >/dev/null
[ ! -e "$voice_drop" ] && [ -f "$sysd/douglas-voice.service.d/other.conf" ] || fail "another drop-in of his voice's was not left alone"

# ═══ what was installed is whole ═════════════════════════════════════════
# Asked what it would run with, from where it was put; then started by hand
# with doors of its own, a recording begun through the owner's, and the
# file every program may read says so: and says nothing of what it is.
python3 - "$o" "$tmp" <<'PY' || fail "the installed douglas-secretary did not start, answer and say a recording is under way"
import json, os, socket, stat, subprocess, sys, time
o, tmp = sys.argv[1], sys.argv[2]
env = {k: v for k, v in os.environ.items() if not k.startswith("SECRETARY_")}
me = __import__("pwd").getpwuid(os.getuid()).pw_name
env.update(SECRETARY_DIR=os.path.join(tmp, "kept"), SECRETARY_RUN=os.path.join(tmp, "run"),
           SECRETARY_STATE=os.path.join(tmp, "state", "state.json"), SECRETARY_COMPUTE="", SECRETARY_LLM_URL="",
           SECRETARY_OWNERS=me, SECRETARY_CAPTURERS=me)
prog = os.path.join(o, "douglas-secretary.py")
got = json.loads(subprocess.run([sys.executable, "-I", prog, "check"], env=env, capture_output=True, text=True,
                                timeout=60).stdout)
assert got["dir"] == os.path.join(tmp, "kept") and got["house"] is False and got["compute"] == "", got
p = subprocess.Popen([sys.executable, "-I", prog, "serve"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    def ask(door, **a):
        for _ in range(100):
            try:
                s = socket.socket(socket.AF_UNIX); s.settimeout(10); s.connect(os.path.join(tmp, "run", door + ".sock"))
                break
            except OSError:
                s.close(); time.sleep(0.1)
        else:
            raise SystemExit("the door did not open")
        with s:
            s.sendall(json.dumps(a).encode() + b"\n")
            return json.loads(s.makefile().readline())
    assert ask("owner", op="overview")["text"] == "Nothing is being recorded."
    assert ask("owner", op="start", id="setup-test-1", title="What it is about")["why"] == "consent"
    assert ask("owner", op="start", id="setup-test-1", consent=True, title="What it is about")["session"]["state"] == "recording"
    # The door for sound starts nothing and reads nothing back.
    assert ask("capture", op="start", id="setup-test-2", consent=True)["ok"] is False
    assert ask("capture", op="transcript", id="setup-test-1")["ok"] is False
    path = os.path.join(tmp, "state", "state.json")
    said = open(path).read()
    state = json.loads(said)
    assert state["recording"] is True and state["state"] == "recording" and state["scope"] == "phone", state
    assert "What it is about" not in said, said
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o644, oct(os.stat(path).st_mode)
    # And what is kept is closed to every other user.
    kept = os.path.join(tmp, "kept")
    open_to_others = [n for n in [kept] + [os.path.join(r, f) for r, ds, fs in os.walk(kept) for f in ds + fs]
                      if stat.S_IMODE(os.stat(n).st_mode) & 0o077]
    assert not open_to_others, open_to_others
    assert ask("owner", op="cancel", id="setup-test-1")["ok"] is True
    assert json.load(open(path))["recording"] is False
    # A meeting can be handed over as a document: what writes one was installed beside it.
    assert ask("owner", op="start", id="setup-test-3", consent=True, title="What it is about")["ok"] is True
    assert ask("owner", op="stop", id="setup-test-3")["ok"] is True
    got = ask("owner", op="export", id="setup-test-3")
    assert got["ok"] is True and __import__("base64").b64decode(got["pdf"]).startswith(b"%PDF-"), got
    assert not [f for r, ds, fs in os.walk(tmp) for f in fs if f.endswith(".pdf")]      # and kept nowhere
finally:
    p.terminate(); p.wait(10)
PY

# ═══ off ═════════════════════════════════════════════════════════════════
sed -i 's/^SECRETARY_HOUSE=0$/SECRETARY_HOUSE=1/' "$e"
run_ss >/dev/null
: > "$calls"
out="$(run_ss off)"
[ ! -e "$agent_drop" ] || fail "off left douglas-agent its group"
[ ! -e "$work_drop" ] || fail "off left the service the door for work"
[ ! -e "$voice_drop" ] || fail "off left his voice the door for sound"
[ -f "$sysd/douglas-voice.service.d/other.conf" ] || fail "off took another drop-in of his voice's"
grep -q '^SECRETARY_OWNER_SOCKET=' "$D/etc/douglas/agent.env" && fail "off left douglas-agent the door's address"
grep -q 'AGENT_TOKEN=not-a-real-token' "$D/etc/douglas/agent.env" || fail "off took something else out of agent.env"
[ -d "$D/var/lib/douglas-secretary" ] || fail "off took the meetings away"
[ -f "$e" ] || fail "off took the owner's settings away"
grep -q 'systemctl disable --now douglas-secretary-owner.socket douglas-secretary-capture.socket douglas-secretary.service' "$calls" \
    || fail "off did not stop it"
[ "$(called 'try-restart douglas-voice')" -eq 1 ] || fail "off did not start his voice again to lose the door for sound"
grep -q 'still in /var/lib/douglas-secretary' <<<"$out" || fail "off did not say that what was recorded is still there: $out"

# ═══ the units ═══════════════════════════════════════════════════════════
u="$repo_dir/douglas"
unit="$u/douglas-secretary.service"
grep -qx 'ExecStart=/usr/bin/python3 -I /opt/douglas/douglas-secretary.py serve' "$unit" || fail "the unit does not run the service"
grep -qx 'User=douglas-secretary' "$unit" || fail "the unit does not run as the service's own user"
grep -qx 'EnvironmentFile=-/etc/douglas/secretary.env' "$unit" || fail "the unit does not read secretary.env"
grep -qx 'ReadWritePaths=/var/lib/douglas-secretary' "$unit" || fail "the unit may write somewhere else"
grep -qx 'ProtectSystem=strict' "$unit" || fail "the unit may write to the system"
# Nothing off this machine by this service's hand.
grep -qx 'IPAddressDeny=any' "$unit" || fail "the unit may reach any address"
grep -qx 'IPAddressAllow=localhost' "$unit" || fail "the unit may reach more than this machine"
# The file that says a recording is under way: somewhere the service can
# write and every program can read, and the service told where.
grep -qx 'RuntimeDirectory=douglas-secretary-state' "$unit" || fail "the unit has nowhere to say a recording is under way"
grep -qx 'RuntimeDirectoryMode=0755' "$unit" || fail "what it says could not be read by his voice"
grep -qx 'Environment=SECRETARY_STATE=/run/douglas-secretary-state/state.json' "$unit" || fail "the service is not told where to say it"
# His memory and his record of what was said to him are not there for it.
for p in /var/lib/douglas-memory /var/lib/douglas /etc/douglas/memory.env /etc/douglas/agent.env; do
    grep -Eq "^InaccessiblePaths=.*-$p( |\$)" "$unit" || fail "the unit can see $p"
done
# A group in the unit itself would stop it starting where that group is not: they are the installer's to give.
grep -q '^SupplementaryGroups=' "$unit" && fail "the unit is given a group whether or not it is there"
grep -qx 'WantedBy=multi-user.target' "$unit" || fail "the unit waits for someone to sign in"
for door in owner capture; do
    s="$u/douglas-secretary-$door.socket"
    grep -qx "ListenStream=/run/douglas-secretary/$door.sock" "$s" || fail "the $door door is somewhere else"
    grep -qx "FileDescriptorName=$door" "$s" || fail "the service would not know the $door door"
    grep -qx "SocketGroup=douglas-secretary-$door" "$s" || fail "the $door door has the wrong group"
    grep -qx 'SocketMode=0660' "$s" || fail "the $door door is open to everyone"
    grep -qx 'Service=douglas-secretary.service' "$s" || fail "the $door door leads somewhere else"
done
if command -v systemd-analyze >/dev/null 2>&1; then
    for f in "$unit" "$u/douglas-secretary-owner.socket" "$u/douglas-secretary-capture.socket"; do
        said="$(systemd-analyze verify --man=no "$f" 2>&1 || true)"
        grep -Eq 'Unknown (key|section|lvalue)|Failed to parse|Invalid (section|argument)|Missing' <<<"$said" \
            && fail "systemd does not read $(basename "$f"): $said"
    done
fi

# ═══ every setting the installer writes is one a program reads ═══════════
python3 - "$repo_dir" <<'PY' || fail "the installer writes a setting its program does not read"
import pathlib, re, sys
root = pathlib.Path(sys.argv[1])
setup = (root / "douglas/secretary-setup.sh").read_text()
service = (root / "douglas/douglas-secretary.py").read_text()
agent = (root / "douglas/douglas-agent.py").read_text()
conf = setup.split("<<'CONF'")[1].split("\nCONF\n")[0]
names = set(re.findall(r"^#?(SECRETARY_[A-Z_]+)=", conf, re.M))
assert len(names) >= 10, names
unread = sorted(n for n in names if f'"{n}"' not in service)
assert not unread, unread
assert '"SECRETARY_OWNER_SOCKET"' in agent
# And where the unit and the installer say the doors are is where the agent is sent.
assert "SECRETARY_OWNER_SOCKET=/run/douglas-secretary/owner.sock" in setup
PY

echo "secretary setup tests passed"
