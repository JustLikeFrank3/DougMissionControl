#!/usr/bin/env python3
"""Tests for walle.py, the gateway to WALL-E.

Two layers. The rules, with a clock that is moved by hand and a broker that
is a list. And the whole program: the real broker client against a stand-in
broker on loopback (CONNECT with a password, SUBSCRIBE, retained messages,
QoS 1 and its acknowledgement), and the real door on a Unix socket.

The stand-in speaks MQTT 3.1.1 as the standard describes it. These tests
show walle.py follows that; they do not show Mosquitto agrees (setup.sh
tries that on the machine, with every switch off).

Nothing here leaves the machine, and nothing here is WALL-E.

Run:  python3 walle/test_walle.py
"""
import http.client
import json
import os
import socket
import stat
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import walle  # noqa: E402

FAILED = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        FAILED.append(name)


ROBOT = "SHARKTEST0001Z1J4"
ROOMS = ["Sam's Room", "Bedroom", "Office", "Living Room", "Kitchen", "Den", "Room 1", "Hallway"]
P = walle.PREFIX


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t

    def tick(self, s):
        self.t += s


def allowed(topic, payload, robot=ROBOT, rooms=ROOMS):
    """The whole of what may ever reach the broker."""
    if topic == f"{P}/{robot}/command":
        return payload in ("start", "pause", "return_to_base")
    if topic == f"{P}/{robot}/send_command":
        d = json.loads(payload)
        p = d.get("params", {})
        return (set(d) == {"command", "params"} and d["command"] == "clean_rooms"
                and set(p) == {"rooms", "clean_count", "mode", "clean_type"}
                and bool(p["rooms"]) and all(r in rooms for r in p["rooms"])
                and (p["clean_count"], p["mode"]) in ((1, "UserRoom"), (2, "UltraClean"))
                and p["clean_type"] == "dry")
    return False


def feed(app, state="docked", rooms=ROOMS, robot=ROBOT, available="online", bridge="online", reason=None, **attrs):
    app.on_link(True)
    app.on_message(f"{P}/status", json.dumps({"state": bridge, **({"reason": reason} if reason else {})}).encode())
    app.on_message(f"{P}/{robot}/state", json.dumps({"state": state, "fan_speed": "eco"}).encode())
    a = {"battery_level": 100, "is_charging": state == "docked", "is_docked": state == "docked",
         "error_code": 0, "error_text": "", "rssi": 55, "cloud_online": True,
         "model_number": "UR26503CUS", "rooms": rooms, "floor_id": "f1"}
    a.update(attrs)
    app.on_message(f"{P}/{robot}/attributes", json.dumps(a).encode())
    app.on_message(f"{P}/{robot}/available", available.encode())


class Rig:
    """One gateway with a hand-moved clock and a list for a broker."""
    n = 0

    def __init__(self, tmp, on=(), fed=True, robot=""):
        Rig.n += 1
        self.clock = Clock()
        self.sent = []
        self.takes = True
        self.path = str(tmp / f"state{Rig.n}.json")
        self.store = walle.Store(self.path)
        self.app = walle.WallE(self.store, self._publish, now=self.clock, robot=robot)
        if fed:
            feed(self.app)
        for k in on:
            self.app.set_switch(k, True)

    def _publish(self, topic, payload):
        if self.takes is not False:                 # None: it went, and nobody confirmed it
            self.sent.append((topic, payload))
        return self.takes

    def journal(self):
        return self.app.journal(500)


ALL = ("on", "clean", "pause", "dock", "douglas", "word")
HIS = {"line": "deck", "owner_line": True}
T1, T2 = "turn-0001-aaaa", "turn-0002-bbbb"
ROOM = {"line": "voice", "owner_line": True}


def refused(fn, *a, **k):
    """(status, why) if it was refused, None if it went through."""
    try:
        fn(*a, **k)
    except walle.Refused as e:
        return e.status, str(e)
    return None


