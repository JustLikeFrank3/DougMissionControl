#!/usr/bin/env python3
"""dougbeacon — the lamp that shows what Douglas is doing.

Runs ON NODE1, installed by dougbeacon/setup.sh. System python3 only. One
lamp in the room (a WLED lamp, through wled.py) is kept showing one thing:
what Douglas is doing now, in a colour and a way of moving.

Where the state comes from. Nothing is asked of Douglas himself: no tool of
his, no model and no turn is involved. douglas-agent's GET /voice is read,
the short account of the voice pipeline's own state file that every face in
the house already follows (DougVoice's light, the panel's face). It carries
a word for what he is doing, whether a meeting is being recorded, whether
something of his waits for the owner's yes, and how his workshop job stands.
There is no channel that pushes it, so it is read every POLL_S, as DougVoice
reads it. Nothing of what was said is in it, and nothing of it is kept here.

What is shown, and what outranks what (the first that holds):

    recording   a meeting is being recorded (or its recording is paused).
                Above everything, an override by hand included: the light a
                recording has is for whoever is in the room, and nothing
                puts it out.
    by hand     what the owner set from Mission Control, until its time is
                up or it is released; and the test, above that.
    error       Douglas cannot be asked: his pipeline is not running, or
                reads of his machine have failed for GRACE_S.
    completed   for a few seconds, when his job's own report says it is
                done and complete. Never on anything less.
    speaking, listening   the pipeline's word.
    thinking    the pipeline's word, or a turn being answered in the owner's
                own conversation (typed on his phone or Flight Deck), which
                the pipeline's word never shows.
                While either is so and a tool of his is in use, or was a
                moment ago (TOOL_SHOW_S), it is "delegated" instead.
    approval    something of his waits for a yes.
    delegated   his workshop job is running, or his editor has work of his.
    idle

A thing shown for a moment (completed, the test) is not put back by
remembering what was there before: when it ends, what holds then is shown,
which is what was there before only if nothing changed meanwhile.

If this stops, the lamp goes dark by itself: its own timer is restarted
every REARM_S and turns it off DEADMAN_S after the last time. The lamp does
not know that Douglas is unwell; this does, and shows it, for as long as
this runs. A dark lamp means nothing is watching.

The private door (a Unix socket, group dougbeacon-api) is for Mission
Control, which says who is asking:

    GET  /status      everything the owner's card shows
    POST /override    {"kind":"state","state":"thinking","minutes":30}
                      {"kind":"color","color":[r,g,b],"brightness":40,"motion":"steady","minutes":30}
                      {"kind":"off","minutes":120}
                      {"kind":"lamp","minutes":120}   left to its own page
    POST /release     back to following Douglas, now
    POST /test        {"state":"thinking"} one look for a few seconds, or {} for each in turn
    POST /settings    {"brightness":80}, {"quiet":{"on":true,"from":"22:00","to":"07:00","max":15}},
                      {"map":{"idle":{"color":[0,255,255],"brightness":12,"motion":"steady"}}},
                      {"reset":true}

Everything that decides anything is a plain function or a small class with
the clock passed in, so test_dougbeacon.py runs it on any machine.
"""

from __future__ import annotations

import json
import os
import re
import signal
import socketserver
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wled  # noqa: E402

VERSION = "0.1"
POLL_S = 0.5                 # how often Douglas's state is read
GRACE_S = 10.0               # reads of him have failed for this long: he cannot be asked
MISS_STEP_S = 3.0            # the most one failed read counts for, whatever the clock says
VERIFY_S = 15.0              # how often the lamp is asked whether it still shows it
INFO_S = 60.0                # and how often what the lamp is, is read again
DEADMAN_S = 60               # the lamp's own timer; 0 leaves it alone
NOTE_QUIET_S = 5.0           # one "completed" is one flash, however long it is said
TOOL_SHOW_S = 2.0            # a tool that was in use is shown this long: most are over inside one read
OWNER_LINE = "owner"         # the owner's own conversation, where DOUGBEACON_LINES names what counts
MAX_BODY = 16 * 1024
JOURNAL_KEEP = 40            # what was shown lately, in memory only

