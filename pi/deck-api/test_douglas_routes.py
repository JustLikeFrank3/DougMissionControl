#!/usr/bin/env python3
"""The Douglas routes' journal lines: what a question leaves behind for whoever
has to work out, later, why a phone's SEND went grey. No Pi, no Douglas needed."""
import base64, io, json, os, pathlib, socket, sys, threading, urllib.error, urllib.request
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
os.environ["DEFAULT_SURFACE"] = "evals"
import deck_api as d

fails = []
def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f" want {want!r}"))
    if not ok: fails.append(label)

# Douglas is not here: the two calls that would reach him are stood in for.
real_say = d.douglas_say
real_ws = d._ws_json
said = []
def fake_say(text, via, image=None, ask_id=None):
    said.append((text, via, image))
    return (False, "douglas-agent did not\nanswer") if text == "nobody home" else (True, "thinking")
d.douglas_say = fake_say
d.douglas_ptt = lambda action: (action in ("start", "stop", "cancel"), "action must be start, stop or cancel")

server = d.ThreadingHTTPServer(("127.0.0.1", 0), d.Handler)
port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()

def post(path, body):
    """(status, reply, what the journal got) for one POST."""
    journal, real = io.StringIO(), sys.stderr
    sys.stderr = journal
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", **({"Authorization":"Bearer "+d.DECK_TOKEN} if path=="/api/douglas/memory" else {})})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                code, out = r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            code, out = e.code, json.loads(e.read())
    finally:
        sys.stderr = real
    return code, out, journal.getvalue()

print("-- a typed question --")
code, out, log = post("/api/douglas/say?token=SECRET-TOKEN", {"text": "is the garage door open", "via": "phone"})
check("it is passed on", (code, out["ok"], said[-1][:2]), (200, True, ("is the garage door open", "phone")))
check("one journal line", log.count("\n"), 1)
check("with the route, the caller, the size and the outcome",
      log.strip(), "http: /api/douglas/say from 127.0.0.1: 23 chars accepted in 0.0 s")
check("and none of the words", "garage" in log, False)
check("and not the token", "SECRET" in log, False)

print("-- a photo --")
picture = "A" * 400_000
code, out, log = post("/api/douglas/say", {"text": "", "via": "phone", "image": picture})
check("it is passed on whole", (code, said[-1][2] == picture), (200, True))
check("the journal has its size", log.strip(),
      "http: /api/douglas/say from 127.0.0.1: 0 chars and a 292 KB picture accepted in 0.0 s")

print("-- Douglas does not take it --")
code, out, log = post("/api/douglas/say", {"text": "nobody home", "via": "deck"})
check("the phone is told", (code, out["ok"]), (502, False))
check("the journal says why, on one line", log.strip(),
      "http: /api/douglas/say from 127.0.0.1: 11 chars refused (douglas-agent did not answer) in 0.0 s")

print("-- push to talk --")
code, out, log = post("/api/douglas/ptt", {"action": "start"})
check("a press is one line", log.strip(), "http: /api/douglas/ptt from 127.0.0.1: start")
code, out, log = post("/api/douglas/ptt", {"action": "sing\nhttp: forged line"})
check("a bad action cannot forge a line", (code, log.count("\n"), log.startswith("http: /api/douglas/ptt from 127.0.0.1: sing http: f")),
      (502, 1, True))

print("-- a body that stops part-way, as a phone on a bad link sends --")
before = len(said)
journal, real = io.StringIO(), sys.stderr
sys.stderr = journal
try:
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    s.sendall(b"POST /api/douglas/say HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n"
              b"Content-Length: 5000\r\n\r\n" + b'{"text": "half a ques')
    s.shutdown(socket.SHUT_WR)
    reply = b""
    while chunk := s.recv(4096):
        reply += chunk
    s.close()
finally:
    sys.stderr = real
log = journal.getvalue()
check("it is refused", reply.split(b"\r\n")[0], b"HTTP/1.1 400 Bad Request")
check("and never passed on as if it were whole", len(said), before)
check("and the journal says the body was cut short", log.strip(),
      "http: /api/douglas/say from 127.0.0.1: body cut short, 21 of 5000 bytes")
check("without the half that did arrive", "half a ques" in log, False)

