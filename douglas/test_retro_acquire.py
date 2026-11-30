#!/usr/bin/env python3
"""tools/retro-acquire.py against the real douglas-retro behind a stand-in for
deck-api, with a stand-in lsblk and a file for a drive.

    python3 douglas/test_retro_acquire.py

What this proves is the agent's own part: that a drive on another machine is
read and never written, arrives whole in Retro Lab's archive by the checksum
taken where it was read, and that either half goes on from where it was after
an interruption. It has not been run on a MacBook or a Pi.
"""

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

FAILS = 0


def check(name, got, want):
    global FAILS
    ok = got == want
    FAILS += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: got {got!r}" + ("" if ok else f", want {want!r}"))


def has(name, text, *parts, never=()):
    missing = [p for p in parts if p not in str(text)] + [f"(unwanted) {p}" for p in never if p in str(text)]
    global FAILS
    FAILS += bool(missing)
    print(f"  {'FAIL' if missing else 'PASS'}  {name}: " + (f"missing {missing!r} in {str(text)[:700]!r}" if missing else f"got {str(text)[:110]!r}"))


here = os.path.dirname(os.path.abspath(__file__))
root = tempfile.mkdtemp(prefix="retro-acquire-test-")
os.environ.update(RETRO_DIR=os.path.join(root, "archive"), RETRO_RESERVE_GB="0", RETRO_LSBLK=os.path.join(root, "none"))
spec = importlib.util.spec_from_file_location("retro", os.path.join(here, "douglas-retro.py"))
retro = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retro)
retro.log = lambda msg: None
lab = retro.Lab()
threading.Thread(target=lab.work, daemon=True).start()
DROP = {"after": None, "seen": 0, "asked": []}


class Deck(BaseHTTPRequestHandler):
    """deck-api, as far as /api/douglas/retro goes: the token in the header, and one question passed on."""

    def log_message(self, *a):
        pass

    def reply(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_one(self, req):
        if self.headers.get("Authorization") != "Bearer the-deck-token":
            return self.reply(403, {"error": "forbidden"})
        DROP["asked"].append(req.get("op"))
        if req.get("op") == "station":
            DROP.setdefault("stations", []).append(dict(req))
        if req.get("op") == "upload_piece":
            DROP["seen"] += 1
            if DROP["after"] is not None and DROP["seen"] > DROP["after"]:
                self.close_connection = True                 # the link drops: no answer at all
                self.connection.close()
                return None
        return self.reply(200, lab.call(req, True))

    def do_GET(self):
        self.handle_one({k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()})

    def do_POST(self):
        self.handle_one(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))


srv = ThreadingHTTPServer(("127.0.0.1", 0), Deck)
threading.Thread(target=srv.serve_forever, daemon=True).start()
url = f"http://127.0.0.1:{srv.server_address[1]}"
token = os.path.join(root, "token")
with open(token, "w") as f:
    f.write("the-deck-token\n")
drive = os.path.join(root, "sdx")
DATA = os.urandom(3 * 512 * 1024 + 12345)
with open(drive, "wb") as f:
    f.write(DATA)
os.chmod(drive, 0o444)
bindir = os.path.join(root, "bin")
os.makedirs(bindir)
with open(os.path.join(bindir, "lsblk"), "w") as f:
    f.write("#!/bin/sh\ncat " + os.path.join(root, "lsblk.json") + "\n")
os.chmod(os.path.join(bindir, "lsblk"), 0o755)
with open(os.path.join(root, "lsblk.json"), "w") as f:
    json.dump({"blockdevices": [
        {"name": "nvme0n1", "path": "/dev/null", "type": "disk", "size": 1 << 40, "model": "System", "serial": "S",
         "children": [{"name": "nvme0n1p1", "mountpoints": ["/"]}]},
        {"name": "sdx", "path": drive, "type": "disk", "size": len(DATA), "vendor": "QUANTUM", "model": "FIREBALL", "serial": "QF77",
         "mountpoints": [None]},
        {"name": "sdy", "path": drive, "type": "disk", "size": len(DATA), "model": "Mounted", "serial": "M",
         "children": [{"name": "sdy1", "mountpoints": ["/media/frank/OLD"]}]}]}, f)
agent = os.path.join(here, "..", "tools", "retro-acquire.py")
env = dict(os.environ, PATH=bindir + ":/usr/bin:/bin", RETRO_DECK=url, HOME=root)
env.pop("RETRO_DECK_TOKEN", None)
buf = os.path.join(root, "buffer")


def run(*args, token_file=token, timeout=120):
    r = subprocess.run([sys.executable, agent, "--token-file", token_file, "--buffer", buf, *args], env=env, capture_output=True,
                       text=True, timeout=timeout)
    return r.returncode, r.stdout + r.stderr


print("== the drives on the machine it runs on")
code, out = run("drives")
has("each drive, and which may be imaged", out, "QUANTUM FIREBALL", "serial QF77 - can be imaged", "the system's own disk: not imaged",
    "mounted (/media/frank/OLD): unmount it first")
here_name = __import__("socket").gethostname().split(".")[0][:60]
has("and Retro Lab is told which drives are connected here, so that they can be asked for there", out,
    "Retro Lab has been told which drives are connected here")
has("what stations there are can be asked", lab.call({"op": "stations"}, False)["text"], f"{here_name} is standing by, with sdx (QUANTUM FIREBALL")
check("a station's word is taken at the owner's door only", lab.call({"op": "station", "name": "x", "state": "idle"}, False)["ok"], False)
has("the system's disk is refused", run("send", "/dev/nvme0n1")[1], "is the disk this system is on: it is not imaged from here")
has("a mounted one is refused, and not unmounted", run("send", "/dev/sdy")[1], "is mounted (/media/frank/OLD). Unmount it first")
has("one that is not there", run("send", "/dev/sdz")[1], "is not a whole drive on this machine")
bad = os.path.join(root, "bad-token")
with open(bad, "w") as f:
    f.write("wrong")
