#!/usr/bin/env python3
"""WALL-E through Mission Control: who each token opens, what reaches walle's
socket, with which role and which body, Douglas's five MCP tools, the fleet
entry, and the notice on the phone. walle itself is stood in for on a
temporary Unix socket; its own rules are tested in walle/. No Pi needed, and
nothing here can move WALL-E.

The tokens below are made up for this test and are never printed: a check
says which token it used by name ("the deck's token"), not by value."""
import io, json, os, pathlib, socket, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
TOK = {"deck": "deck-" + os.urandom(8).hex(), "read": "read-" + os.urandom(8).hex(),
       "camera": "camera-" + os.urandom(8).hex(), "walle": "walle-" + os.urandom(8).hex()}
os.environ.update({"DEFAULT_SURFACE": "evals", "DECK_TOKEN": TOK["deck"], "DECK_READ_TOKEN": TOK["read"],
                   "DECK_CAMERA_TOKEN": TOK["camera"], "DECK_WALLE_TOKEN": TOK["walle"]})
for k in ("APNS_KEY_FILE", "APNS_KEY_ID", "APNS_TEAM_ID", "APNS_TOPIC"):
    os.environ.pop(k, None)
import deck_api as d
d.FLEET_KEEP_S = 0

# Everything the journal is told, for the checks at the end that no words,
# room names or tokens went into it.
JOURNAL = io.StringIO()
class Tee(io.TextIOBase):
    def write(self, s):
        JOURNAL.write(s)
        return len(s)
real_stderr, sys.stderr = sys.stderr, Tee()

fails = []
def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f" want {want!r}"))
    if not ok: fails.append(label)

# Checks that are also run against code broken on purpose: each returns the
# labels it found wrong, and says nothing.
def quietly(pairs):
    return [label for label, ok in pairs if not ok]

# ── walle, stood in for: it records what it is asked, by whom, with what ──
tmp = tempfile.mkdtemp()
SOCK = os.path.join(tmp, "api.sock")
d.WALLE_SOCKET = SOCK
ASKED = []
WORDS = "clean the living room please"
STATUS = {"name": "WALL-E", "state": "docked", "battery": 100, "charging": True, "docked": True,
          "error": None, "age_s": 212, "reachable": True, "trouble": None, "needs_signin": False,
          "rooms": ["Kitchen", "Living Room"],
          "switches": {"on": True, "clean": True, "pause": True, "dock": True, "douglas": True, "word": True},
          "bridge": "online", "robot": "…AB12", "robots_seen": 1, "suction": 0, "signal": -60,
          "model": "UR26503CUS", "pending": None}
REPLY = {}       # (method, path) -> (status, body), for one test to change

def default_reply(method, path, role):
    if (method, path) in REPLY:
        return REPLY[(method, path)]
    if path == "/status":
        return 200, STATUS
    if path == "/rooms":
        return 200, {"rooms": STATUS["rooms"]}
    if path == "/journal":
        return (200, {"journal": [{"at": 1, "role": "owner", "what": "switch", "result": "on"}]}) \
            if role == "owner" else (404, {"error": "not found"})
    if path in ("/clean", "/pause", "/dock", "/yes"):
        return 200, {"ok": True, "started": "clean" if path in ("/clean", "/yes") else path[1:], "rooms": [], "passes": 1}
    if path == "/switch":
        return 200, {"switches": STATUS["switches"]}
    return 200, {"ok": True}

def walle_side():
    srv = socket.socket(socket.AF_UNIX)
    srv.bind(SOCK)
    srv.listen(8)
    while True:
        c, _ = srv.accept()
        f = c.makefile("rb")
        first = f.readline().decode().split()
        hdrs = {}
        while (line := f.readline().decode().strip()):
            k, _, v = line.partition(":")
            hdrs[k.lower()] = v.strip()
        raw = f.read(int(hdrs.get("content-length", 0)))
        role = hdrs.get("x-walle-role")
        ASKED.append((first[0], first[1], role, json.loads(raw) if raw else None))
        code, out = default_reply(first[0], first[1], role)
        c.sendall(f"HTTP/1.0 {code} X\r\nContent-Type: application/json\r\n\r\n".encode() + json.dumps(out).encode())
        f.close()
        c.close()
threading.Thread(target=walle_side, daemon=True).start()
time.sleep(0.2)

server = d.ThreadingHTTPServer(("127.0.0.1", 0), d.Handler)
port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()

