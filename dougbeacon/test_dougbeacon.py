#!/usr/bin/env python3
"""Tests for dougbeacon.py and wled.py against a stand-in lamp and a stand-in
for Douglas's agent.

The stand-in lamp speaks WLED's JSON API as the real lamp was seen to speak
it on 2026-12-20 (firmware 17.0.0-devV5): /json/info, /json/effects,
/json/state read and written, a write answered with the whole state when it
asks for it ("v"), and the timer ("nl") that turns the lamp off when its
time is up and restarts only after it has seen "off". It numbers its effects
its own way, which is not the real lamp's, so that nothing here can pass by
knowing a number. These are stand-in tests: they show the service keeps to
that API, not that a lamp behaves as its documentation says.

No lamp, no Douglas and no waiting: the clocks are passed in, except in the
last class, which runs the real program with real threads for a second.

Run:  python3 dougbeacon/test_dougbeacon.py
"""
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dougbeacon as db  # noqa: E402
import wled  # noqa: E402

db.log = lambda *_: None              # what it would write to the journal is not part of any test's output
TOKEN = "test-agent-token-" + "t" * 20
# The stand-in's own numbering: Solid is not 0 and nothing is where WLED has it.
NAMES = ["Blink", "RSVD", "Solid", "Wipe", "Chase", "Colorloop", "Breathe", "Fade", "Running", "Scan", "RSVD"]


class Clock:
    """Both clocks, moved by hand. A sleep moves them too, so that nothing
    in a test waits."""

    def __init__(self):
        self.t, self.w = 1000.0, 1_800_000_000.0

    def mono(self):
        return self.t

    def wall(self):
        return self.w

    def sleep(self, s):
        self.advance(s)

    def advance(self, s):
        self.t += s
        self.w += s


class FakeLamp:
    """A WLED lamp's state and manners, in memory."""

    def __init__(self, clock=time.monotonic, names=None, segments=1):
        self.clock = clock
        self.names = list(names or NAMES)
        self.nseg = segments
        self.mode = "ok"             # ok | down | garbage | hang | redirect | stubborn
        self.writes, self.hits = [], 0
        self.elsewhere = ""          # where a redirect points
        self.boot()

    def boot(self):
        self.booted = self.clock()
        self.on, self.bri = True, 255
        self.seg = [{"id": i, "start": i * 55, "stop": (i + 1) * 55, "on": True, "bri": 255, "fx": 0, "sx": 128,
                     "ix": 128, "pal": 0, "col": [[0, 100, 0], [0, 0, 0], [0, 0, 0]]} for i in range(self.nseg)]
        self.nl = {"on": False, "dur": 60, "mode": 1, "tbri": 0}
        self.nl_start = None

    def _timer(self):
        if self.nl["on"] and self.nl_start is not None and self.clock() - self.nl_start >= self.nl["dur"] * 60:
            self.nl["on"], self.nl_start = False, None
            self.on = False                              # mode 0: off when the time is up

    def state(self):
        self._timer()
        rem = -1 if not self.nl["on"] else max(0, round(self.nl["dur"] * 60 - (self.clock() - self.nl_start)))
        return {"on": self.on, "bri": self.bri, "transition": 7, "ps": -1, "nl": dict(self.nl, rem=rem),
                "seg": [dict(g, col=[list(c) for c in g["col"]]) for g in self.seg]}

    def info(self):
        return {"ver": "17.0.0-standin", "arch": "esp32", "uptime": int(self.clock() - self.booted),
                "leds": {"count": 110, "pwr": 120, "maxpwr": 850, "fps": 42}, "wifi": {"signal": 96, "rssi": -52},
                "mac": "001122334455", "ip": "192.0.2.50"}

    def write(self, body):
        self._timer()
        self.writes.append(body)
        if self.mode == "stubborn":                      # says yes and changes nothing
            return self.state() if body.get("v") else {"success": True}
        if "on" in body:
            self.on = bool(body["on"])
        if "bri" in body:
            self.bri = int(body["bri"])
        for g in body.get("seg") or []:
            mine = next((s for s in self.seg if s["id"] == g.get("id")), None)
            if mine is None:
                continue
            for k in ("on", "bri", "fx", "sx", "ix", "pal"):
                if k in g and not (k == "fx" and not 0 <= g[k] < len(self.names)):   # a number it lacks is ignored
                    mine[k] = g[k]
            for i, c in enumerate(g.get("col") or []):
                mine["col"][i] = list(c)
        nl = body.get("nl")
        if isinstance(nl, dict):
            was = self.nl["on"]
            for k in ("dur", "mode", "tbri"):
                if k in nl:
                    self.nl[k] = nl[k]
            if "on" in nl:
                self.nl["on"] = bool(nl["on"])
                if not self.nl["on"]:
                    self.nl_start = None
                elif not was:                            # the timer starts only from "off"
                    self.nl_start = self.clock()
        return self.state() if body.get("v") else {"success": True}

    def shows(self):
        """What a person would see: (on, brightness, effect's name, first colour)."""
        self._timer()
        g = self.seg[0]
        return (self.on, self.bri, self.names[g["fx"]], tuple(g["col"][0]))


def serve(make_handler):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    return srv


def lamp_server(lamp: FakeLamp):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def handle_one_request(self):
            try:
                super().handle_one_request()
            except (BrokenPipeError, ConnectionResetError):      # the caller gave up waiting, as it should
                self.close_connection = True

        def _send(self, code, body, ctype="application/json", extra=None):
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def _any(self, body=None):
            lamp.hits += 1
            if lamp.mode == "down":
                return self._send(503, {"error": "busy"})
            if lamp.mode == "garbage":
                return self._send(200, b"<html>not json", "text/html")
            if lamp.mode == "hang":
                time.sleep(0.6)
                return self._send(200, {})
            if lamp.mode == "redirect":
                return self._send(302, b"", extra={"Location": lamp.elsewhere + self.path})
            if self.path == "/json/info":
                return self._send(200, lamp.info())
            if self.path == "/json/effects":
                return self._send(200, lamp.names)
            if self.path == "/json/state":
                return self._send(200, lamp.state() if body is None else lamp.write(body))
            return self._send(404, {"error": "no"})

        def do_GET(self):  # noqa: N802
            self._any()

        def do_POST(self):  # noqa: N802
            n = int(self.headers.get("Content-Length") or 0)
            self._any(json.loads(self.rfile.read(n) or b"{}"))

    return serve(H)


class FakeAgent:
    def __init__(self):
        self.brief = {"state": "idle", "line": "", "pending": False, "page": "", "waiting": None}
        self.mode = "ok"
        self.asked = []

    def server(self):
        agent = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):  # noqa: N802
                agent.asked.append(self.path)
                ok = self.path == f"/voice?token={TOKEN}"
                body = (b"not json" if agent.mode == "garbage" else json.dumps(agent.brief if ok else
                                                                               {"error": "forbidden"}).encode())
                self.send_response(503 if agent.mode == "down" else 200 if ok else 403)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        return serve(H)


class Rig:
    """A beacon, a driver and a stand-in lamp on one hand-moved clock."""

    def __init__(self, test: unittest.TestCase, *, names=None, segments=1, deadman_s=60, lines=frozenset(),
                 settings=None, state_dir=None, timeout=5.0):
        self.clock = Clock()
        self.lamp = FakeLamp(self.clock.mono, names, segments)
        self.srv = lamp_server(self.lamp)
        test.addCleanup(self.srv.shutdown)
        test.addCleanup(self.srv.server_close)
        self.dir = state_dir or tempfile.mkdtemp()
        self.minute = 12 * 60
        # A wait long enough that a busy machine is not taken for a silent
        # lamp: a retry would show here as a write made twice.
        self.wled = wled.WLED("127.0.0.1", self.srv.server_port, timeout=timeout, retries=1, clock=self.clock.mono,
                              wall=self.clock.wall, sleep=self.clock.sleep)
        self.settings = settings or db.Settings(os.path.join(self.dir, "settings.json"))
        self.beacon = db.Beacon(self.settings, lines=lines, override_path=os.path.join(self.dir, "override.json"),
                                mono=self.clock.mono, wall=self.clock.wall, minute_of_day=lambda: self.minute)
        self.driver = db.Driver(self.beacon, self.wled, deadman_s=deadman_s, mono=self.clock.mono,
                                wall=self.clock.wall)

    def say(self, word="idle", **more):
        ok = self.beacon.heard(dict({"state": word, "line": "", "pending": False}, **more))
        self.driver.tick()
        return ok

    def tick(self, seconds=0.0):
        self.clock.advance(seconds)
        self.driver.tick()

    def run(self, seconds, word="idle", step=0.5, **more):
        """Time passing with Douglas read every half second, as the service reads him."""
        for _ in range(int(seconds / step)):
            self.clock.advance(step)
            self.say(word, **more)

    def color(self, state):
        return tuple(db.DEFAULT_MAP[state]["color"])


def bri(pct):
    return max(1, min(255, round(pct * 2.55)))


# ── what Douglas's state says ────────────────────────────────────────────

