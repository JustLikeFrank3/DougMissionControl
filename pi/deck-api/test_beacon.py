#!/usr/bin/env python3
"""DougBeacon through Mission Control: which token opens the lamp, what
reaches dougbeacon's socket and as whom, and the lamp's line in the fleet.
dougbeacon itself is stood in for; its own rules are tested in
dougbeacon/test_dougbeacon.py. No Pi and no lamp needed."""
import json, os, pathlib, socket, sys, tempfile, threading, time, urllib.error, urllib.request
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
os.environ.update({"DEFAULT_SURFACE": "evals", "DECK_TOKEN": "the-deck-token",
                   "DECK_READ_TOKEN": "the-read-token", "DECK_CAMERA_TOKEN": "the-camera-token"})
import deck_api as d
d.FLEET_KEEP_S = 0

fails = []
def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f" want {want!r}"))
    if not ok: fails.append(label)

# dougbeacon, stood in for: it records what it is asked and by whom.
tmp = tempfile.mkdtemp()
d.DOUGBEACON_SOCKET = os.path.join(tmp, "api.sock")
ASKED = []
STATUS = {"ok": True, "version": "0.1", "mode": "runtime",
          "showing": {"state": "thinking", "why": "word", "mode": "runtime", "since": 1_800_000_000.0},
          "lamp": {"online": True, "last_ok": 1_800_000_005.0, "last_error": "", "firmware": "17.0.0"},
          "douglas": {"reach": "ok", "word": "thinking"}, "settings": {"brightness": 100}}
SIDE = {"mode": "ok"}

def beacon_side():
    srv = socket.socket(socket.AF_UNIX)
    srv.bind(d.DOUGBEACON_SOCKET)
    srv.listen(8)
    while True:
        c, _ = srv.accept()
        f = c.makefile("rb")
        first = f.readline().decode().split()
        hdrs = {}
        while (line := f.readline().decode().strip()):
            k, _, v = line.partition(":")
            hdrs[k.lower()] = v.strip()
        body = f.read(int(hdrs.get("content-length", 0)))
        ASKED.append((first[0], first[1], hdrs.get("x-dougbeacon-role"), json.loads(body or b"{}")))
        if SIDE["mode"] == "nonsense":
            c.sendall(b"HTTP/1.0 200 OK\r\n\r\n<html>")
        elif SIDE["mode"] == "refuses":
            c.sendall(b"HTTP/1.0 400 Bad Request\r\nContent-Type: application/json\r\n\r\n"
                      + json.dumps({"ok": False, "message": "minutes is a number from 1 to 1440"}).encode())
        else:
            c.sendall(b"HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n" + json.dumps(STATUS).encode())
        f.close()
        c.close()
threading.Thread(target=beacon_side, daemon=True).start()
time.sleep(0.2)

server = d.ThreadingHTTPServer(("127.0.0.1", 0), d.Handler)
port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()

def call(method, path, body=None, away=True):
    """(status, body). away: as if from another machine, not the panel."""
    h = {"Content-Type": "application/json"}
    if away:
        h["X-Forwarded-For"] = "100.64.0.9"
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, headers=h,
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")

print("-- the owner --")
code, v = call("GET", "/api/beacon?token=the-deck-token")
check("the card's reading", (code, v["up"], v["installed"], v["showing"]["state"]), (200, True, True, "thinking"))
check("asked of dougbeacon as the owner", ASKED[-1][:3], ("GET", "/status", "owner"))
code, v = call("GET", "/api/beacon", away=False)
check("the panel itself needs no token", code, 200)
for op, path, more in (("override", "/override", {"kind": "state", "state": "speaking", "minutes": 5}),
                       ("release", "/release", {}), ("test", "/test", {"state": "error"}),
                       ("settings", "/settings", {"brightness": 40})):
    code, v = call("POST", "/api/beacon?token=the-deck-token", dict({"op": op}, **more))
    check(f"{op} is carried to its own path, without the op", (code, ASKED[-1][:2], ASKED[-1][3]),
          (200, ("POST", path), more))
    check(f"{op} as the owner", ASKED[-1][2], "owner")
n = len(ASKED)
for bad in ({"op": "reboot"}, {"op": "../status"}, {}, {"op": ["override"]}, {"kind": "off"}):
    try:
        code, v = call("POST", "/api/beacon?token=the-deck-token", bad)
    except Exception as e:                      # an op that cannot even be looked up must not take the route down
        code, v = 0, {"error": type(e).__name__}
    check(f"an op that is not one is refused here: {bad}", code, 400)
