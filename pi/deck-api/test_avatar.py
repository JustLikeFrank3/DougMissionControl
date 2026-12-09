#!/usr/bin/env python3
"""The avatar routes: Douglas's face is optional, and says so plainly when it
is not there. No Pi, no workstation, no graphics card needed: douglas-avatar
is stood in for by a few lines that speak its frame stream."""
import base64, io, json, os, pathlib, socket, struct, sys, threading, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
os.environ["DEFAULT_SURFACE"] = "evals"
import deck_api as d
d.AVATAR_IDENTITY = "legacy"

fails = []
def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f" want {want!r}"))
    if not ok: fails.append(label)

# -- the stand-in workstation ------------------------------------------------
SEEN = []                      # (method, path, token, turn, bytes of body)
ASKED = []                     # the port each of those came in on: which stand-in was asked
HOUSE = {"on": False}
JPEG = b"\xff\xd8" + b"j" * 30 + b"\xff\xd9"

def frames(n, house=False):
    out = json.dumps({"v": 1, "fps": 25, "turn": "t", "house": house}).encode() + b"\n"
    if house:
        out += struct.pack(">III", 0xFFFFFFFF, 480, 0)
    for i in range(n):
        out += struct.pack(">III", i, i * 40, len(JPEG)) + JPEG
    return out + struct.pack(">III", n, n * 40, 0)