STATES = ("idle", "listening", "thinking", "speaking", "recording", "delegated", "approval", "completed", "error")
WORDS = ("idle", "listening", "thinking", "speaking", "sleeping", "error", "absent")
# The colours and the ways of moving the lamp starts with. Each can be
# changed from Mission Control; "seconds" is how long a thing shown for a
# moment stays.
#
# Six of them are the owner's scheme of 2026-12-21: ready is solid green,
# thinking a slow pulse of yellow, speaking a pulse of blue, a tool at work
# a pulse of purple, a yes that is waited for blinking amber, an error
# solid red. "A tool at work" is `delegated`: a job of his running, or work
# handed to his editor, which is what the pipeline says of tools; a tool
# called inside a turn is not told of apart from "thinking".
#
# Purple was the recording's until then. A recording must look like nothing
# else, so it is white, the one look with every colour in it.
DEFAULT_MAP = {
    "idle":      {"color": [0, 220, 30],    "brightness": 12, "motion": "steady"},
    "listening": {"color": [255, 0, 200],   "brightness": 60, "motion": "pulse"},
    "thinking":  {"color": [255, 190, 0],   "brightness": 60, "motion": "breathe"},
    "speaking":  {"color": [0, 60, 255],    "brightness": 70, "motion": "pulse"},
    "recording": {"color": [255, 255, 255], "brightness": 80, "motion": "steady"},
    "delegated": {"color": [150, 0, 255],   "brightness": 60, "motion": "pulse"},
    "approval":  {"color": [255, 100, 0],   "brightness": 60, "motion": "blink"},
    "completed": {"color": [0, 220, 60],    "brightness": 70, "motion": "steady", "seconds": 5},
    "error":     {"color": [255, 0, 0],     "brightness": 70, "motion": "steady"},
}
PAUSED_DIM = 0.45            # a paused recording keeps its colour, dimmer
FLOOR_PCT = 3.0              # nothing that is shown is dimmer than this
DEFAULT_SETTINGS = {"brightness": 100, "quiet": {"on": False, "from": "22:00", "to": "07:00", "max": 15}, "map": {}}
OVERRIDE_KINDS = ("state", "color", "off", "lamp")
OVERRIDE_MINUTES = 30
OVERRIDE_MAX_MINUTES = 24 * 60
TEST_STEP_S = 2.5
CLOCK = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
WHY = {"recording": "a meeting is being recorded", "paused": "a recording is paused",
       "absent": "his voice pipeline is not running", "silent": "Douglas did not answer",
       "error": "his pipeline reports an error", "completed": "his job finished, done and complete",
       "pending": "something of his waits for a yes", "job": "his workshop job is running",
       "editor": "his editor has work of his", "word": "his pipeline's word",
       "tool": "a tool of his is in use", "owner": "he is answering a typed question"}


def log(msg: str) -> None:
    print(f"dougbeacon: {msg}", flush=True)


# ── Douglas's state, as it is read ───────────────────────────────────────

def reading(brief) -> dict | None:
    """douglas-agent's /voice, in the one shape it is known to have. None
    for anything else: an answer that is not understood is no answer."""
    if not isinstance(brief, dict) or brief.get("state") not in WORDS:
        return None
    # The agent says "recording" only while a session is live, so that it is
    # there at all is the fact. A word for how it stands that is not known
    # here still counts as recording: a light too many is the lesser fault.
    rec = brief.get("recording")
    waiting = brief.get("waiting")
    line = brief.get("line")
    uses = brief.get("tool_uses")
    return {"word": brief["state"],
            # That a tool of his is in use, how many have been (so that one
            # which began and ended between two reads is still noticed), and
            # that the owner's own conversation is answering. An agent that
            # says none of this is read as before.
            "tool": brief.get("tool") is True,
            "tool_uses": uses if type(uses) is int and uses >= 0 else None,
            "owner": brief.get("owner_turn") is True,
            "line": line if isinstance(line, str) and re.fullmatch(r"[a-z]{1,16}", line) else "",
            "recording": ("paused" if rec.get("state") == "paused" else "recording") if isinstance(rec, dict) else "",
            "pending": brief.get("pending") is True,
            "editor": isinstance(waiting, dict) and waiting.get("what") == "editor",
            "job": brief["job"] if brief.get("job") in ("running", "done", "failed") else "",
            "completed": brief.get("completed") is True}


def arbitrate(sig: dict | None, *, reach: str, lines: frozenset = frozenset(), note: str = "",
              tooled: bool = False) -> tuple[str, str]:
    """What Douglas's own state says the lamp shows, before anything set by
    hand: (state, why). `reach` is "ok", "starting" (nothing read yet, and
    not long enough to say so) or "lost". "" for the state means nothing is
    known yet and the lamp is left as it is. `tooled` says a tool of his was
    seen in use a moment ago."""
    if reach == "starting" or (sig is None and reach == "ok"):
        return "", ""
    if reach == "lost" or sig is None:
        return "error", "silent"
    if sig["recording"]:
        return "recording", sig["recording"]
    if sig["word"] in ("absent", "error"):
        return "error", sig["word"]
    if note in STATES:
        return note, note
    quiet = bool(lines) and bool(sig["line"]) and sig["line"] not in lines
    if sig["word"] in ("speaking", "listening") and not quiet:
        return sig["word"], "word"
    # A turn in hand: on a line of the pipeline's, or in the owner's own
    # conversation. A tool counts only inside one: with no turn that this
    # lamp follows, it is some other line's.
    house = sig["word"] == "thinking" and not quiet
    owner = sig.get("owner", False) and (not lines or OWNER_LINE in lines)
    if house or owner:
        if sig.get("tool", False) or tooled:
            return "delegated", "tool"
        return "thinking", "word" if house else "owner"
    if sig["pending"]:
        return "approval", "pending"
    if sig["job"] == "running":
        return "delegated", "job"
    if sig["editor"]:
        return "delegated", "editor"
    return "idle", "word"