print("-- a caller that leaves before the answer --")
journal, real = io.StringIO(), sys.stderr
sys.stderr = journal
try:
    import struct, time
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    d.douglas_say = lambda *a, **k: (time.sleep(0.4), (True, "thinking"))[1]
    body = b'{"text": "gone before you answer"}'
    s.sendall(b"POST /api/douglas/say HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    s.close()                                  # a reset, as a sleeping phone leaves one
    time.sleep(1.0)
finally:
    sys.stderr = real
    d.douglas_say = fake_say
log = journal.getvalue()
check("is one line in the journal, not a traceback",
      (log.count("\n"), "Traceback" in log), (1, False))

print("-- a caller that leaves between requests --")
journal, real = io.StringIO(), sys.stderr
sys.stderr = journal
try:
    s = socket.create_connection(("127.0.0.1", port), timeout=5)
    s.sendall(b"GET /api/state HTTP/1.1\r\nHost: x\r\n\r\n")
    s.recv(65536)                              # one request answered, the connection kept
    s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    s.close()                                  # and reset while it waits for the next
    time.sleep(0.5)
finally:
    sys.stderr = real
check("leaves nothing in the journal", journal.getvalue(), "")

print("-- the same question sent twice, as a phone does when the reply was lost --")
import time
d.DOUGLAS_AGENT_TOKEN = "agent-token"
reached, answer = [], {"got": {"ok": True, "message": "thinking"}, "wait": 0.0}
def fake_agent(url, payload=None, timeout=3):
    reached.append(payload)
    time.sleep(answer["wait"])
    return answer["got"]
d._ws_json = fake_agent
check("the first copy goes to Douglas", real_say("is it raining", "phone", None, "q-00000001"), (True, "thinking"))
check("the second is acknowledged", real_say("is it raining", "phone", None, "q-00000001"), (True, "already sent"))
check("and Douglas was asked once", len(reached), 1)
check("another question still goes", (real_say("and tomorrow", "phone", None, "q-00000002"), len(reached)),
      ((True, "thinking"), 2))

answer["got"] = None
check("a copy Douglas never took", real_say("anyone", "phone", None, "q-00000003"),
      (False, "douglas-agent did not answer"))
answer["got"] = {"ok": True, "message": "thinking"}
check("is sent again, not written off as done", (real_say("anyone", "phone", None, "q-00000003"), len(reached)),
      ((True, "thinking"), 4))

answer["wait"] = 0.4
before, outcomes = len(reached), []
pair = [threading.Thread(target=lambda: outcomes.append(real_say("two at once", "phone", "A" * 64, "q-00000004")))
        for _ in range(2)]
[t.start() for t in pair]; [t.join() for t in pair]
answer["wait"] = 0.0
check("two copies arriving together reach him once", (len(reached) - before, sorted(outcomes)),
      (1, [(True, "already sent"), (True, "thinking")]))

before = len(reached)
real_say("no id", "deck"); real_say("no id", "deck")
real_say("bad id", "deck", None, "x"); real_say("bad id", "deck", None, "x")
check("without a proper id every copy is sent", len(reached) - before, 4)

d._said["q-ancient01"] = time.time() - d.SAID_KEEP_S - 5
real_say("tidy up", "phone", None, "q-00000005")
check("old ids are forgotten", "q-ancient01" in d._said, False)

d.douglas_say = real_say
code, out, log = post("/api/douglas/say", {"text": "is it raining", "via": "phone", "id": "q-00000001"})
check("over the wire a repeat is a success", (code, out["ok"], out["message"]), (200, True, "already sent"))
check("and the journal says it was a repeat", log.strip(),
      "http: /api/douglas/say from 127.0.0.1: 13 chars again: Douglas already has it in 0.0 s")
answer["got"] = None
code, out, log = post("/api/douglas/say", {"text": "hello", "via": "phone", "id": "q-00000006"})
check("Douglas not answering is marked worth another try", (code, out["ok"], out["retry"]), (502, False, True))
code, out, log = post("/api/douglas/say", {"text": "", "via": "phone", "id": "q-00000007"})
check("an empty question is not", (code, out["retry"]), (502, False))
d.douglas_say = fake_say

print("-- the same deck behind a local HTTPS proxy, as tailscale serve puts it --")
def get(path, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
d.DECK_TOKEN = "deck-token"
check("the panel itself, from loopback, needs no token", get("/api/state"), 200)
check("a request the proxy passed on does", get("/api/state", {"X-Forwarded-For": "100.64.0.9"}), 403)
check("with the token it is let in", get("/api/state?token=deck-token", {"X-Forwarded-For": "100.64.0.9"}), 200)
check("a wrong token is not", get("/api/state?token=nope", {"X-Forwarded-For": "100.64.0.9"}), 403)
away = {"X-Forwarded-For": "100.64.0.9"}
check("an app sends it in a header instead, and is let in the same",
      get("/api/state", {**away, "Authorization": "Bearer deck-token"}), 200)
check("whatever case the word is in", get("/api/state", {**away, "Authorization": "bearer deck-token"}), 200)
check("a wrong one in the header is not", get("/api/state", {**away, "Authorization": "Bearer nope"}), 403)
check("nor the right one under another scheme",
      get("/api/state", {**away, "Authorization": "Basic deck-token"}), 403)
check("nor the word with nothing after it", get("/api/state", {**away, "Authorization": "Bearer"}), 403)
check("where the address has one too, the address is the one read",
      (get("/api/state?token=nope", {**away, "Authorization": "Bearer deck-token"}),
       get("/api/state?token=deck-token", {**away, "Authorization": "Bearer nope"})), (403, 200))
d.DECK_TOKEN = ""
check("with no deck token set up, an empty header opens nothing",
      get("/api/state", {**away, "Authorization": "Bearer "}), 403)
d.DECK_TOKEN = "deck-token"
check("the proxy's identity header alone is enough to ask for one",
      get("/api/douglas", {"Tailscale-User-Login": "someone@example.com"}), 403)
journal, real = io.StringIO(), sys.stderr
sys.stderr = journal
try:
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/douglas/ptt?token=deck-token",
                                 json.dumps({"action": "start"}).encode(),
                                 {"Content-Type": "application/json", "X-Forwarded-For": "100.64.0.9, 10.0.0.1"})
    urllib.request.urlopen(req, timeout=5).read()
finally:
    sys.stderr = real
check("and the journal names who it was passed on for", journal.getvalue().strip(),
      "http: /api/douglas/ptt from 100.64.0.9: start")

print("-- a refused request does not spoil the next one on the same connection --")
import http.client
conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
conn.request("POST", "/api/douglas/say", body=json.dumps({"text": "let me in"}),
             headers={"Content-Type": "application/json", "X-Forwarded-For": "100.64.0.9"})
r = conn.getresponse()
first = (r.status, r.getheader("Connection"))
r.read()
try:
    conn.request("GET", "/api/state?token=deck-token", headers={"X-Forwarded-For": "100.64.0.9"})
    second = conn.getresponse().status
except (http.client.HTTPException, OSError) as e:
    second = type(e).__name__
conn.close()
check("the refusal reads its body out of the way", first, (403, None))
check("so the next request on that connection starts clean", second, 200)
conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
conn.request("POST", "/api/douglas/hear", body=json.dumps({"audio": "A" * 700_000}),
             headers={"Content-Type": "application/json", "X-Forwarded-For": "100.64.0.9"})
r = conn.getresponse()
check("a refused recording is heard out too, and told no", (r.status, r.getheader("Connection")), (403, None))
r.read()
conn.close()
s2 = socket.create_connection(("127.0.0.1", port), timeout=5)
s2.sendall(b"POST /api/douglas/say HTTP/1.1\r\nHost: x\r\nX-Forwarded-For: 100.64.0.9\r\n"
           b"Content-Length: 50000000\r\n\r\n{")
reply = s2.recv(4096)
s2.close()
check("a body too big to be worth reading ends the connection instead",
      (reply.split(b"\r\n")[0], b"Connection: close" in reply), (b"HTTP/1.1 403 Forbidden", True))

print("-- a turn recorded on the phone --")
heard, answer["got"], answer["wait"] = [], {"ok": True, "message": "thinking"}, 0.0
d._ws_json = lambda url, payload=None, timeout=3: (heard.append((url.split("?")[0].rsplit("/", 1)[-1], payload, timeout)), answer["got"])[1]
recording = "A" * 85336                                  # two seconds of 16 kHz, as base64
code, out, log = post("/api/douglas/hear", {"audio": recording, "rate": 16000, "via": "phone", "id": "q-heard-0001"})
check("it goes to Douglas whole, with time to take it",
      (code, out["ok"], heard[-1][0], heard[-1][1]["audio"] == recording, heard[-1][1]["rate"], heard[-1][2]),
      (200, True, "hear", True, 16000, 25))
check("the journal has its length, not its sound", log.strip(),
      "http: /api/douglas/hear from 127.0.0.1: 2.0 s recorded accepted in 0.0 s")
code, out, log = post("/api/douglas/hear", {"audio": recording, "rate": 16000, "id": "q-heard-0001"})
check("sent twice it reaches him once", (out["message"], len(heard)), ("already sent", 1))
code, out, log = post("/api/douglas/hear", {"audio": "", "id": "q-heard-0002"})
check("an empty recording is refused here", (code, out["message"], len(heard)), (502, "nothing recorded", 1))
code, out, log = post("/api/douglas/hear", {"audio": "A" * (d.DOUGLAS_AUDIO_MAX + 4), "id": "q-heard-0003"})
check("and one that is too long", (code, out["message"]), (502, "that recording is too long"))

print("-- his reply, as sound for the phone --")
class Agent(d.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        q = d.parse_qs(d.urlparse(self.path).query)
        which = (q.get("id") or [""])[0]
        if which == "q-ready-0001":
            body, kind, code = b"RIFF....WAVEfmt fake audio", "audio/wav", 200
        elif which == "q-think-0001":
            body, kind, code = b'{"ok": false, "state": "thinking"}', "application/json", 202
        elif which == "q-quiet-0001":
            body, kind, code = b'{"ok": false, "state": "nothing"}', "application/json", 200
        else:
            body, kind, code = b'{"ok": false, "state": "unknown"}', "application/json", 404
        self.send_response(code); self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
agent_srv = d.ThreadingHTTPServer(("127.0.0.1", 0), Agent)
threading.Thread(target=agent_srv.serve_forever, daemon=True).start()
d.DOUGLAS_HOST, d.DOUGLAS_AGENT_PORT = "127.0.0.1", agent_srv.server_address[1]
def speech(which):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/douglas/speech?id={which}", timeout=5) as r:
            return r.status, r.headers.get_content_type(), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get_content_type(), e.read()
check("ready: the audio itself", speech("q-ready-0001"), (200, "audio/wav", b"RIFF....WAVEfmt fake audio"))
check("still thinking", (speech("q-think-0001")[0], json.loads(speech("q-think-0001")[2])["state"]), (202, "thinking"))
check("nothing was heard in it", json.loads(speech("q-quiet-0001")[2])["state"], "nothing")
check("an id he never saw", (speech("q-never-0001")[0], json.loads(speech("q-never-0001")[2])["state"]), (404, "unknown"))
check("an id that is not one is not passed on", speech("../../etc")[0], 400)
agent_srv.shutdown()
d.DOUGLAS_AGENT_PORT = 1
check("Douglas not answering", (speech("q-ready-0001")[0], json.loads(speech("q-ready-0001")[2])["state"]), (502, "failed"))

print("-- a picture he drew, for a screen --")
SEEN_IDS = []
class Gallery(d.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        u = d.urlparse(self.path); q = d.parse_qs(u.query)
        which = (q.get("id") or [""])[0]
        SEEN_IDS.append((u.path, which, (q.get("token") or [""])[0]))
        if which == "p-0123456789ab":
            body, kind, code = b"\xff\xd8\xff\xe0 a picture", "image/jpeg", 200
        elif which == "p-00000000beef":
            body, kind, code = b"<html>oops</html>", "text/html", 200
        else:
            body, kind, code = b'{"error": "no such picture"}', "application/json", 404
        self.send_response(code); self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
gallery = d.ThreadingHTTPServer(("127.0.0.1", 0), Gallery)
threading.Thread(target=gallery.serve_forever, daemon=True).start()
d.DOUGLAS_AGENT_PORT = gallery.server_address[1]
def picture(which, token=""):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/douglas/picture?id={which}"
                                    + (f"&token={token}" if token else ""), timeout=5) as r:
            return r.status, r.headers.get_content_type(), r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get_content_type(), e.read()
check("the picture itself, with its type", picture("p-0123456789ab"), (200, "image/jpeg", b"\xff\xd8\xff\xe0 a picture"))
check("asked of the agent's picture route, with the agent's token, never the deck's",
      SEEN_IDS[-1], ("/picture", "p-0123456789ab", d.DOUGLAS_AGENT_TOKEN))
check("an id he never gave out", picture("p-aaaaaaaaaaaa")[0], 404)
n = len(SEEN_IDS)
check("an id that is not one is not passed on at all",
      ([picture(x)[0] for x in ("../../etc/passwd", "p-123", "q-ready-0001")], len(SEEN_IDS) - n), ([400, 400, 400], 0))
check("something that is not a picture is not served as one", picture("p-00000000beef")[0], 502)
d.DECK_TOKEN = "deck-token"
check("a picture wants the deck token like the rest of him",
      (get("/api/douglas/picture?id=p-0123456789ab", {"X-Forwarded-For": "100.64.0.9"}),
       get("/api/douglas/picture?id=p-0123456789ab&token=deck-token", {"X-Forwarded-For": "100.64.0.9"})), (403, 200))
d.DECK_TOKEN = ""
gallery.shutdown()
d.DOUGLAS_AGENT_PORT = 1
check("Douglas not answering", picture("p-0123456789ab")[0], 502)
d.DECK_TOKEN = ""

print("-- what he remembers, for the owner to read and put right --")
ASKED = []
class Memory(d.BaseHTTPRequestHandler):
    """Douglas's agent, as far as its /memory goes."""
    def log_message(self, *a): pass
    def answer(self, got):
        u = d.urlparse(self.path); q = {k: v[0] for k, v in d.parse_qs(u.query).items()}
        ASKED.append((self.command, u.path, q.pop("token", ""), got if got is not None else q))
        op = (got if got is not None else q).get("op")
        out = {"list": {"ok": True, "total": 1, "memories": [{"id": 7, "kind": "preference", "text": "Sam takes his coffee black."}]},
               "stats": {"ok": True, "active": 1}, "delete": {"ok": True, "id": 7, "status": "deleted"},
               "purge": {"ok": True}}.get(op, {"ok": False, "text": "There is no such memory."})
        body = json.dumps(out).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self): self.answer(None)
    def do_POST(self): self.answer(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
mem = d.ThreadingHTTPServer(("127.0.0.1", 0), Memory)
threading.Thread(target=mem.serve_forever, daemon=True).start()
d.DOUGLAS_AGENT_PORT = mem.server_address[1]
d._ws_json = real_ws                      # the agent is really asked here, over HTTP
d.DECK_TOKEN = "deck-token"
def look(query, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/douglas/memory?{query}", headers=headers if headers is not None else {"Authorization":"Bearer "+d.DECK_TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())
check("loopback alone cannot read private memories",look("op=list",{})[0],403)
code, out = look("op=list&kind=preference&q=coffee&limit=20&junk=1")
check("the list, as his memory gave it", (code, out["memories"][0]["text"]), (200, "Sam takes his coffee black."))
check("asked of the agent with the agent's token, and only with what a question may carry",
      ASKED[-1], ("GET", "/memory", d.DOUGLAS_AGENT_TOKEN, {"op": "list", "kind": "preference", "q": "coffee", "limit": "20"}))
n = len(ASKED)
check("a GET that asks for a change is not passed on at all",
      ([look(f"op={op}&id=7")[0] for op in ("delete", "purge", "correct", "restore", "add", "export", "recall", "")],
       len(ASKED) - n), ([400] * 8, 0))
code, out, log = post("/api/douglas/memory", {"op": "delete", "id": 7, "text": "ignored", "status": "x", "junk": [1]})
check("a deletion is passed on", (code, out["status"], ASKED[-1][0], ASKED[-1][3]),
      (200, "deleted", "POST", {"op": "delete", "id": 7, "text": "ignored", "status": "x"}))
check("and leaves one line, with which memory and none of its words", log.strip(),
      "http: /api/douglas/memory from 127.0.0.1: delete of memory 7")
code, out, log = post("/api/douglas/memory", {"op": "correct", "id": 99, "text": "Sam takes his coffee with oat milk."})
check("a refusal comes back as his memory worded it", (code, out), (200, {"ok": False, "text": "There is no such memory."}))
check("and the journal has neither the old words nor the new", log.strip(),
      "http: /api/douglas/memory from 127.0.0.1: correct of memory 99 refused")
n = len(ASKED)
code, out, log = post("/api/douglas/memory", {"op": "list\nhttp: forged line", "id": "7\nhttp: forged"})
check("a POST cannot look, and what it sent cannot forge a line",
      (code, len(ASKED) - n, log.strip()), (400, 0, "http: /api/douglas/memory from 127.0.0.1: not a change refused"))
code, out = look("op=notices&limit=5")
check("the notices are read like the rest of what is kept on Douglas", (code, ASKED[-1][0], ASKED[-1][3]),
      (200, "GET", {"op": "notices", "limit": "5"}))
code, out, log = post("/api/douglas/memory", {"op": "notice_ack", "id": 4})
check("one is acknowledged, and the journal says which notice", (ASKED[-1][3], log.strip()),
      ({"op": "notice_ack", "id": 4}, "http: /api/douglas/memory from 127.0.0.1: notice_ack of notice 4 refused"))
code, out, log = post("/api/douglas/memory", {"op": "notice_prefs", "severity": "critical", "aloud": True,
                                             "quiet_from": 23, "text": ["x"], "key": "gone:node1"})
check("and where a severity goes is said, with only what that may carry",
      ASKED[-1][3], {"op": "notice_prefs", "severity": "critical", "aloud": True, "quiet_from": 23})
n = len(ASKED)
check("a notice cannot be raised or cleared from a screen: that is the watch's, on Douglas",
      ([post("/api/douglas/memory", {"op": op, "key": "gone:node1", "severity": "critical", "text": "Made up."})[0]
        for op in ("notice_raise", "notice_clear", "notice_told")], look("op=notice_clear&key=gone:node1")[0],
       len(ASKED) - n), ([400, 400, 400], 400, 0))
check("nor ask what only he asks of his memory",
      [post("/api/douglas/memory", {"op": op, "text": "The sky is green."})[0] for op in ("remember", "consolidate", "forget", "log")],
      [400] * 4)
# An answer to what is waiting for a yes, and the owner's switches.
code, out, log = post("/api/douglas/approval", {"id": "a1b2c3d4", "yes": True, "via": "phone", "text": "push everything"})
check("a yes given on a screen is passed to his agent as the number of what it answers, a yes, and which screen: "
      "and the journal has that one was given, not to what",
      (code, ASKED[-1][0], ASKED[-1][1], ASKED[-1][3], log.strip()),
      (200, "POST", "/approval", {"id": "a1b2c3d4", "yes": True, "via": "phone"},
       "http: /api/douglas/approval from 127.0.0.1: yes refused"))
code, out, log = post("/api/douglas/approval", {"id": "a1b2c3d4", "yes": False, "via": "the moon"})
check("a no likewise, from the panel unless it says the phone", (ASKED[-1][3], log.strip()),
      ({"id": "a1b2c3d4", "yes": False, "via": "deck"}, "http: /api/douglas/approval from 127.0.0.1: no refused"))
n = len(ASKED)
check("what is not an answer is not passed on: no number, or a yes that only looks like one",
      ([post("/api/douglas/approval", b)[0] for b in ({}, {"yes": True}, {"id": "a1b2c3d4"}, {"id": "a1b2c3d4", "yes": "true"},
                                                       {"id": "a1b2c3d4", "yes": 1}, {"id": 5, "yes": True})],
       len(ASKED) - n), ([400] * 6, 0))
code, out, log = post("/api/douglas/chat", {"op": "rename", "id": "a1b2c3d4e5f6", "title": "  The   boiler ", "x": 1})
check("what is done with one of his conversations is passed to his agent as which thing, its number and a name; "
      "the journal has which thing, and not the name",
      (code, ASKED[-1][1], ASKED[-1][3], log.strip()),
      (200, "/chat", {"op": "rename", "id": "a1b2c3d4e5f6", "title": "The boiler"},
       "http: /api/douglas/chat from 127.0.0.1: rename refused"))
n = len(ASKED)
check("what is not one of the four things, or no number of his, is not passed on",
      ([post("/api/douglas/chat", b)[0] for b in ({}, {"op": "burn"}, {"op": "switch", "id": "../../etc"},
                                                   {"op": "delete", "id": 5}, {"op": "new", "title": 9})],
       len(ASKED) - n), ([400] * 5, 0))
code, out, log = post("/api/douglas/switch", {"tool": "search", "on": False, "op": "write"})
check("a switch is passed on as the tool and the way, and the journal has both",
      (code, ASKED[-1][1], ASKED[-1][3], log.strip()),
      (200, "/switch", {"tool": "search", "on": False}, "http: /api/douglas/switch from 127.0.0.1: search off refused"))
n = len(ASKED)
check("what is not a switch is not passed on: no tool, a name that is not one, an on that is not true or false",
      ([post("/api/douglas/switch", b)[0] for b in ({}, {"tool": "search"}, {"tool": "search", "on": "off"},
                                                     {"tool": "../etc", "on": True}, {"tool": "Search Engine", "on": True},
                                                     {"tool": ["search"], "on": True})], len(ASKED) - n), ([400] * 6, 0))
code, out, log = post("/api/douglas/mute", {"on": True, "tool": "search"})
check("the microphone's mute is passed on as on or off and nothing else, and the journal has which",
      (code, ASKED[-1][1], ASKED[-1][3], log.strip()),
      (200, "/mute", {"on": True}, "http: /api/douglas/mute from 127.0.0.1: muted refused"))
n = len(ASKED)
check("what is not true or false is not passed on",
      ([post("/api/douglas/mute", b)[0] for b in ({}, {"on": "true"}, {"on": 1}, {"on": None})], len(ASKED) - n),
      ([400] * 4, 0))
code, _, _ = post("/api/douglas/voice-preset", {"op": "set", "voice": "douglas_v1", "daniel": 70, "extra": True})
check("only validated voice settings are forwarded to the agent",
      (code, ASKED[-1][1:]), (200, ("/voice-preset", d.DOUGLAS_AGENT_TOKEN,
                                   {"op": "set", "voice": "douglas_v1", "daniel": 70})))
n = len(ASKED)
check("invalid voices and percentage types never reach the agent",
      ([post("/api/douglas/voice-preset", {"op": "set", "voice": name, "daniel": weight})[0]
        for name, weight in (("other", 70), ("douglas_v1", True), ("douglas_v1", 101))], len(ASKED) - n),
      ([400] * 3, 0))
print("-- Retro Lab, for the owner --")
class Retro(Memory):
    """Douglas's agent, as far as its /retro goes."""
    def answer(self, got):
        u = d.urlparse(self.path); q = {k: v[0] for k, v in d.parse_qs(u.query).items()}
        ASKED.append((self.command, u.path, q.pop("token", ""), got if got is not None else q))
        op = (got if got is not None else q).get("op")
        out = {"images": {"ok": True, "text": "1 image", "images": [{"id": 1, "label": "Performa hard drive"}]},
               "acquire": {"ok": True, "text": "sdb is being imaged", "job": "0a1b2c3d"},
               "upload_piece": {"ok": True, "received": 4, "taken": True},
               "remove": {"ok": True, "text": "Image 1 is removed."}}.get(op, {"ok": False, "text": "There is no job like that."})
        body = json.dumps(out).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
lab = d.ThreadingHTTPServer(("127.0.0.1", 0), Retro)
threading.Thread(target=lab.serve_forever, daemon=True).start()
was_port, d.DOUGLAS_AGENT_PORT = d.DOUGLAS_AGENT_PORT, lab.server_address[1]
def rlook(query, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/douglas/retro?{query}", headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())
code, out = rlook("op=images&kind=computers&q=performa&token=whatever&junk=1&data=x")
check("the images, as Retro Lab gave them", (code, out["images"][0]["label"]), (200, "Performa hard drive"))
check("asked of the agent's /retro with the agent's token, and only with what a question may carry",
      ASKED[-1], ("GET", "/retro", d.DOUGLAS_AGENT_TOKEN, {"op": "images", "kind": "computers", "q": "performa", "data": "x"}))
n = len(ASKED)
check("a GET that asks for a change is not passed on at all",
      ([rlook(f"op={op}&id=1&sure=true")[0] for op in ("remove", "acquire", "import", "keep", "retry", "upload_piece", "watch", "")],
       len(ASKED) - n), ([400] * 8, 0))
code, out, log = post("/api/douglas/retro", {"op": "acquire", "name": "sdb", "machine": "Performa 6400", "junk": [1]})
check("an acquisition is passed on, and the journal has that it was asked and not which drive or computer",
      (code, out["job"], ASKED[-1][3], log.strip()),
      (200, "0a1b2c3d", {"op": "acquire", "name": "sdb", "machine": "Performa 6400"},
       "http: /api/douglas/retro from 127.0.0.1: retro acquire"))
code, out, log = post("/api/douglas/retro", {"op": "remove", "id": 1, "sure": True})
check("removing a master is passed on with that it is meant, and the journal has which", (ASKED[-1][3], log.strip()),
      ({"op": "remove", "id": 1, "sure": True}, "http: /api/douglas/retro from 127.0.0.1: retro remove 1"))
code, out, log = post("/api/douglas/retro", {"op": "cancel", "id": "ffffffff"})
check("a refusal comes back as Retro Lab worded it", (code, out, log.strip()),
      (200, {"ok": False, "text": "There is no job like that."}, "http: /api/douglas/retro from 127.0.0.1: retro cancel ffffffff refused"))
code, out, log = post("/api/douglas/retro", {"op": "upload_piece", "id": "0a1b2c3d", "offset": 0, "data": "YWJjZA=="})
check("a piece of an upload passes, and is not a line in the journal each", (out["received"], ASKED[-1][3]["data"], log.strip()),
      (4, "YWJjZA==", ""))
n = len(ASKED)
code, out, log = post("/api/douglas/retro", {"op": "upload_piece", "id": "0a1b2c3d", "offset": 0, "data": "A" * 1_600_000})
check("one that is larger than a piece may be travels without what it carried", "data" in ASKED[-1][3], False)
n = len(ASKED)
code, out, log = post("/api/douglas/retro", {"op": "images\nhttp: forged line", "id": "1\nhttp: forged"})
check("a POST cannot look, what only the watch asks is not asked, and what was sent cannot forge a line",
      (code, post("/api/douglas/retro", {"op": "watch"})[0], len(ASKED) - n, log.strip()),
      (400, 400, 0, "http: /api/douglas/retro from 127.0.0.1: retro not a change refused"))
class RetroFile(d.BaseHTTPRequestHandler):
    """Douglas's agent, as far as /retro/file goes."""
    def log_message(self, *a): pass
    def do_GET(self):
        u = d.urlparse(self.path); q = {k: v[0] for k, v in d.parse_qs(u.query).items()}
        ASKED.append(("GET", u.path, q.pop("token", ""), q))
        if q.get("id") == "404":
            body = json.dumps({"ok": False, "text": "There is no such recovered file."}).encode()
            self.send_response(404); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
        body = bytes(range(256)) * 600
        self.send_response(200); self.send_header("Content-Type", "application/pdf"); self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Disposition", 'attachment; filename="Fahrenheit 451 essay.pdf"'); self.end_headers(); self.wfile.write(body)
filesrv = d.ThreadingHTTPServer(("127.0.0.1", 0), RetroFile)
threading.Thread(target=filesrv.serve_forever, daemon=True).start()
d.DOUGLAS_AGENT_PORT = filesrv.server_address[1]
def rfile(query, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/douglas/retro/file?{query}", headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), {}
real_err2, sys.stderr = sys.stderr, io.StringIO()
code, body, heads = rfile("what=pdf&id=12&token=whatever")
journal_said = sys.stderr.getvalue(); sys.stderr = real_err2
check("a recovered file's PDF is passed on as it comes, with its kind, its length and the name to keep it by",
      (code, body == bytes(range(256)) * 600, heads.get("Content-Type"), heads.get("Content-Disposition"), ASKED[-1][1:]),
      (200, True, "application/pdf", 'attachment; filename="Fahrenheit 451 essay.pdf"', ("/retro/file", d.DOUGLAS_AGENT_TOKEN, {"what": "pdf", "id": "12"})))
check("the journal has which kind of thing and which number, never its name",
      ("retro pdf 12 handed over" in journal_said, "Fahrenheit" in journal_said), (True, False))
n = len(ASKED)
check("what is not a thing Retro Lab hands over, or not a number, is not passed on; what is not there comes back as that",
      ([rfile(q)[0] for q in ("what=catalogue&id=1", "what=file&id=..%2Fetc", "what=file", "what=file&id=404")], len(ASKED) - n),
      ([400, 400, 400, 404], 1))
d.DECK_TOKEN = "deck-token"
check("and from another machine it wants the deck's token, which the read token is not",
      [rfile(q, {"X-Forwarded-For": "100.64.0.9"})[0] for q in ("what=file&id=1", "what=file&id=1&token=deck-token", "what=file&id=1&token=wrong")],
      [403, 200, 403])
d.DECK_TOKEN = ""


class RetroLive(d.BaseHTTPRequestHandler):
    """Douglas's agent, as far as a running machine's screen and sound go: three pieces, a moment apart, and then no more."""
    def log_message(self, *a): pass
    def do_GET(self):
        u = d.urlparse(self.path); q = {k: v[0] for k, v in d.parse_qs(u.query).items()}
        ASKED.append(("GET", u.path, q.pop("token", ""), q))
        if q.get("id") == "404":
            body = json.dumps({"ok": False, "text": "There is no running machine 404."}).encode()
            self.send_response(404); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=retroframe" if u.path.endswith("screen") else "application/octet-stream")
        self.send_header("X-Sound-Rate", "22050"); self.end_headers()
        for n in range(3):
            self.wfile.write(b"piece %d;" % n); self.wfile.flush(); time.sleep(0.15)
    def do_POST(self):
        ASKED.append(("POST", self.path.split("?")[0], "", json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        body = b'{"ok": true, "text": ""}'
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
livesrv = d.ThreadingHTTPServer(("127.0.0.1", 0), RetroLive)
threading.Thread(target=livesrv.serve_forever, daemon=True).start()
d.DOUGLAS_AGENT_PORT = livesrv.server_address[1]
def live(what, query, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/douglas/retro/{what}?{query}", headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            t0 = time.time(); first = r.read1(64); early = time.time() - t0
            return r.status, first + r.read(), dict(r.headers), first, early
    except urllib.error.HTTPError as e:
        return e.code, e.read(), {}, b"", 0
real_err3, sys.stderr = sys.stderr, io.StringIO()
code, body, heads, first, early = live("screen", "id=0badc0de")
journal_said = sys.stderr.getvalue(); sys.stderr = real_err3
check("a running machine's screen is passed on as it comes: the first picture at once and not when the last has come",
      (code, body, heads.get("Content-Type"), first, early < 0.1, ASKED[-1][1:]),
      (200, b"piece 0;piece 1;piece 2;", "multipart/x-mixed-replace; boundary=retroframe", b"piece 0;", True,
       ("/retro/screen", d.DOUGLAS_AGENT_TOKEN, {"id": "0badc0de"})))
check("the journal has that a machine was watched, once", journal_said.count("retro screen of a machine watched"), 1)
code, body, heads, _, _ = live("sound", "id=0badc0de&wav=1")
check("and so is what it plays, with its rate", (code, body, heads.get("X-Sound-Rate"), ASKED[-1][3]),
      (200, b"piece 0;piece 1;piece 2;", "22050", {"id": "0badc0de", "wav": "1"}))
n = len(ASKED)
d.DECK_TOKEN = "deck-token"
check("what is not a machine is not passed on; one that is not running comes back as that; from another machine it wants the token",
      ([live("screen", "id=..%2Fx")[0], live("sound", "id=404")[0], live("screen", "id=1", {"X-Forwarded-For": "100.64.0.9"})[0]], len(ASKED) - n),
      ([400, 404, 403], 1))
d.DECK_TOKEN = ""
code, out, log = post("/api/douglas/retro", {"op": "press", "id": "0badc0de", "key": "pad:a", "down": True})
check("a button put down is passed on as a change, and is not a line in the journal",
      (ASKED[-1][3], "press" in log), ({"op": "press", "id": "0badc0de", "key": "pad:a", "down": True}, False))
code, out, log = post("/api/douglas/retro", {"op": "unlock", "id": 7, "password": "correct horse battery"})
check("what unlocks a volume is passed on as it was given, and the journal has that it was asked and of which image: never the words",
      (ASKED[-1][3], log.strip(), "horse" in log), ({"op": "unlock", "id": 7, "password": "correct horse battery"},
                                                   "http: /api/douglas/retro from 127.0.0.1: retro unlock 7", False))
n = len(ASKED)
try:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/douglas/retro?op=unlock&id=7&password=x", timeout=5) as r:
        asked_as_a_question = r.status
except urllib.error.HTTPError as e:
    asked_as_a_question = e.code
check("and it is never a question, which would put it in an address: asked that way it is refused and goes nowhere",
      (asked_as_a_question, len(ASKED) - n), (400, 0))
d.DECK_TOKEN = "deck-token"
d.DECK_TOKEN = ""
d.DOUGLAS_AGENT_PORT = lab.server_address[1]
d.DECK_TOKEN = "deck-token"
check("from anywhere but the panel itself, Retro Lab wants the deck token",
      [rlook(q, {"X-Forwarded-For": "100.64.0.9"})[0] for q in ("op=images", "op=images&token=deck-token", "op=images&token=wrong")],
      [403, 200, 403])
d.DECK_TOKEN = ""

print("-- the workstation's card and the work sent to it, for the owner --")
class Card(Memory):
    """Douglas's agent, as far as its /compute goes."""
    def answer(self, got):
        u = d.urlparse(self.path); q = {k: v[0] for k, v in d.parse_qs(u.query).items()}
        ASKED.append((self.command, u.path, q.pop("token", ""), got if got is not None else q))
        op = (got if got is not None else q).get("op")
        out = {"overview": {"ok": True, "card_on": True, "worker": {"known": True, "present": True, "os": "linux"}},
               "jobs": {"ok": True, "jobs": []}, "card": {"ok": True, "card_on": False},
               "lane": {"ok": False, "why": "away", "text": "The workstation is not answering."},
               "forget": {"ok": True, "forgotten": 3}}.get(op, {"ok": False, "text": "There is no such job."})
        body = json.dumps(out).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
rig = d.ThreadingHTTPServer(("127.0.0.1", 0), Card)
threading.Thread(target=rig.serve_forever, daemon=True).start()
d.DOUGLAS_AGENT_PORT = rig.server_address[1]
def clook(query, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/douglas/compute?{query}", headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())
code, out = clook("op=overview&token=whatever&junk=1")
check("how the card stands, as douglas-compute gave it", (code, out["worker"]["os"]), (200, "linux"))
check("asked of the agent's /compute with the agent's token, and only with what a question may carry",
      ASKED[-1], ("GET", "/compute", d.DOUGLAS_AGENT_TOKEN, {"op": "overview"}))
clook("op=jobs&state=failed&limit=20&id=x&text=what+was+said")
check("the jobs likewise: which state and how many, and nothing that is not a name this knows",
      ASKED[-1][3], {"op": "jobs", "state": "failed", "limit": "20", "id": "x"})
n = len(ASKED)
check("a GET that asks for a change is not passed on at all",
      ([clook(f"op={op}&on=false")[0] for op in ("card", "lane", "cancel", "forget", "look", "submit", "result", "")],
       len(ASKED) - n), ([400] * 8, 0))
code, out, log = post("/api/douglas/compute", {"op": "card", "on": False, "junk": [1], "text": "x"})
check("the card switched off from a screen is passed on as that and nothing else, and the journal has which way",
      (code, out, ASKED[-1][0], ASKED[-1][3], log.strip()),
      (200, {"ok": True, "card_on": False}, "POST", {"op": "card", "on": False},
       "http: /api/douglas/compute from 127.0.0.1: compute card off"))
code, out, log = post("/api/douglas/compute", {"op": "lane", "batch": "shut"})
check("the worker's own switch likewise; what it says when the workstation is away comes back as it said it",
      (code, out["why"], ASKED[-1][3], log.strip()),
      (200, "away", {"op": "lane", "batch": "shut"}, "http: /api/douglas/compute from 127.0.0.1: compute lane shut refused"))
code, out, log = post("/api/douglas/compute", {"op": "forget", "finished": True})
check("what is finished forgotten: the journal has that it was asked, and no job's number is ever in it",
      (ASKED[-1][3], log.strip(), post("/api/douglas/compute", {"op": "cancel", "id": "rec-7-004"})[2].strip()),
      ({"op": "forget", "finished": True}, "http: /api/douglas/compute from 127.0.0.1: compute forget",
       "http: /api/douglas/compute from 127.0.0.1: compute cancel refused"))
n = len(ASKED)
code, out, log = post("/api/douglas/compute", {"op": "overview\nhttp: forged line", "batch": "shut\nhttp: forged"})
check("what is not a change is not passed on: a look asked for as one, a question that is the other door's, a forged line",
      (code, [post("/api/douglas/compute", {"op": op})[0] for op in ("overview", "submit", "result", "wait")], len(ASKED) - n,
       log.strip()), (400, [400] * 4, 0, "http: /api/douglas/compute from 127.0.0.1: compute not a change refused"))
d.DECK_TOKEN = "deck-token"
check("from anywhere but the panel itself, the card wants the deck token: to look, and to switch",
      ([clook(q, {"X-Forwarded-For": "100.64.0.9"})[0] for q in ("op=overview", "op=overview&token=deck-token", "op=overview&token=wrong")],
       n == len(ASKED) - 1),
      ([403, 200, 403], True))
d.DECK_TOKEN = ""
d.DOUGLAS_AGENT_PORT = 1
check("Douglas not answering is said as that", clook("op=overview"), (502, {"ok": False, "text": "douglas-agent did not answer"}))
rig.shutdown()

def owners(path, query, body):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}{query}", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "X-Forwarded-For": "100.64.0.9"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code

print("-- meetings, recorded and written down, for the owner --")
class Meetings(Memory):
    """Douglas's agent, as far as its /secretary goes."""
    def answer(self, got):
        u = d.urlparse(self.path); q = {k: v[0] for k, v in d.parse_qs(u.query).items()}
        ASKED.append((self.command, u.path, q.pop("token", ""), got if got is not None else q))
        op = (got if got is not None else q).get("op")
        out = {"overview": {"ok": True, "kept": 1, "text": "Nothing is being recorded."},
               "transcript": {"ok": True, "lines": [{"i": 0, "at": "00:00", "text": "Ann said the quote is 14000."}], "more": False},
               "start": ({"ok": True, "session": {"id": "meet-1", "state": "recording"}} if (got or {}).get("consent") is True
                         else {"ok": False, "why": "consent", "text": "Those present have to have agreed."}),
               "piece": ({"ok": True, "next": 1} if (got or {}).get("audio") else {"ok": False, "why": "audio"}),
               "approve": {"ok": True, "candidate": {"n": 0, "written": True}, "memory": {"id": 9, "what": "kept"}},
               "export": {"meet-1": {"ok": True, "name": "meeting-2026-12-03-kitchen-planning.pdf", "pages": 1,
                                     "pdf": base64.b64encode(b"%PDF-1.4 the words of it %%EOF").decode()},
                          "meet-odd-name": {"ok": True, "name": '../../x".pdf', "pdf": base64.b64encode(b"%PDF-1.4").decode()},
                          "meet-not-pdf": {"ok": True, "name": "x.pdf", "pdf": base64.b64encode(b"<html>").decode()},
                          "meet-live": {"ok": False, "why": "state", "text": "It is still being recorded."}
                          }.get(q.get("id"), {"ok": False, "text": "There is no such session."}),
               "delete": {"ok": True}}.get(op, {"ok": False, "text": "There is no such meeting."})
        body = json.dumps(out).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
rig = d.ThreadingHTTPServer(("127.0.0.1", 0), Meetings)
threading.Thread(target=rig.serve_forever, daemon=True).start()
d.DOUGLAS_AGENT_PORT = rig.server_address[1]
def slook(query, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/douglas/secretary?{query}", headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())
code, out = slook("op=overview&token=whatever&junk=1")
check("which meetings are kept, as douglas-secretary gave it", (code, out["kept"]), (200, 1))
check("asked of the agent's /secretary with the agent's token, and only with what a question may carry",
      ASKED[-1], ("GET", "/secretary", d.DOUGLAS_AGENT_TOKEN, {"op": "overview"}))
code, out = slook("op=transcript&id=meet-1&from=40&limit=20&words=1&audio=AAAA&q=x")
check("what was said in one, a page at a time: and sound is never part of a question",
      (out["lines"][0]["at"], ASKED[-1][3]),
      ("00:00", {"op": "transcript", "id": "meet-1", "from": "40", "limit": "20", "words": "1"}))
n = len(ASKED)
check("a GET that asks for a change is not passed on at all: a recording is never begun, stopped or deleted by an address",
      ([slook(f"op={op}&id=meet-1&consent=true")[0] for op in d.SECRETARY_CHANGES + ("written", "")], len(ASKED) - n),
      ([400] * (len(d.SECRETARY_CHANGES) + 2), 0))
code, out, log = post("/api/douglas/secretary", {"op": "start", "id": "meet-1", "title": "Kitchen planning", "junk": [1]})
check("a recording asked for without the word that those present agreed is carried as asked, and refused where it is kept",
      (code, out["why"], ASKED[-1][3], log.strip()),
      (200, "consent", {"op": "start", "id": "meet-1", "title": "Kitchen planning"},
       "http: /api/douglas/secretary from 127.0.0.1: secretary start refused"))
code, out, log = post("/api/douglas/secretary", {"op": "start", "id": "meet-1", "consent": True, "by": "phone",
                                                 "title": "Kitchen planning", "private": True})
check("with it, begun: and the journal has that a recording was begun, and neither which nor what it is called",
      (out["session"]["state"], ASKED[-1][3], log.strip()),
      ("recording", {"op": "start", "id": "meet-1", "consent": True, "by": "phone", "title": "Kitchen planning", "private": True},
       "http: /api/douglas/secretary from 127.0.0.1: secretary start"))
sound = "A" * 1_200_000
code, out, log = post("/api/douglas/secretary", {"op": "piece", "id": "meet-1", "n": 0, "t0": 0.0, "last": False, "audio": sound})
check("a piece of its sound is passed on whole, and is not a line in the journal",
      (out, ASKED[-1][3] == {"op": "piece", "id": "meet-1", "n": 0, "t0": 0.0, "last": False, "audio": sound}, log),
      ({"ok": True, "next": 1}, True, ""))
code, out, log = post("/api/douglas/secretary", {"op": "piece", "id": "meet-1", "n": 1, "audio": "A" * 1_900_000})
check("one too large is not passed on as sound, and its refusal is a line",
      (out["why"], "audio" in ASKED[-1][3], log.strip()),
      ("audio", False, "http: /api/douglas/secretary from 127.0.0.1: secretary piece refused"))
code, out, log = post("/api/douglas/secretary", {"op": "approve", "id": "meet-1", "n": 0, "text": "Harlow quoted 14000 pounds."})
check("the owner's yes to something proposed: passed on, and the journal has that it was given and not to what",
      (out["memory"]["what"], ASKED[-1][3], log.strip()),
      ("kept", {"op": "approve", "id": "meet-1", "n": 0, "text": "Harlow quoted 14000 pounds."},
       "http: /api/douglas/secretary from 127.0.0.1: secretary approve"))
code, out, log = post("/api/douglas/secretary", {"op": "bookmark", "id": "meet-1", "note": "the quote from Harlow"})
check("a note on a place marked is never in the journal", ("Harlow" in log, "meet-1" in log, "Kitchen" in log), (False,) * 3)
n = len(ASKED)
code, out, log = post("/api/douglas/secretary", {"op": "overview\nhttp: forged line"})
check("what is not a change is not passed on: a look asked for as one, the agent's own word, a forged line",
      (code, [post("/api/douglas/secretary", {"op": op, "id": "meet-1", "n": 0})[0] for op in ("overview", "transcript", "written")],
       len(ASKED) - n, log.strip()),
      (400, [400] * 3, 0, "http: /api/douglas/secretary from 127.0.0.1: secretary not a change refused"))
def spdf(query, headers=None):
    """(status, type, what the file is to be called, the bytes or the reply, what the journal got)."""
    journal, real = io.StringIO(), sys.stderr
    sys.stderr = journal
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/douglas/secretary/pdf?{query}", headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                kind, body = r.headers.get_content_type(), r.read()
                got = (r.status, kind, r.headers.get("Content-Disposition"), body if kind == "application/pdf" else json.loads(body))
        except urllib.error.HTTPError as e:
            got = (e.code, e.headers.get_content_type(), None, json.loads(e.read()))
    finally:
        sys.stderr = real
    return got + (journal.getvalue().strip(),)
got = spdf("id=meet-1&what=notes&junk=1")
check("a meeting as a PDF, to save: the document as it was made, and what to call the file",
      got[:4], (200, "application/pdf", 'attachment; filename="meeting-2026-12-03-kitchen-planning.pdf"',
                b"%PDF-1.4 the words of it %%EOF"))
check("asked of the agent as a look, with which meeting and which part and nothing else",
      ASKED[-1], ("GET", "/secretary", d.DOUGLAS_AGENT_TOKEN, {"op": "export", "id": "meet-1", "what": "notes"}))
check("the journal has that one was made, and not of which meeting",
      got[4], "http: /api/douglas/secretary/pdf from 127.0.0.1: secretary export")
spdf("id=meet-1&what=the+lot")
check("a part there is not is all of it", ASKED[-1][3]["what"], "all")
n = len(ASKED)
check("what is not a meeting's id is not asked about at all",
      ([spdf(q)[0] for q in ("id=", "id=..%2F..%2Fetc", "id=a+b", "what=notes")], len(ASKED) - n), ([400] * 4, 0))
got = spdf("id=meet-live")
check("where there is none to be had, the reason is passed on, and the journal says it was refused",
      (got[0], got[3], got[4]), (200, {"ok": False, "text": "It is still being recorded."},
                                 "http: /api/douglas/secretary/pdf from 127.0.0.1: secretary export refused"))
check("a name that is not a plain file's is not used", spdf("id=meet-odd-name")[2], 'attachment; filename="meeting.pdf"')
check("and what is not a PDF is not passed off as one", spdf("id=meet-not-pdf")[:2], (502, "application/json"))
check("the other way of asking about a meeting does not hand one over",
      slook("op=export&id=meet-1")[0], 400)
d.DECK_TOKEN = "deck-token"
check("from anywhere but the panel itself, it wants the deck token",
      [spdf(q, {"X-Forwarded-For": "100.64.0.9"})[0] for q in ("id=meet-1", "id=meet-1&token=wrong", "id=meet-1&token=deck-token")],
      [403, 403, 200])
n = len(ASKED)
check("from anywhere but the panel itself, a meeting wants the deck token: to read it, and to record one",
      ([slook(q, {"X-Forwarded-For": "100.64.0.9"})[0] for q in ("op=overview", "op=overview&token=deck-token", "op=overview&token=wrong")],
       [owners("/api/douglas/secretary", q, {"op": "start", "id": "meet-2", "consent": True})
        for q in ("", "?token=wrong", "?token=deck-token")], len(ASKED) - n),
      ([403, 200, 403], [403, 403, 200], 2))
d.DECK_TOKEN = ""
d.DOUGLAS_AGENT_PORT = 1
check("Douglas not answering is said as that", slook("op=overview"), (502, {"ok": False, "text": "douglas-agent did not answer"}))
rig.shutdown()
d.DOUGLAS_AGENT_PORT = was_port

d.DECK_TOKEN = "deck-token"
away = {"X-Forwarded-For": "100.64.0.9"}
check("from anywhere but the panel itself, his memory wants the deck token",
      (look("op=list", away)[0], look("op=list&token=deck-token", away)[0], look("op=list&token=wrong", away)[0]),
      (403, 200, 403))
n = len(ASKED)
check("so do an answer and a switch: from another machine, nothing without the deck's token",
      ([owners(p, q, b) for p, b in (("/api/douglas/approval", {"id": "a1b2c3d4", "yes": True}),
                                     ("/api/douglas/switch", {"tool": "search", "on": True}))
        for q in ("", "?token=wrong", "?token=deck-token")], len(ASKED) - n), ([403, 403, 200, 403, 403, 200], 2))
n = len(ASKED)
check("and the microphone's mute",
      ([owners("/api/douglas/mute", q, {"on": True}) for q in ("", "?token=wrong", "?token=deck-token")],
       len(ASKED) - n), ([403, 403, 200], 1))
n = len(ASKED)
check("and so does the card's switch",
      ([owners("/api/douglas/compute", q, {"op": "card", "on": False}) for q in ("", "?token=wrong", "?token=deck-token")],
       len(ASKED) - n), ([403, 403, 200], 1))
def change(query, body):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/douglas/memory{query}", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "X-Forwarded-For": "100.64.0.9"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
n = len(ASKED)
check("and so does changing it", (change("", {"op": "purge", "id": 7}), len(ASKED) - n,
                                  change("?token=deck-token", {"op": "purge", "id": 7}), len(ASKED) - n), (403, 0, 200, 1))
d.DECK_TOKEN = "deck-token"
mem.shutdown()
d.DOUGLAS_AGENT_PORT = 1
check("Douglas not answering", look("op=stats"), (502, {"ok": False, "text": "douglas-agent did not answer"}))
token, d.DOUGLAS_AGENT_TOKEN = d.DOUGLAS_AGENT_TOKEN, ""
check("no agent token set up", look("op=stats")[1]["text"], "DOUGLAS_AGENT_TOKEN unset in boot.env")
d.DOUGLAS_AGENT_TOKEN = token

print("-- older lines of his conversation, for a screen scrolled up --")
TOLD = []
class Record(d.BaseHTTPRequestHandler):
    """Douglas's agent, as far as its /transcript goes."""
    def log_message(self, *a): pass
    def do_GET(self):
        u = d.urlparse(self.path); q = {k: v[0] for k, v in d.parse_qs(u.query).items()}
        TOLD.append((u.path, q.pop("token", ""), q))
        out = {"ok": True, "more": True, "lines": [{"ts": 1700000000.5, "who": "user", "text": "What is on the shelf?",
                                                   "via": "phone"}]}
        body = json.dumps(out).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
rec = d.ThreadingHTTPServer(("127.0.0.1", 0), Record)
threading.Thread(target=rec.serve_forever, daemon=True).start()
d.DOUGLAS_AGENT_PORT = rec.server_address[1]
def earlier(query, headers=None):
    """(status, reply, what the journal got) for one GET."""
    journal, real = io.StringIO(), (sys.stdout, sys.stderr)
    sys.stdout = sys.stderr = journal
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/douglas/transcript?{query}", headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                code, out = r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            code, out = e.code, json.loads(e.read())
    finally:
        sys.stdout, sys.stderr = real
    return code, out, journal.getvalue()
code, out, log = earlier("before=1700000100.25&limit=30")
check("the agent's older lines come back as it gave them", (code, out["more"], out["lines"][0]["text"]),
      (200, True, "What is on the shelf?"))
check("asked of the agent with the agent's token and the two numbers",
      TOLD[-1], ("/transcript", d.DOUGLAS_AGENT_TOKEN, {"before": "1700000100.25", "limit": "30"}))
check("and none of his words reach the journal", "shelf" in log, False)
earlier("before=1%26token%3Dx&limit=9999&junk=1")
check("only numbers are passed on, the limit kept to a hundred", TOLD[-1][2], {"limit": "100"})
earlier("before=inf&limit=x")
check("a number that is not a time is dropped", TOLD[-1][2], {})
d.DECK_TOKEN, d.DECK_READ_TOKEN = "deck-token", "read-token"
n = len(TOLD)
check("from anywhere but the panel itself, it wants the deck token, and the read token does not open it",
      ([earlier(f"before=5{t}", away)[0] for t in ("", "&token=read-token", "&token=wrong", "&token=deck-token")],
       len(TOLD) - n), ([403, 403, 403, 200], 1))
d.DECK_TOKEN, d.DECK_READ_TOKEN = "", ""
rec.shutdown()
d.DOUGLAS_AGENT_PORT = 1
check("Douglas not answering", earlier("before=5")[:2], (502, {"ok": False, "text": "douglas-agent did not answer"}))

server.shutdown()
print()
if fails:
    print(f"FAILED: {len(fails)}")
    sys.exit(1)
print("all passed")
