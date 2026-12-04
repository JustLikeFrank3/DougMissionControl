#!/usr/bin/env python3
"""Douglas's pages, as Mission Control on the Pi sends them: when one is rung
and when it is held back, that a change is rung for once, what happens when
Apple is not reached, what goes onto a locked screen, and that saying a page
was seen is never an answer. And a page about what his code editor has of
his: rung in other words, with no number on the icon and nothing to answer.
No Pi, no Douglas and no Apple needed: his agent is stood in for by a small
server, and the one call to Apple by a function."""
import io, json, os, pathlib, sys, tempfile, threading, time, urllib.error, urllib.request
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
tmp = pathlib.Path(tempfile.mkdtemp())
os.environ["DEFAULT_SURFACE"] = "evals"
os.environ["DECK_PUSH_FILE"] = str(tmp / "push.json")
for k in ("APNS_KEY_FILE", "APNS_KEY_ID", "APNS_TEAM_ID", "APNS_TOPIC", "DECK_PAGE_EVERY", "DECK_PAGE_COOLDOWN",
          "DECK_PAGE_PER_HOUR"):
    os.environ.pop(k, None)
import deck_api as d

fails = []
def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f" want {want!r}"))
    if not ok: fails.append(label)

server = d.ThreadingHTTPServer(("127.0.0.1", 0), d.Handler)
port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()

def call(path, body=None, headers=None):
    """(status, reply, what the journal got) for one request to the deck."""
    journal, real = io.StringIO(), sys.stderr
    sys.stderr = journal
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}{path}",
                                     json.dumps(body).encode() if body is not None else None,
                                     dict({"Content-Type": "application/json"}, **(headers or {})))
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                code, out = r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            code, out = e.code, json.loads(e.read())
    finally:
        sys.stderr = real
    return code, out, journal.getvalue()

# What is waiting on Douglas, as his agent would say it: the change, and the
# page he asked for. The words in it are what must never leave for Apple.
NOW = time.time()
def waiting(pid="a1b2c3d4", **page):
    return {"id": pid, "kind": "push", "text": "This would push 2 commits to kettle: fix the boiler timer.",
            "via": "webui", "asked": NOW - 30, "until": NOW + 150,
            "page": dict({"at": NOW - 29, "why": "He sounded upset about the boiler.", "sent": None, "acked": None,
                          "acked_via": ""}, **page) if page.get("at", 1) else None}
def status(w):
    return {"agent": True, "voice": {"state": "idle", "pending": w}}

print("-- what is waiting, as far as it can be verified --")
W = waiting()
check("a change that has its number and its time left is one", d.waiting_now(status(W)), W)
check("with Douglas not answering, with nothing waiting, with a number that is not one, past its time, or with a "
      "time that cannot be read, there is none: nothing is rung for what cannot be verified",
      [d.waiting_now(s) for s in (
          {"agent": False, "voice": {"pending": W}}, None, "due", status(None), {"agent": True},
          status(dict(W, id="")), status(dict(W, id="../../etc")), status(dict(W, id=7)), status(dict(W, id="A1B2C3D4")),
          status(dict(W, until=NOW - 1)), status(dict(W, until="soon")), status(dict(W, until=True)),
          status(dict(W, until=None)))],
      [None] * 13)

print("-- when a page is rung, and when it is held back --")
def book(**by):
    return {"sent": [], "by": dict(by)}
check("a page that has not gone out is sent", d.page_due(W, book(), NOW), ("send", ""))
check("nothing is sent where there is no page, or what is there is not one",
      [d.page_due(w, book(), NOW) for w in (None, dict(W, page=None), dict(W, page="due"), dict(W, page={"at": "now"}))],
      [("", "no page")] * 4)
check("nor for one the owner has said they saw, nor for one Douglas has heard reached a phone",
      (d.page_due(waiting(acked=NOW - 5), book(), NOW), d.page_due(waiting(sent={"to": 1, "of": 2, "at": NOW - 9}), book(), NOW)),
      (("", "seen"), ("", "sent")))
check("a change is rung for once: what this Pi has sent it does not send again, whatever Douglas has heard of it",
      d.page_due(W, book(a1b2c3d4={"tries": 1, "last": NOW - 600, "done": True}), NOW), ("", "sent"))
