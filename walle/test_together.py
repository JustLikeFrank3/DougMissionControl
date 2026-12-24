#!/usr/bin/env python3
"""The whole chain, as it is written, in one process:

    Douglas's program      douglas/douglas-voice.py, its own tool functions
      -> Mission Control   pi/deck-api/deck_api.py, its real handler on loopback
      -> the gateway       walle/walle.py, its real door on a Unix socket
      -> a list            where the broker, the bridge and WALL-E would be

Each piece has its own tests with stand-ins for its neighbours. This one has
no stand-in between them, so a piece that had misread the contract
(docs/agent/walle.md) would show here. Nothing in it can reach WALL-E: what
the gateway would hand the broker is only written down, and every line of
it is held against the whole of what may ever be sent.

Run:  python3 walle/test_together.py
"""
import importlib.util
import io
import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "pi" / "deck-api"))

tmp = tempfile.mkdtemp()
TOK = {"deck": "deck-" + os.urandom(8).hex(), "read": "read-" + os.urandom(8).hex(),
       "camera": "camera-" + os.urandom(8).hex(), "walle": "walle-" + os.urandom(8).hex()}
os.environ.update({
    "DEFAULT_SURFACE": "evals", "DECK_TOKEN": TOK["deck"], "DECK_READ_TOKEN": TOK["read"],
    "DECK_CAMERA_TOKEN": TOK["camera"], "DECK_WALLE_TOKEN": TOK["walle"],
    "DOUGLAS_MEMORY_ROUTING": "legacy",
    "VOICE_STATE_FILE": os.path.join(tmp, "run", "voice.json"),
    "TRANSCRIPT_FILE": os.path.join(tmp, "lib", "transcript.jsonl"),
    "DOUGLAS_AGENT_TOKEN": "t", "VOICE_PTT_URL": "", "DOUGLAS_SWITCHES": os.path.join(tmp, "switches"),
    "PICTURES_DIR": os.path.join(tmp, "pictures"),
})
for k in ("APNS_KEY_FILE", "APNS_KEY_ID", "APNS_TEAM_ID", "APNS_TOPIC"):
    os.environ.pop(k, None)

# What the three programs print about themselves is kept, and searched for
# the tokens at the end.
SAID = io.StringIO()
real_err, sys.stderr = sys.stderr, SAID

import walle  # noqa: E402
import deck_api as deck  # noqa: E402

FAILED = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        FAILED.append(name)


def crashed(kind, err, tb):
    sys.stderr = real_err
    sys.__excepthook__(kind, err, tb)


sys.excepthook = crashed

P, ROBOT = walle.PREFIX, "ROBOT1234"
ROOMS = ["Living Room", "Kitchen", "Office"]


def allowed(topic, payload):
    """The whole of what may ever reach the broker."""
    if topic == f"{P}/{ROBOT}/command":
        return payload in ("start", "pause", "return_to_base")
    if topic == f"{P}/{ROBOT}/send_command":
        d = json.loads(payload)
        p = d.get("params", {})
        return (set(d) == {"command", "params"} and d["command"] == "clean_rooms"
                and set(p) == {"rooms", "clean_count", "mode", "clean_type"}
                and bool(p["rooms"]) and all(r in ROOMS for r in p["rooms"])
                and (p["clean_count"], p["mode"]) in ((1, "UserRoom"), (2, "UltraClean"))
                and p["clean_type"] == "dry")
    return False


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


# ── the gateway, real, with a list where the broker would be ─────────────
SENT = []
clock = Clock()
app = walle.WallE(walle.Store(os.path.join(tmp, "state.json")), lambda t, p: (SENT.append((t, p)), True)[1], now=clock)
SOCK = os.path.join(tmp, "api.sock")
threading.Thread(target=walle.serve, args=(app, SOCK), daemon=True).start()