class Workstation(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _reply(self, code, body, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def _seen(self, n=0):
        SEEN.append((self.command, self.path, self.headers.get("Authorization"), self.headers.get("X-Turn"), n))
        ASKED.append(self.server.server_address[1])
    def do_GET(self):
        self._seen()
        if self.headers.get("Authorization") != "Bearer FACE-TOKEN":
            return self._reply(403, b'{"error":"forbidden"}')
        if self.path == "/health":
            return self._reply(200, json.dumps({"ok": True, "renderer": "ditto", "loops": ["idle", "thinking", "bogus"],
                                                "size": 512, "fps": 25, "busy": False, "card_mem_mib": 4800,
                                                "look": "70592be3d5dd2470"}).encode())
        if self.path == "/portrait":
            return self._reply(200, JPEG, "image/jpeg")
        if self.path == "/loop?state=idle":
            return self._reply(200, b"mp4-of-idle", "video/mp4")
        if self.path.startswith("/loop"):
            return self._reply(404, b'{"ok":false}')
        if self.path == "/house/watch":
            if not HOUSE["on"]:
                self.send_response(204); self.send_header("Content-Length", "0"); self.end_headers(); return
            return self._reply(200, frames(2, house=True), "application/x-douglas-frames")
        self._reply(404, b"{}")
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self._seen(len(body))
        if self.path == "/render":
            if not body.startswith(b"RIFF"):
                return self._reply(400, b'{"ok":false}')
            return self._reply(200, frames(3), "application/x-douglas-frames")
        if self.path == "/cancel":
            return self._reply(200, b'{"ok":true,"cancelled":true}')
        self._reply(404, b"{}")

ws = ThreadingHTTPServer(("127.0.0.1", 0), Workstation)
threading.Thread(target=ws.serve_forever, daemon=True).start()

handled = threading.Event()

class ReportedHandler(d.Handler):
    def handle(self):
        try:
            super().handle()
        finally:
            handled.set()

server = d.ThreadingHTTPServer(("127.0.0.1", 0), ReportedHandler)
port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()

def call(path, body=None):
    """(status, content type, bytes, what the journal got)."""
    journal, real = io.StringIO(), sys.stderr
    handled.clear()
    sys.stderr = journal
    try:
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data,
                                     {"Content-Type": "application/json"} if data else {})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                out = (r.status, r.headers.get_content_type(), r.read())
        except urllib.error.HTTPError as e:
            out = (e.code, e.headers.get_content_type(), e.read())
        # The relay logs the completed byte count after writing the response.
        assert handled.wait(5), "the request handler did not finish"
    finally:
        sys.stderr = real
    return out + (journal.getvalue(),)

WAV = b"RIFF" + b"\x00" * 2000
B64 = base64.b64encode(WAV).decode()

print("-- no avatar set up: every screen keeps its voice --")
d.AVATAR_URL, d.AVATAR_TOKEN = "", ""
code, _, body, _ = call("/api/avatar")
check("it says there is none", (code, json.loads(body)), (200, {"configured": False, "up": False}))
check("no portrait", call("/api/avatar/portrait")[0], 404)
check("nothing is drawn", call("/api/avatar/render", {"audio": B64})[0], 404)
check("and the workstation was never asked", SEEN, [])

print("-- set up, and the workstation is there --")
d.AVATAR_URL, d.AVATAR_TOKEN = f"http://127.0.0.1:{ws.server_address[1]}", "FACE-TOKEN"
d._avatar.update(at=0.0, got=None)
code, _, body, _ = call("/api/avatar")
st = json.loads(body)
check("it is up", (code, st["configured"], st["up"], st["renderer"]), (200, True, True, "ditto"))
check("only the loops there are", st["loops"], ["idle", "thinking"])
check("which portrait it is, for a screen to ask by", st["look"], "70592be3d5dd2470")
check("and nothing of the card's is passed on", "card_mem_mib" in st, False)
check("the token went in a header, not the address", (SEEN[-1][1], SEEN[-1][2]), ("/health", "Bearer FACE-TOKEN"))
n = len(SEEN)
call("/api/avatar")
check("asked again at once, it is not asked again", len(SEEN), n)

code, ctype, body, _ = call("/api/avatar/portrait")
check("the portrait", (code, ctype, body), (200, "image/jpeg", JPEG))
code, ctype, body, _ = call("/api/avatar/loop?state=idle")
check("a loop", (code, ctype, body), (200, "video/mp4", b"mp4-of-idle"))
code, ctype, body, _ = call("/api/avatar/loop?state=idle&v=70592be3d5dd2470")
check("asked for by its look, it is the same loop", (code, body, SEEN[-1][1]), (200, b"mp4-of-idle", "/loop?state=idle"))
check("a state that is not one", call("/api/avatar/loop?state=dancing")[0], 400)
check("a loop not drawn yet", call("/api/avatar/loop?state=listening")[0], 404)

print("-- speech drawn --")
code, ctype, body, log = call("/api/avatar/render?token=SECRET-TOKEN", {"audio": B64, "turn": "q-phone-0001"})
check("the frames come back as they were sent", (code, ctype, body), (200, "application/x-douglas-frames", frames(3)))
check("the workstation got the sound itself, and whose turn it was",
      SEEN[-1][:2] + SEEN[-1][3:], ("POST", "/render", "q-phone-0001", len(WAV)))
check("one journal line, of sizes and time", log.strip().startswith(
      "http: /api/avatar/render from 127.0.0.1: 1 KB of speech drawn, 0 KB of frames in "), True)
check("and not the token", "SECRET" in log, False)
check("sound that is not base64", call("/api/avatar/render", {"audio": "not base64!"})[0], 400)
check("no sound at all", call("/api/avatar/render", {"turn": "x"})[0], 400)
check("sound the workstation will not draw", call("/api/avatar/render", {"audio": base64.b64encode(b"junk").decode()})[0], 502)
call("/api/avatar/render", {"audio": B64, "turn": "../../etc"})
check("a turn that is not a name is not passed on", SEEN[-1][3], None)
code, _, body, _ = call("/api/avatar/cancel", {"turn": "q-phone-0001"})
check("cancelling is passed on", (code, json.loads(body), SEEN[-1][1], SEEN[-1][3]),
      (200, {"ok": True, "cancelled": True}, "/cancel", "q-phone-0001"))

print("-- what he is doing, for a face to follow --")
asked = []
real_ws = d._ws_json
def fake_voice(url, payload=None, timeout=3, most=256_000):
    asked.append(url.split("?")[0].rsplit("/", 1)[1])
    return VOICE["says"]
VOICE = {"says": {"state": "thinking", "pending": True, "heard": {"words": 4}, "transcript": ["private"]}}
d._ws_json = fake_voice
d.DOUGLAS_AGENT_TOKEN = "AGENT"
d._avatar_state.update(at=0.0, got=None)
code, _, body, _ = call("/api/avatar/state")
check("one word, whether a yes is waited for and whether a face keeps out of this turn, and nothing else of his",
      (code, json.loads(body), asked), (200, {"state": "thinking", "pending": True, "quiet": False}, ["voice"]))
call("/api/avatar/state")
check("several screens at once are one question", len(asked), 1)


for flag in (True, False):
    VOICE["says"] = {"state":"speaking", "pending":flag, "muted":flag,
                     "recording":{"state":"recording" if flag else "paused","scope":"phone"}}
    d._avatar_state.update(at=0, got=None)
    v = json.loads(call("/api/avatar/state")[2])
    check("recording and approval independently track the real voice brief",
          (v["state"],v["pending"],v.get("muted", False),v["recorder"]),
          ("speaking",flag,flag,"recording" if flag else "paused"))


def face_for(line):
    VOICE["says"] = {"state": "thinking", "pending": False, "line": line}
    d._avatar_state.update(at=0.0, got=None)
    return json.loads(call("/api/avatar/state")[2])


check("as installed the face is for a turn spoken in the house, or asked at the panel or on the phone",
      (sorted(d.FACE_LINES), [face_for(l)["quiet"] for l in ("voice", "deck", "phone", "chat")]),
      (["chat", "deck", "phone", "voice"], [False] * 4))
check("one typed on the chat page, in a code editor or through ChatGPT is somebody at a keyboard somewhere "
      "else: the face keeps out of it, and which line it was is not passed on",
      [face_for(l) for l in ("webui", "editor", "chatgpt")], [{"state": "thinking", "pending": False, "quiet": True}] * 3)
check("a pipeline that does not say which line a turn is on (an older one), or says what is not a line, is "
      "followed as before", [face_for(l)["quiet"] for l in (None, "", 7, ["editor"])], [False] * 4)
STATUS = {}
was_ws = d._ws_json
d._ws_json = lambda url, *a, **k: json.loads(json.dumps(STATUS)) if "/status?" in url else was_ws(url, *a, **k)


def status_quiet(voice):
    STATUS["voice"] = voice
    return d.douglas_status()["voice"]["quiet"]


check("his full status says the same, for the faces on the phone page and in the app",
      [status_quiet({"state": "thinking", "line": "editor"}), status_quiet({"state": "thinking", "line": "voice"}),
       status_quiet({"state": "idle"})], [True, False, False])
STATUS.pop("voice")
check("and a status with no voice in it is passed on as it is", d.douglas_status(), {"agent": True})
d._ws_json = was_ws
real_lines, d.FACE_LINES = d.FACE_LINES, frozenset({"voice"})
check("which lines the face is for is the owner's setting", [face_for(l)["quiet"] for l in ("voice", "phone")],
      [False, True])
d.FACE_LINES = real_lines
def face_with(**more):
    VOICE["says"] = dict({"state": "idle", "pending": False}, **more)
    d._avatar_state.update(at=0.0, got=None)
    return json.loads(call("/api/avatar/state")[2])


check("how his workshop job stands and a cue for his face are one known word each, passed on as they are",
      [(face_with(job=j, expression=e).get("job"), face_with(job=j, expression=e).get("cue"))
       for j, e in (("running", "amused"), ("done", "curious"), ("failed", "exasperated"))],
      [("running", "amused"), ("done", "curious"), ("failed", "exasperated")])
check("anything else is nothing: no other word, no text, no shape it might hide something in",
      [face_with(job=j, expression=e) for j, e in (("finished", "furious"), ("Running", "<b>amused</b>"),
                                                     ({"running": True}, ["amused"]), (1, None))],
      [{"state": "idle", "pending": False, "quiet": False}] * 4)
VOICE["says"] = {"state": "dancing"}
d._avatar_state.update(at=0.0, got=None)
check("a state that is not one is no state", json.loads(call("/api/avatar/state")[2]), {"state": "absent", "pending": False})
VOICE["says"] = None
d._avatar_state.update(at=0.0, got=None)
check("he cannot be asked: absent, and a screen shows no face", json.loads(call("/api/avatar/state")[2])["state"], "absent")
d._ws_json = real_ws

print("-- the house mirror --")
check("nothing being said: nothing to show", call("/api/avatar/house")[0], 204)
HOUSE["on"] = True
code, ctype, body, _ = call("/api/avatar/house")
check("speech in the house, as silent frames", (code, ctype, body), (200, "application/x-douglas-frames", frames(2, house=True)))

print("-- the workstation is off --")
ws.shutdown(); ws.server_close()
d._avatar.update(at=0.0, got=None)
code, _, body, _ = call("/api/avatar")
check("it says so, quickly", (code, json.loads(body)), (200, {"configured": True, "up": False}))
code, _, body, log = call("/api/avatar/render", {"audio": B64})
check("drawing fails cleanly", (code, json.loads(body)["ok"]), (502, False))
check("and the journal says why", "face not drawn" in log, True)
check("the house mirror has nothing", call("/api/avatar/house")[0], 502)

print("-- two names for one workstation --")
# It starts as Windows or as Linux, and is a different machine on the tailnet
# as each: AVATAR_URL names both, and only one ever answers. Here "localhost"
# is its name under Windows and "127.0.0.1" its name under Linux.
was_url = d.AVATAR_URL

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); n = s.getsockname()[1]; s.close()
    return n