def call(method, path, body=None, token=None, how="query", away=True, headers=None, raw=None):
    """(status, answer). token: a key of TOK, or None. how: "query" (the
    phone page's way) or "bearer" (the app's). away: as if from another
    machine through the HTTPS proxy, not the panel itself."""
    h = {"Content-Type": "application/json", **(headers or {})}
    if away:
        h["X-Forwarded-For"] = "100.64.0.9"
    if token and how == "bearer":
        h["Authorization"] = "Bearer " + TOK[token]
    elif token:
        path += ("&" if "?" in path else "?") + "token=" + TOK[token]
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method, headers=h, data=data)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            got = r.read()
            return r.status, json.loads(got) if got else None
    except urllib.error.HTTPError as e:
        got = e.read()
        try:
            return e.code, json.loads(got) if got else None
        except ValueError:
            return e.code, None

RPC = {"n": 0}
def rpc(method, params=None, token="walle", how="bearer", **kw):
    RPC["n"] += 1
    msg = {"jsonrpc": "2.0", "id": RPC["n"], "method": method}
    if params is not None:
        msg["params"] = params
    return call("POST", "/api/walle/mcp", msg, token=token, how=how, **kw)

def tool(name, arguments=None, walle=None):
    params = {"name": name}
    if arguments is not None:
        params["arguments"] = arguments
    if walle is not None:
        params["_meta"] = {"walle": walle}
    code, out = rpc("tools/call", params)
    return code, out

OWNER_LINE = {"line": "voice", "owner_line": True, "words": WORDS, "turn": "turn-0001-aaaa"}

# ── the owner's routes ───────────────────────────────────────────────────
print("-- the owner's routes: passed on, as the owner, with the screen deck-api names --")
code, out = call("GET", "/api/walle", token="deck")
check("the reading, and that he is installed", (code, out["installed"], out["state"], out["pending"]),
      (200, True, "docked", None))
check("asked of walle as the owner", ASKED[-1], ("GET", "/status", "owner", None))
code, out = call("GET", "/api/walle/journal", token="deck", how="bearer")
check("the journal", (code, len(out["journal"]), ASKED[-1][:3]), (200, 1, ("GET", "/journal", "owner")))

def owner_screens():
    """The screen is deck-api's word, whatever the body says."""
    out = []
    call("POST", "/api/walle/switch", {"name": "on", "on": True, "screen": "douglas", "role": "douglas"}, token="deck")
    out.append(("switch from the phone page", ASKED[-1] == ("POST", "/switch", "owner",
                                                            {"name": "on", "on": True, "screen": "phone"})))
    call("POST", "/api/walle/clean", {"rooms": ["Kitchen"], "passes": 2, "screen": "panel", "line": "voice",
                                      "owner_line": True, "words": WORDS}, token="deck", how="bearer")
    out.append(("clean from the app", ASKED[-1] == ("POST", "/clean", "owner",
                                                    {"rooms": ["Kitchen"], "passes": 2, "screen": "app"})))
    call("POST", "/api/walle/pause", {"screen": "app"}, away=False)
    out.append(("pause from the panel", ASKED[-1] == ("POST", "/pause", "owner", {"screen": "panel"})))
    call("POST", "/api/walle/dock", {"screen": ""}, token="deck")
    out.append(("dock from the phone page", ASKED[-1] == ("POST", "/dock", "owner", {"screen": "phone"})))
    call("POST", "/api/walle/yes", {"id": "a1b2c3d4e5f60718", "screen": "x"}, token="deck", how="bearer")
    out.append(("yes from the app", ASKED[-1] == ("POST", "/yes", "owner", {"id": "a1b2c3d4e5f60718", "screen": "app"})))
    call("POST", "/api/walle/no", {"id": "a1b2c3d4e5f60718"}, token="deck")
    out.append(("no from the phone page", ASKED[-1] == ("POST", "/no", "owner", {"id": "a1b2c3d4e5f60718", "screen": "phone"})))
    call("POST", "/api/walle/clean", {}, token="deck")
    out.append(("a whole-floor clean is an empty body but for the screen",
                ASKED[-1] == ("POST", "/clean", "owner", {"screen": "phone"})))
    return out
for label, ok in owner_screens():
    check(label, ok, True)

n = len(ASKED)
for path, body, label in (("/api/walle/switch", {"name": "on", "on": "yes"}, "a switch's on is true or false"),
                          ("/api/walle/switch", {"name": "../x", "on": True}, "a switch's name is a word"),
                          ("/api/walle/clean", {"passes": 3}, "passes is 1 or 2"),
                          ("/api/walle/clean", {"passes": True}, "passes is not a true"),
                          ("/api/walle/clean", {"rooms": "Kitchen"}, "rooms is a list"),
                          ("/api/walle/clean", {"rooms": ["x" * 65]}, "a room's name is short"),
                          ("/api/walle/clean", {"rooms": ["r"] * 33}, "at most 32 rooms"),
                          ("/api/walle/yes", {"id": 5}, "an id is a string"),
                          ("/api/walle/no", {"id": "../../journal"}, "an id is not a path")):
    code, out = call("POST", path, body, token="deck")
    check(f"refused here: {label}", (code, out["error"]), (400, "refused"))