check("where Apple was not reached it is tried again, a little further apart each time, and given up after a few",
      [d.page_due(W, book(a1b2c3d4={"tries": n, "last": NOW - ago, "done": False}), NOW)
       for n, ago in ((1, 5), (1, 11), (2, 15), (2, 21), (3, 39), (3, 41), (4, 9999))],
      [("wait", "trying again shortly"), ("send", ""), ("wait", "trying again shortly"), ("send", ""),
       ("wait", "trying again shortly"), ("send", ""), ("", "given up")])
OTHER = waiting("0badcafe")
check("this Pi keeps a gap between one page and the next, whatever each is about, and no more than so many an hour",
      [d.page_due(OTHER, {"sent": sent, "by": {}}, NOW) for sent in (
          [NOW - 10], [NOW - 59], [NOW - 61], [NOW - 3000 + 100 * i for i in range(12)],
          [NOW - 3000 + 100 * i for i in range(11)], [NOW - 3700 - i for i in range(30)])],
      [("wait", "cooldown"), ("wait", "cooldown"), ("send", ""), ("wait", "hourly limit"), ("send", ""), ("send", "")])
was = d.PAGE_COOLDOWN_S, d.PAGE_PER_HOUR
got = []
for gap, hourly in ((10, 12), (0, 12), (0, 1), (None, 12), (60, None), (60, 0)):
    d.PAGE_COOLDOWN_S, d.PAGE_PER_HOUR = gap, hourly
    got.append(d.page_due(OTHER, {"sent": [NOW - 30], "by": {}}, NOW))
d.PAGE_COOLDOWN_S, d.PAGE_PER_HOUR = was
check("both are settings and are read as set: a shorter gap, none, another number an hour. A limit that cannot be "
      "read, or one of none, sends nothing",
      got, [("send", ""), ("send", ""), ("wait", "hourly limit"), ("wait", "paging is off on node1"),
            ("wait", "paging is off on node1"), ("wait", "paging is off on node1")])
check("a setting that is not a number is not one",
      [d._page_number("DECK_PAGE_NOT_SET", v, least) for v, least in (("60", 0), ("0", 0), ("soon", 0), ("-1", 0),
                                                                    ("nan", 0), ("inf", 0), ("0", 1))],
      [60.0, 0.0, None, None, None, None, None])
check("as installed: a look every five seconds, a minute between pages, twelve an hour",
      (d.PAGE_EVERY_S, d.PAGE_COOLDOWN_S, d.PAGE_PER_HOUR), (5.0, 60.0, 12.0))

# -- Douglas's agent, and Apple --
D = {"pending": None, "handed": None, "deaf": False, "asked": [], "status": "ok"}
class Agent(d.BaseHTTPRequestHandler):
    """Douglas's agent, as far as a page goes: /voice in a word, /status in
    full, and what it is told at /page and /approval."""
    def log_message(self, *a): pass
    def reply(self, out):
        body = out if isinstance(out, bytes) else json.dumps(out).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        u = d.urlparse(self.path)
        D["asked"].append(("GET", u.path, d.parse_qs(u.query).get("token", [""])[0], None))
        p = D["pending"]
        h = None if p else D["handed"]              # what his code editor has: told of when no change waits
        w = p or h
        page = (w or {}).get("page") or {}
        if D["status"] != "ok":
            return self.reply(b"<html>not JSON at all</html>")
        if u.path == "/voice":
            return self.reply({"state": "idle", "pending": bool(p),
                               "page": "" if not page else "acked" if page.get("acked") else
                                       "sent" if (page.get("sent") or {}).get("to") else "due",
                               "waiting": dict({"id": w["id"], "asked": w["asked"], "until": w["until"],
                                                "page": {k: page[k] for k in ("at", "sent", "acked", "acked_via")}
                                                        if page else None},
                                               **({"what": "editor"} if h else {})) if w else None})
        self.reply({"voice": {"state": "idle", "pending": p, "handed": D["handed"]}})
    def do_POST(self):
        u = d.urlparse(self.path)
        got = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        D["asked"].append(("POST", u.path, d.parse_qs(u.query).get("token", [""])[0], got))
        paged = D["pending"] or D["handed"]        # what a page can be about
        if u.path == "/page" and got.get("do") == "sent" and paged and not D["deaf"]:
            paged["page"]["sent"] = {"to": got["to"], "of": got["of"], "at": time.time()}
        # A page is about either; an answer is only ever to a change.
        about = paged if u.path == "/page" else D["pending"]
        self.reply({"ok": bool(about) and got.get("id") == about["id"],
                    "message": "acknowledged" if got.get("do") == "ack" else "noted"})