def start(n):
    srv = ThreadingHTTPServer(("127.0.0.1", n), Workstation)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

def stop(srv):
    srv.shutdown(); srv.server_close()

def ask():
    """/api/avatar, as if three seconds had passed since it was last asked."""
    d._avatar.update(at=0.0, got=None)
    _, _, body, log = call("/api/avatar")
    return json.loads(body), log

def asked_since(n):
    return ["windows" if a == win_port else "linux" if a == lin_port else a for a in ASKED[n:]]

d.AVATAR_URL = " http://a.example:9112/ ,http://b.example:9112//   http://c.example:9112 "
check("spaces between them, a comma taken for one, and no stroke left on the end",
      d.avatar_addresses(), ("http://a.example:9112", "http://b.example:9112", "http://c.example:9112"))
check("the first is the one in use", d.avatar_address(), "http://a.example:9112")
d._avatar_missed("http://a.example:9112"); d._avatar_missed("http://a.example:9112")
check("two requests that failed in one outage move it on once, not twice", d.avatar_address(), "http://b.example:9112")
d._avatar_missed("http://nowhere.example:9112")
check("and one that failed at an address no longer in use moves nothing", d.avatar_address(), "http://b.example:9112")
d._avatar_missed("http://b.example:9112"); d._avatar_missed("http://c.example:9112")
check("after the last comes the first again", d.avatar_address(), "http://a.example:9112")
d._avatar_missed("http://a.example:9112")
d.AVATAR_URL = "http://c.example:9112 http://a.example:9112"
check("a setting that is not what it was begins at its first", d.avatar_address(), "http://c.example:9112")
d.AVATAR_URL = " , "
n = len(SEEN)
check("nothing but spaces and commas is no address: there is no face, as with none set",
      (ask()[0], call("/api/avatar/portrait")[0], call("/api/avatar/render", {"audio": B64})[0],
       call("/api/avatar/cancel", {"turn": "x"})[0], len(SEEN) - n),
      ({"configured": False, "up": False}, 404, 404, 404, 0))