check("and none of them reached walle", len(ASKED), n)

REPLY[("POST", "/clean")] = (409, {"error": "refused", "why": "he is already cleaning"})
code, out = call("POST", "/api/walle/clean", {"rooms": ["Kitchen"]}, token="deck")
check("walle's refusal is passed on with its status and why", (code, out), (409, {"error": "refused", "why": "he is already cleaning"}))
REPLY.clear()

print("-- who may not use the owner's routes --")
def owner_closed():
    out = []
    n = len(ASKED)
    for tok in (None, "read", "camera", "walle"):
        for how in ("query", "bearer"):
            for method, path in (("GET", "/api/walle"), ("GET", "/api/walle/journal"), ("POST", "/api/walle/clean"),
                                 ("POST", "/api/walle/switch"), ("POST", "/api/walle/yes")):
                code, _ = call(method, path, {"name": "on", "on": True, "id": "a1"} if method == "POST" else None,
                               token=tok, how=how)
                out.append((f"{method} {path} with {tok or 'no'} token ({how})", code == 403))
    out.append(("nothing reached walle", len(ASKED) == n))
    return out
bad = quietly(owner_closed())
check("no token, the fleet's, the camera's or Douglas's WALL-E token opens an owner's route", bad, [])

print("-- Douglas's WALL-E token opens his route and nothing else --")
def walle_token_narrow():
    out = []
    n = len(ASKED)
    for how in ("query", "bearer"):
        for method, path in (("GET", "/api/state"), ("GET", "/api/fleet"), ("GET", "/api/cameras"),
                             ("GET", "/api/eyes/cameras"), ("POST", "/api/eyes/image"), ("GET", "/api/douglas"),
                             ("GET", "/api/douglas/memory"), ("POST", "/api/boot"), ("GET", "/api/push"),
                             ("GET", "/api/walle"), ("POST", "/api/walle/dock")):
            code, _ = call(method, path, {"camera": "x"} if method == "POST" else None, token="walle", how=how)
            out.append((f"{method} {path} ({how})", code == 403))
    out.append(("nothing reached walle on them", len(ASKED) == n))
    code, got = rpc("ping")
    out.append(("but it opens /api/walle/mcp", code == 200 and got.get("result") == {}))
    return out
# Nothing a route opened by mistake could reach is real: no boot is pressed
# and Douglas's machine is not asked, if this test were to fail.
d.fire_boot = lambda *a, **k: (False, "stood in")
d.douglas_status = lambda: {"agent": False}
bad = quietly(walle_token_narrow())
check("the WALL-E token opens /api/walle/mcp alone", bad, [])

def mcp_closed():
    out = []
    n = len(ASKED)
    for tok, how, away, label in (("deck", "bearer", True, "the deck's token"), ("deck", "query", True, "the deck's token in the address"),
                                  ("camera", "bearer", True, "the camera token"), ("read", "bearer", True, "the fleet's token"),
                                  (None, "bearer", False, "loopback, the panel itself"),
                                  ("deck", "bearer", False, "the deck's token on loopback"),
                                  (None, "bearer", True, "no token")):
        code, _ = rpc("tools/call", {"name": "walle_dock", "_meta": {"walle": OWNER_LINE}},
                      token=tok, how=how, away=away)
        out.append((label, code == 403))
    out.append(("nothing reached walle", len(ASKED) == n))
    return out
bad = quietly(mcp_closed())
check("the owner's token, the camera token, the fleet's token and loopback do not open /api/walle/mcp", bad, [])

code, _ = rpc("ping", headers={"Origin": "http://example.invalid"})
check("a request a web page made is refused, token or not", code, 403)
code, _ = call("GET", "/api/walle/mcp", token="walle", how="bearer")
check("GET on his route: POST only", code, 405)
code, _ = call("GET", "/api/walle/mcp", token="deck", how="bearer")
check("GET on his route with the deck's token: refused", code, 403)

saved = d.DECK_WALLE_TOKEN
d.DECK_WALLE_TOKEN = ""
code, _ = rpc("ping")
check("token unset: the route is closed to the token it had", code, 403)
code, _ = call("POST", "/api/walle/mcp?token=", {"jsonrpc": "2.0", "id": 1, "method": "ping"})
check("token unset: closed to an empty token", code, 403)
code, _ = call("POST", "/api/walle/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"}, away=False)
check("token unset: closed to loopback", code, 403)
d.DECK_WALLE_TOKEN = saved

# The same token as another is no token: decided when deck-api starts. In a
# child, so this one keeps its tokens; it prints only whether one is set.
child = subprocess.run([sys.executable, "-c", "import deck_api as d; print(bool(d.DECK_WALLE_TOKEN))"],
                       cwd=str(pathlib.Path(__file__).resolve().parent), capture_output=True, text=True, timeout=60,
                       env=dict(os.environ, DECK_WALLE_TOKEN=TOK["camera"]))