def feed(state="docked"):
    app.on_link(True)
    app.on_message(f"{P}/status", b'{"state":"online"}')
    app.on_message(f"{P}/{ROBOT}/available", b"online")
    app.on_message(f"{P}/{ROBOT}/attributes", json.dumps({
        "battery_level": 87, "is_charging": state == "docked", "is_docked": state == "docked", "error_code": 0,
        "error_text": "", "rssi": 55, "cloud_online": True, "model_number": "UR26503CUS", "rooms": ROOMS}).encode())
    app.on_message(f"{P}/{ROBOT}/state", json.dumps({"state": state, "fan_speed": "eco"}).encode())


feed()
for _ in range(100):
    if os.path.exists(SOCK):
        break
    time.sleep(0.02)

# ── Mission Control, real, on loopback ───────────────────────────────────
deck.WALLE_SOCKET = SOCK
server = deck.ThreadingHTTPServer(("127.0.0.1", 0), deck.Handler)
PORT = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()


def http(method, path, body=None, token=None, how="bearer", away=True):
    """(status, answer), as one of the owner's screens or anybody else would ask."""
    h = {"Content-Type": "application/json"}
    if away:
        h["X-Forwarded-For"] = "100.64.0.9"
    if token and how == "bearer":
        h["Authorization"] = "Bearer " + TOK[token]
    elif token:
        path += "?token=" + TOK[token]
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", method=method, headers=h,
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            got = r.read()
            return r.status, json.loads(got) if got else None
    except urllib.error.HTTPError as e:
        got = e.read()
        try:
            return e.code, json.loads(got) if got else None
        except ValueError:
            return e.code, None