win_port, lin_port = free_port(), free_port()
windows, linux = f"http://localhost:{win_port}", f"http://127.0.0.1:{lin_port}"
lin = start(lin_port)
d.AVATAR_URL = f"{windows} {linux}/"
n = len(ASKED)
st, log = ask()
check("under Linux, asked for the first time: its Windows name does not answer, and that is all this asking says",
      (st, asked_since(n), "answers at" in log), ({"configured": True, "up": False}, [], False))
st, log = ask()
check("the asking after finds it under its other name, and says which",
      (st["up"], st["node"], asked_since(n)), (True, "127.0.0.1", ["linux"]))
check("the journal says so once, by name, without the token",
      (log.count("avatar: his face answers at 127.0.0.1"), "FACE-TOKEN" in log), (1, False))
n = len(ASKED)
st, log = ask()
code, _, body, _ = call("/api/avatar/portrait")
check("and it is kept: the next asking and the portrait go there, and nothing more is said",
      (st["up"], code, body, asked_since(n), "answers at" in log), (True, 200, JPEG, ["linux", "linux"], False))
code, ctype, body, _ = call("/api/avatar/render", {"audio": B64, "turn": "q-phone-0002"})
check("speech is drawn there", (code, body, asked_since(n)[-1], SEEN[-1][1]), (200, frames(3), "linux", "/render"))