check("a WALL-E token that is the camera token counts as unset", child.stdout.strip(), "False")

# ── MCP: the protocol ────────────────────────────────────────────────────
print("-- MCP: initialize, notifications, ping, tools/list, nothing else --")
code, out = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                               "clientInfo": {"name": "douglas", "version": "1"}})
r = out["result"]
check("initialize: the version asked for, tools, and who answers",
      (code, r["protocolVersion"], r["capabilities"], r["serverInfo"]["name"]),
      (200, "2025-06-18", {"tools": {"listChanged": False}}, "walle"))
code, out = rpc("initialize", {"protocolVersion": "1999-01-01"})
check("initialize: a version not known is answered with the newest known", out["result"]["protocolVersion"],
      d.MCP_VERSIONS[0])
code, out = call("POST", "/api/walle/mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"},
                 token="walle", how="bearer")
check("notifications/initialized: accepted, no answer", (code, out), (202, None))
n = len(ASKED)
code, out = call("POST", "/api/walle/mcp", {"jsonrpc": "2.0", "method": "tools/call",
                                            "params": {"name": "walle_dock", "_meta": {"walle": OWNER_LINE}}},
                 token="walle", how="bearer")
check("a tools/call sent as a notification (no id) does nothing", (code, len(ASKED) - n), (202, 0))
code, out = rpc("ping")
check("ping", (code, out), (200, {"jsonrpc": "2.0", "id": RPC["n"], "result": {}}))
for m in ("resources/list", "prompts/list", "tools/call_raw", "logging/setLevel", "completion/complete"):
    code, out = rpc(m)
    check(f"{m}: no such method", out["error"]["code"], -32601)
code, out = call("POST", "/api/walle/mcp", [{"jsonrpc": "2.0", "id": 1, "method": "ping"}], token="walle", how="bearer")
check("a batch is refused", (code, out["error"]["code"]), (400, -32600))
code, out = call("POST", "/api/walle/mcp", raw=b"{not json", token="walle", how="bearer")
check("not JSON", (code, out["error"]["code"]), (400, -32700))
code, out = call("POST", "/api/walle/mcp", {"jsonrpc": "1.0", "id": 1, "method": "ping"}, token="walle", how="bearer")
check("not JSON-RPC 2.0", (code, out["error"]["code"]), (400, -32600))
code, out = call("POST", "/api/walle/mcp", {"jsonrpc": "2.0", "id": True, "method": "ping"}, token="walle", how="bearer")
check("an id that is a true is not an id", (code, out["error"]["code"]), (400, -32600))
code, out = rpc("tools/call", {"name": "walle_rooms", "arguments": {}, "_meta": {"walle": {"words": "x" * 20000}}})
check("a body over 16 KB is refused whole", (code, out["error"]["code"]), (413, -32600))

code, out = rpc("tools/list")
tools = out["result"]["tools"]
def tool_list_closed(tools):
    names = [t["name"] for t in tools]
    out = [("exactly five tools", names == ["walle_status", "walle_rooms", "walle_clean", "walle_pause", "walle_dock"])]
    for t in tools:
        s = t["inputSchema"]
        out.append((f"{t['name']}: closed schema", s.get("type") == "object" and s.get("additionalProperties") is False))
        for k, p in s.get("properties", {}).items():
            out.append((f"{t['name']}.{k}: not who is speaking", k not in ("line", "owner_line", "words", "yes", "no", "id")))
    out.append(("walle_clean takes rooms and passes, nothing else",
                set(tools[2]["inputSchema"]["properties"]) == {"rooms", "passes"}))
    out.append(("rooms: at most 32 strings; passes: 1 or 2",
                tools[2]["inputSchema"]["properties"]["rooms"]["maxItems"] == 32
                and tools[2]["inputSchema"]["properties"]["rooms"]["items"]["type"] == "string"
                and tools[2]["inputSchema"]["properties"]["passes"]["enum"] == [1, 2]))
    out.append(("the yes is not a tool", "yes" not in json.dumps([t["name"] for t in tools])))
    return out
check("tools/list: five tools, each closed", quietly(tool_list_closed(tools)), [])