class Arbitration(unittest.TestCase):
    def sig(self, word="idle", **more):
        return db.reading(dict({"state": word, "line": "", "pending": False}, **more))

    def pick(self, sig, **kw):
        return db.arbitrate(sig, reach=kw.pop("reach", "ok"), **kw)[0]

    def test_each_word_is_its_own_state(self):
        for word in ("idle", "listening", "thinking", "speaking"):
            self.assertEqual(self.pick(self.sig(word)), word)
        self.assertEqual(self.pick(self.sig("sleeping")), "idle")

    def test_order_when_several_things_hold(self):
        rec = {"recording": {"state": "recording", "scope": "house"}}
        everything = dict(rec, pending=True, job="running", completed=True)
        # recording is above all of it
        self.assertEqual(self.pick(self.sig("thinking", **everything), note="completed"), "recording")
        # then that he cannot be asked, then the flash, then what he is doing
        self.assertEqual(self.pick(self.sig("absent", pending=True, job="running"), note="completed"), "error")
        self.assertEqual(self.pick(self.sig("thinking", pending=True, job="running"), note="completed"), "completed")
        self.assertEqual(self.pick(self.sig("thinking", pending=True, job="running")), "thinking")
        self.assertEqual(self.pick(self.sig("speaking", pending=True)), "speaking")
        # with nothing being said: a yes that is waited for, then work that is out
        self.assertEqual(self.pick(self.sig("idle", pending=True, job="running")), "approval")
        self.assertEqual(self.pick(self.sig("idle", job="running")), "delegated")
        self.assertEqual(self.pick(self.sig("idle", waiting={"what": "editor", "id": 3})), "delegated")
        self.assertEqual(self.pick(self.sig("idle")), "idle")

    def test_the_same_inputs_always_give_the_same_answer(self):
        sig = self.sig("listening", pending=True, job="running")
        self.assertEqual({db.arbitrate(sig, reach="ok") for _ in range(50)}, {("listening", "word")})

    def test_paused_recording_is_still_recording(self):
        got = db.arbitrate(self.sig("idle", recording={"state": "paused"}), reach="ok")
        self.assertEqual(got, ("recording", "paused"))

    def test_not_reached_is_an_error_and_nothing_known_is_nothing(self):
        self.assertEqual(db.arbitrate(None, reach="starting"), ("", ""))
        self.assertEqual(db.arbitrate(None, reach="lost"), ("error", "silent"))
        self.assertEqual(db.arbitrate(self.sig("thinking"), reach="lost"), ("error", "silent"))
        self.assertEqual(db.arbitrate(self.sig("absent"), reach="ok"), ("error", "absent"))
        self.assertEqual(db.arbitrate(self.sig("error"), reach="ok"), ("error", "error"))

    def test_a_turn_on_a_line_not_followed_is_not_shown(self):
        sig = self.sig("thinking", line="editor", pending=True)
        self.assertEqual(self.pick(sig, lines=frozenset({"voice", "deck"})), "approval")
        self.assertEqual(self.pick(sig), "thinking")                     # all lines, as it is installed
        self.assertEqual(self.pick(self.sig("thinking", line="voice"), lines=frozenset({"voice"})), "thinking")

    def test_an_answer_not_understood_is_no_answer(self):
        for bad in (None, [], "idle", {}, {"state": "dancing"}, {"state": 3}):
            self.assertIsNone(db.reading(bad))
        r = db.reading({"state": "idle", "pending": "yes", "completed": 1, "job": "exploded", "line": "Not A Line",
                        "recording": "yes", "waiting": "editor", "tool": "search", "tool_uses": "7",
                        "owner_turn": "thinking"})
        self.assertEqual(r, {"word": "idle", "line": "", "recording": "", "pending": False, "editor": False,
                             "job": "", "completed": False, "tool": False, "tool_uses": None, "owner": False})
        for uses in (True, -1, 2.0, None, [3], {"n": 3}):
            self.assertIsNone(db.reading({"state": "idle", "tool_uses": uses})["tool_uses"], uses)
        for yes in (1, "true", {"name": "search"}, ["search"]):                # only the plain word counts
            got = db.reading({"state": "idle", "tool": yes, "owner_turn": yes})
            self.assertEqual((got["tool"], got["owner"]), (False, False), yes)

    def test_a_recording_in_a_state_not_known_here_is_still_a_recording(self):
        for rec in ({"state": "recording"}, {"state": "stopping"}, {"state": None}, {}, {"scope": "house"}):
            self.assertEqual(db.reading({"state": "idle", "recording": rec})["recording"], "recording", rec)
        self.assertEqual(db.reading({"state": "idle", "recording": {"state": "paused"}})["recording"], "paused")
        for rec in (None, False, "", 0, [], "recording"):
            self.assertEqual(db.reading({"state": "idle", "recording": rec})["recording"], "", rec)


# ── a state, as light ────────────────────────────────────────────────────

# ── at work where the pipeline's word does not say so ────────────────────

class AtWork(unittest.TestCase):
    """A turn answered in the owner's own conversation, and a tool in use:
    what douglas-agent says of them in /voice beside the pipeline's word."""

    def sig(self, word="idle", **more):
        return db.reading(dict({"state": word, "line": "", "pending": False}, **more))

    def test_a_typed_turn_is_thinking(self):
        self.assertEqual(db.arbitrate(self.sig("idle", owner_turn=True), reach="ok"), ("thinking", "owner"))
        # and it stands where thinking stands: above a yes that is waited for and work that is out
        self.assertEqual(db.arbitrate(self.sig("idle", owner_turn=True, pending=True, job="running"), reach="ok")[0],
                         "thinking")
        # what the room hears and says is still above it
        for word in ("speaking", "listening"):
            self.assertEqual(db.arbitrate(self.sig(word, owner_turn=True), reach="ok"), (word, "word"))
        # and so is everything that was above thinking before
        self.assertEqual(db.arbitrate(self.sig("idle", owner_turn=True, recording={"state": "recording"}),
                                      reach="ok")[0], "recording")
        self.assertEqual(db.arbitrate(self.sig("absent", owner_turn=True), reach="ok")[0], "error")
        self.assertEqual(db.arbitrate(self.sig("idle", owner_turn=True), reach="lost")[0], "error")
        self.assertEqual(db.arbitrate(self.sig("idle", owner_turn=True), reach="ok", note="completed")[0], "completed")

    def test_a_tool_in_use_is_shown_inside_a_turn(self):
        self.assertEqual(db.arbitrate(self.sig("thinking", tool=True), reach="ok"), ("delegated", "tool"))
        self.assertEqual(db.arbitrate(self.sig("idle", owner_turn=True, tool=True), reach="ok"), ("delegated", "tool"))
        # one seen a moment ago counts the same
        self.assertEqual(db.arbitrate(self.sig("thinking"), reach="ok", tooled=True), ("delegated", "tool"))
        self.assertEqual(db.arbitrate(self.sig("idle", owner_turn=True), reach="ok", tooled=True), ("delegated", "tool"))
        # with no turn in hand it is nobody's that this lamp follows
        self.assertEqual(db.arbitrate(self.sig("idle", tool=True), reach="ok", tooled=True), ("idle", "word"))
        self.assertEqual(db.arbitrate(self.sig("idle", tool=True, pending=True), reach="ok")[0], "approval")
        # and nothing it was below before is put under it
        for word in ("speaking", "listening"):
            self.assertEqual(db.arbitrate(self.sig(word, tool=True), reach="ok", tooled=True)[0], word)
        self.assertEqual(db.arbitrate(self.sig("thinking", tool=True, recording={"state": "paused"}),
                                      reach="ok", tooled=True)[0], "recording")
        self.assertEqual(db.arbitrate(self.sig("thinking", tool=True), reach="ok", note="completed", tooled=True)[0],
                         "completed")

    def test_lines_that_are_not_followed(self):
        only = frozenset({"voice", "deck"})
        # a tool in a turn on a line this lamp does not follow is not shown
        self.assertEqual(db.arbitrate(self.sig("thinking", line="editor", tool=True), reach="ok", lines=only,
                                      tooled=True), ("idle", "word"))
        self.assertEqual(db.arbitrate(self.sig("thinking", line="voice", tool=True), reach="ok", lines=only),
                         ("delegated", "tool"))
        # where lines are named, the owner's conversation is one to name
        self.assertEqual(db.arbitrate(self.sig("idle", owner_turn=True, tool=True), reach="ok", lines=only),
                         ("idle", "word"))
        self.assertEqual(db.arbitrate(self.sig("idle", owner_turn=True), reach="ok",
                                      lines=only | {db.OWNER_LINE}), ("thinking", "owner"))
        self.assertEqual(db.arbitrate(self.sig("idle", owner_turn=True), reach="ok"), ("thinking", "owner"))

    def test_an_agent_that_says_none_of_it_is_read_as_before(self):
        old = {"state": "thinking", "line": "deck", "pending": False, "page": "", "waiting": None}
        r = db.reading(old)
        self.assertEqual((r["tool"], r["tool_uses"], r["owner"]), (False, None, False))
        self.assertEqual(db.arbitrate(r, reach="ok"), ("thinking", "word"))
        self.assertEqual(db.arbitrate(db.reading(dict(old, state="idle")), reach="ok"), ("idle", "word"))

    def test_every_reason_has_its_words_for_the_card(self):
        for sig, kw in ((self.sig("thinking", tool=True), {}), (self.sig("idle", owner_turn=True), {})):
            self.assertIn(db.arbitrate(sig, reach="ok", **kw)[1], db.WHY)

    def test_a_typed_turn_on_the_lamp_and_back(self):
        r = Rig(self)
        r.say("idle")
        self.assertEqual(r.lamp.shows()[3], r.color("idle"))
        r.run(3, "idle", owner_turn=True)
        self.assertEqual(r.lamp.shows()[3], r.color("thinking"))
        r.run(1, "idle")
        self.assertEqual(r.lamp.shows()[3], r.color("idle"))
        self.assertEqual([(j["state"], j["why"]) for j in r.driver.journal][-3:],
                         [("idle", "word"), ("thinking", "owner"), ("idle", "word")])

    def test_a_tool_is_shown_for_as_long_as_it_lasts_and_a_moment_more(self):
        r = Rig(self)
        r.run(1, "thinking", tool_uses=4)
        self.assertEqual(r.lamp.shows()[3], r.color("thinking"))
        r.run(10, "thinking", tool=True, tool_uses=5)                   # a picture looked at, say
        self.assertEqual(r.lamp.shows()[3], r.color("delegated"))
        r.run(db.TOOL_SHOW_S - 0.5, "thinking", tool_uses=5)            # over: still shown for a moment
        self.assertEqual(r.lamp.shows()[3], r.color("delegated"))
        r.run(1, "thinking", tool_uses=5)
        self.assertEqual(r.lamp.shows()[3], r.color("thinking"))
        self.assertEqual([j["state"] for j in r.driver.journal], ["thinking", "delegated", "thinking"])

    def test_one_that_began_and_ended_between_two_reads_is_still_seen(self):
        r = Rig(self)
        r.run(1, "thinking", tool_uses=4)
        r.clock.advance(0.5)
        r.say("thinking", tool_uses=5)                                  # never read as "in use"
        self.assertEqual(r.lamp.shows()[3], r.color("delegated"))
        r.run(db.TOOL_SHOW_S + 0.5, "thinking", tool_uses=5)
        self.assertEqual(r.lamp.shows()[3], r.color("thinking"))

    def test_a_count_says_nothing_by_itself(self):
        r = Rig(self)
        r.say("thinking", tool_uses=57)                                 # the first read after this started
        self.assertEqual(r.lamp.shows()[3], r.color("thinking"))
        r.clock.advance(0.5)
        r.say("thinking", tool_uses=2)                                  # his programs restarted: it went back
        self.assertEqual(r.lamp.shows()[3], r.color("thinking"))
        r.clock.advance(db.TOOL_SHOW_S + 3)                             # he was not read for a while
        r.say("thinking", tool_uses=6)
        self.assertEqual(r.lamp.shows()[3], r.color("thinking"))
        r.clock.advance(0.5)
        r.say("thinking")                                               # an agent that stopped counting
        r.clock.advance(0.5)
        r.say("thinking", tool_uses=1)
        self.assertEqual(r.lamp.shows()[3], r.color("thinking"))
        self.assertEqual([j["state"] for j in r.driver.journal], ["thinking"])

    def test_it_ends_with_the_turn(self):
        r = Rig(self)
        r.run(1, "thinking", tool=True, tool_uses=1)
        self.assertEqual(r.lamp.shows()[3], r.color("delegated"))
        r.clock.advance(0.5)
        r.say("speaking", tool_uses=1)                                  # he answers: at once, not a moment later
        self.assertEqual(r.lamp.shows()[3], r.color("speaking"))
        r.clock.advance(0.5)
        r.say("idle", tool_uses=1)
        self.assertEqual(r.lamp.shows()[3], r.color("idle"))

    def test_set_by_hand_and_the_test_stay_above_it(self):
        r = Rig(self)
        r.say("idle")
        self.assertEqual(r.beacon.set_override({"kind": "state", "state": "error", "minutes": 5}), "")
        r.run(2, "idle", owner_turn=True, tool=True, tool_uses=3)
        self.assertEqual(r.lamp.shows()[3], r.color("error"))
        self.assertEqual(r.beacon.desired()["mode"], "manual")