# ── what the owner set ───────────────────────────────────────────────────

def clean_entry(state: str, entry) -> dict | None:
    """One line of the map, checked: a colour, a brightness, a way of
    moving, and for a thing shown for a moment how long. None if it is not
    one."""
    if state not in STATES or not isinstance(entry, dict):
        return None
    look = wled.clean_look(dict({"on": True}, **{k: entry[k] for k in ("color", "brightness", "motion", "speed")
                                                 if k in entry}))
    if look is None:
        return None
    out = {k: look[k] for k in ("color", "brightness", "motion", "speed") if k in look}
    out["brightness"] = round(out["brightness"])
    if "speed" in out:
        out["speed"] = round(out["speed"])
    if state == "completed":
        secs = entry.get("seconds", DEFAULT_MAP["completed"]["seconds"])
        if not isinstance(secs, (int, float)) or isinstance(secs, bool) or not 1 <= secs <= 30:
            return None
        out["seconds"] = round(secs)
    return out


def clean_quiet(q) -> dict | None:
    if not isinstance(q, dict):
        return None
    on, a, b, most = q.get("on"), q.get("from"), q.get("to"), q.get("max")
    if not isinstance(on, bool) or not all(isinstance(x, str) and CLOCK.fullmatch(x) for x in (a, b)):
        return None
    if not isinstance(most, (int, float)) or isinstance(most, bool) or not 1 <= most <= 100:
        return None
    return {"on": on, "from": a, "to": b, "max": round(most)}


def in_quiet(quiet: dict, minutes: int) -> bool:
    """Whether a minute of the day (0..1439, the Pi's own clock) is inside
    the quiet hours. An evening-to-morning span crosses midnight."""
    if not quiet.get("on"):
        return False
    a = int(quiet["from"][:2]) * 60 + int(quiet["from"][3:])
    b = int(quiet["to"][:2]) * 60 + int(quiet["to"][3:])
    return a <= minutes < b if a < b else (minutes >= a or minutes < b) if a != b else False


class Settings:
    """Brightness, quiet hours and the map: the owner's, kept in one file.
    A file that is not understood is left where it is and the defaults are
    used; it is never repaired by guessing."""

    def __init__(self, path: str | None):
        self.path = path
        self.data = json.loads(json.dumps(DEFAULT_SETTINGS))
        if path:
            try:
                with open(path, encoding="utf-8") as f:
                    self._take(json.load(f))
            except FileNotFoundError:
                pass
            except (OSError, ValueError) as e:
                log(f"settings not read ({type(e).__name__}): the defaults are used")

    def _take(self, got) -> None:
        if not isinstance(got, dict):
            return
        b = got.get("brightness")
        if isinstance(b, (int, float)) and not isinstance(b, bool) and 5 <= b <= 100:
            self.data["brightness"] = round(b)
        q = clean_quiet(got.get("quiet"))
        if q:
            self.data["quiet"] = q
        for state, entry in (got.get("map") or {}).items() if isinstance(got.get("map"), dict) else ():
            e = clean_entry(state, entry)
            if e:
                self.data["map"][state] = e

    def entry(self, state: str) -> dict:
        return dict(DEFAULT_MAP[state], **self.data["map"].get(state, {}))

    def map(self) -> dict:
        return {s: dict(self.entry(s), changed=s in self.data["map"]) for s in STATES}

    def change(self, body: dict) -> str:
        """Apply the owner's change. "" when it was taken, else why not:
        nothing is changed unless all of it is understood."""
        new = json.loads(json.dumps(self.data))
        if body.get("reset") is True:
            new["map"] = {}
        if "brightness" in body:
            b = body["brightness"]
            if not isinstance(b, (int, float)) or isinstance(b, bool) or not 5 <= b <= 100:
                return "brightness is a number from 5 to 100"
            new["brightness"] = round(b)
        if "quiet" in body:
            q = clean_quiet(body["quiet"])
            if not q:
                return 'quiet hours are {"on": true|false, "from": "HH:MM", "to": "HH:MM", "max": 1..100}'
            new["quiet"] = q
        if "map" in body:
            if not isinstance(body["map"], dict) or not body["map"]:
                return "the map is one entry for each state changed"
            for state, entry in body["map"].items():
                # What it came with, then what the owner had changed, then
                # this change: the later one wins, part by part.
                e = clean_entry(state, {**DEFAULT_MAP.get(state, {}), **new["map"].get(state, {}),
                                        **(entry if isinstance(entry, dict) else {})})
                if not e:
                    return f"not a look for {state!r}: a colour, a brightness, a way of moving"
                new["map"][state] = e
        if not any(k in body for k in ("reset", "brightness", "quiet", "map")):
            return "nothing to change"
        self.data = new
        self.save()
        return ""

    def save(self) -> None:
        if not self.path:
            return
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=1)
        os.replace(tmp, self.path)


