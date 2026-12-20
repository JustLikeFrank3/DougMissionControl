#!/usr/bin/env python3
"""Move the owner's SharkNinja sign-in from the workstation to node1, without
it touching a command line, a log, the screen or this conversation.

Run ON THE WORKSTATION, after walle/setup.sh has been run on node1:
    python3 -I walle/install-token.py [ssh-host] [--keep]

The sign-in is the token file `walle/discover.py signin` made
(~/.config/walle/shark2mqtt_tokens.json). It is sent over ssh on standard
input to `/opt/walle/setup.sh token` on node1 (the installer leaves a copy
of itself there), which puts it in the bridge's own
directory (0600, user shark2mqtt) and restarts the bridge.

It is a move, not a copy. SharkNinja's sign-in hands out a new token each
time one is renewed, and treats an old one turning up again as stolen: two
machines renewing from the same file would sign each other out. So once
node1 has it, the workstation's copy is removed (--keep leaves it, for a
second go when the first did not take; do not use what it leaves behind).

It prints sizes, never values.
"""
import os
import subprocess
import sys

args = [a for a in sys.argv[1:] if a != "--keep"]
keep = "--keep" in sys.argv[1:]
host = args[0] if args else "fvm3@node1"
src = os.path.expanduser("~/.config/walle/shark2mqtt_tokens.json")

try:
    with open(src, "rb") as f:
        body = f.read(64 * 1024)
except OSError:
    sys.exit(f"no sign-in at {src}: run `python3 walle/discover.py signin` first")
if not body.strip():
    sys.exit(f"{src} is empty")

r = subprocess.run(["ssh", host, "sudo /opt/walle/setup.sh token"], input=body, capture_output=True)
out = r.stdout.decode(errors="replace").strip()
if r.returncode or "the sign-in is in place" not in out:
    sys.exit(f"not installed ({r.returncode}): {(r.stderr.decode(errors='replace').strip() or out)[-400:]}\n"
             f"The sign-in is still at {src}.")
print(f"node1 has the sign-in ({len(body)} bytes), and the bridge was restarted with it.")
if keep:
    print(f"Kept {src}, as asked. Do not sign in from it again: node1 renews it from now on.")
else:
    os.unlink(src)
    print(f"Removed {src}: the sign-in lives on node1 only now.")