has("with the wrong token, nothing is read and nothing sent", (run("send", "/dev/sdx", token_file=bad)[1], os.path.exists(buf)),
    "The deck would not take the token")

print("== a drive read here and sent, with the link dropping on the way")
# (the wrong token got as far as reading the drive: the image is in the buffer, which is where it should be)
DROP.update(after=2, seen=0)
code, out = run("send", "/dev/sdx", "--machine", "Performa 6400", "--label", "Performa hard drive", timeout=300)
has("the link drops after two pieces: it says where it got to and that it can be gone on with", (code, out),
    "The deck stopped answering at", "run the same command again to go on")
kept = [n for n in os.listdir(buf)]
check("the image, and which upload it was, are still in the buffer", sorted(n.split(".", 1)[1] for n in kept), ["img", "img.read", "img.upload"])
check("nothing is in the archive yet", lab.call({"op": "images"}, False)["images"], [])
DROP.update(after=None)
before = len(DROP["asked"])
code, out = run("send", "/dev/sdx", "--machine", "Performa 6400", "--label", "Performa hard drive", timeout=300)
has("run again, it goes on from where it was, without reading the drive again or sending what arrived", (code, out), "0",
    "The drive was read before", "Going on with the upload from 1.0 MB", "It has arrived", "It is done",
    "the copy in the buffer is deleted")
check("only the pieces that were missing were sent", DROP["asked"][before:].count("upload_piece"), 2)
told = [(x["state"], x["label"]) for x in DROP["stations"] if x["state"] != "idle"]
check("as it worked it said how far it was, by the drive's own name: sending what it had read, and at the end that it was done",
      (told[0], told[-1], {x["total"] for x in DROP["stations"] if x["state"] == "sending"} == {len(DATA)}),
      (("sending", "QUANTUM FIREBALL"), ("done", "QUANTUM FIREBALL"), True))
jobs_said = lab.call({"op": "jobs"}, False)
has("and Retro Lab says so with its own jobs, and to Douglas", (jobs_said["text"], jobs_said["stations"][0]["phase"]),
    f"On another machine: {here_name} has sent QUANTUM FIREBALL", "done")
lab.stations[here_name]["at"] -= 700
check("a station that has said nothing for ten minutes is forgotten", lab.call({"op": "stations"}, False)["stations"], [])
img = lab.call({"op": "images"}, False)["images"]
check("it is in the archive whole, by the checksum taken where it was read, under the name and computer given",
      [(i["sha256"], i["label"], i["machine"], i["source"]) for i in img],
      [(hashlib.sha256(DATA).hexdigest(), "Performa hard drive", "Performa 6400", "upload")])
check("the drive is as it was, and the buffer is empty",
      (hashlib.sha256(open(drive, "rb").read()).hexdigest() == hashlib.sha256(DATA).hexdigest(), os.listdir(buf)), (True, []))

with open(os.path.join(root, "lsblk.json")) as f:
    blk = json.load(f)
second = os.path.join(root, "sdw")
with open(second, "wb") as f:
    f.write(os.urandom(700000))
blk["blockdevices"].append({"name": "sdw", "path": second, "type": "disk", "size": 700000, "model": "ST3491A", "serial": "W1",
                            "mountpoints": [None]})
with open(os.path.join(root, "lsblk.json"), "w") as f:
    json.dump(blk, f)
DROP["stations"] = []
code, out = run("send", "/dev/sdw", timeout=300)
check("a drive read from the start says first that it is being read, how much of it there is, and then that it is done",
      (code, DROP["stations"][0]["state"], DROP["stations"][0]["total"], DROP["stations"][0]["label"], DROP["stations"][-1]["state"]),
      (0, "reading", 700000, "ST3491A", "done"))

print("== an image that exists already, and one that changes on the way")
other = os.path.join(root, "Workbench.adf")
with open(other, "wb") as f:
    f.write(b"DOS\x00" + bytes(901116))
code, out = run("send-file", other, "--machine", "Amiga 500", "--shelf", "floppies")
has("sent, and left where it was", (code, out, os.path.exists(other)), "0", "It is done", "True")
check("on the shelf that was named", [i["kind"] for i in lab.call({"op": "images"}, False)["images"] if i["label"] == "Workbench.adf"], ["floppies"])
job = [w for w in out.split() if len(w) == 8 and all(c in "0123456789abcdef" for c in w)][0]
has("how its job is doing can be asked later", run("status", job)[1], "It is done")
real_call = lab.call


def tamper(req, owner):
    if req.get("op") == "upload_piece" and req.get("offset") == 0:
        import base64
        raw = bytearray(base64.b64decode(req["data"]))
        raw[100] ^= 1
        req = dict(req, data=base64.b64encode(bytes(raw)).decode())
    return real_call(req, owner)


lab.call = tamper
third = os.path.join(root, "third.img")
with open(third, "wb") as f:
    f.write(os.urandom(700000))
code, out = run("send-file", third)
lab.call = real_call
has("a byte changed on the way: Retro Lab does not take it into the archive, and the agent says the image is still here", (code, out),
    "1", "its checksum is not the one the sender gave", "The image is still in the buffer here")
check("and it is not in the archive", len(lab.call({"op": "images"}, False)["images"]), 3)      # the two drives and the file sent before: not this one

shutil.rmtree(root, ignore_errors=True)
print("retro-acquire tests passed" if not FAILS else f"{FAILS} FAILED")
sys.exit(1 if FAILS else 0)