class Mapping(unittest.TestCase):
    def test_every_state_has_its_colour_and_way_of_moving(self):
        r = Rig(self)
        want = {"idle": "Solid", "listening": "Breathe", "thinking": "Breathe", "speaking": "Breathe",
                "delegated": "Breathe", "approval": "Blink", "error": "Solid"}
        said = {"idle": {}, "listening": {}, "thinking": {}, "speaking": {}, "delegated": {"job": "running"},
                "approval": {"pending": True}}
        for state, effect in want.items():
            if state == "error":
                r.say("absent")
            else:
                r.say(state if state in ("idle", "listening", "thinking", "speaking") else "idle", **said[state])
            self.assertEqual(r.lamp.shows(), (True, bri(db.DEFAULT_MAP[state]["brightness"]), effect, r.color(state)),
                             state)
        r.say("idle", recording={"state": "recording"})
        self.assertEqual(r.lamp.shows()[2:], ("Solid", r.color("recording")))

    def test_the_spec_table_is_what_is_installed(self):
        m = db.DEFAULT_MAP
        self.assertEqual(set(m), set(db.STATES))
        self.assertEqual({s: m[s]["motion"] for s in m},
                         {"idle": "steady", "listening": "pulse", "thinking": "breathe", "speaking": "pulse",
                          "recording": "steady", "delegated": "pulse", "approval": "blink", "completed": "steady",
                          "error": "steady"})
        self.assertLess(m["idle"]["brightness"], 20)                      # low
        self.assertLess(wled.MOTIONS["breathe"]["speed"], wled.MOTIONS["pulse"]["speed"])   # thinking is the slow one
        red, green, blue = (lambda c: c[0]), (lambda c: c[1]), (lambda c: c[2])
        self.assertTrue(red(m["error"]["color"]) == 255 and green(m["error"]["color"]) == 0)
        self.assertTrue(green(m["completed"]["color"]) > 200 and red(m["completed"]["color"]) == 0)

    def test_the_owners_scheme(self):
        """Ready solid green, thinking a slow pulse of yellow, speaking a pulse
        of blue, a tool at work a pulse of purple, a yes waited for blinking
        amber, an error solid red (2026-12-21)."""
        m = db.DEFAULT_MAP
        red, green, blue = (lambda s: m[s]["color"][0]), (lambda s: m[s]["color"][1]), (lambda s: m[s]["color"][2])
        self.assertEqual([m[s]["motion"] for s in ("idle", "thinking", "speaking", "delegated", "approval", "error")],
                         ["steady", "breathe", "pulse", "pulse", "blink", "steady"])
        self.assertTrue(green("idle") > 200 and red("idle") == 0 and blue("idle") < 60)                    # green
        self.assertTrue(red("thinking") == 255 and green("thinking") >= 170 and blue("thinking") == 0)      # yellow
        self.assertTrue(blue("speaking") == 255 and red("speaking") == 0 and green("speaking") < 100)       # blue
        self.assertTrue(blue("delegated") == 255 and 100 <= red("delegated") < 200 and green("delegated") == 0)   # purple
        self.assertTrue(red("approval") == 255 and 60 <= green("approval") <= 130 and blue("approval") == 0)      # amber
        self.assertTrue(red("error") == 255 and green("error") == 0 and blue("error") == 0)                 # red
        self.assertGreaterEqual(green("thinking") - green("approval"), 60)                                   # yellow is not amber
        self.assertNotIn("speed", m["approval"])                          # a blink at its own pace

    def test_a_recording_looks_like_nothing_else(self):
        m = db.DEFAULT_MAP
        self.assertEqual(m["recording"]["motion"], "steady")
        self.assertGreaterEqual(min(m["recording"]["color"]), 200)        # white: every colour in it
        for state in db.STATES:
            if state != "recording":
                self.assertLessEqual(min(m[state]["color"]), 60, state)   # every other look lacks one
        looks = [(tuple(m[s]["color"]), m[s]["motion"]) for s in db.STATES]
        self.assertEqual(len(set(looks)), len(looks))                     # and no two states are one look

    def test_effects_are_found_by_name_not_by_number(self):
        r = Rig(self)
        r.say("thinking")
        self.assertEqual(r.lamp.seg[0]["fx"], NAMES.index("Breathe"))
        shuffled = ["Solid", "Blink", "Breathe"]                         # another firmware's numbering
        r2 = Rig(self, names=shuffled)
        r2.say("thinking")
        self.assertEqual(r2.lamp.seg[0]["fx"], 2)
        r2.say("idle", pending=True)
        self.assertEqual(r2.lamp.seg[0]["fx"], 1)

    def test_an_effect_the_lamp_lacks_falls_back_and_says_so(self):
        r = Rig(self, names=["Solid", "Fade", "Strobe", "Scan"])
        r.say("thinking")
        self.assertEqual(r.lamp.shows()[2], "Fade")                      # the next candidate for breathing
        r.say("idle", pending=True)
        self.assertEqual(r.lamp.shows()[2], "Strobe")                    # and for blinking
        r.wled.apply({"on": True, "color": [1, 2, 3], "brightness": 50, "motion": "chase"})
        self.assertEqual(r.lamp.shows()[2], "Scan")                      # and for a chase
        bare = Rig(self, names=["Rainbow", "Solid"])
        bare.say("thinking")
        self.assertEqual(bare.lamp.shows()[2:], ("Solid", bare.color("thinking")))
        self.assertEqual(bare.wled.health()["motions"]["breathe"], "Solid")

    def test_a_lamp_without_solid_is_not_driven(self):
        r = Rig(self, names=["Rainbow", "Sparkle"])
        r.say("thinking")
        self.assertEqual(r.lamp.writes, [])
        self.assertEqual(r.wled.last_error, "effects")

    def test_every_segment_gets_the_look_and_its_bounds_are_left_alone(self):
        r = Rig(self, segments=2)
        r.say("speaking")
        self.assertEqual([tuple(g["col"][0]) for g in r.lamp.seg], [r.color("speaking")] * 2)
        self.assertEqual([(g["start"], g["stop"]) for g in r.lamp.seg], [(0, 55), (55, 110)])
        for w in r.lamp.writes:
            for g in w.get("seg") or []:
                self.assertFalse({"start", "stop", "len", "grp", "spc", "of"} & set(g))
            self.assertFalse({"ps", "psave", "pdel", "rb", "cfg", "udpn", "lor", "live"} & set(w))

    def test_the_map_can_be_changed_and_put_back(self):
        r = Rig(self)
        self.assertEqual(r.settings.change({"map": {"idle": {"color": [10, 20, 30], "brightness": 40}}}), "")
        r.say("idle")
        self.assertEqual(r.lamp.shows(), (True, bri(40), "Solid", (10, 20, 30)))
        again = db.Settings(r.settings.path)                              # kept across a restart
        self.assertEqual(again.entry("idle")["color"], [10, 20, 30])
        self.assertTrue(again.map()["idle"]["changed"])
        self.assertEqual(r.settings.change({"reset": True}), "")
        r.say("idle")
        self.assertEqual(r.lamp.shows()[3], r.color("idle"))

    def test_one_part_at_a_time_as_the_card_sends_it(self):
        s = db.Settings(None)
        for part in ({"motion": "pulse"}, {"brightness": 50}, {"brightness": 40}, {"color": [1, 2, 3]}, {"motion": "chase"}):
            self.assertEqual(s.change({"map": {"thinking": part}}), "", part)
        self.assertEqual(s.entry("thinking"), {"color": [1, 2, 3], "brightness": 40, "motion": "chase"})
        self.assertEqual(s.entry("idle"), db.DEFAULT_MAP["idle"])

    def test_a_change_not_understood_changes_nothing(self):
        s = db.Settings(None)
        before = json.dumps(s.data)
        for bad in ({"map": {"idle": {"color": [1, 2]}}}, {"map": {"idle": {"color": [1, 2, 300]}}},
                    {"map": {"dancing": {"color": [1, 2, 3]}}}, {"map": {"idle": {"motion": "wobble"}}},
                    {"map": {"idle": {"brightness": 0}}}, {"brightness": 2}, {"brightness": "high"},
                    {"quiet": {"on": True, "from": "25:00", "to": "07:00", "max": 10}}, {"quiet": "yes"},
                    {"map": {"completed": {"seconds": 900}}}, {}, {"brightness": 50, "map": {"idle": {"color": "red"}}}):
            self.assertNotEqual(s.change(bad), "", bad)
            self.assertEqual(json.dumps(s.data), before, bad)

    def test_a_settings_file_not_understood_is_left_and_the_defaults_used(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, "settings.json")
        with open(path, "w") as f:
            f.write("{ this is not json")
        s = db.Settings(path)
        self.assertEqual(s.data["brightness"], 100)
        with open(path) as f:
            self.assertEqual(f.read(), "{ this is not json")