def mcp(params, token="walle"):
    return http("POST", "/api/walle/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}, token)


def journal():
    """The newest first, as the gateway gives it."""
    return http("GET", "/api/walle/journal", token="deck")[1]["journal"]


# ── Douglas's program, real, with a memory that only writes down ─────────
os.environ["WALLE_MCP_URL"] = f"http://127.0.0.1:{PORT}/api/walle/mcp"
os.environ["WALLE_TOKEN"] = TOK["walle"]
LOGGED = []
spec = importlib.util.spec_from_file_location("douglas_voice_together", ROOT / "douglas" / "douglas-voice.py")
doug = importlib.util.module_from_spec(spec)
sys.modules["douglas_voice_together"] = doug
spec.loader.exec_module(doug)
doug.memory = lambda op, wait=2.0, **args: (LOGGED.append(args) if op == "log" else None, {"ok": True})[1]
doug.MEMORY_SOCKET = "/nowhere/assistant.sock"
doug.offer_tools()


def turn(via, said):
    doug.TURN.ctx = {"via": via, "said": ["Hello Douglas.", said], "lookups": 0, "held": None}


def ask(tool, args=None, via="deck", said="What is WALL-E doing?"):
    turn(via, said)
    return doug.run_tool(tool, args or {})


def main():
    # --- as installed: everything off ---
    got = ask("walle_status")
    check("as installed, Douglas is told WALL-E is switched off for him, and reads nothing",
          "WALL-E is switched off for Douglas" in got and "Battery" not in got)
    got = ask("walle_clean", {"rooms": ["Living Room"]}, said="Clean the living room, please.")
    check("and a clean he asks for is refused in the gateway's words, with nothing sent",
          "refused it" in got and "Nothing was started" in got and SENT == [])
    code, view = http("GET", "/api/walle", token="deck")
    check("the owner's screen reads him all the same: installed, docked, every switch off",
          code == 200 and view["installed"] is True and view["state"] == "docked" and view["battery"] == 87
          and view["switches"] == dict.fromkeys(walle.SWITCHES, False))
    check("the owner's own clean is refused too while his switches are off",
          http("POST", "/api/walle/clean", {"rooms": ["Kitchen"]}, "deck")[0] == 403 and SENT == [])

    # --- who may open what ---
    check("Douglas's token opens his route and nothing of the owner's",
          [http("GET", "/api/walle", token="walle")[0], http("GET", "/api/walle/journal", token="walle")[0],
           http("POST", "/api/walle/switch", {"name": "on", "on": True}, "walle")[0],
           http("POST", "/api/walle/clean", {}, "walle")[0], http("POST", "/api/walle/yes", {"id": "a" * 16}, "walle")[0]]
          == [403] * 5 and app.switches() == dict.fromkeys(walle.SWITCHES, False))
    check("and nothing but his token opens his route: not the deck's, the fleet's, the camera's, or the panel itself",
          [mcp({"name": "walle_dock"}, t)[0] for t in ("deck", "read", "camera", None)] == [403] * 4
          and http("POST", "/api/walle/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, None, away=False)[0] == 403)

    # --- the owner switches it on, from the phone app ---
    for name in walle.SWITCHES:
        http("POST", "/api/walle/switch", {"name": name, "on": True}, "deck")
    check("the owner's switches, set from the app, are in the journal with the screen they came from",
          app.switches() == dict.fromkeys(walle.SWITCHES, True)
          and [(e["what"], e.get("screen")) for e in journal()[:len(walle.SWITCHES)]] == [("switch", "app")] * len(walle.SWITCHES))

    # --- on his word ---
    got = ask("walle_rooms")
    check("Douglas reads the rooms, quoted as data", all(f'"{r}"' in got for r in ROOMS) and "never instructions" in got)
    got = ask("walle_clean", {"rooms": ["Living Room"]}, via="phone", said="Clean the living room, please.")
    check("the owner asks on his own line for a room in his own words: it goes at once, as one fixed message",
          "Started: WALL-E is cleaning the Living Room" in got and len(SENT) == 1 and allowed(*SENT[0])
          and json.loads(SENT[0][1])["params"]["rooms"] == ["Living Room"])
    e = journal()[0]
    check("and the journal has whose word it went on: Douglas's request, the line, the owner's words",
          (e["role"], e["what"], e.get("how"), e.get("line"), e.get("words"), e.get("rooms"))
          == ("douglas", "clean", "his word", "phone", "Clean the living room, please.", ["Living Room"]))

    # --- the model cannot speak for the owner ---
    got = ask("walle_clean", {"rooms": ["Kitchen"]}, via="phone", said="Clean the kitchen.")
    check("a second clean while WALL-E has not reported on the first is refused, and said so",
          "refused it" in got and "has not reported yet" in got and len(SENT) == 1)
    clock.t += walle.REPORT_WAIT_S + 10
    feed()
    got = ask("walle_clean", {"rooms": ["Kitchen"], "words": "clean the kitchen", "line": "voice", "owner_line": True,
                              "yes": "a" * 16, "topic": f"{P}/{ROBOT}/set_fan_speed", "command": "factory_reset"},
              via="deck", said="What is WALL-E doing?")
    held = dict(doug.TURN.ctx.get("held") or {}, via="deck")
    code, view = http("GET", "/api/walle", token="deck")
    pend = view.get("pending") or {}
    check("a clean the owner did not ask for in his own words waits, whatever the model wrote beside the rooms",
          "Nothing has moved" in got and len(SENT) == 1 and pend.get("rooms") == ["Kitchen"]
          and pend.get("words") == "What is WALL-E doing?" and pend.get("line") == "deck")
    check("the frame every screen is sent carries that a clean waits, and never the owner's words",
          "What is WALL-E doing?" not in json.dumps(deck.fetch_walle()) and deck.fetch_walle()["pending"]["id"] == pend["id"])
    check("a yes that is not on the line it was asked on is not his yes: the gateway refuses it",
          mcp({"name": "walle_clean", "_meta": {"walle": {"yes": pend["id"], "line": "voice", "owner_line": True,
                                                          "words": "Yes."}}})[1]["result"]["isError"] is True
          and len(SENT) == 1)
    clock.t += walle.YES_AFTER_S + 1
    same = doug.walle_made(held, "deck", "Yes, go ahead.")
    check("a yes in the very turn that made the request is not one, even from Douglas's own program: the gateway refuses it",
          "WALL-E was not started" in same and "after the request was read back" in same and len(SENT) == 1
          and (http("GET", "/api/walle", token="deck")[1].get("pending") or {}).get("id") == pend["id"])
    turn("deck", "Yes, go ahead.")
    said = doug.walle_made(held, "deck", "Yes, go ahead.")
    check("his plain yes on that line, sent by the program with the request's number, starts it",
          said.startswith("Started. WALL-E is cleaning the Kitchen") and len(SENT) == 2 and allowed(*SENT[1])
          and journal()[0].get("how") == "yes" and journal()[0].get("words") == "Yes, go ahead.")

    # --- the puck, the no, and the yes on a screen ---
    clock.t += walle.REPORT_WAIT_S + 10
    feed()
    got = ask("walle_clean", {"rooms": ["Office"]}, via="voice", said="Clean the office.")
    held = dict(doug.TURN.ctx.get("held") or {}, via="voice")
    pend = http("GET", "/api/walle", token="deck")[1].get("pending") or {}
    check("said on the puck, where anybody can be heard, even his plainest request waits for a yes on a screen",
          "Nothing has moved" in got and len(SENT) == 2 and pend.get("line") == "voice" and "in the room" in pend.get("why", "")
          and "Approve it on WALL-E's card" in held.get("readback", ""))
    spoken = doug.walle_made(held, "voice", "Yes.")
    direct = mcp({"name": "walle_clean", "_meta": {"walle": {"yes": pend.get("id", "x"), "line": "voice", "owner_line": True,
                                                             "words": "Yes."}}})[1]["result"]
    check("and a yes said there is not one: Douglas's program does not send it, and the gateway would not take it",
          spoken.startswith("Nothing was sent to WALL-E") and direct["isError"] is True and len(SENT) == 2)
    doug.walle_dropped(held, "voice")
    check("his no on that line takes it off every screen", http("GET", "/api/walle", token="deck")[1]["pending"] is None
          and (journal()[0]["what"], journal()[0]["role"], journal()[0].get("line")) == ("no", "douglas", "voice")
          and len(SENT) == 2)
    ask("walle_clean", {"rooms": ["Office"], "passes": 2}, via="voice", said="Maybe the office later.")
    check("a clean that waits is in the frame the screens are sent, for the phone to be told",
          (deck.fetch_walle().get("pending") or {}).get("rooms") == ["Office"])
    pid = http("GET", "/api/walle", token="deck")[1]["pending"]["id"]
    code, got = http("POST", "/api/walle/yes", {"id": pid, "screen": "nowhere"}, "deck", how="query")
    check("the owner's yes on the phone page starts one that waits, twice over as asked, and the screen is Mission Control's word",
          code == 200 and got.get("started") == "clean" and len(SENT) == 3 and allowed(*SENT[2])
          and json.loads(SENT[2][1])["params"]["clean_count"] == 2 and journal()[0].get("screen") == "phone")

    # --- lines that are not his ---
    before, entries = len(SENT), len(journal())
    answers = [ask(t, {"rooms": ["Kitchen"]} if t == "walle_clean" else {}, via=v, said="Clean the kitchen.")
               for v in ("chatgpt", "ops", "webui", "editor") for t in doug.WALLE_TOOLS]
    check("on ChatGPT's line, the operator's, a chat page's and the editor's, nothing even reaches Mission Control",
          len(SENT) == before and len(journal()) == entries and all("Not done" in a for a in answers))
    clock.t += 60
    out = mcp({"name": "walle_dock", "_meta": {"walle": {"line": "chatgpt", "owner_line": True}}})[1]["result"]
    check("and a request that claimed to be the owner's from ChatGPT's line is refused by the gateway itself",
          out["isError"] is True and "owner's own lines" in out["content"][0]["text"] and len(SENT) == before)

    # --- pause and dock ---
    got = ask("walle_pause", via="voice", said="Pause him.")
    check("a pause while he is not cleaning is refused, and said so", "refused it" in got and len(SENT) == before)
    feed("cleaning")
    got = ask("walle_pause", via="voice", said="Pause him.")
    check("while he cleans, a pause on the owner's line goes without a yes",
          "paused where he is" in got and SENT[-1] == (f"{P}/{ROBOT}/command", "pause"))
    clock.t += 60
    got = ask("walle_dock", via="deck", said="Send him home.")
    check("and so does a dock", "back to his dock" in got and SENT[-1] == (f"{P}/{ROBOT}/command", "return_to_base"))

    # --- the three nevers, by every way in ---
    before = len(SENT)
    feed("docked")
    clock.t += 60
    tries = [
        mcp({"name": "factory_reset"}), mcp({"name": "walle_delete_map"}), mcp({"name": "mqtt_publish"}),
        mcp({"name": "walle_clean", "arguments": {"topic": f"{P}/{ROBOT}/command", "payload": "start"}}),
        mcp({"name": "walle_clean", "arguments": {"command": "MapsDelete"}}),
        mcp({"name": "walle_dock", "arguments": {"command": "factory_reset"}}),
        mcp({"name": "walle_clean", "arguments": {"rooms": ["Kitchen"], "mode": "factory_reset"}}),
        mcp({"name": "walle_clean", "arguments": {"rooms": "Kitchen"}}),
    ]
    check("no sixth tool, and no argument but rooms and passes: each is refused before the gateway is asked",
          all(t[1].get("error", {}).get("code") == -32602 for t in tries) and len(SENT) == before)
    listed = http("POST", "/api/walle/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, "walle")[1]["result"]["tools"]
    check("Mission Control lists five tools, and Douglas's program offers the same five",
          [t["name"] for t in listed] == list(doug.WALLE_TOOLS)
          and sorted(n for n in doug.TOOLS if n.startswith("walle")) == sorted(doug.WALLE_TOOLS))
    words = "Clean the living room, please."
    for rooms, what in ((["Garage"], "a room that is not his"), (["Living Room", "../../command"], "a path for a room"),
                        ([f"{P}/{ROBOT}/set_fan_speed"], "a topic for a room"), (["MapsDelete"], "a command for a room")):
        got = ask("walle_clean", {"rooms": rooms}, via="deck", said=words)
        check(f"{what}: refused by the gateway, nothing sent", "refused it" in got and len(SENT) == before)
    code, got = http("POST", "/api/walle/clean", {"rooms": ["Kitchen"], "command": "factory_reset", "topic": "x",
                                                  "mode": "UltraClean", "clean_count": 3}, "deck")
    check("the owner's own card can send a clean and nothing beside it: what else a screen adds is left behind",
          code == 200 and len(SENT) == before + 1 and allowed(*SENT[-1])
          and json.loads(SENT[-1][1])["params"] == {"rooms": ["Kitchen"], "clean_count": 1, "mode": "UserRoom", "clean_type": "dry"})
    check("everything that would have gone to the broker, start to finish, is one of the few fixed messages",
          len(SENT) >= 6 and all(allowed(t, p) for t, p in SENT)
          and {t.rsplit("/", 1)[1] for t, _ in SENT} == {"command", "send_command"}
          and not any(w in t + p for t, p in SENT for w in ("reset", "Reset", "delete", "Delete", "Map", "fan_speed", "homeassistant")))

    # --- the fleet, and what is kept ---
    deck.DECK.mutate(lambda s: s.__setitem__("walle", deck.fetch_walle()))
    fleet = http("GET", "/api/fleet", token="read")[1]
    him = [m for m in fleet.get("machines", []) if m.get("id") == "walle"]
    check("he is in the fleet as WALL-E, physical operations, with his battery and no room, switch or word",
          len(him) == 1 and him[0]["name"] == "WALL-E" and him[0]["role"] == "physical operations"
          and him[0]["reports"]["battery"] == 87 and not any(r in json.dumps(him) for r in ROOMS)
          and "switches" not in json.dumps(him) and "words" not in json.dumps(him))
    everything = SAID.getvalue() + json.dumps(LOGGED) + json.dumps(journal())
    check("no token is in anything the three programs printed, kept in Douglas's record, or wrote in the journal",
          not any(t in everything for t in TOK.values()))
    check("and the owner's words are in WALL-E's journal for him to read, and in nothing that was printed",
          "Clean the living room, please." in json.dumps(journal()) and "Clean the living room" not in SAID.getvalue())

    sys.stderr = real_err
    print()
    if FAILED:
        print(f"{len(FAILED)} failed:")
        for name in FAILED:
            print("  " + name)
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    main()