# ── the beacon: what is to be shown ──────────────────────────────────────

class Beacon:
    """What the lamp is to show, at any moment, and why. No lamp and no
    network in here: `heard`/`missed` are told what was read of Douglas,
    `desired` says what follows from it. The clocks are passed in."""

    def __init__(self, settings: Settings, *, grace_s: float = GRACE_S, lines: frozenset = frozenset(),
                 override_path: str | None = None, mono=time.monotonic, wall=time.time,
                 minute_of_day=None):
        self.settings = settings
        self.grace_s, self.lines = grace_s, lines
        self.mono, self.wall = mono, wall
        self.minute_of_day = minute_of_day or (lambda: (lambda t: t.tm_hour * 60 + t.tm_min)(time.localtime()))
        self.lock = threading.RLock()
        self.started = mono()
        self.sig: dict | None = None
        self.sig_at: float | None = None          # monotonic: the last good reading
        self.sig_wall: float | None = None
        self.miss = ""
        # For how long reads of him have failed, counted read by read. Not
        # the time since the last good one: when this program itself stood
        # still (the Pi hung, or was busy), that would be his silence on the
        # clock and none of his doing.
        self.silent_s = 0.0
        self.polled_at: float | None = None
        self.was_completed = False
        self.note: tuple[str, float] | None = None    # (state, until) on the monotonic clock
        self.note_at = -1e9
        self.tool_at = -1e9                           # monotonic: a tool of his was last seen in use
        self.override: dict | None = None
        self.override_path = override_path
        self.test: dict | None = None
        self._load_override()

    # what was read of Douglas ───────────────────────────────────────────

    def heard(self, brief) -> bool:
        """One answer of douglas-agent's /voice. False if it was not one."""
        r = reading(brief)
        if r is None:
            return self.missed("nonsense")
        now = self.mono()
        with self.lock:
            # One flash for one job: the agent says "completed" for a few
            # seconds, and only the moment it starts saying so counts. One
            # that comes during a recording is not kept for afterwards: a
            # green light as a recording ends would say something else.
            if (r["completed"] and not self.was_completed and now - self.note_at > NOTE_QUIET_S
                    and not r["recording"]):
                self.note = ("completed", now + self.settings.entry("completed")["seconds"])
                self.note_at = now
            self.was_completed = r["completed"]
            # A tool in use now, or one more than at the read before: one
            # that began and ended in between. Only against a read that is
            # itself fresh: after a gap, or a restart at either end, the
            # count is taken as it stands and says nothing.
            was = self.sig["tool_uses"] if self.sig and now - (self.sig_at or -1e9) <= TOOL_SHOW_S else None
            if r["tool"] or (was is not None and r["tool_uses"] is not None and r["tool_uses"] > was):
                self.tool_at = now
            self.sig, self.sig_at, self.sig_wall, self.miss = r, now, self.wall(), ""
            self.silent_s, self.polled_at = 0.0, now
        return True

    def missed(self, why: str = "silent") -> bool:
        now = self.mono()
        with self.lock:
            since = self.polled_at if self.polled_at is not None else self.started
            self.silent_s += min(MISS_STEP_S, max(0.0, now - since))
            self.polled_at = now
            self.miss = str(why)[:24]
            self.was_completed = False
        return False

    def reach(self) -> str:
        """"ok", "lost" once reads of him have failed for the grace, or
        "starting" while he has never been read and that is not yet so."""
        if self.silent_s > self.grace_s:
            return "lost"
        return "starting" if self.sig_at is None else "ok"

    # what the owner set by hand ─────────────────────────────────────────

    def _load_override(self) -> None:
        if not self.override_path:
            return
        try:
            with open(self.override_path, encoding="utf-8") as f:
                got = json.load(f)
        except (OSError, ValueError):
            return
        if isinstance(got, dict) and self._override_ok(got) == "" and got.get("until", 0) > self.wall():
            self.override = got

    def _save_override(self) -> None:
        if not self.override_path:
            return
        try:
            if self.override is None:
                try:
                    os.unlink(self.override_path)
                except FileNotFoundError:
                    pass
                return
            tmp = self.override_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.override, f)
            os.replace(tmp, self.override_path)
        except OSError as e:
            log(f"override not kept ({type(e).__name__})")

    @staticmethod
    def _override_ok(o: dict) -> str:
        kind = o.get("kind")
        if kind not in OVERRIDE_KINDS:
            return 'kind is one of "state", "color", "off", "lamp"'
        if kind == "state" and o.get("state") not in STATES:
            return "state is one of: " + ", ".join(STATES)
        if kind == "color" and wled.clean_look({"on": True, "color": o.get("color"), "brightness": o.get("brightness", 50),
                                                "motion": o.get("motion", "steady"), **({"speed": o["speed"]}
                                                                                       if "speed" in o else {})}) is None:
            return "a colour is three numbers from 0 to 255, a brightness from 1 to 100, and a way of moving"
        return ""

    def set_override(self, body: dict) -> str:
        """The owner sets the lamp by hand, for a time. "" when taken."""
        why = self._override_ok(body)
        if why:
            return why
        minutes = body.get("minutes", OVERRIDE_MINUTES)
        if not isinstance(minutes, (int, float)) or isinstance(minutes, bool) or not 1 <= minutes <= OVERRIDE_MAX_MINUTES:
            return f"minutes is a number from 1 to {OVERRIDE_MAX_MINUTES}: it always ends by itself"
        now = self.wall()
        o = {"kind": body["kind"], "set": now, "until": now + float(minutes) * 60}
        if o["kind"] == "state":
            o["state"] = body["state"]
        if o["kind"] == "color":
            o.update(color=[int(c) for c in body["color"]], brightness=round(body.get("brightness", 50)),
                     motion=body.get("motion", "steady"))
            if "speed" in body:
                o["speed"] = round(body["speed"])
        with self.lock:
            self.override, self.test = o, None
            self._save_override()
        return ""

    def release(self) -> None:
        with self.lock:
            self.override, self.test = None, None
            self._save_override()

    def start_test(self, body: dict) -> str:
        state = body.get("state")
        if state is not None and state not in STATES:
            return "state is one of: " + ", ".join(STATES)
        with self.lock:
            if self.sig and self.sig["recording"] and self.reach() == "ok":
                return "a recording is being shown, and nothing is shown over that"
            steps = [state] if state else list(STATES)
            self.test = {"steps": steps, "start": self.mono(), "step_s": 4.0 if state else TEST_STEP_S}
        return ""

    # what follows ───────────────────────────────────────────────────────

    def _look(self, state: str, *, why: str = "", capped: bool = True) -> dict:
        e = self.settings.entry(state)
        bri = float(e["brightness"]) * self.settings.data["brightness"] / 100.0
        if why == "paused":
            bri *= PAUSED_DIM
        quiet = self.settings.data["quiet"]
        if capped and in_quiet(quiet, self.minute_of_day()):
            bri = min(bri, float(quiet["max"]))
        look = {"on": True, "color": list(e["color"]), "brightness": max(FLOOR_PCT, min(100.0, bri)),
                "motion": e["motion"]}
        if "speed" in e:
            look["speed"] = e["speed"]
        return look

    def desired(self) -> dict:
        """What the lamp is to show now: {"state", "why", "mode", "look"}.
        `mode` is "runtime" (following Douglas), "manual", "test", "lamp"
        (left to its own page: nothing is sent to it) or "starting"
        (nothing known yet: the lamp is left as it is). `look` is None in
        the last two."""
        now, wall = self.mono(), self.wall()
        with self.lock:
            if self.override and self.override["until"] <= wall:
                self.override = None
                self._save_override()
            if self.note and self.note[1] <= now:
                self.note = None
            if self.test and now - self.test["start"] >= len(self.test["steps"]) * self.test["step_s"]:
                self.test = None
            reach = self.reach()
            state, why = arbitrate(self.sig, reach=reach, lines=self.lines, note=self.note[0] if self.note else "",
                                   tooled=now - self.tool_at < TOOL_SHOW_S)
            runtime = {"state": state, "why": why}
            if state == "recording":
                # Above the test and above what was set by hand. A test that
                # was running is over.
                self.test = None
                return {"state": state, "why": why, "mode": "runtime", "look": self._look(state, why=why),
                        "runtime": runtime}
            if self.test:
                step = self.test["steps"][min(len(self.test["steps"]) - 1,
                                              int((now - self.test["start"]) / self.test["step_s"]))]
                return {"state": step, "why": "test", "mode": "test", "look": self._look(step, capped=False),
                        "runtime": runtime}
            o = self.override
            if o:
                if o["kind"] == "lamp":
                    return {"state": "", "why": "lamp", "mode": "lamp", "look": None, "runtime": runtime}
                if o["kind"] == "off":
                    return {"state": "off", "why": "manual", "mode": "manual", "look": {"on": False},
                            "runtime": runtime}
                if o["kind"] == "state":
                    return {"state": o["state"], "why": "manual", "mode": "manual",
                            "look": self._look(o["state"], capped=False), "runtime": runtime}
                look = {"on": True, "color": o["color"], "brightness": float(o["brightness"]), "motion": o["motion"]}
                if "speed" in o:
                    look["speed"] = o["speed"]
                return {"state": "color", "why": "manual", "mode": "manual", "look": look, "runtime": runtime}
            if not state:
                return {"state": "", "why": "", "mode": "starting", "look": None, "runtime": runtime}
            return {"state": state, "why": why, "mode": "runtime", "look": self._look(state, why=why),
                    "runtime": runtime}

    def douglas(self) -> dict:
        """How Douglas was last read, for the card: no more than a word."""
        with self.lock:
            s = self.sig or {}
            return {"reach": self.reach(), "last_ok": self.sig_wall, "miss": self.miss,
                    "word": s.get("word", ""), "recording": s.get("recording", ""), "pending": bool(s.get("pending")),
                    "job": s.get("job", ""), "editor": bool(s.get("editor"))}