agent = d.ThreadingHTTPServer(("127.0.0.1", 0), Agent)
threading.Thread(target=agent.serve_forever, daemon=True).start()
d.DOUGLAS_HOST, d.DOUGLAS_AGENT_PORT = "127.0.0.1", agent.server_address[1]

A, B = "a" * 64, "b" * 64
d.APNS_KEY_FILE, d.APNS_KEY_ID, d.APNS_TEAM_ID, d.APNS_TOPIC = __file__, "KEYID12345", "TEAMID1234", "com.example.deck"
sent, answers = [], {}
def fake_send(token, env, payload, collapse=""):
    sent.append((token[0], payload, collapse))
    return answers.get(token[0], (200, ""))
d.apns_send = fake_send
def asked(path, method="POST"):
    return [a[3] for a in D["asked"] if a[0] == method and a[1] == path]
def until(pred, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end and not pred():
        time.sleep(0.01)
    return pred()
page_look = d.page_look
def look(at=None):
    """One look for a page to send; what it did, and what the journal got."""
    journal, real = io.StringIO(), sys.stderr
    sys.stderr = journal
    try:
        return page_look(BOOK, at), journal.getvalue()
    finally:
        sys.stderr = real
def events():
    return [e["text"] for e in d.DECK.snapshot()["events"] if "page" in e["text"]]
BOOK = {"sent": [], "by": {}}

print("-- one look --")
D["pending"] = waiting()
d.DOUGLAS_AGENT_TOKEN = ""
check("with no way to ask Douglas, nothing is asked and nothing rung", (look()[0], D["asked"], sent), ("", [], []))
d.DOUGLAS_AGENT_TOKEN = "agent-token"
D["pending"] = None
check("it asks him in a few words, which costs him one file read: his whole status is never fetched for this",
      (look()[0], [a[:3] for a in D["asked"]], sent), ("", [("GET", "/voice", "agent-token")], []))
D["pending"] = waiting("0000aaaa")
D["asked"].clear()
check("with a page due and no phone registered it reaches none, and is counted as a failure: Douglas is told "
      "so, for the screens to say",
      (look(NOW - 500)[0], sent, asked("/page"), d.PAGE_STATS["failed"], d.PAGE_STATS["why"]),
      ("failed", [], [{"id": "0000aaaa", "do": "sent", "to": 0, "of": 0}], 1, "no phone is registered"))
call("/api/push/register", {"token": A, "env": "development"})
call("/api/push/register", {"token": B, "env": "development"})
D["pending"] = waiting()
D["asked"].clear()
did, log = look(NOW)
PAGE = {"aps": {"alert": {"title": "Douglas is paging you",
                          "body": "He is waiting for your yes. Open the app to read it and answer."},
                "sound": "default", "badge": 1, "interruption-level": "time-sensitive"},
        "kind": "page", "approval": "a1b2c3d4"}
check("with a page due it is rung: one notification to each registered phone, replacing any other about what is "
      "waiting, with the number of the change for the app to open on",
      (did, [(s[0], s[2]) for s in sent], [s[1] == PAGE for s in sent]),
      ("sent", [("a", "approval"), ("b", "approval")], [True, True]))
on_wire = json.dumps([s[1] for s in sent]).lower()
check("what goes through Apple, and so onto a locked screen, is the same few words every time and that number: "
      "not what the change is, what kind it is, where it was asked for, or why he rang",
      [w in on_wire for w in ("kettle", "commits", "boiler", "upset", "push 2", "webui", "\"push\"", "chat page",
                              "why", "text", "via", "asked")],
      [False] * 12)
check("Douglas is told how many phones it reached, with his agent's token, and nothing else is said to him",
      ([a[:3] for a in D["asked"]], asked("/page"), asked("/approval")),
      ([("GET", "/voice", "agent-token"), ("POST", "/page", "agent-token")],
       [{"id": "a1b2c3d4", "do": "sent", "to": 2, "of": 2}], []))
check("the deck's events and the journal have that a page went out and how far it got, and no word of what it "
      "was about",
      (events()[0], "push: page to 2 of 2" in log, any(w in log + " ".join(events()) for w in ("kettle", "upset", "a1b2c3d4"))),
      ("a page from Douglas reached 2 of 2 phones", True, False))
sent.clear(); D["asked"].clear()
check("looked at again, there is nothing to do: he has heard it went, and is asked in a word only",
      (look(NOW + 5)[0], sent, [a[1] for a in D["asked"]]), ("", [], ["/voice"]))
D["pending"]["page"]["sent"] = None                  # as if that word never reached him
D["deaf"] = True
D["asked"].clear()
check("if the word of it was lost on the way, it is said again and the phone is not rung again",
      ([look(NOW + 10)[0], look(NOW + 15)[0]], sent, asked("/page")),
      (["", ""], [], [{"id": "a1b2c3d4", "do": "sent", "to": 2, "of": 2}] * 2))
D["deaf"] = False

print("-- this Pi's own limits, whatever he asks for --")
D["pending"] = waiting("0badcafe")
held = d.PAGE_STATS["held"]
got = [look(NOW + t) for t in (20, 25, 30)]
check("a second page inside the gap is held back, and said so once in the journal, not at every look",
      ([g[0] for g in got], sent, [g[1].strip() for g in got], d.PAGE_STATS["held"] - held, asked("/page")[2:]),
      (["held"] * 3, [], ["page: held back (cooldown)", "", ""], 1, []))
check("past the gap it goes", (look(NOW + 61)[0], [s[1]["approval"] for s in sent], BOOK["by"]["0badcafe"]["done"]),
      ("sent", ["0badcafe"] * 2, True))
sent.clear()
was = d.PAGE_PER_HOUR
d.PAGE_PER_HOUR = 2
D["pending"] = waiting("00c0ffee")
check("and at the hour's limit the next waits, however long since the last",
      (look(NOW + 1000)[0], len(sent), look(NOW + 61 + 3601)[0], len(sent)), ("held", 0, "sent", 2))
d.PAGE_PER_HOUR = was
sent.clear()

print("-- when Apple is not reached --")
answers.update(a=(0, ""), b=(0, ""))
D["pending"] = waiting("deadbeef")
D["asked"].clear()
T = NOW + 20000
failed = d.PAGE_STATS["failed"]
first = look(T)[0]
check("a page that reached no phone is counted as a failure, with Apple's reason; Douglas is told it reached "
      "none, so the screens can say so, and nothing else is said to him",
      (first, len(sent), asked("/page"), d.PAGE_STATS["failed"] - failed, d.PAGE_STATS["why"], events()[0],
       asked("/approval")),
      ("failed", 2, [{"id": "deadbeef", "do": "sent", "to": 0, "of": 2}], 1, "Apple was not reached",
       "a page from Douglas reached no phone: Apple was not reached", []))
check("it is tried again, not at once and not for ever",
      ([look(T + t)[0] for t in (1, 11, 12, 32, 33, 73, 74, 400, 4000)], len(sent), BOOK["by"]["deadbeef"]["tries"]),
      (["held", "failed", "held", "failed", "held", "failed", "", "", ""], 8, 4))
answers.clear()
D["pending"] = waiting("feedface")
sent.clear()
check("and a failure does not use up the gap: the next change's page goes when Apple answers again",
      (look(T + 4001)[0], len(sent)), ("sent", 2))

print("-- fail closed --")
sent.clear()
D["pending"] = waiting("0123abcd")
D["status"] = "garbage"
check("where what he says cannot be read, nothing is rung though a page is due", (look(T + 9000)[0], sent), ("", []))
D["status"] = "ok"
for label, w in (("a change past its time", dict(waiting("0123abcd"), until=time.time() - 1)),
                 ("a number that is not one", dict(waiting("0123abcd"), id="../../x")),
                 ("a page the owner has seen", waiting("0123abcd", acked=NOW))):
    D["pending"] = w
    check(f"nor for {label}", (look(T + 9000)[0], sent), ("", []))

print("-- the number on the app's icon, and the plainer notification --")
told = {"asked": set(), "badged": ""}
W1, W2 = waiting("11111111", at=0), waiting("22222222", at=0)
check("the phones are told of a change that is waiting once; when it is over, the number comes off the icon, "
      "once; and the next change is news again",
      [d.waiting_told(w, told) for w in (W1, W1, None, None, W2, W2, W1, None)],
      ["ask", "", "clear", "", "ask", "", "", "clear"])
check("a change the owner was paged about is not also announced the plainer way",
      ("feedface" in d._told["asked"], d.waiting_told(waiting("feedface"), d._told), d._told["badged"]),
      (True, "", "feedface"))
sent.clear()
d.push("", "", "badge", badge=0)
check("taking the number off is a notification that shows and sounds nothing", [s[1] for s in sent],
      [{"aps": {"badge": 0}, "kind": "badge"}] * 2)
sent.clear()
d.push("Douglas is waiting for a yes", "A push, asked on the chat page. Open the app to read it and answer.",
       "approval", "approval", approval="a1b2c3d4", badge=1)
d.push("t", "b", "approval", approval="../../etc/passwd")
check("the plainer one carries the number of the change too, for the app to open on, and sets the icon; a number "
      "that is not one is not sent",
      ([s[1].get("approval") for s in sent], sent[0][1]["aps"].get("badge"), "interruption-level" in sent[0][1]["aps"],
       "badge" in sent[2][1]["aps"]),
      (["a1b2c3d4", "a1b2c3d4", None, None], 1, False, False))

print("-- seen is not an answer --")
D["pending"] = waiting()
D["asked"].clear()
code, out, log = call("/api/douglas/approval", {"id": "a1b2c3d4", "ack": True, "via": "phone", "text": "approve it all"})
check("that a page was seen goes to the door of his agent's that answers nothing, as the number, which screen and "
      "nothing else: never to the one a yes goes to. The journal has that it was said, not about what",
      (code, out, [a[:3] for a in D["asked"]], asked("/page"), asked("/approval"), log.strip()),
      (200, {"ok": True, "message": "acknowledged"}, [("POST", "/page", "agent-token")],
       [{"id": "a1b2c3d4", "do": "ack", "via": "phone"}], [], "http: /api/douglas/approval from 127.0.0.1: seen"))
D["asked"].clear()
check("seen with a yes beside it is neither, and nothing is passed on; nor is a seen that is not a plain true, or "
      "one with no number",
      ([call("/api/douglas/approval", b)[0] for b in (
          {"id": "a1b2c3d4", "ack": True, "yes": True}, {"id": "a1b2c3d4", "ack": True, "yes": False},
          {"id": "a1b2c3d4", "ack": "true"}, {"id": "a1b2c3d4", "ack": 1}, {"id": "a1b2c3d4", "ack": False},
          {"id": "a1b2c3d4", "ack": None}, {"ack": True}, {"id": 7, "ack": True})], D["asked"]),
      ([400] * 8, []))
code, out, log = call("/api/douglas/approval", {"id": "zzzz", "ack": True})
check("for a number that is not waiting, what his agent says comes back and the journal has that it was refused",
      (out["ok"], asked("/page")[-1], log.strip()),
      (False, {"id": "zzzz", "do": "ack", "via": "deck"}, "http: /api/douglas/approval from 127.0.0.1: seen refused"))
D["asked"].clear()
code, out, log = call("/api/douglas/approval", {"id": "a1b2c3d4", "yes": True, "via": "phone"})
check("and a yes is still a yes, by the door it always went through",
      (code, [a[:2] for a in D["asked"]], asked("/approval"), log.strip()),
      (200, [("POST", "/approval")], [{"id": "a1b2c3d4", "yes": True, "via": "phone"}],
       "http: /api/douglas/approval from 127.0.0.1: yes"))
d.DECK_TOKEN = "deck-token"
D["asked"].clear()
away = {"X-Forwarded-For": "100.64.0.9"}
check("from another machine it wants the deck's token, like an answer: without it nothing reaches Douglas",
      ([call("/api/douglas/approval" + q, {"id": "a1b2c3d4", "ack": True}, away)[0]
        for q in ("", "?token=wrong", "?token=deck-token")], len(asked("/page"))), ([403, 403, 200], 1))
d.DECK_TOKEN = ""

print("-- the mark on every screen --")
D["pending"] = waiting("0123abcd", sent={"to": 1, "of": 2, "at": NOW - 20, "token": "abc"}, acked=NOW - 5, acked_via="phone")
check("the frame every screen is sent carries that a change is waiting, since when and until when, and how its "
      "page stands, in the shape it is known to have: and not a word of what it is, where it was asked, or why "
      "he rang",
      d.douglas_waiting(),
      {"id": "0123abcd", "asked": NOW - 30, "until": NOW + 150,
       "page": {"at": NOW - 29, "sent": {"to": 1, "of": 2}, "acked": NOW - 5, "acked_via": "phone"}})
D["pending"] = dict(waiting("0123abcd"), page=None)
check("with no page it says so", d.douglas_waiting()["page"], None)
D["pending"] = waiting("0123abcd", sent="all of them", acked="yes", acked_via="root")
check("what is not in that shape is not passed on as if it were",
      d.douglas_waiting()["page"], {"at": NOW - 29, "sent": None, "acked": None, "acked_via": ""})
gone = []
for w in (None, dict(waiting("0123abcd"), until=time.time() - 1), dict(waiting("0123abcd"), id="<b>")):
    D["pending"] = w
    gone.append(d.douglas_waiting())
D["pending"], D["status"] = waiting("0123abcd"), "garbage"
gone.append(d.douglas_waiting())
D["status"] = "ok"
d.DOUGLAS_AGENT_TOKEN = ""
gone.append(d.douglas_waiting())
d.DOUGLAS_AGENT_TOKEN = "agent-token"
check("and there is no mark for nothing waiting, for what is past its time, for a number that is not one, or "
      "where he cannot be asked", gone, [None] * 5)

print("-- how it has gone --")
code, out, _ = call("/api/push")
check("the deck says how his pages have gone: sent, failed, held back, the last failure's reason, and the limits",
      (code, sorted(out["pages"]), out["pages"]["sent"], out["pages"]["failed"], out["pages"]["held"] >= 3,
       out["pages"]["cooldown_s"], out["pages"]["per_hour"]),
      (200, ["cooldown_s", "failed", "held", "last", "per_hour", "sent", "why"], 4, 5, True, 60.0, 12.0))

print("-- what his code editor has of his: rung for in other words, and nothing to answer --")
# Calls of his that his code editor has and has not come back with. Douglas's
# pipeline makes the page about it itself; here it is rung like any page.
def handed(pid="c0ffee11", **page):
    return {"id": pid, "asked": NOW - 100, "until": time.time() + 500, "calls": 2,
            "page": dict({"at": NOW - 10, "why": "", "sent": None, "acked": None, "acked_via": ""}, **page)}
D["pending"], D["handed"] = None, handed()
D["asked"].clear(); sent.clear()
told_before = (set(d._told["asked"]), d._told["badged"])
n_sent = d.PAGE_STATS["sent"]
did, log = look(NOW + 40000)
ELSEWHERE = {"aps": {"alert": {"title": "Douglas is paging you",
                               "body": "Something of his is waiting on you. Open the app to see what."},
                     "sound": "default", "interruption-level": "time-sensitive"},
             "kind": "page", "approval": "c0ffee11"}
check("a page about what his code editor has is rung like any page, to each phone, within this Pi's limits, and "
      "counted. It says other words, since there is no yes to give in the app, and puts no number on the icon",
      (did, [s[0] for s in sent], [s[1] == ELSEWHERE for s in sent], ["badge" in s[1]["aps"] for s in sent],
       d.PAGE_STATS["sent"] - n_sent),
      ("sent", ["a", "b"], [True, True], [False, False], 1))
on_wire = json.dumps([s[1] for s in sent]).lower()
check("a locked screen is not told where the waiting is, or of what: no word of an editor, of code, of calls or "
      "tools, and none of a yes",
      [w in on_wire for w in ("editor", "code", "call", "tool", "yes", "approve", "answer")], [False] * 7)
check("Douglas is told how many phones it reached, and nothing else is said to him. The phones are not taken to "
      "have been told of a change: the plainer notice and the icon's number are for those alone",
      (asked("/page"), asked("/approval"), (set(d._told["asked"]), d._told["badged"]) == told_before,
       d.waiting_now(d.douglas_status()), d.waiting_told(d.waiting_now(d.douglas_status()), {"asked": set(), "badged": ""})),
      ([{"id": "c0ffee11", "do": "sent", "to": 2, "of": 2}], [], True, None, ""))
sent.clear()
check("it is rung once", (look(NOW + 40100)[0], sent), ("", []))
frame = d.douglas_waiting()
check("the frame every screen is sent says it is the editor's, with its number, its times and how its page "
      "stands, and nothing of how many calls or what they are",
      (frame["what"], sorted(frame), frame["id"], frame["page"]["sent"]),
      ("editor", ["asked", "id", "page", "until", "what"], "c0ffee11", {"to": 2, "of": 2}))
D["asked"].clear()
code, out, log = call("/api/douglas/approval", {"id": "c0ffee11", "ack": True, "via": "phone"})
check("that it was seen goes to the door that answers nothing, like any seen",
      (code, out, asked("/page"), asked("/approval")),
      (200, {"ok": True, "message": "acknowledged"}, [{"id": "c0ffee11", "do": "ack", "via": "phone"}], []))
code, out, log = call("/api/douglas/approval", {"id": "c0ffee11", "yes": True, "via": "phone"})
check("a yes with its number is passed, like any yes, to the door answers go through, where there is no such "
      "change: this Pi has no way of its own to answer the editor",
      (out["ok"], asked("/approval")), (False, [{"id": "c0ffee11", "yes": True, "via": "phone"}]))
D["pending"] = waiting("0123abcd", at=0)
check("with a change waiting as well, the frame is the change's: that one can be answered here",
      (d.douglas_waiting()["id"], "what" in d.douglas_waiting()), ("0123abcd", False))
D["pending"] = None
D["handed"] = dict(handed(), until=time.time() - 1)
check("and what is no longer said to be waiting there is not in the frame, and is not rung for",
      (d.douglas_waiting(), look(NOW + 50000)[0]), (None, ""))
D["handed"] = None
D["asked"].clear()
check("given what he was just asked, the frame does not ask him again",
      (d.douglas_waiting({"waiting": None}), d.douglas_waiting(None), D["asked"]), (None, None, []))

print("-- a meeting being recorded: the mark every screen is sent --")
check("none, where he says nothing of one or cannot be asked",
      [d.douglas_recording(b) for b in (None, {}, {"state": "idle"}, {"recording": None}, {"recording": "yes"},
                                        {"recording": {"state": "stopped", "elapsed_s": 40}})], [None] * 6)
check("one under way: how it stands, by what and for how long, as he says it",
      d.douglas_recording({"recording": {"state": "recording", "scope": "phone", "elapsed_s": 754.4,
                                         "interrupted": False, "asked": False}}),
      {"state": "recording", "scope": "phone", "elapsed_s": 754.4, "interrupted": False, "asked": False})
check("and only in the shape it is known to have: no title, no number of his, nothing that is not one of these",
      d.douglas_recording({"recording": {"state": "paused", "scope": "the\nwhole house", "elapsed_s": "long",
                                         "interrupted": "yes", "asked": True, "id": "meet-1",
                                         "title": "Kitchen planning"}}),
      {"state": "paused", "scope": "", "elapsed_s": 0.0, "interrupted": False, "asked": True})

print("-- the watch --")
looks = []
def broken(book):
    looks.append(book is d._pages)
    raise OSError("the disk is gone, and here is what the change said")
d.page_look, d.PAGE_EVERY_S = broken, 0.01
threading.Thread(target=d.page_watch, daemon=True).start()
went_on = until(lambda: len(looks) >= 3)
d.page_look, d.PAGE_EVERY_S = (lambda book: ""), 5.0
check("it runs on a thread of its own, and a look that fails does not end it: the deck's events have that one "
      "failed and what kind of failure, never its words, and it looks again",
      (went_on, all(looks), events()[0]), (True, True, "page look failed: OSError"))

print()
print("FAILED: " + "; ".join(fails) if fails else "ALL PASS")
sys.exit(1 if fails else 0)