def rules(tmp):
    # --- the fixed table ---
    check("the table has three words and one room message, and nothing else",
          walle.message("clean", ROBOT) == (f"{P}/{ROBOT}/command", "start")
          and walle.message("pause", ROBOT) == (f"{P}/{ROBOT}/command", "pause")
          and walle.message("dock", ROBOT) == (f"{P}/{ROBOT}/command", "return_to_base")
          and allowed(*walle.message("clean", ROBOT, ["Kitchen"], 1))
          and allowed(*walle.message("clean", ROBOT, ["Kitchen", "Office"], 2)))
    unknown = 0
    for kind in ("stop", "locate", "mop", "vacuum_and_mop", "explore", "reset", "set_fan_speed", "", "command"):
        try:
            walle.message(kind, ROBOT)
        except KeyError:
            unknown += 1
    check("a kind that is not clean, pause or dock cannot be built at all", unknown == 9)
    src = Path(walle.__file__).read_text()
    check("the program does not know the bridge's other topics or SharkNinja's other settings",
          not any(w in src for w in ("set_fan_speed", "set_water_flow", "clean_mode", "Find_Device",
                                     "MapsDelete", "DeleteMaps", "Schedule", "Explore", "locate",
                                     "vacuum_and_mop", "factory")))

    # --- everything is off until the owner switches it on ---
    r = Rig(tmp)
    check("a new gateway has every switch off", r.app.switches() == dict.fromkeys(ALL, False))
    offs = [refused(r.app.clean, "owner"), refused(r.app.pause, "owner"), refused(r.app.dock, "owner"),
            refused(r.app.clean, "douglas", ["Kitchen"], **HIS, words="clean the kitchen"),
            refused(r.app.pause, "douglas", **HIS), refused(r.app.dock, "douglas", **HIS)]
    check("so nothing is sent for anybody, and each refusal says why",
          all(o and o[0] == 403 and "switched off" in o[1] for o in offs) and r.sent == [])
    check("and Douglas reads nothing", refused(r.app.may_read, "douglas") is not None
          and refused(r.app.may_read, "owner") is None)
    r.app.set_switch("on", True)
    check("the main switch alone opens no command",
          all(refused(f, "owner") for f in (r.app.clean, r.app.pause, r.app.dock)) and r.sent == [])
    check("a switch is one of six, and on or off",
          refused(r.app.set_switch, "factory_reset", True) is not None
          and refused(r.app.set_switch, "clean", "yes") is not None
          and refused(r.app.set_switch, "clean", 1) is not None)

    # --- the owner's own command goes ---
    r = Rig(tmp, on=("on", "clean", "pause", "dock"))
    got = r.app.clean("owner", ["kitchen", "SAMS ROOM"], 1, screen="panel")
    check("the owner's clean goes at once, with the rooms as WALL-E spells them",
          got["started"] == "clean" and got["rooms"] == ["Kitchen", "Sam's Room"] and len(r.sent) == 1
          and allowed(*r.sent[0]) and json.loads(r.sent[0][1])["params"]["rooms"] == ["Kitchen", "Sam's Room"])
    check("too soon after it, the next is refused",
          refused(r.app.clean, "owner") == (429, "a command was sent a moment ago") and len(r.sent) == 1)
    r.clock.tick(6)
    check("no rooms is the whole floor", r.app.clean("owner")["rooms"] == [] and r.sent[-1] == (f"{P}/{ROBOT}/command", "start"))
    r.clock.tick(6)
    bad = [refused(r.app.clean, "owner", ["Garage"]), refused(r.app.clean, "owner", "Kitchen"),
           refused(r.app.clean, "owner", [["Kitchen"]]), refused(r.app.clean, "owner", ["Kitchen"], 3),
           refused(r.app.clean, "owner", ["Kitchen"], True), refused(r.app.clean, "owner", ["Kitchen"], "2"),
           refused(r.app.clean, "owner", ["Kitchen"], 2.0), refused(r.app.clean, "owner", [], 2),
           refused(r.app.clean, "owner", ["Kitchen"] * 40)]
    check("a room not on his list, a malformed list, a wrong pass count: refused, nothing sent",
          all(bad) and [b[0] for b in bad] == [404, 400, 400, 400, 400, 400, 400, 400, 400] and len(r.sent) == 2)
    got = r.app.clean("owner", ["Office", "office"], 2)
    check("two passes is the Matrix clean, and a room named twice is cleaned once",
          json.loads(r.sent[-1][1])["params"] == {"rooms": ["Office"], "clean_count": 2,
                                                  "mode": "UltraClean", "clean_type": "dry"})

    # --- what WALL-E is doing decides what makes sense ---
    r = Rig(tmp, on=("on", "clean", "pause", "dock"))
    check("pause when he is not cleaning: refused", refused(r.app.pause, "owner") == (409, "he is not cleaning"))
    check("dock when he is docked: refused", refused(r.app.dock, "owner") == (409, "he is already on his dock"))
    feed(r.app, state="cleaning")
    check("clean while he is cleaning: refused", refused(r.app.clean, "owner", ["Kitchen"])[0] == 409)
    check("pause while he is cleaning goes", r.app.pause("owner")["started"] == "pause" and r.sent[-1][1] == "pause")
    r.clock.tick(6)
    check("dock while he is out goes", r.app.dock("owner")["started"] == "dock" and r.sent[-1][1] == "return_to_base")
    feed(r.app, state="error", error_code=7, error_text="Side wheel is stuck")
    r.clock.tick(6)
    check("clean while he reports an error: refused, and the reading has the error in words",
          refused(r.app.clean, "owner")[0] == 409
          and r.app.reading("owner")["error"] == {"code": 7, "text": "Side wheel is stuck"})

    # --- nothing is sent on a reading that cannot be trusted ---
    def trouble(change, word):
        r = Rig(tmp, on=("on", "clean", "pause", "dock"))
        change(r.app)
        got = refused(r.app.clean, "owner", ["Kitchen"])
        rd = r.app.reading("owner")
        return bool(got) and got[0] == 503 and word in got[1] and r.sent == [] and not rd["reachable"] and word in rd["trouble"]
    check("no broker: nothing is sent", trouble(lambda a: a.on_link(False), "lost the broker"))
    check("the bridge down: nothing is sent", trouble(lambda a: feed(a, bridge="offline"), "bridge to SharkNinja is down"))
    check("the sign-in ended: nothing is sent, and the owner is told to sign in",
          trouble(lambda a: feed(a, bridge="auth_error", reason="login_needed"), "sign in again")
          and trouble(lambda a: feed(a, bridge="auth_error"), "sign in again"))
    r = Rig(tmp, on=("on", "clean"))
    feed(r.app, bridge="auth_error", reason="login_needed")
    ended = r.app.reading("owner")["needs_signin"]
    feed(r.app, bridge="auth_error", reason="unavailable")
    check("SharkNinja's sign-in merely slow: nothing is sent, and the owner is not sent to sign in",
          ended is True and r.app.reading("owner")["needs_signin"] is False
          and "waiting to try again" in refused(r.app.clean, "owner")[1] and r.sent == [])
    check("WALL-E off the network: nothing is sent", trouble(lambda a: feed(a, available="offline"), "off the network"))
    check("SharkNinja says he is not connected: nothing is sent",
          trouble(lambda a: feed(a, cloud_online=False), "off the network"))
    check("a second robot on the account, and none chosen: nothing is sent",
          trouble(lambda a: feed(a, robot="OTHERROBOT0002"), "more than one robot"))
    r = Rig(tmp, on=("on", "clean"), fed=False)
    check("before the bridge has said anything: nothing is sent",
          refused(r.app.clean, "owner")[0] == 503 and r.app.reading("owner")["state"] == "unknown")
    r = Rig(tmp, on=("on", "clean"), robot=ROBOT)
    feed(r.app, robot="OTHERROBOT0002")
    check("with the owner's robot chosen, a second robot changes nothing",
          r.app.clean("owner", ["Kitchen"])["started"] == "clean" and allowed(*r.sent[0]))
    r = Rig(tmp, on=("on", "clean"), fed=False)
    for robot in ("a+b", "#", "x/y", "sh", "bad id here", "é" * 8):
        feed(r.app, robot=robot)
    check("an id that could bend a topic is never taken for a robot", r.app.robots == {})
    r.takes = False
    feed(r.app)
    got = refused(r.app.clean, "owner", ["Kitchen"])
    check("a message the broker did not take is said so, and is in the journal",
          got == (503, "the broker did not take the message: nothing was sent") and "refused" in r.journal()[0]["result"])
    r = Rig(tmp, on=("on", "clean", "douglas", "word"))
    r.takes = None
    got = refused(r.app.clean, "owner", ["Kitchen"])
    check("one that went and was never confirmed is not called refused: it is not known whether he got it",
          got[0] == 502 and "not known whether" in got[1] and len(r.sent) == 1
          and "refused" not in r.journal()[0]["result"] and "not confirmed" in r.journal()[0]["result"]
          and r.journal()[0]["sent"]["payload"] == r.sent[0][1])
    r.takes = True
    r.clock.tick(walle.MIN_GAP_S + 1)
    again = refused(r.app.clean, "douglas", ["Kitchen"], **HIS, words="clean the kitchen")
    check("and Douglas's side cannot send the same again while WALL-E has not reported",
          again == (409, "a clean was sent a moment ago and he has not reported yet") and len(r.sent) == 1)

    # --- Douglas: only on the owner's lines ---
    r = Rig(tmp, on=ALL)
    words = "clean the kitchen"
    lines = [refused(r.app.clean, "douglas", ["Kitchen"], line="voice", owner_line=False, words=words),
             refused(r.app.clean, "douglas", ["Kitchen"], line="voice", owner_line="true", words=words),
             refused(r.app.clean, "douglas", ["Kitchen"], line="voice", owner_line=1, words=words),
             refused(r.app.clean, "douglas", ["Kitchen"], line="chatgpt", owner_line=True, words=words),
             refused(r.app.clean, "douglas", ["Kitchen"], line="ops", owner_line=True, words=words),
             refused(r.app.clean, "douglas", ["Kitchen"], line="ChatGPT ", owner_line=True, words=words),
             refused(r.app.clean, "douglas", ["Kitchen"], line="", owner_line=True, words=words),
             refused(r.app.clean, "douglas", ["Kitchen"], line="chat", owner_line=True, words=words),
             refused(r.app.clean, "douglas", ["Kitchen"], line="kitchen-tablet", owner_line=True, words=words),
             refused(r.app.clean, "douglas", ["Kitchen"], line="DECK", owner_line=True, words=words),
             refused(r.app.pause, "douglas", line="chatgpt", owner_line=True),
             refused(r.app.dock, "douglas", line="voice", owner_line=False)]
    check("not the owner's line, or a line that never is: refused, whatever it says of itself",
          all(o and o[0] == 403 and "owner's own lines" in o[1] for o in lines) and r.sent == [])
    r.app.set_switch("douglas", False)
    check("Douglas's switch off: refused on any line",
          refused(r.app.clean, "douglas", ["Kitchen"], **HIS, words=words)[0] == 403 and r.sent == [])

    # --- his word ---
    def word(text, rooms, passes=1):
        return walle.his_word(text, rooms, passes, ROOMS)
    check("his word: a plain request for the rooms asked for",
          word("clean the living room", ["Living Room"])
          and word("Douglas, can you vacuum Sam's room and the kitchen?", ["Sam's Room", "Kitchen"])
          and word("Clean room one, please.", ["Room 1"]) and word("clean the house", [])
          and word("vacuum the office twice", ["Office"], 2))
    check("his word: the ways a person asks",
          word("Can you clean the living room for me, please?", ["Living Room"])
          and word("Hey Douglas, have WALL-E vacuum the office and the kitchen", ["Office", "Kitchen"])
          and word("Yes, clean the kitchen", ["Kitchen"]) and word("start cleaning the kitchen now", ["Kitchen"])
          and word("I want you to clean the kitchen floor", ["Kitchen"])
          and word("deep clean the office", ["Office"], 2) and word("Tell Wall-E to go clean Sam's room, thanks", ["Sam's Room"]))
    check("his word: the whole floor only when he named it",
          word("clean everywhere", []) and word("vacuum the whole house please", []) and word("clean all the rooms", [])
          and not word("clean", []) and not word("start cleaning", []) and not word("Douglas, vacuum please", [])
          and not word("vacuum the garage", []) and not word("clean the house", ["Kitchen"]))
    check("not his word: a sentence that is about something else, though it has the word in it",
          not word("clean up this email draft", []) and not word("The kitchen is clean now, thanks", ["Kitchen"])
          and not word("the kitchen looks clean", ["Kitchen"])
          and not word("can you clean up my notes from the office meeting", ["Office"])
          and not word("I need to clean the kitchen myself", ["Kitchen"])
          and not word("I want to clean the kitchen", ["Kitchen"]) and not word("I need to vacuum the office", ["Office"])
          and word("I'd like him to vacuum the office", ["Office"])
          and not word("should we clean the kitchen", ["Kitchen"]) and not word("can he clean the kitchen", ["Kitchen"]))
    check("not his word: taken back, put off, or turned round in the same breath",
          not word("Wally, avoid cleaning the kitchen", ["Kitchen"]) and not word("clean the kitchen? nah", ["Kitchen"])
          and not word("clean the kitchen. I mean, nah, forget it", ["Kitchen"])
          and not word("clean the kitchen in an hour", ["Kitchen"]) and not word("clean the kitchen at 5pm", ["Kitchen"])
          and not word("hold off, then clean the kitchen", ["Kitchen"]) and not word("never clean the kitchen", ["Kitchen"])
          and not word("no, clean the kitchen", ["Kitchen"]) and not word("clean the kitchen but not now", ["Kitchen"])
          and not word("clean the kitchen " + "please " * 30, ["Kitchen"]))
    check("not his word: about himself or somebody else, or a question that is not asking for it",
          not word("I'd like to vacuum the bathroom", ["Bathroom"]) and not word("Need to vacuum the living room", ["Living Room"])
          and not word("Have to clean the kitchen", ["Kitchen"]) and not word("Just want to clean the kitchen", ["Kitchen"])
          and not word("Tell him I need to clean the kitchen", ["Kitchen"])
          and not word("Can the robot clean the bathroom?", ["Bathroom"]) and not word("Want to vacuum the hallway?", ["Hallway"])
          and not word("So you want to clean the office?", ["Office"]) and not word("Clean the kitchen?", ["Kitchen"])
          and not word("you clean the kitchen", ["Kitchen"]) and not word("to clean the kitchen", ["Kitchen"])
          and not word("let's clean the kitchen", ["Kitchen"]) and not word("the robot clean the kitchen", ["Kitchen"])
          and word("Will you clean the kitchen?", ["Kitchen"]) and word("Could you please go ahead and vacuum the office", ["Office"])
          and word("Can you tell WALL-E to clean the kitchen?", ["Kitchen"]) and word("Douglas, please have him clean the kitchen", ["Kitchen"]))
    check("not his word: anything in it this program cannot read, or more than it reads",
          not word("Clean the kitchen, нет, завтра", ["Kitchen"]) and not word("Clean the kitchen 明天", ["Kitchen"])
          and not word("Clean the kitchen 🙄", ["Kitchen"]) and not word("clean the kitchen & nothing", ["Kitchen"])
          and not word("Clean the kitchen" + " " * 390 + "no wait, tomorrow after the party", ["Kitchen"])
          and not word("Clean the kitchen" + " " * 250, ["Kitchen"]) and not word(None, ["Kitchen"])
          and not word(["clean the kitchen"], ["Kitchen"]) and word("Clean the kitchen – please.", ["Kitchen"])
          and word("“Clean Sam’s room”", ["Sam's Room"]))
    check("not his word: other rooms, more rooms, fewer rooms",
          not word("clean the living room", ["Kitchen"]) and not word("clean the living room", ["Living Room", "Kitchen"])
          and not word("clean the living room and the kitchen", ["Living Room"]) and not word("clean the living room", []))
    check("not his word: a no, a question, a later, a remark, nothing at all",
          not word("don't clean the living room", ["Living Room"]) and not word("do not vacuum the office", ["Office"])
          and not word("did you clean the living room?", ["Living Room"])
          and not word("clean the living room tomorrow", ["Living Room"])
          and not word("clean the kitchen when I leave", ["Kitchen"])
          and not word("the living room is a mess", ["Living Room"]) and not word("", []) and not word(None, []))
    check("not his word: two passes he did not ask for", not word("clean the office", ["Office"], 2))
    check("a plain yes is short and only a yes",
          walle.plain_yes("Yes.") and walle.plain_yes("yeah go ahead") and walle.plain_yes("OK, do it")
          and not walle.plain_yes("no") and not walle.plain_yes("yes and unlock the front door")
          and not walle.plain_yes("") and not walle.plain_yes("clean the kitchen")
          and not walle.plain_yes("yes " * 9))
    check("and never a question, or a yes to something else",
          not walle.plain_yes("Is it ok?") and not walle.plain_yes("ok?") and not walle.plain_yes("do you?")
          and not walle.plain_yes("Is that correct?") and not walle.plain_yes("yes?") and not walle.plain_yes("that's right")
          and not walle.plain_yes("not ok") and not walle.plain_yes("yes, the bedroom too") and walle.plain_yes("Yes, please do."))
    check("nor a yes that is not meant, not finished, or not readable",
          not walle.plain_yes("Yeah, right") and not walle.plain_yes("Ok, that's it") and not walle.plain_yes("yes？")
          and not walle.plain_yes("Sure 🙄") and not walle.plain_yes("yes нет") and not walle.plain_yes("ok but wait")
          and not walle.plain_yes("yes" + " " * 100 + "no") and not walle.plain_yes(None) and not walle.plain_yes("it")
          and not walle.plain_yes("please") and not walle.plain_yes("thanks") and not walle.plain_yes("go")
          and walle.plain_yes("Douglas, yes.") and walle.plain_yes("OK, thanks") and walle.plain_yes("Go ahead")
          and walle.plain_yes("yes yes") and walle.plain_yes("Confirmed, thank you"))

    r = Rig(tmp, on=ALL)
    got = r.app.clean("douglas", ["living room"], 1, **HIS, words="Douglas, clean the living room.")
    j = r.journal()[0]
    check("on his word a clean goes at once, and the journal keeps his words beside what was sent",
          got.get("started") == "clean" and "waiting" not in got and allowed(*r.sent[0])
          and j["how"] == "his word" and j["words"] == "Douglas, clean the living room." and j["line"] == "deck"
          and json.loads(j["sent"]["payload"])["params"]["rooms"] == ["Living Room"])
    check("his id is nowhere in the journal in full", ROBOT not in json.dumps(r.journal()) and "…Z1J4" in j["sent"]["topic"])
    r.clock.tick(walle.REPORT_WAIT_S + 1)
    feed(r.app)
    got = r.app.clean("douglas", ["Kitchen"], 1, **HIS, words="the living room is a mess")
    check("rooms that are not his words do not go: the request waits, and nothing is sent",
          got.get("waiting") is True and got["rooms"] == ["Kitchen"] and "not plainly" in got["why"]
          and len(r.sent) == 1 and r.app.reading("owner")["pending"]["id"] == got["id"]
          and r.app.reading("douglas")["waiting"]["id"] == got["id"])
    check("one request waits at a time",
          refused(r.app.clean, "douglas", ["Office"], **HIS, words="clean the office") == (409, "a request is already waiting for the owner's yes"))
    check("a yes under another id is no yes",
          refused(r.app.approve, "owner", "0" * 16)[0] == 404 and refused(r.app.approve, "owner", None)[0] == 404
          and len(r.sent) == 1)
    done = r.app.approve("owner", got["id"], screen="app")
    j = r.journal()[0]
    check("the owner's yes on a screen sends it, and the journal says which screen",
          done["started"] == "clean" and done["rooms"] == ["Kitchen"] and allowed(*r.sent[-1])
          and j["how"] == "yes" and j["screen"] == "app" and j["asked_on"] == "deck"
          and r.app.reading("owner")["pending"] is None)
    check("and it cannot be said twice", refused(r.app.approve, "owner", got["id"])[0] == 404 and len(r.sent) == 2)

    r = Rig(tmp, on=("on", "clean", "douglas"))                  # "his word" off
    got = r.app.clean("douglas", ["Kitchen"], **HIS, words="clean the kitchen")
    check("with his-word off, even his plain request waits for the hold", got.get("waiting") is True and r.sent == [])
    check("and Douglas's side cannot give that yes",
          refused(r.app.approve, "douglas", got["id"], **HIS, words="yes")[0] == 403 and r.sent == [])
    r.clock.tick(walle.PENDING_S + 1)
    check("a request nobody answers ends by itself, and the journal says so",
          r.app.reading("owner")["pending"] is None and r.journal()[0]["what"] == "expired"
          and refused(r.app.approve, "owner", got["id"])[0] == 404 and r.sent == [])

    r = Rig(tmp, on=ALL)
    got = r.app.clean("douglas", ["Kitchen", "Office"], 2, **HIS, words="OK thanks", turn=T1)
    same = [refused(r.app.approve, "douglas", got["id"], **HIS, words="OK thanks", turn=T1),
            refused(r.app.approve, "douglas", got["id"], **HIS, words="OK thanks", turn=T2),
            refused(r.app.approve, "douglas", got["id"], **HIS, words="OK thanks")]
    r.clock.tick(walle.YES_AFTER_S + 1)
    same += [refused(r.app.approve, "douglas", got["id"], **HIS, words="OK thanks", turn=T1),
             refused(r.app.approve, "douglas", got["id"], **HIS, words="OK thanks"),
             refused(r.app.approve, "douglas", got["id"], **HIS, words="OK thanks", turn="x"),
             refused(r.app.approve, "douglas", got["id"], **HIS, words="OK thanks", turn=["a-later-turn"])]
    check("the words that made a request cannot also be its yes: not in the same turn, not at once, not with no turn named",
          all(x is not None and x[0] == 403 and "after the request was read back" in x[1] for x in same)
          and r.sent == [] and r.app.reading("owner")["pending"] is not None)
    r = Rig(tmp, on=ALL)
    got = r.app.clean("douglas", ["Office"], **HIS, words="maybe the office")
    r.clock.tick(walle.YES_AFTER_S + 1)
    check("and a request that named no turn has its yes on a screen, not spoken",
          refused(r.app.approve, "douglas", got["id"], **HIS, words="Yes.", turn=T2)[0] == 403 and r.sent == []
          and r.app.approve("owner", got["id"], screen="panel")["started"] == "clean")

    r = Rig(tmp, on=ALL)
    got = r.app.clean("douglas", ["Office"], **HIS, words="how about the office", turn=T1)
    r.clock.tick(walle.YES_AFTER_S + 1)
    spoken = [refused(r.app.approve, "douglas", got["id"], **HIS, words="yes, and the bedroom too", turn=T2),
              refused(r.app.approve, "douglas", got["id"], line="chatgpt", owner_line=True, words="yes", turn=T2),
              refused(r.app.approve, "douglas", got["id"], line="voice", owner_line=False, words="yes", turn=T2),
              refused(r.app.approve, "douglas", got["id"], **HIS, words="yes" + " " * 500 + "no wait", turn=T2),
              refused(r.app.approve, "douglas", "f" * 16, **HIS, words="yes", turn=T2)]
    check("a spoken yes counts only as a plain yes, on his line, for that request",
          all(spoken) and r.sent == [] and r.app.reading("owner")["pending"] is not None)
    other = dict(HIS, line="phone" if HIS["line"] != "phone" else "voice")
    elsewhere = refused(r.app.approve, "douglas", got["id"], **other, words="Yes.", turn=T2)
    check("nor does his plain yes on another of his lines than the one it was asked on",
          elsewhere is not None and elsewhere[0] == 403 and "line it was asked on" in elsewhere[1] and r.sent == []
          and r.app.reading("owner")["pending"] is not None)
    done = r.app.approve("douglas", got["id"], **HIS, words="Yes, go ahead.", turn=T2)
    check("his plain yes on his own line, in a later turn, sends it",
          done["started"] == "clean" and allowed(*r.sent[0]) and r.journal()[0]["words"] == "Yes, go ahead.")

    r = Rig(tmp, on=ALL)
    got = r.app.clean("douglas", ["Office"], **HIS, words="maybe the office")
    r.app.deny("owner", got["id"], screen="panel")
    check("the owner's no ends it", r.app.reading("owner")["pending"] is None and r.sent == []
          and r.journal()[0]["what"] == "no")
    got = r.app.clean("douglas", ["Office"], **HIS, words="maybe the office")
    other = dict(HIS, line="phone" if HIS["line"] != "phone" else "voice")
    nos = [refused(r.app.deny, "douglas", got["id"], **other),
           refused(r.app.deny, "douglas", got["id"], line=HIS["line"], owner_line=False),
           refused(r.app.deny, "douglas", got["id"], line="chatgpt", owner_line=True),
           refused(r.app.deny, "douglas", "f" * 16, **HIS)]
    check("a no Douglas passes on counts on the line it was asked on, for that request, and nowhere else",
          [n and n[0] for n in nos] == [403, 403, 403, 404] and r.app.reading("owner")["pending"] is not None)
    r.app.set_switch("word", False)
    r.app.deny("douglas", got["id"], **HIS)
    check("his no on that line ends it, whatever is switched on, and the journal says whose no and where",
          r.app.reading("owner")["pending"] is None and r.sent == [] and r.journal()[0]["what"] == "no"
          and r.journal()[0]["line"] == HIS["line"] and r.journal()[0]["role"] == "douglas")
    r.app.set_switch("word", True)
    r.clock.tick(61)
    got = r.app.clean("douglas", ["Office"], **HIS, words="maybe the office")
    r.app.set_switch("clean", False)
    check("switching clean off withdraws what was waiting",
          r.app.reading("owner")["pending"] is None and any(e["what"] == "withdrawn" for e in r.journal()))
    r.app.set_switch("clean", True)
    got = r.app.clean("douglas", ["Office"], **HIS, words="maybe the office")
    feed(r.app, rooms=["Kitchen"])
    check("a yes after the room list changed is refused, and the request is gone",
          refused(r.app.approve, "owner", got["id"])[0] == 409 and r.sent == []
          and r.app.reading("owner")["pending"] is None)
    feed(r.app)
    r.clock.tick(61)
    got = r.app.clean("douglas", ["Office"], **HIS, words="maybe the office")
    feed(r.app, state="cleaning")
    check("a yes while he is already cleaning is refused", refused(r.app.approve, "owner", got["id"])[0] == 409 and r.sent == [])

    r = Rig(tmp, on=ALL)
    went = 0
    for i in range(walle.WORD_STARTS_PER_HOUR + 1):
        got = r.app.clean("douglas", ["Kitchen"], **HIS, words="clean the kitchen")
        went += "waiting" not in got
        r.clock.tick(walle.REPORT_WAIT_S + 10)
        feed(r.app)
    check("past a handful an hour on his word alone, the next one waits for a yes",
          went == walle.WORD_STARTS_PER_HOUR and got.get("waiting") is True and "this hour" in got["why"]
          and len(r.sent) == walle.WORD_STARTS_PER_HOUR)
    r.app.deny("owner", got["id"])
    r.clock.tick(3600)
    check("an hour on, his word is enough again",
          "waiting" not in r.app.clean("douglas", ["Kitchen"], **HIS, words="clean the kitchen"))

    r = Rig(tmp, on=ALL)
    feed(r.app, state="cleaning")
    check("pause and dock on the owner's line need no yes",
          r.app.pause("douglas", **HIS)["started"] == "pause" and (r.clock.tick(6) or True)
          and r.app.dock("douglas", **HIS)["started"] == "dock" and [m[1] for m in r.sent] == ["pause", "return_to_base"])

    # --- whatever is thrown at it, only the table reaches the broker ---
    r = Rig(tmp, on=ALL)
    nasty = ["#", "+", f"{ROBOT}/command", "../command", "x\n", '{"command":"stop"}', "stop", "locate",
             "Kitchen\x00", "K" * 5000, "", " ", "ｋｉｔｃｈｅｎ", "kitchen", "Kitchen", "living  room!!", "ROOM ONE"]
    shapes = [None, [], nasty, ["Kitchen", "#"], [1, 2], [None], {"rooms": ["Kitchen"]}, "Kitchen", 7,
              ["Kitchen"], ["Office", "Bedroom"], [n for n in nasty if n]]
    for rooms in shapes + [[n] for n in nasty]:
        for passes in (1, 2, 0, 3, -1, None, "1", True, [1], 2.0):
            for role, who in (("owner", {"screen": "panel"}),
                              ("douglas", {**HIS, "words": "clean " + " and ".join(map(str, rooms or [])) if isinstance(rooms, list) else "clean"})):
                r.clock.tick(6)
                try:
                    got = r.app.clean(role, rooms, passes, **who)
                    if isinstance(got, dict) and got.get("waiting"):
                        r.app.approve("owner", got["id"])
                except walle.Refused:
                    pass
                feed(r.app)                       # back on his dock for the next
    check("hostile rooms and pass counts: something did go, and every message was from the table",
          len(r.sent) > 10 and all(allowed(t, p) for t, p in r.sent))
    r = Rig(tmp, on=ALL, fed=False)
    feed(r.app, rooms=["Kitchen", 7, None, "x" * 500, "", "  ", "Kitchen", {"a": 1}, "Hall/#", '"},"x":{"'])
    got = r.app.reading("owner")["rooms"]
    r.app.clean("owner", ['"},"x":{"', "Hall/#"])
    sent = json.loads(r.sent[0][1])
    check("a room list from the account is taken as names only, and an odd name stays inside its quotes",
          got == ["Kitchen", "Hall/#", '"},"x":{"'] and set(sent) == {"command", "params"}
          and sent["params"]["rooms"] == ['"},"x":{"', "Hall/#"] and r.sent[0][0] == f"{P}/{ROBOT}/send_command")
    r = Rig(tmp, on=ALL, fed=False)
    for topic, body in ((f"{P}/status", b"\xff\xfe"), (f"{P}/status", b"[1]"), (f"{P}/{ROBOT}/state", b"not json"),
                        (f"{P}/{ROBOT}/attributes", b"[]"), (f"{P}/{ROBOT}/command", b"start"),
                        (f"other/{ROBOT}/state", b"{}"), (f"{P}/{ROBOT}/a/b", b"{}"), (f"{P}", b"{}")):
        r.app.on_message(topic, body)
    check("a malformed message from the broker is dropped, and changes nothing",
          r.app.reading("owner")["state"] == "unknown" and r.app.bridge["state"] == "unknown")

    # --- the reading ---
    r = Rig(tmp, on=("on", "douglas", "clean"))
    r.clock.tick(212)
    o, d = r.app.reading("owner"), r.app.reading("douglas")
    check("the reading: state, battery, charging, how old it is, the rooms",
          (d["state"], d["battery"], d["charging"], d["docked"], d["age_s"], d["rooms"], d["error"], d["reachable"])
          == ("docked", 100, True, True, 212, ROOMS, None, True))
    check("Douglas's reading has no switches, no journal, no id, no words of anyone's",
          not {"switches", "pending", "robot", "bridge", "suction"} & set(d)
          and d["may"] == {"clean": True, "pause": False, "dock": False}
          and o["switches"]["douglas"] is True and o["robot"] == "…Z1J4" and o["bridge"] == "online")

    # --- the journal and what is kept ---
    r = Rig(tmp, on=("on", "clean", "dock"))
    r.app.clean("owner", ["Kitchen"], screen="phone")
    feed(r.app, state="cleaning")
    check("what WALL-E reported after a command is in the journal",
          (r.journal()[0]["what"], r.journal()[0]["result"], r.journal()[0]["after"]) == ("reported", "cleaning", "clean"))
    r.clock.tick(6)
    r.app.dock("owner")
    r.clock.tick(walle.REPORT_WAIT_S + 1)
    r.app.reading("owner")
    check("and so is his saying nothing", (r.journal()[0]["what"], r.journal()[0]["result"]) == ("reported", "no change"))
    for i in range(walle.JOURNAL_KEEP + 20):
        r.app.set_switch("pause", i % 2 == 0)
    check("the journal keeps the last 500", len(r.store.data["journal"]) == walle.JOURNAL_KEEP)
    mode = stat.S_IMODE(os.stat(r.path).st_mode)
    again = walle.WallE(walle.Store(r.path), lambda t, p: True, now=r.clock)
    check("state is one file only its user can read, and the switches outlast a restart",
          mode == 0o600 and again.switches()["clean"] is True and again.switches()["douglas"] is False
          and len(again.journal(500)) == walle.JOURNAL_KEEP)
    r = Rig(tmp, on=ALL)
    r.app.clean("douglas", ["Office"], **HIS, words="maybe the office")
    again = walle.WallE(walle.Store(r.path), lambda t, p: True, now=r.clock)
    check("a request that was waiting does not outlast a restart", again.pending is None)

    r = Rig(tmp, on=ALL)
    long = "Clean the kitchen" + " " * 390 + "no wait, tomorrow after the party"
    got = r.app.clean("douglas", ["Kitchen"], **HIS, words=long)
    check("all of what he said is read, however long: the part that is kept in the journal is not what is judged",
          got.get("waiting") is True and r.sent == [] and len(r.journal()[0]["words"]) == walle.MAX_WORDS)

    # --- a journal that cannot be written ---
    r = Rig(tmp, on=ALL)
    save = r.app.store.save

    def full():
        raise OSError(28, "No space left on device")
    r.app.store.save = full
    got = r.app.clean("owner", ["Kitchen"], screen="panel")
    r.app.store.save = save
    check("a command that went is said to have gone, though the journal could not be written, and is in the log",
          got.get("started") == "clean" and len(r.sent) == 1)

    # --- the puck: whoever is in the room ---
    r = Rig(tmp, on=ALL)
    got = r.app.clean("douglas", ["Kitchen"], **ROOM, words="clean the kitchen")
    check("said in the room, even his plainest request waits for a yes on a screen",
          got.get("waiting") is True and "in the room" in got["why"] and r.sent == [])
    spoken = refused(r.app.approve, "douglas", got["id"], **ROOM, words="Yes.")
    check("and a yes said in the room is not one", spoken is not None and spoken[0] == 403 and r.sent == []
          and r.app.reading("owner")["pending"] is not None)
    done = r.app.approve("owner", got["id"], screen="panel")
    check("the owner's yes on a screen sends it", done["started"] == "clean" and len(r.sent) == 1 and allowed(*r.sent[0]))
    r.clock.tick(walle.REPORT_WAIT_S + 1)
    feed(r.app)
    got = r.app.clean("douglas", ["Office"], **ROOM, words="clean the office")
    r.app.deny("douglas", got["id"], **ROOM)
    check("a no said in the room does take it away", r.app.reading("owner")["pending"] is None and len(r.sent) == 1)
    feed(r.app, state="cleaning")
    r.app.pause("douglas", **ROOM)
    check("and a pause said in the room goes: stopping him needs nobody's yes",
          r.sent[-1] == (f"{P}/{ROBOT}/command", "pause"))

    # --- the journal cannot be flooded ---
    r = Rig(tmp, on=("on",))
    marks = len([e for e in r.journal() if e["role"] == "owner"])
    for i in range(walle.JOURNAL_KEEP + 200):
        if i % 50 == 0:
            r.clock.tick(61)
        refused(r.app.clean, "douglas", ["Kitchen"], **HIS, words="clean the kitchen")
    j = r.journal()
    check("refusals to Douglas beyond a number a minute are refused and not written down",
          len([e for e in j if e["role"] == "douglas"]) <= (walle.JOURNAL_KEEP + 200) // 50 * walle.DOUGLAS_REFUSALS_PER_MIN
          and refused(r.app.clean, "douglas", ["Kitchen"], **HIS, words="clean the kitchen")[0] == 403)
    r = Rig(tmp, on=("on",))
    for i in range(walle.JOURNAL_KEEP * 2):
        r.clock.tick(4)
        refused(r.app.clean, "douglas", ["Kitchen"], **HIS, words="clean the kitchen")
    j = r.journal()
    check("and however many are written, what the owner did is still in the journal",
          len(j) == walle.JOURNAL_KEEP and len([e for e in j if e["role"] == "owner"]) == marks and marks >= 1)

    r = Rig(tmp, on=ALL)
    r.app.clean("douglas", ["Kitchen"], **HIS, words="clean the kitchen")
    feed(r.app, state="cleaning")
    feed(r.app)
    kept = [(e["what"], e["role"]) for e in r.journal() if "sent" in e or e["what"] == "reported" or e["role"] == "owner"]
    asked = turned = 0
    for i in range(400):
        r.clock.tick(walle.REPORT_WAIT_S + 61 if i % 4 == 0 else 1)
        got = refused(r.app.clean, "douglas", ["Office"], **HIS, words="maybe the office")
        if got is None:
            asked += 1
            r.app.deny("douglas", r.app.reading("owner")["pending"]["id"], **HIS)
        else:
            turned += got[0] == 429
    j = r.journal()
    check("asking and taking back, over and over: what was sent, what he reported and what the owner did all stay",
          [(e["what"], e["role"]) for e in j if "sent" in e or e["what"] == "reported" or e["role"] == "owner"] == kept
          and len(kept) >= 3 and asked == 400)
    r = Rig(tmp, on=ALL)
    burst = [refused(r.app.clean, "douglas", ["Office"], **HIS, words="maybe the office") or
             r.app.deny("douglas", r.app.reading("owner")["pending"]["id"], **HIS) for _ in range(walle.DOUGLAS_ASKS_PER_MIN + 3)]
    check("and only so many requests a minute are taken from Douglas's side",
          [b for b in burst if isinstance(b, tuple)] == [(429, "too many requests in a minute: wait a little")] * 3)

    # --- break a rule on purpose: each of these must be noticed ---
    def noticed(breakage, probe):
        r = Rig(tmp, on=ALL)
        undo = breakage(r)
        try:
            return probe(r)
        finally:
            undo()

    def patch(name, value):
        was = getattr(walle, name)
        setattr(walle, name, value)
        return lambda: setattr(walle, name, was)

    def goes_unasked(r):
        got = r.app.clean("douglas", ["Kitchen"], **HIS, words="the living room is a mess")
        return "waiting" not in got
    check("were his-word to say yes to everything, the test above would see a clean go unasked",
          noticed(lambda r: patch("his_word", lambda *a: True), goes_unasked) and not noticed(lambda r: (lambda: None), goes_unasked))

    def chatgpt_moves(r):
        return refused(r.app.clean, "douglas", ["Kitchen"], line="chatgpt", owner_line=True, words="clean the kitchen") is None
    check("were the ChatGPT line counted among his, the test above would see it move him",
          noticed(lambda r: patch("HIS_LINES", ("deck", "phone", "chatgpt")), chatgpt_moves)
          and not noticed(lambda r: (lambda: None), chatgpt_moves))

    def both_lines(r):
        undo = [patch("ROOM_LINES", ()), patch("HIS_LINES", ("deck", "phone", "voice"))]
        return lambda: [u() for u in reversed(undo)]

    def room_moves(r):
        return "waiting" not in r.app.clean("douglas", ["Kitchen"], **ROOM, words="clean the kitchen")
    check("were the puck counted among his screens, the test above would see a voice in the room move him",
          noticed(both_lines, room_moves) and not noticed(lambda r: (lambda: None), room_moves))

    def off_table(r):
        r.app.clean("owner", ["Kitchen"])
        return not all(allowed(t, p) for t, p in r.sent)
    check("were the table to carry one more word, the test above would see it on the broker",
          noticed(lambda r: patch("message", lambda *a, **k: (f"{P}/{ROBOT}/command", "stop")), off_table)
          and not noticed(lambda r: (lambda: None), off_table))