# ── MCP: each tool to its gateway call ───────────────────────────────────
print("-- MCP: each tool's call to walle, always as Douglas, who is speaking from _meta --")
def mapping():
    out = []
    code, got = tool("walle_status", {}, OWNER_LINE)
    out.append(("walle_status is GET /status as douglas", ASKED[-1] == ("GET", "/status", "douglas", None)))
    out.append(("its answer is walle's JSON as text", json.loads(got["result"]["content"][0]["text"])["state"] == "docked"
                and got["result"]["isError"] is False))
    tool("walle_rooms")
    out.append(("walle_rooms is GET /rooms as douglas", ASKED[-1] == ("GET", "/rooms", "douglas", None)))
    tool("walle_clean", {"rooms": ["Living Room"], "passes": 1}, OWNER_LINE)
    out.append(("walle_clean is POST /clean with rooms, passes and _meta",
                ASKED[-1] == ("POST", "/clean", "douglas", {"rooms": ["Living Room"], "passes": 1, "line": "voice",
                                                            "owner_line": True, "words": WORDS, "turn": "turn-0001-aaaa"})))
    tool("walle_clean", None, {"line": "voice", "owner_line": True, "words": "clean the house"})
    out.append(("walle_clean with no arguments: the whole floor, walle decides",
                ASKED[-1] == ("POST", "/clean", "douglas", {"line": "voice", "owner_line": True, "words": "clean the house",
                                                            "turn": ""})))
    tool("walle_pause", {}, OWNER_LINE)
    out.append(("walle_pause is POST /pause with the line alone",
                ASKED[-1] == ("POST", "/pause", "douglas", {"line": "voice", "owner_line": True})))
    tool("walle_dock", {}, OWNER_LINE)
    out.append(("walle_dock is POST /dock with the line alone",
                ASKED[-1] == ("POST", "/dock", "douglas", {"line": "voice", "owner_line": True})))
    tool("walle_dock", {})
    out.append(("no _meta: no line, and not the owner's",
                ASKED[-1] == ("POST", "/dock", "douglas", {"line": "", "owner_line": False})))
    for v in ("true", 1, "yes", None):
        tool("walle_dock", {}, {"line": "voice", "owner_line": v})
        out.append((f"owner_line {v!r} is not true", ASKED[-1][3]["owner_line"] is False))
    tool("walle_clean", {"rooms": ["Kitchen"]}, {"line": "voice", "owner_line": True, "words": "clean the kitchen " + "x" * 400})
    out.append(("words over 400 characters are not passed on (so a clean waits for a yes)",
                ASKED[-1][3]["words"] == ""))
    return out
for label, ok in mapping():
    check(label, ok, True)

print("-- MCP: the model's arguments cannot say who is speaking, or anything else --")
def arguments_closed():
    out = []
    n = len(ASKED)
    for args, label in (({"rooms": ["Kitchen"], "line": "voice"}, "line in arguments"),
                        ({"rooms": ["Kitchen"], "owner_line": True}, "owner_line in arguments"),
                        ({"rooms": ["Kitchen"], "words": "clean the kitchen"}, "words in arguments"),
                        ({"yes": "a1b2c3d4"}, "a yes in arguments"),
                        ({"rooms": ["Kitchen"], "mode": "UltraClean"}, "an argument nobody offered"),
                        ({"passes": "2"}, "passes as a string"), ({"passes": 3}, "passes 3"),
                        ({"passes": 1.5}, "passes 1.5"), ({"rooms": "Kitchen"}, "rooms as a string"),
                        ({"rooms": [""]}, "an empty room"), ({"rooms": ["r"] * 33}, "33 rooms"),
                        ({"rooms": [{"name": "Kitchen"}]}, "a room that is not a name"), ({"rooms": None}, "rooms null")):
        code, got = tool("walle_clean", args, {"line": "chatgpt", "owner_line": False, "words": ""})
        out.append((f"walle_clean: {label}", code == 200 and got.get("error", {}).get("code") == -32602))
    for name in ("walle_status", "walle_rooms", "walle_pause", "walle_dock"):
        code, got = tool(name, {"rooms": []})
        out.append((f"{name} takes no argument", got.get("error", {}).get("code") == -32602))
    for name in ("walle_reset", "walle_locate", "walle_suction", "WALLE_STATUS", ""):
        code, got = tool(name, {})
        out.append((f"no such tool: {name!r}", got.get("error", {}).get("code") == -32602))
    code, got = rpc("tools/call", {"name": "walle_status", "arguments": ["x"]})
    out.append(("arguments that are not an object", got.get("error", {}).get("code") == -32602))
    for meta, label in (({"line": 5}, "a line that is a number"), ({"line": "v" * 33}, "a line that is long"),
                        ({"words": ["clean"]}, "words that are not a string"), ({"yes": 7}, "a yes that is a number"),
                        ({"yes": "../x"}, "a yes that is not an id")):
        code, got = tool("walle_dock", {}, meta)
        out.append((f"_meta: {label}", got.get("error", {}).get("code") == -32602))
    code, got = rpc("tools/call", {"name": "walle_dock", "_meta": "voice"})
    out.append(("_meta that is not an object", got.get("error", {}).get("code") == -32602))
    out.append(("none of it reached walle", len(ASKED) == n))
    return out