n = len(ASKED)
check("a loop it has not drawn is a no from the face", call("/api/avatar/loop?state=listening")[0], 404)
d.AVATAR_TOKEN = "NOT-THE-TOKEN"
st, _ = ask()
check("and so is a token it does not know", st, {"configured": True, "up": False})
d.AVATAR_TOKEN = "FACE-TOKEN"
st, _ = ask()
check("a no is an answer: it is still asked at the same name", (st["up"], asked_since(n)), (True, ["linux"] * 3))

# Restarted, as Windows.
stop(lin)
win = start(win_port)
n = len(ASKED)
st, log = ask()
check("it has gone from its Linux name: this asking says it is not there, and asks nowhere else",
      (st, asked_since(n)), ({"configured": True, "up": False}, []))
st, log = ask()
check("and the next finds it as Windows", (st["up"], st["node"], asked_since(n)), (True, "localhost", ["windows"]))
check("which the journal says, once", log.count("avatar: his face answers at localhost"), 1)

# Restarted as Linux again, and the first thing asked of it is to draw.
stop(win)
lin = start(lin_port)
n = len(ASKED)
code, _, body, log = call("/api/avatar/render", {"audio": B64})
check("speech that could not be handed over is not drawn, and is not sent a second time",
      (code, json.loads(body)["ok"], "face not drawn" in log, asked_since(n)), (502, False, True, []))
code, _, body, _ = call("/api/avatar/render", {"audio": B64})
check("the speech after it is", (code, body, asked_since(n)), (200, frames(3), ["linux"]))

# Off altogether.
stop(lin)
turns = []
for _ in range(4):
    turns.append((d.avatar_address() == windows, ask()))
check("off: each asking is of one name, turn about, and each says only that it is not there",
      ([t[0] for t in turns], [t[1][0] for t in turns]), ([False, True, False, True], [{"configured": True, "up": False}] * 4))
check("and the journal is not told of every name tried", [("answers at" in t[1][1]) for t in turns], [False] * 4)

# One name, as it has always been.
lin = start(lin_port)
d.AVATAR_URL = linux + "/"
n = len(ASKED)
st, log = ask()
check("one address: found at once, at its own path, and the journal has nothing new to say",
      (st["up"], st["node"], asked_since(n), SEEN[-1][1], "answers at" in log), (True, "127.0.0.1", ["linux"], "/health", False))
stop(lin)
st, _ = ask()
check("off, it is not there, and there is nowhere else to ask",
      (st, d.avatar_address(), ask()[0]), ({"configured": True, "up": False}, linux, {"configured": True, "up": False}))
d.AVATAR_URL = was_url
d._avatar.update(at=0.0, got=None)

print("-- a token is needed from anywhere but this Pi --")
real = d.Handler._proxied
d.Handler._proxied = lambda self: "100.64.0.9"
d.DECK_TOKEN = "DECK"
check("status", call("/api/avatar")[0], 403)
check("portrait", call("/api/avatar/portrait")[0], 403)
check("render", call("/api/avatar/render", {"audio": B64})[0], 403)
check("what he is doing", call("/api/avatar/state")[0], 403)
check("with it", call("/api/avatar?token=DECK")[0], 200)
d.Handler._proxied = real

print("-- canonical robot fallback and legacy isolation --")
d.AVATAR_IDENTITY = "robot"
d.ROBOT_PORTRAIT = pathlib.Path(__file__).resolve().parents[1] / "deck-ui/assets/douglas-robot.jpg"
d.AVATAR_URL = ""
st = json.loads(call("/api/avatar")[2])
check("robot is usable without workstation", (st["up"], st["animated"], st["identity"]), (True, False, "robot"))
check("canonical derivative served locally", call("/api/avatar/portrait")[2] == d.ROBOT_PORTRAIT.read_bytes(), True)
check("no render without animated worker", call("/api/avatar/render", {"audio": B64})[0], 404)
d.AVATAR_URL = was_url
d._avatar.update(at=0, got=None)
check("legacy upstream cannot draw canonical robot", json.loads(call("/api/avatar")[2])["animated"], False)

server.shutdown()
print(f"\n{'ALL PASS' if not fails else str(len(fails)) + ' FAILED: ' + ', '.join(fails)}")
sys.exit(1 if fails else 0)