check("and nothing reached dougbeacon", len(ASKED), n)
SIDE["mode"] = "refuses"
code, v = call("POST", "/api/beacon?token=the-deck-token", {"op": "override", "kind": "off", "minutes": 0})
check("dougbeacon's own refusal passes through, in its words", (code, v["message"]),
      (400, "minutes is a number from 1 to 1440"))
SIDE["mode"] = "ok"

print("-- everybody else --")
n = len(ASKED)
for tok in ("the-read-token", "the-camera-token", "", "wrong"):
    code, _ = call("GET", f"/api/beacon?token={tok}")
    check(f"reading refuses {tok or 'no token'}", code, 403)
    code, _ = call("POST", f"/api/beacon?token={tok}", {"op": "override", "kind": "off"})
    check(f"setting refuses {tok or 'no token'}", code, 403)
check("nothing reached dougbeacon", len(ASKED), n)

print("-- the fleet --")
code, v = call("GET", "/api/fleet?token=the-read-token")
row = [m for m in v["machines"] if m["id"] == "dougbeacon"]
check("the lamp has a line, and it is the last", (code, len(row), v["machines"][-1]["id"]), (200, 1, "dougbeacon"))
check("by its fleet name", (row[0]["name"], row[0]["up"], row[0]["seen"], row[0]["state"], row[0]["doors"]),
      ("DOUGBEACON", True, 1_800_000_005.0, "thinking", {"service": True, "lamp": True}))
check("the machines before it are where they were", [m["id"] for m in v["machines"][:4]],
      ["node1", "workstation", "douglas", "dougvoice"])
STATUS["lamp"]["online"] = False
code, v = call("GET", "/api/fleet?token=the-read-token")
row = [m for m in v["machines"] if m["id"] == "dougbeacon"][0]
check("a lamp that does not answer its service is down", (row["up"], row["doors"]), (False, {"service": True, "lamp": False}))
STATUS["lamp"]["online"] = True
STATUS["showing"]["state"] = "<script>alert(1)</script>"
code, v = call("GET", "/api/fleet?token=the-read-token")
check("a state that is not a word is not passed on", [m for m in v["machines"] if m["id"] == "dougbeacon"][0]["state"], "")
STATUS["showing"]["state"] = "thinking"

print("-- dougbeacon answers nonsense --")
SIDE["mode"] = "nonsense"
code, v = call("GET", "/api/beacon?token=the-deck-token")
check("said plainly, and the deck still answers", (code, v["up"], v["installed"]), (200, False, True))
code, v = call("POST", "/api/beacon?token=the-deck-token", {"op": "release"})
check("a change is not claimed", code, 502)
code, v = call("GET", "/api/fleet?token=the-read-token")
check("the fleet says it is down", [m["up"] for m in v["machines"] if m["id"] == "dougbeacon"], [False])
SIDE["mode"] = "ok"

print("-- dougbeacon not there --")
d.DOUGBEACON_SOCKET = os.path.join(tmp, "gone.sock")
code, v = call("GET", "/api/beacon?token=the-deck-token")
check("said plainly", (code, v["installed"], v["up"]), (200, False, False))
code, v = call("POST", "/api/beacon?token=the-deck-token", {"op": "release"})
check("nothing to set", (code, v["installed"]), (503, False))
code, v = call("GET", "/api/fleet?token=the-read-token")
check("and no line in the fleet", [m["id"] for m in v["machines"] if m["id"] == "dougbeacon"], [])

print("-- a socket nobody listens on --")
dead = socket.socket(socket.AF_UNIX)
d.DOUGBEACON_SOCKET = os.path.join(tmp, "dead.sock")
dead.bind(d.DOUGBEACON_SOCKET)
dead.close()
code, v = call("GET", "/api/beacon?token=the-deck-token")
check("installed, not answering", (code, v["installed"], v["up"]), (200, True, False))
code, v = call("GET", "/api/fleet?token=the-read-token")
check("the fleet still answers, with the lamp down",
      (code, [m["up"] for m in v["machines"] if m["id"] == "dougbeacon"]), (200, [False]))

print(f"\n{'FAILED: ' + ', '.join(fails) if fails else 'all passed'}")
sys.exit(1 if fails else 0)