bad = quietly(arguments_closed())
check("every one refused before walle is asked", bad, [])

print("-- the panel's own page, and nobody else's, moves him without a token --")
n = len(ASKED)
code, _ = call("POST", "/api/walle/dock", {}, away=False)
check("the panel's own page, on loopback, with no token: let in", (code, ASKED[-1][:3]), (200, ("POST", "/dock", "owner")))
code, _ = call("POST", "/api/walle/dock", {}, away=False, headers={"Sec-Fetch-Site": "same-origin"})
check("and when its browser says the request is the page's own", code, 200)
n = len(ASKED)
for label, headers in (("a page from somewhere else, open in a browser on the Pi", {"Sec-Fetch-Site": "cross-site"}),
                       ("a page from another site of the same name", {"Sec-Fetch-Site": "same-site"}),
                       ("a name pointed at this machine", {"Host": f"panel.example.net:{port}"}),
                       ("localhost, which the panel never asks for", {"Host": f"localhost:{port}"})):
    for what, body in (("clean", {"rooms": ["Kitchen"]}), ("switch", {"name": "on", "on": True}), ("yes", {"id": "a1b2c3d4e5f60718"})):
        code, _ = call("POST", f"/api/walle/{what}", body, away=False, headers=headers)
        check(f"{label}: {what} refused", code, 403)
check("none of them reached walle", len(ASKED), n)
code, _ = call("POST", "/api/walle/dock", {}, token="deck", how="bearer", headers={"Sec-Fetch-Site": "cross-site"})
check("the deck's token is still the deck's token, wherever the app or the phone page asks from", code, 200)

print("-- MCP: the owner's spoken yes --")
tool("walle_clean", None, {"line": "voice", "owner_line": True, "words": "yes", "yes": "a1b2c3d4e5f60718",
                           "turn": "turn-0002-bbbb"})
check("walle_clean, no arguments, _meta.walle.yes: POST /yes, with the mark of the turn it was said in",
      ASKED[-1], ("POST", "/yes", "douglas", {"id": "a1b2c3d4e5f60718", "line": "voice", "owner_line": True, "words": "yes",
                                              "turn": "turn-0002-bbbb"}))
for bad in ("x", "a" * 65, "turn 0002 bbbb", ["turn-0002-bbbb"], 7, None):
    tool("walle_clean", None, {"line": "voice", "owner_line": True, "words": "yes", "yes": "a1b2c3d4e5f60718", "turn": bad})
    check(f"a turn mark that is not one ({str(bad)[:12]!r}) is passed on as none, which walle takes for no yes at all",
          ASKED[-1][3].get("turn"), "")
tool("walle_clean", {}, {"line": "voice", "owner_line": True, "words": "yes", "yes": "a1b2c3d4e5f60718"})
check("empty arguments are no arguments", ASKED[-1][:2], ("POST", "/yes"))
n = len(ASKED)
code, out = tool("walle_clean", {"rooms": ["Kitchen"]}, {"line": "voice", "owner_line": True, "words": "yes", "yes": "a1b2"})
check("a yes with arguments is refused", out["error"]["code"], -32602)
code, out = tool("walle_dock", {}, {"line": "voice", "owner_line": True, "words": "yes", "yes": "a1b2"})
check("a yes on another tool is refused", out["error"]["code"], -32602)
check("neither reached walle", len(ASKED), n)

print("-- MCP: the owner's spoken no --")
tool("walle_clean", None, {"line": "voice", "owner_line": True, "words": "", "no": "a1b2c3d4e5f60718"})
check("walle_clean, no arguments, _meta.walle.no: POST /no, with the line and never the words",
      ASKED[-1], ("POST", "/no", "douglas", {"id": "a1b2c3d4e5f60718", "line": "voice", "owner_line": True}))
n = len(ASKED)
code, out = tool("walle_clean", {"rooms": ["Kitchen"]}, {"line": "voice", "owner_line": True, "no": "a1b2"})
check("a no with arguments is refused", out["error"]["code"], -32602)
code, out = tool("walle_pause", {}, {"line": "voice", "owner_line": True, "no": "a1b2"})
check("a no on another tool is refused", out["error"]["code"], -32602)
code, out = tool("walle_clean", None, {"line": "voice", "owner_line": True, "yes": "a1b2", "no": "a1b2"})
check("a yes and a no together are refused", out["error"]["code"], -32602)
code, out = tool("walle_clean", None, {"line": "voice", "owner_line": True, "no": "../journal"})
check("a no that is not an id is refused", out["error"]["code"], -32602)
check("none of them reached walle", len(ASKED), n)