class Brightness(unittest.TestCase):
    def test_the_owner_brightness_scales_every_state(self):
        r = Rig(self)
        r.settings.change({"brightness": 50})
        r.say("speaking")
        self.assertEqual(r.lamp.bri, bri(db.DEFAULT_MAP["speaking"]["brightness"] * 0.5))

    def test_quiet_hours_cap_it_across_midnight(self):
        q = {"on": True, "from": "22:00", "to": "07:00", "max": 15}
        self.assertEqual([db.in_quiet(q, m) for m in (21 * 60 + 59, 22 * 60, 23 * 60 + 59, 0, 6 * 60 + 59, 7 * 60)],
                         [False, True, True, True, True, False])
        self.assertFalse(db.in_quiet(dict(q, on=False), 23 * 60))
        day = {"on": True, "from": "09:00", "to": "17:00", "max": 10}
        self.assertEqual([db.in_quiet(day, m) for m in (8 * 60, 9 * 60, 16 * 60 + 59, 17 * 60)],
                         [False, True, True, False])
        r = Rig(self)
        r.settings.change({"quiet": q})
        r.minute = 23 * 60
        r.say("speaking")
        self.assertEqual(r.lamp.bri, bri(15))
        r.say("idle")
        self.assertEqual(r.lamp.bri, bri(12))                             # already under the cap
        r.minute = 12 * 60
        r.say("speaking")
        self.assertEqual(r.lamp.bri, bri(70))

    def test_a_recording_is_dimmed_by_quiet_hours_and_never_put_out(self):
        r = Rig(self)
        r.settings.change({"quiet": {"on": True, "from": "22:00", "to": "07:00", "max": 1}, "brightness": 5})
        r.minute = 2 * 60
        r.say("idle", recording={"state": "recording"})
        on, level, _, color = r.lamp.shows()
        self.assertTrue(on)
        self.assertGreaterEqual(level, bri(db.FLOOR_PCT))
        self.assertEqual(color, r.color("recording"))


# ── recording ────────────────────────────────────────────────────────────

class Recording(unittest.TestCase):
    REC = {"recording": {"state": "recording", "scope": "house", "elapsed_s": 4.0}}

    def purple(self, r):
        return r.lamp.shows()[0] and r.lamp.shows()[3] == r.color("recording")

    def test_it_stays_through_everything_else_he_does(self):
        r = Rig(self)
        r.say("idle", **self.REC)
        self.assertTrue(self.purple(r))
        for word, more in (("thinking", {}), ("speaking", {}), ("listening", {}), ("idle", {"pending": True}),
                           ("idle", {"job": "running"}), ("idle", {"completed": True}), ("thinking", {"pending": True}),
                           ("thinking", {"tool": True, "tool_uses": 3}), ("idle", {"owner_turn": True}),
                           ("idle", {"owner_turn": True, "tool": True, "tool_uses": 9})):
            r.clock.advance(1)
            r.say(word, **dict(self.REC, **more))
            self.assertTrue(self.purple(r), (word, more))
        r.clock.advance(db.TOOL_SHOW_S + 1)                             # (the tool of a moment ago is over too)
        r.say("thinking")                                               # the recording is over
        self.assertEqual(r.lamp.shows()[3], r.color("thinking"))

    def test_what_is_set_by_hand_does_not_hide_it(self):
        r = Rig(self)
        self.assertEqual(r.beacon.set_override({"kind": "off", "minutes": 60}), "")
        r.say("idle")
        self.assertFalse(r.lamp.on)
        r.say("idle", **self.REC)
        self.assertTrue(self.purple(r))
        r.beacon.set_override({"kind": "color", "color": [255, 255, 255], "brightness": 100})
        r.say("idle", **self.REC)
        self.assertTrue(self.purple(r))
        r.say("idle")                                                   # over: the hand's choice is back
        self.assertEqual(r.lamp.shows()[3], (255, 255, 255))

    def test_a_test_is_refused_and_a_running_one_ends(self):
        r = Rig(self)
        r.say("idle", **self.REC)
        self.assertIn("recording", r.beacon.start_test({}))
        r.say("idle")
        self.assertEqual(r.beacon.start_test({}), "")
        r.say("idle")
        r.clock.advance(1)
        r.say("idle", **self.REC)
        self.assertTrue(self.purple(r))
        self.assertIsNone(r.beacon.test)

    def test_a_reading_or_two_lost_does_not_put_it_out(self):
        r = Rig(self)
        r.say("idle", **self.REC)
        for _ in range(8):                                              # eight seconds of nothing from Douglas
            r.clock.advance(1)
            r.beacon.missed("silent")
            r.driver.tick()
            self.assertTrue(self.purple(r))
        r.clock.advance(3)                                              # past the grace: he cannot be asked
        r.beacon.missed("silent")
        r.driver.tick()
        self.assertEqual(r.lamp.shows()[3], r.color("error"))
        r.clock.advance(1)
        r.say("idle", **self.REC)                                       # he answers, still recording
        self.assertTrue(self.purple(r))

    def test_a_lamp_that_restarts_gets_it_back(self):
        r = Rig(self)
        r.say("idle", **self.REC)
        r.lamp.boot()                                                   # power blip: it comes up green
        self.assertEqual(r.lamp.shows()[3], (0, 100, 0))
        r.run(16, "idle", **self.REC)
        self.assertTrue(self.purple(r))
        self.assertGreaterEqual(r.driver.resyncs, 1)

    def test_a_service_that_restarts_shows_it_at_once(self):
        r = Rig(self)
        r.say("idle", **self.REC)
        again = Rig(self)                                               # a new process: nothing remembered
        again.lamp = r.lamp
        again.say("idle", **self.REC)
        self.assertTrue(self.purple(again))

    def test_paused_keeps_the_colour_dimmer(self):
        r = Rig(self)
        r.say("idle", recording={"state": "recording"})
        full = r.lamp.bri
        r.say("idle", recording={"state": "paused"})
        self.assertTrue(self.purple(r))
        self.assertLess(r.lamp.bri, full)


# ── a thing shown for a moment ───────────────────────────────────────────