# ── a stand-in broker ────────────────────────────────────────────────────

class StandIn:
    """MQTT 3.1.1, as much as walle.py uses: one account, retained messages
    on subscribe, QoS 1 in and its acknowledgement, pings."""

    def __init__(self, user="walle", password="broker-pw-for-tests", retained=()):
        self.user, self.password, self.retained = user, password, list(retained)
        self.published, self.conns, self.refusals, self.pings = [], [], 0, 0
        self.acks = True
        self.chatter = None              # a message of the bridge's, sent just before each acknowledgement
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(8)
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    @staticmethod
    def _pkt(head, body):
        return bytes([head]) + walle._varint(len(body)) + body

    def _accept(self):
        while True:
            try:
                conn, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn):
        f = conn.makefile("rb")

        def nxt():
            head = f.read(1)
            if not head:
                raise ConnectionError
            n, shift = 0, 0
            while True:
                b = f.read(1)[0]
                n |= (b & 0x7F) << shift
                shift += 7
                if not b & 0x80:
                    break
            return head[0], f.read(n)

        def text(buf, at):
            n = struct.unpack(">H", buf[at:at + 2])[0]
            return buf[at + 2:at + 2 + n].decode(), at + 2 + n
        try:
            head, body = nxt()
            name, at = text(body, 0)
            level, flags = body[at], body[at + 1]
            _, at = text(body, at + 4)                               # client id
            user, at = text(body, at) if flags & 0x80 else ("", at)
            pw, at = text(body, at) if flags & 0x40 else ("", at)
            if head != 0x10 or name != "MQTT" or level != 4 or (user, pw) != (self.user, self.password):
                self.refusals += 1
                conn.sendall(b"\x20\x02\x00\x05")                    # not authorised
                return
            conn.sendall(b"\x20\x02\x00\x00")
            self.conns.append(conn)
            while True:
                head, body = nxt()
                kind = head >> 4
                if kind == 8:                                        # SUBSCRIBE
                    conn.sendall(b"\x90\x03" + body[:2] + b"\x00")
                    for topic, payload in self.retained:
                        conn.sendall(self._pkt(0x31, walle._field(topic.encode()) + payload))
                elif kind == 3:                                      # PUBLISH
                    qos = (head >> 1) & 3
                    topic, at = text(body, 0)
                    pid = body[at:at + 2] if qos else b""
                    self.published.append((topic, body[at + len(pid):].decode(), qos))
                    if qos and self.acks:
                        if self.chatter:
                            conn.sendall(self._pkt(0x30, walle._field(self.chatter[0].encode()) + self.chatter[1]))
                            time.sleep(0.05)
                        conn.sendall(b"\x40\x02" + pid)
                elif kind == 12:
                    self.pings += 1
                    conn.sendall(b"\xd0\x00")
        except (ConnectionError, OSError, IndexError, struct.error):
            pass
        finally:
            if conn in self.conns:
                self.conns.remove(conn)
            conn.close()

    def push(self, topic, payload):
        for c in list(self.conns):
            c.sendall(self._pkt(0x30, walle._field(topic.encode()) + payload))

    def drop(self):
        for c in list(self.conns):
            c.shutdown(socket.SHUT_RDWR)