print("-- MCP: walle's refusal is an error result, with its why --")
REPLY[("POST", "/clean")] = (403, {"error": "refused", "why": "only on one of the owner's own lines"})
code, out = tool("walle_clean", {"rooms": ["Kitchen"]}, {"line": "chatgpt", "owner_line": True, "words": "clean the kitchen"})
check("isError, and walle's words", (code, out["result"]["isError"], json.loads(out["result"]["content"][0]["text"])),
      (200, True, {"error": "refused", "why": "only on one of the owner's own lines"}))
REPLY.clear()
REPLY[("GET", "/status")] = (200, "not an object")
code, out = tool("walle_status")
check("an answer from walle that is not an object is not passed through",
      (out["result"]["isError"], json.loads(out["result"]["content"][0]["text"])["error"]), (True, "refused"))
REPLY.clear()

# ── the frame, the fleet, the phone ──────────────────────────────────────
print("-- the frame every screen is sent, and the fleet --")
PENDING = {"id": "a1b2c3d4e5f60718", "rooms": ["Kitchen"], "passes": 1, "line": "voice",
           "words": "maybe the kitchen sometime", "why": "the owner's yes is needed", "left_s": 170}
STATUS["pending"] = PENDING
n = len(ASKED)
frame = d.fetch_walle()
check("one question a round, to the socket", (len(ASKED) - n, ASKED[-1][:3]), (1, ("GET", "/status", "owner")))
check("installed, answering, his state", (frame["installed"], frame["answering"], frame["state"], frame["battery"]),
      (True, True, "docked", 100))
check("what is waiting, without the owner's words or line", frame["pending"],
      {"id": "a1b2c3d4e5f60718", "rooms": ["Kitchen"], "passes": 1, "why": "the owner's yes is needed", "left_s": 170})
check("nowhere in the frame", "maybe the kitchen" in json.dumps(frame), False)
d.DECK.mutate(lambda s: s.__setitem__("walle", frame))
code, out = call("GET", "/api/state", token="deck")
check("in the state the screens fetch", out["walle"]["pending"]["id"], "a1b2c3d4e5f60718")
code, out = call("GET", "/api/walle", token="deck")
check("the owner's own reading has the words", out["pending"]["words"], "maybe the kitchen sometime")

def fleet_entry():
    code, f = call("GET", "/api/fleet", token="read")
    w = [m for m in f["machines"] if m["id"] == "walle"]
    out = [("listed once", len(w) == 1)]
    if w:
        w = w[0]
        out += [("as WALL-E, physical operations", (w["name"], w["role"]) == ("WALL-E", "physical operations")),
                ("up, docked, at 100", (w["up"], w["state"], w["reports"]["battery"]) == (True, "docked", 100)),
                ("seen this round", w["seen"] is not None and time.time() - w["seen"] < 60),
                ("no rooms, switches, or anything waiting", not any(k in json.dumps(w) for k in
                                                                    ("Kitchen", "switches", "a1b2c3d4", "pending")))]
    return out
check("WALL-E in /api/fleet, read with the fleet's token", quietly(fleet_entry()), [])

STATUS.update(reachable=False, trouble="WALL-E is off the network")
d.DECK.mutate(lambda s: s.__setitem__("walle", d.fetch_walle()))
w = [m for m in d.fleet()["machines"] if m["id"] == "walle"][0]
check("off the network: not up, and since when he was last reachable", (w["up"], w["seen"] is not None), (False, True))
STATUS.update(reachable=True, trouble=None)

print("-- telling the phone --")
PUSHED = []
d.push_soon = lambda title, text, kind, collapse="": PUSHED.append((title, text, kind, collapse))
d._walle_told.update(pending="", error=None)
STATUS["pending"] = None
d.walle_tell(d.fetch_walle())
check("nothing waiting, no error: nothing", PUSHED, [])
STATUS["pending"] = PENDING
d.walle_tell(d.fetch_walle())
check("a request starts waiting: one notice", [(p[0], p[2]) for p in PUSHED], [("WALL-E is waiting for a yes", "walle")])
check("which says neither the rooms nor anybody's words",
      any(x in json.dumps(PUSHED) for x in ("Kitchen", "maybe", "voice")), False)
d.walle_tell(d.fetch_walle())
check("the same request again: nothing more", len(PUSHED), 1)
STATUS["pending"] = dict(PENDING, id="ffff0000ffff0000")
d.walle_tell(d.fetch_walle())
check("another request: told again", len(PUSHED), 2)
STATUS["pending"] = None
STATUS["error"] = {"code": 7, "text": "Brush stuck under the sofa in the Living Room"}
d.walle_tell(d.fetch_walle())
check("an error appears: told, by its number", PUSHED[-1][:3], ("WALL-E reports an error", "Error 7. Open the app to see it.", "walle"))
check("and not his words for it", "sofa" in json.dumps(PUSHED), False)
d.walle_tell(d.fetch_walle())
check("the same error again: nothing more", len(PUSHED), 3)
d._walle_told.update(pending="", error=None)
d.walle_tell(d.fetch_walle())
check("a deck-api that has just started does not ring for an old error", len(PUSHED), 3)
STATUS["error"] = None
events = [e["text"] for e in d.DECK.snapshot()["events"] if e["source"] == "walle"]
check("each is a line in the events too, without words", (len(events), "Kitchen" in json.dumps(events)), (3, False))