class Notification(unittest.TestCase):
    def test_completed_flashes_then_what_holds_is_shown(self):
        r = Rig(self)
        r.say("idle")
        r.clock.advance(0.5)
        r.say("idle", completed=True, job="done")
        self.assertEqual(r.lamp.shows()[3], r.color("completed"))
        r.run(4.0, "idle", completed=True, job="done")
        self.assertEqual(r.lamp.shows()[3], r.color("completed"))        # still inside its five seconds
        r.run(1.5, "idle")
        self.assertEqual(r.lamp.shows()[3], r.color("idle"))

    def test_what_comes_back_is_what_holds_then_not_what_was_there(self):
        r = Rig(self)
        r.say("idle")
        r.clock.advance(0.5)
        r.say("idle", completed=True)
        r.run(6, "thinking", pending=True)                              # he started a turn meanwhile
        self.assertEqual(r.lamp.shows()[3], r.color("thinking"))
        r.run(1, "idle", pending=True)
        self.assertEqual(r.lamp.shows()[3], r.color("approval"))

    def test_it_expires_even_when_douglas_goes_quiet(self):
        r = Rig(self)
        r.say("idle", completed=True)
        self.assertEqual(r.lamp.shows()[3], r.color("completed"))
        for _ in range(7):                                              # no reading at all after it
            r.clock.advance(1)
            r.beacon.missed()
            r.driver.tick()
        self.assertEqual(r.lamp.shows()[3], r.color("idle"))             # the last reading, still inside the grace

    def test_one_job_is_one_flash_however_long_it_is_said(self):
        r = Rig(self)
        r.say("idle")
        flashes = 0
        was = None
        for i in range(40):                                             # said for four seconds, read ten times a second
            r.clock.advance(0.1)
            r.say("idle", completed=i < 40)
            now = r.lamp.shows()[3] == r.color("completed")
            flashes += now and not was
            was = now
        self.assertEqual(flashes, 1)
        r.run(6, "idle")
        self.assertEqual(r.lamp.shows()[3], r.color("idle"))
        r.say("idle", completed=True)                                   # the next job, later
        self.assertEqual(r.lamp.shows()[3], r.color("completed"))

    def test_a_flag_that_flickers_does_not_flash_twice(self):
        r = Rig(self)
        r.say("idle", completed=True)
        r.clock.advance(1)
        r.beacon.missed()                                               # one reading lost in the middle
        r.clock.advance(1)
        r.say("idle", completed=True)
        until = r.beacon.note[1]
        r.clock.advance(1)
        r.say("idle", completed=True)
        self.assertEqual(r.beacon.note[1], until)

    def test_the_owner_can_set_how_long(self):
        r = Rig(self)
        r.settings.change({"map": {"completed": {"seconds": 2}}})
        r.say("idle", completed=True)
        r.run(2.5, "idle")
        self.assertEqual(r.lamp.shows()[3], r.color("idle"))


class Completion(unittest.TestCase):
    """Green only on the agent's own word that the job is done and complete."""

    def test_nothing_less_than_completed_true_flashes(self):
        for brief in ({"job": "done"}, {"job": "failed"}, {"job": "running"}, {"completed": "true"}, {"completed": 1},
                      {"completed": None}, {"completed": {"ok": True}}, {"avatar_completed": True}, {"done": True}):
            r = Rig(self)
            r.say("idle")
            r.clock.advance(0.5)
            r.say("idle", **brief)
            self.assertIsNone(r.beacon.note, brief)
            self.assertNotEqual(r.lamp.shows()[3], r.color("completed"), brief)

    def test_a_failed_job_is_never_green(self):
        r = Rig(self)
        r.say("idle", job="running")
        self.assertEqual(r.lamp.shows()[3], r.color("delegated"))
        r.run(5, "idle", job="failed")
        self.assertEqual(r.lamp.shows()[3], r.color("idle"))
        self.assertNotIn("completed", [j["state"] for j in r.driver.journal])

    def test_completed_true_does(self):
        r = Rig(self)
        r.say("idle", job="running")
        r.clock.advance(0.5)
        r.say("idle", job="done", completed=True)
        self.assertEqual(r.lamp.shows()[3], r.color("completed"))
        self.assertEqual(r.driver.shown["why"], "completed")


# ── the same thing twice ─────────────────────────────────────────────────

class Duplicates(unittest.TestCase):
    def test_a_look_already_shown_is_not_sent_again(self):
        r = Rig(self, deadman_s=0)
        r.say("thinking")
        sent = len(r.lamp.writes)
        for _ in range(20):
            r.clock.advance(0.5)
            r.say("thinking")
        self.assertEqual(len(r.lamp.writes), sent)

    def test_the_adapter_itself_does_not_resend(self):
        r = Rig(self)
        look = {"on": True, "color": [1, 2, 3], "brightness": 50, "motion": "steady"}
        self.assertTrue(r.wled.apply(look))
        n = r.wled.requests
        self.assertFalse(r.wled.apply(look))
        self.assertFalse(r.wled.apply(dict(look, color=(1, 2, 3), brightness=50.0)))
        self.assertEqual(r.wled.requests, n)
        self.assertTrue(r.wled.apply(look, force=True))

    def test_the_journal_has_one_line_for_one_change(self):
        r = Rig(self)
        for word in ("idle", "idle", "thinking", "thinking", "thinking", "idle"):
            r.clock.advance(0.5)
            r.say(word)
        self.assertEqual([j["state"] for j in r.driver.journal], ["idle", "thinking", "idle"])


# ── a lamp that is away ──────────────────────────────────────────────────