class Unix(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__("walle", timeout=5)
        self.unix = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(5)
        self.sock.connect(self.unix)


def door(path, method, url, role=None, body=None):
    c = Unix(path)
    headers = {"X-WallE-Role": role} if role else {}
    data = None
    if body is not None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    try:
        c.request(method, url, body=data, headers=headers)
    except (BrokenPipeError, ConnectionResetError):
        pass        # refused and shut before all of it was written (one too long): the answer is still there
    r = c.getresponse()
    raw = r.read()
    c.close()
    try:
        return r.status, json.loads(raw)
    except ValueError:
        return r.status, raw


def until(cond, s=5):
    end = time.time() + s
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def whole(tmp):
    retained = [(f"{P}/status", b'{"state":"online"}'),
                (f"{P}/{ROBOT}/state", b'{"state":"docked","fan_speed":"eco"}'),
                (f"{P}/{ROBOT}/attributes", json.dumps({"battery_level": 87, "is_charging": True, "is_docked": True,
                                                        "error_code": 0, "cloud_online": True, "rooms": ROOMS}).encode()),
                (f"{P}/{ROBOT}/available", b"online")]
    broker = StandIn(retained=retained)
    store = walle.Store(str(tmp / "whole.json"))
    link = {}
    app = walle.WallE(store, lambda t, p: link["b"].publish(t, p))
    link["b"] = walle.Broker("127.0.0.1", broker.port, "walle", "broker-pw-for-tests", app.on_message, app.on_link)
    threading.Thread(target=link["b"].run, daemon=True).start()
    sock = str(tmp / "api.sock")
    threading.Thread(target=walle.serve, args=(app, sock), daemon=True).start()
    check("the door opens and the broker is reached", until(lambda: os.path.exists(sock) and app.link))
    check("the door is this user's and the group's, nobody else's",
          stat.S_IMODE(os.stat(sock).st_mode) == 0o660)
    check("what the bridge left on the broker is read", until(lambda: app.reading("owner")["battery"] == 87))

    check("no role, or a made-up one: refused at the door",
          door(sock, "GET", "/status")[0] == 403 and door(sock, "GET", "/status", "root")[0] == 403
          and door(sock, "POST", "/clean", "admin", {})[0] == 403)
    # The head first, the rest half a second later, as a slow caller sends
    # it. A door that answered at the head would have shut on the rest.
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(0.5)
    s.connect(sock)
    s.sendall(b"POST /clean HTTP/1.0\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n")
    try:
        early = s.recv(100)
    except socket.timeout:
        early = None
    s.settimeout(5)
    try:
        s.sendall(b"{}")
        answer = b""
        while chunk := s.recv(65536):
            answer += chunk
    except OSError as e:
        answer = type(e).__name__.encode()
    s.close()
    check("a refusal waits until all that was sent is read: nobody is left writing to a shut door",
          early is None and answer.startswith(b"HTTP/1.0 403 "))
    st, got = door(sock, "GET", "/status", "owner")
    check("the owner reads him through the door", st == 200 and got["state"] == "docked" and got["rooms"] == ROOMS
          and got["switches"] == dict.fromkeys(ALL, False))
    check("Douglas reads nothing while he is switched off",
          door(sock, "GET", "/status", "douglas") == (403, {"error": "refused", "why": "WALL-E is switched off for Douglas"})
          and door(sock, "GET", "/rooms", "douglas")[0] == 403)
    check("the switches and the journal are the owner's alone, and a no to nothing is a no to nothing",
          door(sock, "POST", "/switch", "douglas", {"name": "on", "on": True})[0] == 403
          and door(sock, "GET", "/journal", "douglas")[0] == 404
          and door(sock, "POST", "/no", "douglas", {"id": "x", "line": "voice", "owner_line": True})[0] == 404
          and app.switches() == dict.fromkeys(ALL, False))
    for name in ALL:
        door(sock, "POST", "/switch", "owner", {"name": name, "on": True, "screen": "panel"})
    check("the owner switches it all on", app.switches() == dict.fromkeys(ALL, True)
          and door(sock, "GET", "/rooms", "douglas") == (200, {"rooms": ROOMS}))
    check("there is no other path through the door",
          all(door(sock, m, u, "owner", b)[0] == 404 for m, u, b in (
              ("POST", "/publish", {"topic": f"{P}/{ROBOT}/command", "payload": "stop"}),
              ("POST", "/command", {"command": "stop"}), ("POST", "/reset", {}), ("POST", "/map/delete", {}),
              ("GET", "/../etc/passwd", None), ("POST", "/clean/", {}), ("GET", "/state.json", None)))
          and broker.published == [])
    check("a body that is not JSON, nested without end, or too long is refused and nothing is sent",
          door(sock, "POST", "/clean", "owner", b"{not json")[0] == 400
          and door(sock, "POST", "/clean", "owner", b"[" * 8000)[0] == 400
          and door(sock, "POST", "/clean", "owner", b" " * (walle.MAX_BODY + 1))[0] == 400 and broker.published == [])

    st, got = door(sock, "POST", "/clean", "owner", {"rooms": ["Kitchen"], "passes": 1, "screen": "panel",
                                                     "topic": "x", "payload": "stop", "owner_line": True})
    check("the owner's clean reaches the broker once, acknowledged, and is from the table",
          st == 200 and got["started"] == "clean" and until(lambda: len(broker.published) == 1)
          and allowed(*broker.published[0][:2]) and broker.published[0][2] == 1)
    broker.push(f"{P}/{ROBOT}/state", b'{"state":"cleaning","fan_speed":"eco"}')
    check("and what he reported next is in the journal",
          until(lambda: app.journal()[0]["what"] == "reported") and app.journal()[0]["result"] == "cleaning")
    app.last_sent = 0
    st, got = door(sock, "POST", "/pause", "douglas", {"line": "deck", "owner_line": True})
    check("Douglas's pause on the owner's line reaches the broker",
          st == 200 and until(lambda: len(broker.published) == 2) and broker.published[1][:2] == (f"{P}/{ROBOT}/command", "pause"))
    check("Douglas's pause on another line does not",
          door(sock, "POST", "/pause", "douglas", {"line": "chatgpt", "owner_line": True})[0] == 403
          and door(sock, "POST", "/pause", "douglas", {})[0] == 403 and len(broker.published) == 2)
    broker.push(f"{P}/{ROBOT}/state", b'{"state":"docked","fan_speed":"eco"}')
    until(lambda: app.reading("owner")["state"] == "docked")
    app.last_sent = 0
    st, got = door(sock, "POST", "/clean", "douglas", {"rooms": ["Office"], "line": "voice", "owner_line": True,
                                                       "words": "the office could use it"})
    check("through the door too: not his plain word, so it waits", st == 200 and got["waiting"] is True and len(broker.published) == 2)
    st, done = door(sock, "POST", "/yes", "owner", {"id": got["id"], "screen": "app"})
    check("and the owner's yes through the door sends it",
          st == 200 and done["rooms"] == ["Office"] and until(lambda: len(broker.published) == 3)
          and allowed(*broker.published[2][:2]))

    broker.push(f"{P}/{ROBOT}/state", b'{"state":"docked","fan_speed":"eco"}')
    until(lambda: app.reading("owner")["state"] == "docked")
    app.last_sent = 0
    broker.acks = False
    quick = link["b"].publish
    app.publish = lambda t, p: quick(t, p, wait=0.3)
    st, got = door(sock, "POST", "/clean", "owner", {"rooms": ["Kitchen"]})
    check("a broker that does not acknowledge: the owner is told it is not known whether he got it",
          st == 502 and "not known whether" in got["why"] and "not confirmed" in app.journal()[0]["result"])
    app.publish = quick
    broker.acks = True

    broker.push(f"{P}/{ROBOT}/state", b'{"state":"docked","fan_speed":"eco"}')
    app.last_sent = 0
    broker.chatter = (f"{P}/{ROBOT}/attributes", json.dumps({"battery_level": 86, "is_docked": True, "rooms": ROOMS}).encode())
    began = time.time()
    st, got = door(sock, "POST", "/clean", "owner", {"rooms": ["Office"]})
    check("the bridge speaking just before the broker's acknowledgement does not hide it: sent, confirmed, at once",
          st == 200 and got.get("started") == "clean" and time.time() - began < 2
          and until(lambda: app.reading("owner")["battery"] == 86))
    broker.chatter = None

    broker.drop()
    check("a broker that goes away is noticed, and nothing can be sent meanwhile",
          until(lambda: not app.link) and door(sock, "POST", "/dock", "owner", {})[0] in (429, 503))
    check("and it is found again by itself", until(lambda: app.link, 8))

    bad = walle.Broker("127.0.0.1", broker.port, "walle", "wrong", lambda *a: None, lambda up: seen.append(up))
    seen = []
    threading.Thread(target=bad.run, daemon=True).start()
    check("a wrong broker password gets no connection", until(lambda: broker.refusals >= 1) and True not in seen)
    bad.stopping = True
    link["b"].stopping = True


def main():
    with tempfile.TemporaryDirectory() as d:
        rules(Path(d))
        whole(Path(d))
    print()
    if FAILED:
        print(f"{len(FAILED)} failed:")
        for name in FAILED:
            print("  " + name)
        sys.exit(1)
    print("all passed")


if __name__ == "__main__":
    main()