# ── the driver: the lamp kept at what is to be shown ─────────────────────

class Driver:
    """Keeps one lamp at what the beacon says. `tick` does at most what is
    due now and never raises: a lamp that is away costs one short wait and
    is tried again later, and nothing else in the house hears of it."""

    def __init__(self, beacon: Beacon, lamp, *, verify_s: float = VERIFY_S, info_s: float = INFO_S,
                 deadman_s: int = DEADMAN_S, mono=time.monotonic, wall=time.time):
        self.beacon, self.lamp = beacon, lamp
        self.verify_s, self.info_s, self.deadman_s = verify_s, info_s, int(deadman_s)
        self.mono, self.wall = mono, wall
        self.lock = threading.Lock()
        self.turn = threading.Lock()              # one request to the lamp at a time
        self.shown: dict | None = None            # what the lamp last confirmed: state, why, mode, look, since
        self.journal: list[dict] = []
        self.verified_at = -1e9
        self.info_at = -1e9
        self.armed_at: float | None = None
        self.resyncs = 0
        self.kept: dict | None = None             # the lamp's own look, while a test runs over "lamp" mode
        self.left = False                         # the lamp is left to its own page

    def _note(self, want: dict) -> None:
        entry = {"at": self.wall(), "state": want["state"], "why": want["why"], "mode": want["mode"]}
        with self.lock:
            last = self.shown
            if last and (last["state"], last["mode"], last["why"]) == (entry["state"], entry["mode"], entry["why"]):
                last["look"] = want["look"]
                return
            self.shown = dict(entry, look=want["look"], since=entry["at"])
            self.journal.insert(0, entry)
            del self.journal[JOURNAL_KEEP:]

    def tick(self) -> None:
        with self.turn:
            self._tick()

    def _tick(self) -> None:
        lamp, now = self.lamp, self.mono()
        if not lamp.ready(now):
            return
        want = self.beacon.desired()
        try:
            if want["mode"] == "starting":
                return
            if want["mode"] == "lamp":
                self._leave()
                return
            if self.left and want["mode"] == "test" and self.kept is None:
                self.kept = lamp.snapshot()       # the lamp's own look, given back after the test
            if not lamp.connected:
                lamp.connect()
                self.armed_at = None
            self.left = False
            look = want["look"]
            force = False
            if now - self.info_at >= self.info_s:
                self.info_at = now
                if lamp.look_again():             # it restarted: what it showed is gone
                    lamp.connect()
                    force, self.armed_at = True, None
                    self.resyncs += 1
            if not force and lamp.applied is not None and now - self.verified_at >= self.verify_s:
                self.verified_at = now
                state = lamp.read()
                if not lamp.shows(state):         # set by hand at its own page, or it restarted:
                    lamp.connect()                # learned again, since a restart may be a new firmware
                    force, self.armed_at = True, None
                    self.resyncs += 1
                nl = state.get("nl") if isinstance(state.get("nl"), dict) else {}
                if self.armed_at is not None and nl.get("on") is not True:
                    self.armed_at = None
            if lamp.apply(look, force=force):
                self.verified_at = now
            self._note(want)
            self._timer(look.get("on", True), now)
        except wled.WLEDError:
            self.armed_at = None                  # the lamp's health says the rest

    def _timer(self, lit: bool, now: float) -> None:
        if not self.deadman_s:
            return
        if not lit:
            if self.armed_at is not None:
                self.lamp.disarm()
                self.armed_at = None
            return
        if self.armed_at is None or now - self.armed_at >= self.deadman_s / 3:
            if self.lamp.arm(max(1, -(-self.deadman_s // 60))):
                self.armed_at = now

    def _leave(self) -> None:
        """The lamp is the owner's to set from its own page: the timer is
        stopped, a look kept for a test is given back, and nothing more is
        sent."""
        if self.left and self.kept is None:
            return
        if not self.lamp.connected:
            self.lamp.connect()
        if self.kept is not None:
            self.lamp.restore(self.kept)
            self.kept = None
        if self.armed_at is not None or not self.left:
            if self.deadman_s:
                self.lamp.disarm()
            self.armed_at = None
        self.left = True
        self.lamp.applied = None
        with self.lock:
            if not self.shown or self.shown["mode"] != "lamp":
                entry = {"at": self.wall(), "state": "", "why": "lamp", "mode": "lamp"}
                self.shown = dict(entry, look=None, since=entry["at"])
                self.journal.insert(0, entry)
                del self.journal[JOURNAL_KEEP:]

    def stop(self) -> None:
        """A clean stop: the lamp is turned off at once and its timer
        stopped, so that it never goes on showing what nobody is watching.
        A lamp left to its own page is left as it is."""
        held = self.turn.acquire(timeout=5)
        try:
            self.lamp.next_try = 0.0
            if self.left:
                return
            if not self.lamp.connected:
                self.lamp.connect()
            if self.deadman_s:
                self.lamp.disarm()
            self.lamp.off()
        except (wled.WLEDError, ValueError):
            pass
        finally:
            if held:
                self.turn.release()

    def status(self) -> dict:
        with self.lock:
            shown = dict(self.shown) if self.shown else None
            journal = list(self.journal)
        return {"showing": shown, "journal": journal, "resyncs": self.resyncs,
                "timer": {"seconds": self.deadman_s, "armed": self.armed_at is not None}}


def status(beacon: Beacon, driver: Driver) -> dict:
    want = beacon.desired()
    s = beacon.settings
    with beacon.lock:
        override = dict(beacon.override) if beacon.override else None
        test = bool(beacon.test)
    return dict(driver.status(), ok=True, version=VERSION, now=beacon.wall(), mode=want["mode"],
                wanted={"state": want["state"], "why": want["why"]}, runtime=want["runtime"],
                douglas=beacon.douglas(), lamp=driver.lamp.health(), override=override, testing=test,
                settings={"brightness": s.data["brightness"], "quiet": s.data["quiet"],
                          "quiet_now": in_quiet(s.data["quiet"], beacon.minute_of_day()), "map": s.map()},
                states=list(STATES), motions=list(wled.MOTIONS), reasons=WHY)


# ── Douglas's agent, read ────────────────────────────────────────────────

class Agent:
    """douglas-agent's GET /voice, and nothing else of his. The agent takes
    its token in the address (as the deck and DougVoice send it), so the
    address is never logged or shown; an answer that is not JSON is no
    answer."""

    def __init__(self, host: str, port: int, token: str, timeout: float = 2.0):
        if not wled.HOST.fullmatch(host):
            raise ValueError("Douglas is one host name or address")
        self._url = f"http://{host}:{int(port)}/voice?token={urllib.parse.quote(token, safe='')}"
        self.timeout = timeout
        self._open = urllib.request.build_opener(urllib.request.ProxyHandler({}), wled._NoRedirect()).open

    def voice(self):
        try:
            with self._open(self._url, timeout=self.timeout) as r:
                return json.loads(r.read(64 * 1024))
        except urllib.error.HTTPError as e:
            e.close()
            return None
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, ValueError):
            return None


# ── the private door ─────────────────────────────────────────────────────

def handler(beacon: Beacon, driver: Driver):
    class H(BaseHTTPRequestHandler):
        server_version = "-"
        sys_version = ""

        def address_string(self):
            return "unix"

        def log_message(self, fmt, *args):
            pass

        def handle_one_request(self):
            try:
                super().handle_one_request()
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

        def _json(self, code: int, obj: dict) -> None:
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _owner(self) -> bool:
            return (self.headers.get("X-DougBeacon-Role") or "").strip() == "owner"

        def _answer(self, act) -> None:
            """A fault in here is this request's alone: it is answered, in
            a word, and the lamp goes on being driven."""
            try:
                act()
            except (BrokenPipeError, ConnectionResetError):
                raise
            except Exception as e:  # noqa: BLE001
                log(f"a request failed ({type(e).__name__}) on {self.path.split('?')[0][:40]}")
                self._json(500, {"ok": False, "message": f"DougBeacon failed on that ({type(e).__name__})"})

        def do_GET(self):  # noqa: N802
            self._answer(self._get)

        def do_POST(self):  # noqa: N802
            self._answer(self._post)

        def _get(self):
            if not self._owner():
                return self._json(403, {"ok": False, "message": "no role"})
            if self.path != "/status":
                return self._json(404, {"ok": False, "message": "not found"})
            return self._json(200, status(beacon, driver))

        def _post(self):
            if not self._owner():
                return self._json(403, {"ok": False, "message": "no role"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 <= n <= MAX_BODY:
                    raise ValueError
                body = json.loads(self.rfile.read(n) or b"{}") if n else {}
                if not isinstance(body, dict):
                    raise ValueError
            except ValueError:
                return self._json(400, {"ok": False, "message": "the request is not understood"})
            if self.path == "/override":
                why = beacon.set_override(body)
                if not why:
                    log(f"set by hand: {body.get('kind')}")
            elif self.path == "/release":
                why = beacon.release() or ""
                log("released: following Douglas")
            elif self.path == "/test":
                why = beacon.start_test(body)
            elif self.path == "/settings":
                why = beacon.settings.change(body)
                if not why:
                    log("settings changed: " + ", ".join(k for k in ("brightness", "quiet", "map", "reset") if k in body))
            else:
                return self._json(404, {"ok": False, "message": "not found"})
            if why:
                return self._json(400, {"ok": False, "message": why})
            driver.tick()                     # the lamp follows the owner's hand without waiting its turn
            return self._json(200, status(beacon, driver))

    return H


class UnixHTTPServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 16


# ── the service ──────────────────────────────────────────────────────────

def load_token(path: str) -> str:
    """DOUGLAS_AGENT_TOKEN from the credential systemd hands over: a line
    KEY=value, or the token alone."""
    with open(path, encoding="utf-8") as f:
        text = f.read(4096)
    for line in text.splitlines():
        k, eq, v = line.strip().partition("=")
        if eq and k.strip() == "DOUGLAS_AGENT_TOKEN":
            return v.strip().strip('"').strip("'")
    return text.strip() if "\n" not in text.strip() and "=" not in text else ""


def host_port(value: str, port: int) -> tuple[str, int]:
    host, _, p = value.strip().partition(":")
    return host, int(p) if p else port


def main() -> None:
    env = os.environ
    lamp_at = env.get("DOUGBEACON_LAMP", "")
    if not lamp_at:
        raise SystemExit("dougbeacon: no lamp (DOUGBEACON_LAMP=<address>, set by dougbeacon/setup.sh)")
    cred_dir = env.get("CREDENTIALS_DIRECTORY")
    cred = os.path.join(cred_dir, "agent") if cred_dir else env.get("DOUGBEACON_AGENT_ENV", "")
    token = load_token(cred) if cred and os.path.exists(cred) else ""
    if not token:
        raise SystemExit("dougbeacon: no token for Douglas's agent (systemd LoadCredential=agent:...)")
    state_dir = env.get("STATE_DIRECTORY", "/var/lib/dougbeacon")
    settings = Settings(os.path.join(state_dir, "settings.json"))
    beacon = Beacon(settings, grace_s=float(env.get("DOUGBEACON_GRACE_S", GRACE_S)),
                    lines=frozenset(env.get("DOUGBEACON_LINES", "").split()),
                    override_path=os.path.join(state_dir, "override.json"))
    lamp = wled.WLED(*host_port(lamp_at, 80))
    driver = Driver(beacon, lamp, verify_s=float(env.get("DOUGBEACON_VERIFY_S", VERIFY_S)),
                    deadman_s=int(env.get("DOUGBEACON_DEADMAN_S", DEADMAN_S)))
    agent = Agent(*host_port(env.get("DOUGBEACON_DOUGLAS", "douglas:9111"), 9111), token)
    poll_s = float(env.get("DOUGBEACON_POLL_S", POLL_S))
    stop = threading.Event()

    def follow():
        while not stop.is_set():
            try:
                got = agent.voice()
                if got is None:
                    beacon.missed("silent")
                else:
                    beacon.heard(got)
            except Exception as e:  # noqa: BLE001 - a read that fails any other way is a read that failed
                beacon.missed("error")
                log(f"a read of Douglas failed ({type(e).__name__})")
            stop.wait(poll_s)

    def drive():
        was = None
        while not stop.is_set():
            driver.tick()
            online = lamp.connected and not lamp.fails
            if online != was and (online or lamp.last_error):     # not before it has been tried
                log("the lamp answers" if online else f"the lamp does not answer ({lamp.last_error})")
                was = online
            stop.wait(0.2)

    sock = env.get("DOUGBEACON_SOCKET", "/run/dougbeacon/api.sock")
    if os.path.exists(sock):
        os.unlink(sock)
    old = os.umask(0o117)                       # 0660: this user and the group
    door = UnixHTTPServer(sock, handler(beacon, driver))
    os.umask(old)
    for target in (follow, drive, door.serve_forever):
        threading.Thread(target=target, daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    log(f"{VERSION}: following Douglas every {poll_s:g} s, the lamp's timer at {driver.deadman_s} s, door at {sock}")
    stop.wait()
    time.sleep(0.3)                             # a request to the lamp that is under way finishes
    driver.stop()
    log("stopped: the lamp is off")


if __name__ == "__main__":
    main()