class Unavailable(unittest.TestCase):
    def test_nothing_raises_and_the_reading_goes_on(self):
        r = Rig(self)
        r.say("idle")
        r.lamp.mode = "down"
        for word in ("thinking", "speaking", "idle"):
            r.clock.advance(40)
            self.assertTrue(r.say(word))                                 # Douglas is read whatever the lamp does
        self.assertFalse(r.wled.health()["online"])
        self.assertEqual(r.wled.last_error, "http")
        self.assertEqual(r.beacon.desired()["state"], "idle")

    def test_tries_are_bounded_and_then_it_is_left_alone_for_longer_each_time(self):
        r = Rig(self)
        r.say("idle")
        r.lamp.mode = "down"
        r.clock.advance(0.5)
        hits = r.lamp.hits
        r.say("thinking")
        self.assertEqual(r.lamp.hits - hits, 2)                          # the request and one more try
        waits = []
        for _ in range(8):
            waits.append(round(r.wled.next_try - r.clock.mono(), 2))
            hits = r.lamp.hits
            r.tick(0.1)                                                  # too soon: nothing is sent
            self.assertEqual(r.lamp.hits, hits)
            r.tick(waits[-1])
        self.assertEqual(waits, [1.0, 2.0, 4.0, 8.0, 16.0, 30.0, 30.0, 30.0])

    def test_a_lamp_that_does_not_answer_in_time(self):
        r = Rig(self, timeout=0.3)
        r.lamp.mode = "hang"
        started = time.monotonic()
        r.say("thinking")
        self.assertLess(time.monotonic() - started, 2.0)                 # two short waits, no more
        self.assertEqual(r.wled.last_error, "timeout")

    def test_an_answer_that_is_not_json(self):
        r = Rig(self)
        r.lamp.mode = "garbage"
        r.say("thinking")
        self.assertEqual(r.wled.last_error, "nonsense")
        self.assertIsNone(r.driver.shown)

    def test_a_lamp_that_says_yes_and_does_not_change(self):
        r = Rig(self)
        r.say("idle")
        r.lamp.mode = "stubborn"
        r.clock.advance(0.5)
        r.say("thinking")
        self.assertEqual(r.wled.last_error, "unverified")
        self.assertEqual(r.driver.shown["state"], "idle")                # not claimed as shown
        self.assertFalse(r.wled.ready())                                 # and left alone for a while, like any failure
        r.lamp.mode = "ok"
        r.run(3, "thinking")
        self.assertEqual(r.lamp.shows()[3], r.color("thinking"))

    def test_a_port_nobody_listens_on(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        c = Clock()
        w = wled.WLED("127.0.0.1", port, timeout=0.3, retries=1, clock=c.mono, wall=c.wall, sleep=c.sleep)
        with self.assertRaises(wled.WLEDError) as e:
            w.connect()
        self.assertEqual(e.exception.why, "refused")
        with self.assertRaises(wled.WLEDError) as e:
            w.connect()
        self.assertEqual(e.exception.why, "waiting")

    def test_the_card_says_when_it_last_answered(self):
        r = Rig(self)
        r.say("idle")
        seen = r.wled.last_ok
        r.lamp.mode = "down"
        r.clock.advance(100)
        r.say("thinking")
        h = db.status(r.beacon, r.driver)["lamp"]
        self.assertEqual((h["online"], h["last_ok"], h["last_error"]), (False, seen, "http"))
        self.assertEqual(db.status(r.beacon, r.driver)["showing"]["state"], "idle")
        self.assertEqual(db.status(r.beacon, r.driver)["wanted"]["state"], "thinking")


class Recovery(unittest.TestCase):
    def test_when_it_comes_back_it_shows_what_holds_now(self):
        r = Rig(self)
        r.say("idle")
        r.lamp.mode = "down"
        r.run(20, "thinking")
        r.lamp.mode = "ok"
        r.run(35, "speaking")                                           # the state moved on while it was away
        self.assertEqual(r.lamp.shows()[3], r.color("speaking"))
        self.assertTrue(r.wled.health()["online"])
        self.assertEqual(r.wled.fails, 0)

    def test_a_lamp_back_with_another_firmware_is_learned_again(self):
        r = Rig(self)
        r.say("thinking")
        r.lamp.mode = "down"
        r.run(5, "thinking")
        r.lamp.names = ["Solid", "Breathe", "Chase"]                     # updated while it was away
        r.lamp.boot()
        r.lamp.mode = "ok"
        r.run(16, "thinking")
        self.assertEqual(r.lamp.shows()[2:], ("Breathe", r.color("thinking")))
        self.assertEqual(r.lamp.seg[0]["fx"], 1)

    def test_a_quick_restart_nobody_saw_is_noticed_and_learned_again(self):
        r = Rig(self)
        r.say("thinking")
        r.clock.advance(30)
        r.lamp.boot()
        r.lamp.names = ["Breathe", "Solid"]
        r.lamp.seg[0]["fx"] = 1
        r.run(16, "thinking")
        self.assertEqual(r.lamp.shows()[2:], ("Breathe", r.color("thinking")))

    def test_set_by_hand_at_its_own_page_is_put_back(self):
        r = Rig(self)
        r.say("thinking")
        r.lamp.write({"seg": [{"id": 0, "col": [[9, 9, 9]]}], "bri": 3})   # somebody used the lamp's own page
        r.lamp.writes.clear()
        r.run(16, "thinking")
        self.assertEqual(r.lamp.shows()[1:], (bri(60), "Breathe", r.color("thinking")))

    def test_douglas_back_after_being_away(self):
        r = Rig(self)
        r.say("idle")
        for _ in range(12):
            r.clock.advance(1)
            r.beacon.missed()
            r.driver.tick()
        self.assertEqual(r.lamp.shows()[3], r.color("error"))
        self.assertEqual(r.driver.shown["why"], "silent")
        r.clock.advance(1)
        r.say("listening")
        self.assertEqual(r.lamp.shows()[3], r.color("listening"))

    def test_nothing_is_shown_before_anything_is_known(self):
        r = Rig(self)
        r.driver.tick()
        self.assertEqual(r.lamp.writes, [])                              # the lamp is left as it was found
        for _ in range(11):                                             # he is asked, and does not answer
            r.clock.advance(1)
            r.beacon.missed()
            r.driver.tick()
        self.assertEqual(r.lamp.shows()[3], r.color("error"))

    def test_a_stall_of_our_own_is_not_his_silence(self):
        """Seen on the real lamp on 2026-12-20: the service frozen for 75 s
        and let go flashed red for half a second before it had asked him."""
        r = Rig(self)
        r.say("thinking")
        r.clock.advance(75)                                             # this program stood still; nobody asked him
        r.driver.tick()
        self.assertEqual(r.beacon.desired()["state"], "thinking")
        self.assertNotIn("error", [j["state"] for j in r.driver.journal])
        r.clock.advance(0.5)
        r.beacon.missed()                                               # one read that failed, after it
        r.driver.tick()
        self.assertEqual(r.beacon.desired()["state"], "thinking")        # one failed read is not ten seconds of them
        r.clock.advance(120)                                            # stood still again, mid-silence
        r.beacon.missed()
        r.driver.tick()
        self.assertEqual(r.beacon.desired()["state"], "thinking")
        for _ in range(6):                                              # and now he really is not answering
            r.clock.advance(1)
            r.beacon.missed()
            r.driver.tick()
        self.assertEqual(r.beacon.desired()["state"], "error")
        r.clock.advance(0.5)
        r.say("idle")
        self.assertEqual(r.lamp.shows()[3], r.color("idle"))

    def test_before_he_was_ever_read_a_stall_shows_nothing(self):
        r = Rig(self)
        r.clock.advance(300)
        r.driver.tick()
        self.assertEqual(r.beacon.desired()["mode"], "starting")
        self.assertEqual(r.lamp.writes, [])


# ── the lamp's own timer ─────────────────────────────────────────────────

class Deadman(unittest.TestCase):
    def test_the_lamp_goes_dark_by_itself_when_nobody_speaks_to_it(self):
        r = Rig(self)
        r.say("thinking")
        self.assertTrue(r.lamp.nl["on"])
        self.assertEqual((r.lamp.nl["dur"], r.lamp.nl["mode"]), (1, 0))
        r.clock.advance(59)                                             # the service has died: no tick
        self.assertTrue(r.lamp.shows()[0])
        r.clock.advance(2)
        self.assertFalse(r.lamp.shows()[0])

    def test_while_it_is_spoken_to_it_stays_lit(self):
        r = Rig(self)
        r.run(600, "thinking", step=1.0)
        self.assertTrue(r.lamp.shows()[0])
        self.assertEqual(r.lamp.shows()[3], r.color("thinking"))
        rearms = [w for w in r.lamp.writes if (w.get("nl") or {}).get("on") is True]
        self.assertTrue(25 <= len(rearms) <= 35, len(rearms))            # every twenty seconds
        for i, w in enumerate(r.lamp.writes):                           # each one after an "off", never bare
            if (w.get("nl") or {}).get("on") is True:
                self.assertEqual(r.lamp.writes[i - 1].get("nl"), {"on": False})

    def test_it_comes_back_lit_after_having_gone_dark(self):
        r = Rig(self)
        r.say("thinking")
        r.clock.advance(120)                                            # away for two minutes
        self.assertFalse(r.lamp.shows()[0])
        r.say("thinking")
        self.assertTrue(r.lamp.shows()[0])
        self.assertTrue(r.lamp.nl["on"])

    def test_off_by_hand_stops_the_timer_and_gives_its_settings_back(self):
        r = Rig(self)
        r.say("thinking")
        r.beacon.set_override({"kind": "off"})
        r.driver.tick()
        self.assertFalse(r.lamp.on)
        self.assertEqual(r.lamp.nl, {"on": False, "dur": 60, "mode": 1, "tbri": 0})

    def test_it_can_be_left_alone(self):
        r = Rig(self, deadman_s=0)
        r.run(120, "thinking")
        self.assertEqual([w for w in r.lamp.writes if "nl" in w], [])


# ── by hand ──────────────────────────────────────────────────────────────

class Override(unittest.TestCase):
    def test_it_outranks_what_douglas_is_doing_and_ends_by_itself(self):
        r = Rig(self)
        r.say("thinking")
        self.assertEqual(r.beacon.set_override({"kind": "state", "state": "speaking", "minutes": 10}), "")
        r.say("thinking")
        self.assertEqual(r.lamp.shows()[3], r.color("speaking"))
        self.assertEqual(r.beacon.desired()["mode"], "manual")
        self.assertEqual(r.beacon.desired()["runtime"]["state"], "thinking")   # what he is doing is still known
        r.run(9 * 60, "listening", step=20)
        self.assertEqual(r.lamp.shows()[3], r.color("speaking"))
        r.run(80, "listening", step=20)
        self.assertEqual(r.lamp.shows()[3], r.color("listening"))         # back by itself
        self.assertEqual(r.beacon.desired()["mode"], "runtime")
        self.assertIsNone(r.beacon.override)

    def test_it_outranks_an_error_and_a_flash(self):
        r = Rig(self)
        r.beacon.set_override({"kind": "color", "color": [255, 200, 150], "brightness": 30})
        r.say("absent")
        self.assertEqual(r.lamp.shows()[3], (255, 200, 150))
        r.say("idle", completed=True)
        self.assertEqual(r.lamp.shows(), (True, bri(30), "Solid", (255, 200, 150)))

    def test_release_goes_back_at_once(self):
        r = Rig(self)
        r.beacon.set_override({"kind": "off"})
        r.say("thinking")
        self.assertFalse(r.lamp.on)
        r.beacon.release()
        r.driver.tick()
        self.assertEqual(r.lamp.shows()[2:], ("Breathe", r.color("thinking")))

    def test_it_is_kept_across_a_restart_and_not_past_its_time(self):
        r = Rig(self)
        r.beacon.set_override({"kind": "state", "state": "error", "minutes": 10})
        again = db.Beacon(r.settings, override_path=r.beacon.override_path, mono=r.clock.mono, wall=r.clock.wall)
        self.assertEqual(again.override["state"], "error")
        r.clock.advance(11 * 60)
        late = db.Beacon(r.settings, override_path=r.beacon.override_path, mono=r.clock.mono, wall=r.clock.wall)
        self.assertIsNone(late.override)

    def test_it_always_has_an_end(self):
        r = Rig(self)
        for bad in ({"kind": "off", "minutes": 0}, {"kind": "off", "minutes": 100000}, {"kind": "off", "minutes": "x"},
                    {"kind": "forever"}, {"kind": "state", "state": "dancing"}, {"kind": "state"},
                    {"kind": "color", "color": [1, 2]}, {"kind": "color", "color": [1, 2, 3], "brightness": 0},
                    {"kind": "color", "color": [1, 2, 3], "motion": "wobble"}, {}):
            self.assertNotEqual(r.beacon.set_override(bad), "", bad)
            self.assertIsNone(r.beacon.override)
        self.assertEqual(r.beacon.set_override({"kind": "off"}), "")
        self.assertEqual(r.beacon.override["until"] - r.beacon.override["set"], db.OVERRIDE_MINUTES * 60)

    def test_quiet_hours_do_not_dim_what_was_set_by_hand(self):
        r = Rig(self)
        r.settings.change({"quiet": {"on": True, "from": "00:00", "to": "23:59", "max": 5}})
        r.beacon.set_override({"kind": "color", "color": [255, 255, 255], "brightness": 90})
        r.say("idle")
        self.assertEqual(r.lamp.bri, bri(90))

    def test_left_to_its_own_page_nothing_is_sent(self):
        r = Rig(self)
        r.say("thinking")
        r.beacon.set_override({"kind": "lamp", "minutes": 60})
        r.driver.tick()
        self.assertFalse(r.lamp.nl["on"])                                # its timer is stopped
        r.lamp.write({"seg": [{"id": 0, "fx": 5, "col": [[7, 7, 7]]}]})   # the owner plays with it
        r.lamp.writes.clear()
        hits = r.lamp.hits
        r.run(120, "speaking", step=5)
        self.assertEqual(r.lamp.writes, [])
        self.assertEqual(r.lamp.hits, hits)
        self.assertEqual(r.lamp.shows()[2:], ("Colorloop", (7, 7, 7)))
        self.assertEqual(r.driver.status()["showing"]["mode"], "lamp")
        r.beacon.release()
        r.driver.tick()
        self.assertEqual(r.lamp.shows()[3], r.color("speaking"))


class TestLight(unittest.TestCase):
    def test_every_state_in_turn_then_back(self):
        r = Rig(self)
        r.say("thinking")
        self.assertEqual(r.beacon.start_test({}), "")
        seen = []
        for _ in range(int(len(db.STATES) * db.TEST_STEP_S / 0.5) + 2):
            r.say("thinking")
            if r.beacon.desired()["mode"] == "test":
                seen.append(r.lamp.shows()[3])
            r.clock.advance(0.5)
        self.assertEqual(list(dict.fromkeys(seen)), [r.color(s) for s in db.STATES])
        r.say("thinking")
        self.assertEqual(r.lamp.shows()[3], r.color("thinking"))
        self.assertEqual(r.beacon.desired()["mode"], "runtime")

    def test_one_state_for_a_few_seconds(self):
        r = Rig(self)
        r.say("idle")
        self.assertEqual(r.beacon.start_test({"state": "error"}), "")
        r.say("idle")
        self.assertEqual(r.lamp.shows()[3], r.color("error"))
        r.run(4.5, "idle")
        self.assertEqual(r.lamp.shows()[3], r.color("idle"))
        self.assertNotEqual(r.beacon.start_test({"state": "dancing"}), "")

    def test_after_it_what_was_set_by_hand_is_back(self):
        r = Rig(self)
        r.beacon.set_override({"kind": "color", "color": [5, 6, 7], "brightness": 20})
        r.say("idle")
        r.beacon.start_test({"state": "speaking"})
        r.say("idle")
        self.assertEqual(r.lamp.shows()[3], r.color("speaking"))
        r.run(4.5, "idle")
        self.assertEqual(r.lamp.shows()[3], (5, 6, 7))

    def test_over_a_lamp_left_alone_its_own_look_is_given_back(self):
        r = Rig(self)
        r.say("idle")
        r.beacon.set_override({"kind": "lamp"})
        r.driver.tick()
        r.lamp.write({"bri": 77, "seg": [{"id": 0, "fx": 5, "sx": 9, "col": [[7, 8, 9]]}]})
        r.beacon.start_test({"state": "error"})
        r.say("idle")
        self.assertEqual(r.lamp.shows()[3], r.color("error"))
        r.run(4.5, "idle")
        self.assertEqual(r.lamp.shows(), (True, 77, "Colorloop", (7, 8, 9)))
        self.assertEqual(r.lamp.seg[0]["sx"], 9)
        self.assertFalse(r.lamp.nl["on"])


# ── the transport, by itself ─────────────────────────────────────────────

class Transport(unittest.TestCase):
    def test_it_speaks_to_one_lamp_and_four_paths(self):
        r = Rig(self)
        for path in ("/json/cfg", "/reset", "/json/state?x=1", "http://192.0.2.9/json/state", "/settings/wifi", ""):
            with self.assertRaises(wled.WLEDError):
                r.wled._call(path)
        self.assertEqual(r.lamp.hits, 0)
        for bad in ("192.0.2.1/x", "a b", "", "lamp@evil", "[::1]", "x" * 300, "-lamp"):
            with self.assertRaises(ValueError):
                wled.WLED(bad)

    def test_a_redirect_is_not_followed(self):
        other = FakeLamp()
        srv = lamp_server(other)
        self.addCleanup(srv.shutdown)
        self.addCleanup(srv.server_close)
        r = Rig(self)
        r.lamp.mode = "redirect"
        r.lamp.elsewhere = f"http://127.0.0.1:{srv.server_port}"
        r.say("thinking")
        self.assertEqual(other.hits, 0)
        self.assertEqual(r.wled.last_error, "http")

    def test_the_environment_cannot_send_it_through_a_proxy(self):
        other = FakeLamp()
        srv = lamp_server(other)
        self.addCleanup(srv.shutdown)
        self.addCleanup(srv.server_close)
        old = os.environ.get("http_proxy")
        os.environ["http_proxy"] = f"http://127.0.0.1:{srv.server_port}"
        try:
            r = Rig(self)
            r.say("thinking")
        finally:
            os.environ.pop("http_proxy") if old is None else os.environ.update(http_proxy=old)
        self.assertEqual(other.hits, 0)
        self.assertEqual(r.lamp.shows()[3], r.color("thinking"))

    def test_a_look_is_checked_before_anything_is_sent(self):
        r = Rig(self)
        for bad in (None, {}, {"on": True}, {"on": True, "color": [1, 2, 3]}, {"color": [1, 2, 3], "brightness": 500},
                    {"color": [1, 2, True], "brightness": 5}, {"color": "red", "brightness": 5},
                    {"color": [1, 2, 3], "brightness": 5, "motion": "strobe"},
                    {"color": [1, 2, 3], "brightness": 5, "speed": 900}):
            with self.assertRaises(ValueError):
                r.wled.apply(bad)
        self.assertEqual(r.lamp.hits, 0)

    def test_a_snapshot_is_given_back_whole(self):
        r = Rig(self)
        r.lamp.write({"bri": 44, "seg": [{"id": 0, "fx": 9, "sx": 3, "ix": 4, "col": [[1, 2, 3], [4, 5, 6]]}]})
        snap = r.wled.snapshot()
        r.wled.apply({"on": True, "color": [200, 0, 0], "brightness": 100, "motion": "pulse"})
        self.assertEqual(r.lamp.shows(), (True, 255, "Breathe", (200, 0, 0)))
        r.wled.restore(snap)
        self.assertEqual(r.lamp.shows(), (True, 44, "Scan", (1, 2, 3)))
        self.assertEqual((r.lamp.seg[0]["sx"], r.lamp.seg[0]["ix"], r.lamp.seg[0]["col"][1]), (3, 4, [4, 5, 6]))
        self.assertIsNone(r.wled.applied)                                # the next look is sent whole
        with self.assertRaises(ValueError):
            r.wled.restore({"on": True})

    def test_speed_and_the_chase_floor(self):
        r = Rig(self)
        r.wled.apply({"on": True, "color": [0, 200, 100], "brightness": 50, "motion": "chase", "speed": 10})
        g = r.lamp.seg[0]
        self.assertEqual((g["sx"], g["col"][0], g["col"][1]), (26, [0, 200, 100], [0, 24, 12]))
        r.wled.apply({"on": True, "color": [0, 200, 100], "brightness": 50, "motion": "pulse"})
        self.assertEqual((r.lamp.seg[0]["sx"], r.lamp.seg[0]["col"][1]), (wled.MOTIONS["pulse"]["speed"], [0, 0, 0]))

    def test_a_blink_is_the_colour_and_dark(self):
        r = Rig(self)
        r.wled.apply({"on": True, "color": [255, 100, 0], "brightness": 60, "motion": "blink"})
        g = r.lamp.seg[0]
        self.assertEqual(r.lamp.shows(), (True, bri(60), "Blink", (255, 100, 0)))
        self.assertEqual((g["sx"], g["ix"], g["col"][1]), (wled.MOTIONS["blink"]["speed"], 128, [0, 0, 0]))
        self.assertLess(wled.MOTIONS["blink"]["speed"], 230)              # a blink, not a strobe light

    def test_health_for_a_screen(self):
        r = Rig(self)
        r.say("thinking")
        h = r.wled.health()
        self.assertEqual((h["online"], h["firmware"], h["leds"], h["limit_ma"], h["signal_pct"]),
                         (True, "17.0.0-standin", 110, 850, 96))
        self.assertEqual(h["motions"], {"steady": "Solid", "breathe": "Breathe", "pulse": "Breathe", "blink": "Blink",
                                        "chase": "Chase"})
        self.assertNotIn("mac", json.dumps(h))
        self.assertNotIn("192.0.2.50", json.dumps(h))


# ── Douglas's agent, read ────────────────────────────────────────────────

class AgentReading(unittest.TestCase):
    def setUp(self):
        self.fake = FakeAgent()
        self.srv = self.fake.server()
        self.addCleanup(self.srv.shutdown)
        self.addCleanup(self.srv.server_close)
        self.agent = db.Agent("127.0.0.1", self.srv.server_port, TOKEN, timeout=0.5)

    def test_it_reads_voice_and_only_voice(self):
        self.fake.brief["state"] = "thinking"
        self.assertEqual(self.agent.voice()["state"], "thinking")
        self.assertEqual(self.fake.asked, [f"/voice?token={TOKEN}"])

    def test_a_wrong_token_or_a_dead_agent_is_no_answer(self):
        wrong = db.Agent("127.0.0.1", self.srv.server_port, "not-the-token", timeout=0.5)
        self.assertIsNone(wrong.voice())
        for mode in ("down", "garbage"):
            self.fake.mode = mode
            self.assertIsNone(self.agent.voice())

    def test_the_token_is_never_in_what_it_says_about_itself(self):
        self.assertNotIn(TOKEN, repr(self.agent) + str(vars(self.agent).keys()))
        with self.assertRaises(ValueError):
            db.Agent("douglas/../x", 9111, TOKEN)

    def test_the_token_file_in_either_shape(self):
        d = tempfile.mkdtemp()
        for text, want in ((f"DOUGLAS_AGENT_TOKEN={TOKEN}\n", TOKEN), (f'# hi\nOTHER=1\nDOUGLAS_AGENT_TOKEN="{TOKEN}"\n', TOKEN),
                           (TOKEN + "\n", TOKEN), ("OTHER=1\n", ""), ("", "")):
            path = os.path.join(d, "agent")
            with open(path, "w") as f:
                f.write(text)
            self.assertEqual(db.load_token(path), want)


# ── the private door ─────────────────────────────────────────────────────

def ask(sock_path, method, path, body=None, role="owner"):
    data = json.dumps(body).encode() if body is not None else b""
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(5)
    s.connect(sock_path)
    head = f"{method} {path} HTTP/1.0\r\n" + (f"X-DougBeacon-Role: {role}\r\n" if role else "")
    s.sendall((head + f"Content-Type: application/json\r\nContent-Length: {len(data)}\r\n\r\n").encode() + data)
    raw = b""
    while True:
        chunk = s.recv(65536)
        if not chunk:
            break
        raw += chunk
    s.close()
    head, _, payload = raw.partition(b"\r\n\r\n")
    return int(head.split()[1]), json.loads(payload)


class Door(unittest.TestCase):
    def setUp(self):
        self.r = Rig(self)
        self.path = os.path.join(tempfile.mkdtemp(), "api.sock")
        self.door = db.UnixHTTPServer(self.path, db.handler(self.r.beacon, self.r.driver))
        threading.Thread(target=self.door.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(self.door.shutdown)
        self.addCleanup(self.door.server_close)

    def test_nobody_without_the_role(self):
        for role in ("", "douglas", "guest", "OWNER "):
            code, _ = ask(self.path, "GET", "/status", role=role)
            self.assertEqual(code, 403 if role.strip() != "owner" else 200, role)
        self.assertEqual(ask(self.path, "POST", "/override", {"kind": "off"}, role="douglas")[0], 403)
        self.assertIsNone(self.r.beacon.override)

    def test_status_has_what_the_card_shows_and_nothing_of_what_was_said(self):
        self.r.say("thinking", pending=True, waiting={"id": 7, "asked": 1.0, "until": 2.0, "words": "delete the files"},
                   heard={"text": "a private sentence"}, transcript="another")
        code, st = ask(self.path, "GET", "/status")
        self.assertEqual(code, 200)
        self.assertEqual((st["mode"], st["showing"]["state"], st["runtime"]["state"]), ("runtime", "thinking", "thinking"))
        self.assertEqual(st["douglas"]["word"], "thinking")
        self.assertTrue(st["douglas"]["pending"])
        self.assertTrue(st["lamp"]["online"])
        self.assertEqual(set(st["settings"]["map"]), set(db.STATES))
        self.assertEqual(st["timer"], {"seconds": 60, "armed": True})
        text = json.dumps(st)
        for private in ("delete the files", "a private sentence", "another", TOKEN):
            self.assertNotIn(private, text)

    def test_the_owner_sets_it_and_the_lamp_follows_at_once(self):
        self.r.say("idle")
        code, st = ask(self.path, "POST", "/override", {"kind": "state", "state": "speaking", "minutes": 5})
        self.assertEqual((code, st["mode"], st["showing"]["state"]), (200, "manual", "speaking"))
        self.assertEqual(self.r.lamp.shows()[3], self.r.color("speaking"))
        code, st = ask(self.path, "POST", "/release", {})
        self.assertEqual((code, st["mode"]), (200, "runtime"))
        self.assertEqual(self.r.lamp.shows()[3], self.r.color("idle"))

    def test_test_and_settings(self):
        self.r.say("idle")
        code, st = ask(self.path, "POST", "/test", {"state": "error"})
        self.assertEqual((code, st["mode"], st["testing"]), (200, "test", True))
        self.assertEqual(self.r.lamp.shows()[3], self.r.color("error"))
        code, st = ask(self.path, "POST", "/settings", {"brightness": 40})
        self.assertEqual((code, st["settings"]["brightness"]), (200, 40))
        code, st = ask(self.path, "POST", "/settings", {"map": {"idle": {"color": [1, 2, 3]}}})
        self.assertEqual(st["settings"]["map"]["idle"]["color"], [1, 2, 3])
        self.assertTrue(st["settings"]["map"]["idle"]["changed"])

    def test_a_fault_inside_is_answered_and_the_door_stays_open(self):
        def broken(body):
            raise TypeError("as on 2026-12-20")
        self.r.beacon.settings.change = broken
        code, out = ask(self.path, "POST", "/settings", {"brightness": 40})
        self.assertEqual((code, out["ok"]), (500, False))
        self.assertIn("TypeError", out["message"])
        self.assertNotIn("2026-12-20", out["message"])                  # the type, never what it said
        self.assertEqual(ask(self.path, "GET", "/status")[0], 200)

    def test_what_is_not_understood_is_refused_in_words(self):
        for path, body in (("/override", {"kind": "forever"}), ("/settings", {"brightness": 900}), ("/test", {"state": "x"}),
                           ("/settings", {})):
            code, out = ask(self.path, "POST", path, body)
            self.assertEqual((code, out["ok"]), (400, False), path)
            self.assertTrue(out["message"])
        self.assertEqual(ask(self.path, "POST", "/reboot", {})[0], 404)
        self.assertEqual(ask(self.path, "GET", "/settings")[0], 404)


# ── the real program, for a second ───────────────────────────────────────

class Program(unittest.TestCase):
    """dougbeacon.py as systemd starts it, with real threads and the real
    clock, against the stand-ins: that the pieces are joined up."""

    def test_it_follows_douglas_answers_the_door_and_turns_the_lamp_off_when_stopped(self):
        lamp = FakeLamp()
        lsrv = lamp_server(lamp)
        fake = FakeAgent()
        asrv = fake.server()
        for s in (lsrv, asrv):
            self.addCleanup(s.shutdown)
            self.addCleanup(s.server_close)
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "agent"), "w") as f:
            f.write(f"DOUGLAS_AGENT_TOKEN={TOKEN}\n")
        sock = os.path.join(d, "api.sock")
        env = {"PATH": os.environ.get("PATH", ""), "DOUGBEACON_LAMP": f"127.0.0.1:{lsrv.server_port}",
               "DOUGBEACON_DOUGLAS": f"127.0.0.1:{asrv.server_port}", "DOUGBEACON_AGENT_ENV": os.path.join(d, "agent"),
               "DOUGBEACON_SOCKET": sock, "STATE_DIRECTORY": d, "DOUGBEACON_POLL_S": "0.05"}
        fake.brief["state"] = "thinking"
        p = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "dougbeacon.py")], env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(lambda: p.poll() is None and p.kill())

        def until(cond, what, seconds=8.0):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                if cond():
                    return
                time.sleep(0.05)
            self.fail(f"never: {what} (lamp shows {lamp.shows()})")

        thinking, speaking = tuple(db.DEFAULT_MAP["thinking"]["color"]), tuple(db.DEFAULT_MAP["speaking"]["color"])
        until(lambda: lamp.shows()[2:] == ("Breathe", thinking), "the lamp breathing in the colour of thinking")
        fake.brief["state"] = "speaking"
        until(lambda: lamp.shows()[3] == speaking, "the lamp following him to speaking")
        until(lambda: os.path.exists(sock), "the door")
        code, st = ask(sock, "GET", "/status")
        self.assertEqual((code, st["showing"]["state"], st["douglas"]["reach"]), (200, "speaking", "ok"))
        self.assertEqual(oct(os.stat(sock).st_mode & 0o777), "0o660")
        self.assertTrue(lamp.nl["on"])
        fake.mode = "down"                                               # Douglas stops answering
        code, st = ask(sock, "POST", "/override", {"kind": "state", "state": "idle", "minutes": 1})
        until(lambda: lamp.shows()[3] == tuple(db.DEFAULT_MAP["idle"]["color"]), "the owner's hand on the lamp")
        p.send_signal(signal.SIGTERM)
        out, _ = p.communicate(timeout=10)
        self.assertEqual(p.returncode, 0, out)
        self.assertFalse(lamp.on)                                        # off at once, not a minute later
        self.assertFalse(lamp.nl["on"])
        self.assertNotIn(TOKEN, out)
        self.assertTrue(os.path.exists(os.path.join(d, "override.json")))

    def test_it_will_not_start_without_a_lamp_or_a_token(self):
        for env, word in (({}, "no lamp"), ({"DOUGBEACON_LAMP": "127.0.0.1:9"}, "no token")):
            p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "dougbeacon.py")],
                               env=dict({"PATH": os.environ.get("PATH", "")}, **env), capture_output=True, text=True,
                               timeout=10)
            self.assertNotEqual(p.returncode, 0)
            self.assertIn(word, p.stderr)


if __name__ == "__main__":
    unittest.main()