# ── walle not there ──────────────────────────────────────────────────────
print("-- walle not installed --")
d.WALLE_SOCKET = os.path.join(tmp, "gone.sock")
code, out = call("GET", "/api/walle", token="deck")
check("the owner's reading says so", (code, out), (200, {"installed": False}))
code, out = call("POST", "/api/walle/clean", {}, token="deck")
check("a request is a clear error", (code, out["why"]), (503, d.WALLE_ABSENT))
code, out = call("GET", "/api/walle/journal", token="deck")
check("the journal too", code, 503)
code, out = tool("walle_status")
check("Douglas's tool: an error result, saying why",
      (out["result"]["isError"], json.loads(out["result"]["content"][0]["text"])["why"]), (True, d.WALLE_ABSENT))
frame = d.fetch_walle()
check("the frame: not installed", (frame["installed"], frame["answering"]), (False, False))
d.DECK.mutate(lambda s: s.__setitem__("walle", frame))
check("and he is not in the fleet", [m["id"] for m in d.fleet()["machines"] if m["id"] == "walle"], [])
PUSHED.clear()
d.walle_tell(frame)
check("nothing is told about a WALL-E nobody can read", PUSHED, [])
d.WALLE_SOCKET = SOCK

# ── the journal ──────────────────────────────────────────────────────────
print("-- what the journal got --")
said = JOURNAL.getvalue()
check("lines were written", "walle clean from the app: HTTP 200" in said and "walle mcp walle_dock: HTTP 200" in said, True)
check("no owner's words in it", any(x in said for x in (WORDS, "clean the house", "maybe the kitchen")), False)
check("no room names in it", any(x in said for x in ("Kitchen", "Living Room")), False)
check("no token in it", any(t in said for t in TOK.values()), False)

# ── broken on purpose: the checks above notice ──────────────────────────
print("-- broken on purpose: each break is noticed --")
real_auth = d.Handler._authorised
d.Handler._authorised = lambda self, q: real_auth(self, q) or self._token(q) == TOK["walle"]
check("broken on purpose: the gate takes the WALL-E token, and the check sees it",
      bool(quietly(walle_token_narrow())), True)
d.Handler._authorised = real_auth

real_may = d.Handler._may_ask_walle
d.Handler._may_ask_walle = lambda self, q: real_may(self, q) or self._authorised(q)
check("broken on purpose: the deck's token and loopback open Douglas's route, and the check sees it",
      bool(quietly(mcp_closed())), True)
d.Handler._may_ask_walle = real_may

real_owner = d.walle_owner
d.walle_owner = lambda what, body, screen: real_owner(what, body, str(body.get("screen") or screen))
check("broken on purpose: the screen taken from the body, and the check sees it",
      bool(quietly(owner_screens())), True)
d.walle_owner = real_owner

d.WALLE_TOOL_ARGS["walle_clean"] = ("rooms", "passes", "line", "owner_line", "words")
check("broken on purpose: the model's arguments may name the line, and the check sees it",
      bool(quietly(arguments_closed())), True)
d.WALLE_TOOL_ARGS["walle_clean"] = ("rooms", "passes")

opened = json.loads(json.dumps(tools))
opened[3]["inputSchema"]["additionalProperties"] = True
check("broken on purpose: a tool's schema left open, and the check sees it",
      bool(quietly(tool_list_closed(opened))), True)
check("broken on purpose: a sixth tool, and the check sees it",
      bool(quietly(tool_list_closed(tools + [{"name": "walle_reset", "inputSchema": d._NOTHING}]))), True)

real_meta = d.walle_meta
def loose_meta(params):
    out, why = real_meta(params)
    if out is not None:                        # anything truthy taken for the owner's line
        out["owner_line"] = bool(((params.get("_meta") or {}).get("walle") or {}).get("owner_line"))
    return out, why
d.walle_meta = loose_meta
check("broken on purpose: owner_line \"true\" taken for true, and the check sees it",
      bool(quietly(mapping())), True)
d.walle_meta = real_meta

check("and after the breaks, all is as it was",
      quietly(walle_token_narrow()) + quietly(mcp_closed()) + quietly(arguments_closed()) + quietly(mapping()), [])

sys.stderr = real_stderr
print(f"\n{'FAILED: ' + ', '.join(fails) if fails else 'all passed'}")
sys.exit(1 if fails else 0)
