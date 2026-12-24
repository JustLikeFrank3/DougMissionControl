#!/usr/bin/env python3
"""walle — Mission Control's one door to WALL-E, the household's Shark robot
vacuum, the fleet's physical operations unit.

WALL-E is reached through SharkNinja's service by one program, the bridge
(shark2mqtt, upstream, pinned), which talks to a broker on this machine's
loopback. This program listens to what the bridge reports and is the only
thing that may put a command on that broker. Every command is built from a
fixed table (message(), below): three words and one room-clean message whose
only variable parts are room names from WALL-E's own list and a pass count of
1 or 2. No caller hands over a topic or a payload, and there is no code here
that would send one.

One private door: a Unix socket (/run/walle/api.sock) that only deck-api
(Mission Control) on this machine may open. deck-api says who asks in
X-WallE-Role:

  owner    the panel, the phone page, the iPhone app. State, rooms, journal,
           the switches, clean / pause / dock (his own command: it goes), and
           yes or no to a request that is waiting.
  douglas  his five tools: status, rooms, clean, pause, dock. Never a switch,
           never the journal, never a yes from the screens.

The rules are kept here, not in a screen and not in Douglas:

  * Everything is off until the owner switches it on: one switch for all of
    it, one each for clean, pause and dock, one for Douglas, and one for
    "his word" (below).
  * Douglas may ask only on one of the owner's own lines. His program, not
    the model, says which line it was and passes the owner's exact words.
  * A clean Douglas asks for goes at once only when it is the owner's word:
    the "his word" switch is on, the words are plainly a request to clean,
    and the rooms asked for are the rooms named in those words (checked here,
    against WALL-E's own room list). Anything else waits for a yes: the hold
    on APPROVE in Mission Control, or the owner's plain yes on his own line.
  * Nothing is sent on a reading that cannot be trusted: no broker, the
    bridge down, its sign-in ended, WALL-E off the network, or two robots
    where one was expected.
  * Every switch, request, refusal, yes and message sent is written to the
    journal (the last 500) and to journald, with what WALL-E reported next.

Standard library only; run with python3 -I. The broker's password comes from
systemd's LoadCredential. State lives in /var/lib/walle/state.json (0600).
"""
import json
import os
import queue
import re
import secrets
import socket
import socketserver
import struct
import sys
import threading
import time
import unicodedata
from http.server import BaseHTTPRequestHandler

VERSION = "0.1"
NAME = "WALL-E"
PREFIX = "shark2mqtt"         # the bridge's topic prefix
JOURNAL_KEEP = 500
PENDING_S = 180               # a request waits this long for its yes, like every approval
MIN_GAP_S = 5                 # between two commands, whoever asks
WORD_STARTS_PER_HOUR = 4      # cleans started on the owner's word alone; past it, they wait for a yes
REPORT_WAIT_S = 120           # how long WALL-E has to report a change after a command
MAX_BODY = 16 * 1024
MAX_ROOMS = 32                # the bridge's own limit
MAX_NAME = 64
MAX_WORDS = 400               # of the owner's words kept beside a request

ROLES = ("owner", "douglas")
SWITCHES = ("on", "clean", "pause", "dock", "douglas", "word")
# Lines that are never the owner's, whatever the caller says about them.
# Where a request Douglas passes on may have been said. A list of the lines
# that count, not of those that do not: a line this program has never heard
# of is nobody's. HIS are the owner's own screens (Mission Control on the
# panel, the phone page, the iPhone app), behind the deck's token: there his
# word and his yes count. ROOM is the puck: whoever is in the room, or a
# television, can be heard on it, so a clean asked for there is taken, read
# back and waits for a yes on a screen, and a yes said there is not one.
HIS_LINES = ("deck", "phone")
ROOM_LINES = ("voice",)
DOUGLAS_REFUSALS_PER_MIN = 20   # more than this in a minute are answered and not written down
DOUGLAS_ASKS_PER_MIN = 4        # requests of Douglas's that may be left waiting for a yes, a minute
YES_AFTER_S = 2                 # a yes sooner than this after the request was never read back to anybody
TURN_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")
STATES = ("docked", "cleaning", "paused", "returning", "idle", "error")
# Why the bridge says it cannot sign in. The first two need the owner; the
# rest pass by themselves (SharkNinja slow or limiting, the bridge waiting).
SIGNIN_ENDED = ("login_needed", "failed", "")
SIGNIN_WAITING = ("unavailable", "backoff", "rate_limited", "daily_limit")
ROBOT_ID = re.compile(r"^[A-Za-z0-9_-]{4,64}$")


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def short(robot):
    return f"…{robot[-4:]}" if robot else "?"


# ── the fixed table ──────────────────────────────────────────────────────
# Everything this program can put on the broker. `rooms` are names already
# checked against WALL-E's own list; `robot` has matched ROBOT_ID.

def message(kind, robot, rooms=(), passes=1, prefix=PREFIX):
    if kind == "clean" and rooms:
        twice = passes == 2
        return (f"{prefix}/{robot}/send_command", json.dumps({
            "command": "clean_rooms",
            "params": {"rooms": list(rooms), "clean_count": 2 if twice else 1,
                       "mode": "UltraClean" if twice else "UserRoom", "clean_type": "dry"},
        }, separators=(",", ":"), ensure_ascii=True))
    word = {"clean": "start", "pause": "pause", "dock": "return_to_base"}[kind]
    return (f"{prefix}/{robot}/command", word)


# ── the owner's word ─────────────────────────────────────────────────────
# Whether what the owner said is a request to clean exactly these rooms, and
# nothing but that. It is a list of what the sentence MAY be made of, not of
# what it may not: a polite way of asking, a word for cleaning, the rooms'
# own names, and a few small words around them. One word outside that
# ("clean up this email draft", "the kitchen is clean now", "clean the
# kitchen in an hour", "don't clean the kitchen") and it is not his word: it
# is read back and waits for a yes instead. The whole floor goes only when
# he named it ("the house", "everywhere"); a bare "clean" waits.

NUMBERS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
           "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10"}
CLEAN_WORDS = {"clean", "cleaning", "vacuum", "vacuuming", "hoover", "hoovering", "sweep", "sweeping"}
TWICE = {"twice", "matrix", "deep", "double", "thorough", "thoroughly", "passes", "times"}
# Before the word for cleaning, in this order and nothing else: a greeting
# or his name; then a way of asking that is addressed to Douglas or to
# WALL-E ("can you", "have him", "I want you to"); then "go ahead and" and
# the like. "I want to clean the kitchen", "need to vacuum the office" and
# "can the robot clean the bathroom" are about something else, and wait.
_ROBOT = r"(?:him|wall e|walle|wally|the robot)"
LEAD = re.compile(
    r"(?:(?:hey|hi|ok|okay|yes|yeah|sure|alright|so|now|please|douglas|doug) )*"
    r"(?:(?:i (?:want|need|would like)|id like) (?:you|" + _ROBOT + r") to "
    r"|(?P<ask>(?:can|could|would|will) you (?:please )?)?"
    r"(?:(?:have|tell|ask|get|send|let) " + _ROBOT + r" (?:to )?)?)"
    r"(?:(?:go ahead and|go and|go|just|please|start) )*"
    r"(?:(?:deep|double|thorough|thoroughly|matrix) )?")
# After it, around the rooms' names.
TAIL = {"up", "the", "my", "our", "and", "then", "also", "too", "as", "well", "please", "now",
        "right", "away", "for", "me", "us", "thanks", "thank", "you", "douglas", "doug",
        "whole", "entire", "floor", "floors", "2", "over"} | TWICE | CLEAN_WORDS
# The whole floor, named. Only these make a clean with no rooms his word.
WHOLE = {"house", "everywhere", "everything", "place", "apartment", "home"}
WHOLE_AROUND = {"all", "every", "of", "it", "room", "rooms"}
MAX_SAID = 24                # a request is a sentence, not a paragraph
MAX_SAID_CHARS = 200
# A yes, and what may stand beside it.
YES = re.compile(
    r"(?:(?:douglas|doug) )?"
    r"(?:(?:yes|yeah|yep|yup|ok|okay|sure|correct|affirmative|approve|approved|confirm|confirmed"
    r"|go ahead|do it|please do)(?: |$))+"
    r"(?:(?:please|douglas|doug|thanks|thank you|go ahead|do it|please do)(?: |$))*")
# What a sentence of his may be written in. Anything else in it (another
# alphabet, a picture, a sign) is something this program cannot read, and
# what it cannot read it does not take for a request or a yes.
READABLE = re.compile(r"[a-z0-9 \t\n.,!?;:'\"()\-]*")


def readable(text, most):
    """The text as this program reads it, or None if it is too long or has
    something in it this program cannot read."""
    if not isinstance(text, str) or len(text) > most:
        return None
    t = unicodedata.normalize("NFKC", text).lower()
    for a, b in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("—", "-"), ("–", "-"), ("…", ".")):
        t = t.replace(a, b)
    return t if READABLE.fullmatch(t) else None


def plain(text):
    """Lower case, no punctuation, apostrophes dropped, small numbers as digits."""
    t = unicodedata.normalize("NFKC", str(text or "")).lower().replace("’", "").replace("'", "")
    return [NUMBERS.get(w, w) for w in re.findall(r"[a-z0-9]+", t)]


def names(words, room):
    r = plain(room)
    return bool(r) and any(words[i:i + len(r)] == r for i in range(len(words) - len(r) + 1))


def rooms_in(words, all_rooms):
    """(the rooms named in these words, the words that are left). Longer
    names are looked for first, so "Living Room" is not also "Room"."""
    left, named = list(words), []
    for room in sorted(all_rooms, key=lambda r: -len(plain(r))):
        r = plain(room)
        i = 0
        while r and i <= len(left) - len(r):
            if left[i:i + len(r)] == r:
                left[i:i + len(r)] = [None]          # a gap, so two names do not join up
                if room not in named:
                    named.append(room)
            i += 1
    return named, [w for w in left if w is not None]


def his_word(text, rooms, passes, all_rooms):
    """All of what he said, as he said it: never a shortened copy."""
    t = readable(text, MAX_SAID_CHARS)
    if t is None:
        return False
    w = plain(t)
    at = next((i for i, x in enumerate(w) if x in CLEAN_WORDS), None)
    if at is None or len(w) > MAX_SAID:
        return False
    lead = LEAD.fullmatch("".join(x + " " for x in w[:at]))
    if not lead:
        return False
    if "?" in t and not lead.group("ask"):
        return False                    # "clean the kitchen?" is a question; "can you clean the kitchen?" asks for it
    named, left = rooms_in(w[at + 1:], all_rooms)
    if set(named) != set(rooms):
        return False
    if rooms:
        allowed = TAIL
    else:
        # No rooms asked for is the whole floor: only when he named it.
        allowed = TAIL | WHOLE | WHOLE_AROUND
        if not (set(left) & WHOLE or (set(left) & {"all", "every"} and set(left) & {"room", "rooms"})):
            return False
    if set(left) - allowed:
        return False
    return passes == 1 or bool(set(w) & TWICE)


def plain_yes(text):
    """A yes and nothing else: not a question, not a yes with something added."""
    t = readable(text, 60)
    if t is None or "?" in t:
        return False
    w = plain(t)
    return 0 < len(w) <= 8 and bool(YES.fullmatch(" ".join(w)))


class Refused(Exception):
    """A request this program will not carry out, with the reason in words."""

    def __init__(self, why, status=409):
        super().__init__(why)
        self.status = status


class Store:
    """Everything this service remembers, in one 0600 JSON file, written atomically."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.data = {"switches": {}, "journal": [], "word_starts": []}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                got = json.load(f)
            if isinstance(got, dict):
                self.data.update(got)

    def save(self):
        with self.lock:
            tmp = f"{self.path}.tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)


class WallE:
    def __init__(self, store, publish, now=time.time, prefix=PREFIX, robot=""):
        self.store = store
        self.publish = publish         # (topic, payload) -> True once the broker has it
        self.now = now
        self.prefix = prefix
        self.pinned = robot            # the one robot id to answer to, if the owner set it
        self.lock = threading.RLock()
        self.link = False              # are we connected to the broker
        self.bridge = {"state": "unknown", "reason": "", "at": 0.0}
        self.robots = {}               # id -> {"state", "attributes", "available", "at"}
        self.pending = None            # one request waiting for its yes
        self.last_sent = 0.0
        self.watch = None              # what was sent, until WALL-E reports a change
        self.refusals = []             # when Douglas's side was last refused, this minute
        self.asks = []                 # when Douglas's side last left a request waiting, this minute

    # ── what the bridge says ─────────────────────────────────────────────

    def on_link(self, up):
        with self.lock:
            if self.link != up:
                log(f"broker: {'connected' if up else 'lost'}")
            self.link = up

    def on_message(self, topic, payload):
        """Called for every message under the bridge's prefix. Nothing in a
        message is trusted beyond its type: it is data from the account."""
        head = self.prefix + "/"
        if not topic.startswith(head):
            return
        parts = topic[len(head):].split("/")
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError:
            return
        with self.lock:
            if parts == ["status"]:
                try:
                    got = json.loads(text)
                    got = got if isinstance(got, dict) else {}
                except ValueError:
                    got = {}
                state = got.get("state")
                state = state if state in ("online", "offline", "auth_error") else "unknown"
                reason = got.get("reason")
                reason = reason if reason in SIGNIN_ENDED + SIGNIN_WAITING else ""
                if state != self.bridge["state"]:
                    log(f"bridge: {state} {reason}".rstrip())
                self.bridge = {"state": state, "reason": reason, "at": self.now()}
                return
            if len(parts) != 2 or not ROBOT_ID.match(parts[0]):
                return
            if parts[1] not in ("state", "attributes", "available"):
                return
            if parts[0] not in self.robots and len(self.robots) >= 4:
                return
            rec = self.robots.setdefault(parts[0], {"state": {}, "attributes": {}, "available": "", "at": 0.0})
            if parts[1] == "available":
                rec["available"] = text.strip() if text.strip() in ("online", "offline") else ""
                return
            try:
                got = json.loads(text)
            except ValueError:
                return
            if not isinstance(got, dict):
                return
            before = self._state_of(rec)
            rec[parts[1]] = got
            rec["at"] = self.now()
            after = self._state_of(rec)
            if self.watch and self.watch["robot"] == parts[0] and after != before:
                self._journal("walle", "reported", result=after, after=self.watch["what"])
                self.watch = None
            self._tick()

    @staticmethod
    def _state_of(rec):
        s = rec["state"].get("state")
        return s if s in STATES else "unknown"

    def _tick(self):
        """Things that end by themselves: a request nobody answered, and a
        command WALL-E never reported on."""
        now = self.now()
        if self.pending and now >= self.pending["until"]:
            p, self.pending = self.pending, None
            self._journal("walle", "expired", rooms=p["rooms"], passes=p["passes"],
                          result="nobody said yes", id=p["id"])
        if self.watch and now >= self.watch["until"]:
            w, self.watch = self.watch, None
            self._journal("walle", "reported", result="no change", after=w["what"])

    # ── what is so ───────────────────────────────────────────────────────

    def _robot(self):
        """(id, record) of the one robot this program answers to, or (None, None)."""
        if self.pinned:
            return (self.pinned, self.robots[self.pinned]) if self.pinned in self.robots else (None, None)
        if len(self.robots) == 1:
            return next(iter(self.robots.items()))
        return None, None

    def _rooms(self, rec):
        got = (rec or {}).get("attributes", {}).get("rooms")
        if not isinstance(got, list):
            return []
        out = []
        for r in got[:MAX_ROOMS]:
            if isinstance(r, str) and r.strip() and len(r) <= MAX_NAME and r not in out:
                out.append(r)
        return out

    def _trouble(self):
        """Why nothing can be sent just now, in words, or None."""
        if not self.link:
            return "Mission Control has lost the broker"
        if self._needs_signin():
            return "the sign-in to SharkNinja has ended: the owner has to sign in again"
        if self.bridge["state"] == "auth_error":
            return "SharkNinja's sign-in is not answering: the bridge is waiting to try again"
        if self.bridge["state"] != "online":
            return "the bridge to SharkNinja is down"
        robot, rec = self._robot()
        if rec is None:
            return ("more than one robot is on the account and none is chosen"
                    if len(self.robots) > 1 and not self.pinned
                    else "the bridge has not reported WALL-E yet")
        if rec["available"] != "online" or rec["attributes"].get("cloud_online") is False:
            return "WALL-E is off the network"
        return None

    def _needs_signin(self):
        return self.bridge["state"] == "auth_error" and self.bridge["reason"] in SIGNIN_ENDED

    def switches(self):
        saved = self.store.data.get("switches", {})
        return {k: saved.get(k) is True for k in SWITCHES}

    def reading(self, role):
        with self.lock:
            self._tick()
            robot, rec = self._robot()
            attrs = (rec or {}).get("attributes", {})
            sw = self.switches()
            trouble = self._trouble()
            code = attrs.get("error_code")
            out = {
                "name": NAME,
                "state": self._state_of(rec) if rec else "unknown",
                "battery": attrs.get("battery_level") if isinstance(attrs.get("battery_level"), int) else None,
                "charging": attrs.get("is_charging") if isinstance(attrs.get("is_charging"), bool) else None,
                "docked": attrs.get("is_docked") if isinstance(attrs.get("is_docked"), bool) else None,
                "error": ({"code": code, "text": str(attrs.get("error_text") or "")[:120]}
                          if isinstance(code, int) and code != 0 else None),
                # Never "live": the bridge asks SharkNinja every few minutes.
                "age_s": int(self.now() - rec["at"]) if rec and rec["at"] else None,
                "reachable": trouble is None,
                "trouble": trouble,
                "needs_signin": self._needs_signin(),
                "rooms": self._rooms(rec),
            }
            p = self.pending
            if role == "owner":
                out.update({
                    "switches": sw,
                    "bridge": self.bridge["state"] if self.link else "no broker",
                    "robot": short(robot) if robot else None,
                    "robots_seen": len(self.robots),
                    "suction": rec["state"].get("fan_speed") if rec else None,
                    "signal": attrs.get("rssi") if isinstance(attrs.get("rssi"), int) else None,
                    "model": str(attrs.get("model_number") or "")[:32],
                    "pending": ({"id": p["id"], "rooms": p["rooms"], "passes": p["passes"],
                                 "line": p["line"], "words": p["words"], "why": p["why"],
                                 "left_s": max(0, int(p["until"] - self.now()))} if p else None),
                })
            else:
                out.update({
                    "may": {k: sw["on"] and sw["douglas"] and sw[k] for k in ("clean", "pause", "dock")},
                    "waiting": ({"id": p["id"], "rooms": p["rooms"], "passes": p["passes"],
                                 "left_s": max(0, int(p["until"] - self.now()))} if p else None),
                })
            return out

    def rooms(self):
        with self.lock:
            return self._rooms(self._robot()[1])

    def journal(self, n=100):
        with self.lock:
            return list(reversed(self.store.data.get("journal", [])[-n:]))

    def _journal(self, role, what, result="ok", **extra):
        entry = {"at": int(self.now() * 1000), "role": role, "what": what,
                 "result": str(result)[:120], **{k: v for k, v in extra.items() if v not in (None, "", [])}}
        with self.store.lock:
            kept = self.store.data.get("journal", []) + [entry]
            while len(kept) > JOURNAL_KEEP:
                # What the owner did, what was sent to WALL-E and what he
                # reported are the last to go: requests and refusals cannot
                # push more than half the journal's worth of them out.
                others = [i for i, e in enumerate(kept)
                          if e.get("role") != "owner" and "sent" not in e and e.get("what") != "reported"]
                kept.pop(others[0] if len(others) > JOURNAL_KEEP // 2 else 0)
            self.store.data["journal"] = kept
            self.store.save()
        rooms = ", ".join(extra.get("rooms") or [])
        log(f"journal: {role} {what}{' [' + rooms + ']' if rooms else ''} {entry['result']}")

    # ── the switches (the owner's alone) ─────────────────────────────────

    def set_switch(self, name, on, screen=""):
        if name not in SWITCHES or not isinstance(on, bool):
            raise Refused("no such switch", 400)
        with self.lock:
            self.store.data.setdefault("switches", {})[name] = on
            if not on and self.pending and name in ("on", "clean", "douglas"):
                p, self.pending = self.pending, None
                self._journal("walle", "withdrawn", rooms=p["rooms"], result=f"{name} switched off", id=p["id"])
            self._journal("owner", "switch", result="on" if on else "off", switch=name, screen=screen)
            return self.switches()

    # ── commands ─────────────────────────────────────────────────────────

    def _refuse(self, role, what, why, status=409, **extra):
        """Written down and refused. Douglas's side cannot fill the journal
        with refusals: past a number a minute they are still refused, in the
        same words, and no longer written down."""
        if role == "douglas":
            now = self.now()
            self.refusals = [t for t in self.refusals if now - t < 60] + [now]
            if len(self.refusals) > DOUGLAS_REFUSALS_PER_MIN:
                if len(self.refusals) == DOUGLAS_REFUSALS_PER_MIN + 1:
                    log("journal: more refusals to Douglas this minute than are written down")
                raise Refused(why, status)
        self._journal(role, what, result=f"refused: {why}", **extra)
        raise Refused(why, status)

    def may_read(self, role):
        sw = self.switches()
        if role == "douglas" and not (sw["on"] and sw["douglas"]):
            raise Refused("WALL-E is switched off for Douglas", 403)

    def _may(self, role, what, owner_line, said):
        """Who may ask for this at all. `said` is who is speaking, for the
        journal. Returns nothing; refuses in words."""
        sw = self.switches()
        if not sw["on"]:
            self._refuse(role, what, "WALL-E is switched off in Mission Control", 403, **said)
        if not sw[what]:
            self._refuse(role, what, f"{what} is switched off in Mission Control", 403, **said)
        if role == "douglas":
            if not sw["douglas"]:
                self._refuse(role, what, "WALL-E is switched off for Douglas", 403, **said)
            if owner_line is not True or said.get("line") not in HIS_LINES + ROOM_LINES:
                self._refuse(role, what, "only on one of the owner's own lines", 403, **said)

    def _ready(self, role, what, **extra):
        trouble = self._trouble()
        if trouble:
            self._refuse(role, what, trouble, 503, **extra)
        robot, rec = self._robot()
        if not ROBOT_ID.match(robot):
            self._refuse(role, what, "WALL-E's id is not one this program will use", 503, **extra)
        return robot, rec

    def _known(self, role, rooms, passes, rec):
        """The rooms as WALL-E's own list spells them, and the pass count."""
        if type(passes) is not int or passes not in (1, 2):
            self._refuse(role, "clean", "one pass or two", 400)
        if rooms is None:
            rooms = []
        if not isinstance(rooms, list) or len(rooms) > MAX_ROOMS or not all(isinstance(r, str) for r in rooms):
            self._refuse(role, "clean", "rooms are a list of names from WALL-E's room list", 400)
        have = {" ".join(plain(r)): r for r in self._rooms(rec)}
        out = []
        for r in rooms:
            real = have.get(" ".join(plain(r)))
            if real is None:
                self._refuse(role, "clean", "that room is not on WALL-E's list", 404,
                             asked=str(r)[:MAX_NAME])
            if real not in out:
                out.append(real)
        if passes == 2 and not out:
            self._refuse(role, "clean", "two passes are by room: name the rooms", 400)
        return out, passes

    def _send(self, role, what, robot, rooms=(), passes=1, **extra):
        now = self.now()
        if now - self.last_sent < MIN_GAP_S:
            self._refuse(role, what, "a command was sent a moment ago", 429, rooms=list(rooms), **extra)
        topic, payload = message(what, robot, rooms, passes, self.prefix)
        shown = {"topic": topic.replace(robot, short(robot)), "payload": payload}
        self.last_sent = now
        try:
            ok = self.publish(topic, payload)        # True: the broker has it. False: it never went. None: not known
        except Exception as e:                       # the broker went away before it went
            log(f"send: {type(e).__name__}")
            ok = False
        if ok is False:
            self._refuse(role, what, "the broker did not take the message: nothing was sent", 503,
                         rooms=list(rooms), sent=shown, **extra)
        self.watch = {"robot": robot, "what": what, "until": now + REPORT_WAIT_S}
        result = "ok" if ok is True else "sent, not confirmed: not known whether he got it"
        try:
            self._journal(role, what, rooms=list(rooms), passes=passes if what == "clean" else None,
                          result=result, sent=shown, **extra)
        except Exception as e:
            # It went, and the journal could not be written. It is still
            # said, here and to whoever asked: never lost, never an error
            # that reads as "nothing happened".
            log(f"journal NOT WRITTEN ({type(e).__name__}): {role} {what} {result} "
                f"{json.dumps(shown, ensure_ascii=True)}")
        if ok is not True:
            # It went out and the broker never said it had it. He may be
            # moving: that is said, and never called a refusal.
            raise Refused("the message went out and the broker did not confirm it: it is not known whether "
                          "WALL-E got it. Look at his status before asking again", 502)
        return {"ok": True, "started": what, "rooms": list(rooms), "passes": passes if what == "clean" else None}

    def _word_room(self):
        """Is there room this hour for one more clean on the owner's word alone?"""
        hour_ago = self.now() - 3600
        starts = [t for t in self.store.data.get("word_starts", []) if t > hour_ago]
        self.store.data["word_starts"] = starts
        return len(starts) < WORD_STARTS_PER_HOUR

    def clean(self, role, rooms=None, passes=1, line="", owner_line=False, words="", screen="", turn=""):
        with self.lock:
            self._tick()
            all_said = words if isinstance(words, str) else ""      # read whole; only the journal's copy is cut
            turn = turn if isinstance(turn, str) and TURN_ID.fullmatch(turn) else ""
            line, words = str(line or "")[:32], str(words or "")[:MAX_WORDS]
            said = {"line": line, "words": words} if role == "douglas" else {"screen": screen}
            self._may(role, "clean", owner_line, said)
            robot, rec = self._ready(role, "clean", **said)
            rooms, passes = self._known(role, rooms, passes, rec)
            state = self._state_of(rec)
            if state == "cleaning":
                self._refuse(role, "clean", "he is already cleaning", rooms=rooms, **said)
            if state == "error":
                self._refuse(role, "clean", "he reports an error: see to him first", rooms=rooms, **said)
            if role == "owner":
                return self._send(role, "clean", robot, rooms, passes, **said)
            if self.watch and self.watch["what"] == "clean":
                self._refuse(role, "clean", "a clean was sent a moment ago and he has not reported yet",
                             rooms=rooms, **said)
            if self.pending:
                self._refuse(role, "clean", "a request is already waiting for the owner's yes",
                             rooms=rooms, **said)
            why = None
            if not self.switches()["word"]:
                why = "the owner's yes is needed"
            elif line in ROOM_LINES:
                why = "it was said in the room, where anybody can be heard: the yes is given on a screen"
            elif not his_word(all_said, rooms, passes, self._rooms(rec)):
                why = "those rooms are not plainly what the owner asked for"
            elif not self._word_room():
                why = "enough cleans have gone on his word alone this hour"
            if why is None:
                self.store.data["word_starts"].append(self.now())
                return self._send(role, "clean", robot, rooms, passes, how="his word", **said)
            minute_ago = self.now() - 60
            self.asks = [t for t in self.asks if t > minute_ago]
            if len(self.asks) >= DOUGLAS_ASKS_PER_MIN:
                self._refuse(role, "clean", "too many requests in a minute: wait a little", 429, rooms=rooms, **said)
            self.asks.append(self.now())
            self.pending = {"id": secrets.token_hex(8), "rooms": rooms, "passes": passes,
                            "line": line, "words": words, "why": why, "turn": turn,
                            "at": self.now(), "until": self.now() + PENDING_S}
            self._journal(role, "asked", rooms=rooms, passes=passes, result=f"waiting: {why}",
                          id=self.pending["id"], **said)
            return {"ok": True, "waiting": True, "id": self.pending["id"], "rooms": rooms,
                    "passes": passes, "why": why, "for_s": PENDING_S}

    def _answer(self, role, pid, what="yes", **extra):
        self._tick()
        p = self.pending
        if not p or not isinstance(pid, str) or not secrets.compare_digest(p["id"], pid):
            self._refuse(role, what, "nothing is waiting under that id", 404, **extra)
        if role == "douglas" and extra.get("line") != p["line"]:
            # An answer Douglas's program passes on counts on the line the
            # request was made on, and on no other.
            self._refuse(role, what, "that was not said on the line it was asked on", 403, **extra)
        return p

    def approve(self, role, pid, line="", owner_line=False, words="", screen="", turn=""):
        """The yes. From the owner's screens; or, when "his word" is on, the
        owner's plain yes on his own line, passed on by Douglas's program:
        said in a later turn than the request, after it was read back."""
        with self.lock:
            all_said = words if isinstance(words, str) else ""
            said = ({"line": str(line or "")[:32], "words": str(words or "")[:MAX_WORDS]}
                    if role == "douglas" else {"screen": screen})
            p = self._answer(role, pid, **said)
            rooms = p["rooms"]
            self._may(role, "clean", owner_line, {**said, "rooms": rooms})
            if role == "douglas":
                if not self.switches()["word"] or said["line"] in ROOM_LINES:
                    self._refuse(role, "yes", "the yes for this one is given in Mission Control", 403,
                                 rooms=rooms, **said)
                if self.watch and self.watch["what"] == "clean":
                    self._refuse(role, "yes", "a clean was sent a moment ago and he has not reported yet",
                                 rooms=rooms, **said)
                if not (isinstance(turn, str) and TURN_ID.fullmatch(turn) and p.get("turn")
                        and not secrets.compare_digest(turn, p["turn"])) or self.now() - p["at"] < YES_AFTER_S:
                    # The words that made the request cannot also be its yes.
                    self._refuse(role, "yes", "a yes is said after the request was read back, not with it", 403,
                                 rooms=rooms, **said)
                if not plain_yes(all_said):
                    self._refuse(role, "yes", "that was not a plain yes", 403, rooms=rooms, **said)
            robot, rec = self._ready(role, "clean", rooms=rooms, **said)
            if any(r not in self._rooms(rec) for r in rooms):
                self.pending = None
                self._refuse(role, "yes", "the room list has changed: ask again", rooms=rooms, **said)
            if self._state_of(rec) in ("cleaning", "error"):
                self._refuse(role, "yes", "he is cleaning or reports an error", rooms=rooms, **said)
            self.pending = None
            return self._send(role, "clean", robot, rooms, p["passes"], how="yes", id=p["id"],
                              asked_on=p["line"], **said)

    def deny(self, role, pid, line="", owner_line=False, screen=""):
        """The no. From the owner's screens; or the owner's no on the line he
        was asked on, passed on by Douglas's program. It needs no switch: a
        no only ever takes a waiting request away."""
        with self.lock:
            said = {"line": str(line or "")[:32]} if role == "douglas" else {"screen": screen}
            p = self._answer(role, pid, "no", **said)
            if role == "douglas" and (owner_line is not True or said["line"] not in HIS_LINES + ROOM_LINES):
                self._refuse(role, "no", "not on one of the owner's own lines", 403, **said)
            self.pending = None
            self._journal(role, "no", rooms=p["rooms"], id=p["id"], **said)
            return {"ok": True}

    def _simple(self, role, what, wrong, line, owner_line, screen):
        with self.lock:
            self._tick()
            said = {"line": str(line or "")[:32]} if role == "douglas" else {"screen": screen}
            self._may(role, what, owner_line, said)
            robot, rec = self._ready(role, what, **said)
            state = self._state_of(rec)
            if state in wrong:
                self._refuse(role, what, wrong[state], **said)
            return self._send(role, what, robot, **said)

    def pause(self, role, line="", owner_line=False, screen=""):
        wrong = {s: "he is not cleaning" for s in STATES + ("unknown",) if s != "cleaning"}
        return self._simple(role, "pause", wrong, line, owner_line, screen)

    def dock(self, role, line="", owner_line=False, screen=""):
        wrong = {"docked": "he is already on his dock", "returning": "he is already on his way home"}
        return self._simple(role, "dock", wrong, line, owner_line, screen)


# ── the broker ───────────────────────────────────────────────────────────

def _varint(n):
    out = bytearray()
    while True:
        b, n = n % 128, n // 128
        out.append(b | 0x80 if n else b)
        if not n:
            return bytes(out)


def _field(b):
    return struct.pack(">H", len(b)) + b


class Broker:
    """A small MQTT 3.1.1 client: enough to hear what the bridge publishes
    (QoS 0) and to hand the broker one message and know it has it (QoS 1)."""

    KEEPALIVE_S = 30

    def __init__(self, host, port, user, password, on_message, on_link, prefix=PREFIX, timeout=10):
        self.addr, self.user, self.password = (host, port), user, password
        self.on_message, self.on_link = on_message, on_link
        self.prefix, self.timeout = prefix, timeout
        self.sock = None
        self.wlock = threading.Lock()
        self.acks = {}
        self.next_id = 0
        self.heard = 0.0
        self.stopping = False
        # What arrives is handed on by a thread of its own, so the reader is
        # always free to see an acknowledgement: on_message may wait on a
        # lock that is held by whoever is waiting for exactly that.
        self.inbox = queue.Queue(maxsize=2000)
        threading.Thread(target=self._hand_on, daemon=True).start()

    def _hand_on(self):
        while True:
            topic, payload = self.inbox.get()
            try:
                self.on_message(topic, payload)
            except Exception as e:
                log(f"message: {type(e).__name__}")

    def _packet(self, head, body):
        return bytes([head]) + _varint(len(body)) + body

    def _read(self, f, n):
        got = f.read(n)
        if got is None or len(got) != n:
            raise ConnectionError("broker closed")
        return got

    def _next(self, f):
        head = self._read(f, 1)[0]
        n, shift = 0, 0
        for _ in range(4):
            b = self._read(f, 1)[0]
            n |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                break
        else:
            raise ConnectionError("bad length")
        if n > 1024 * 1024:
            raise ConnectionError("too long")
        return head, self._read(f, n)

    def _session(self):
        sock = socket.create_connection(self.addr, timeout=self.timeout)
        try:
            f = sock.makefile("rb")
            flags = 0x02 | (0x80 if self.user else 0) | (0x40 if self.password else 0)
            body = (_field(b"MQTT") + bytes([4, flags]) + struct.pack(">H", self.KEEPALIVE_S)
                    + _field(f"walle-{secrets.token_hex(4)}".encode()))
            if self.user:
                body += _field(self.user.encode())
            if self.password:
                body += _field(self.password.encode())
            sock.sendall(self._packet(0x10, body))
            head, got = self._next(f)
            if head != 0x20 or len(got) != 2 or got[1] != 0:
                raise ConnectionError(f"broker refused the connection ({got[1] if len(got) == 2 else '?'})")
            sock.sendall(self._packet(0x82, struct.pack(">H", 1) + _field(f"{self.prefix}/#".encode()) + b"\x00"))
            head, got = self._next(f)
            if head != 0x90 or got[-1:] == b"\x80":
                raise ConnectionError("broker refused the subscription")
            sock.settimeout(None)                          # reads block; _alive() watches
            # A send that cannot go in five seconds fails; it never waits for ever.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDTIMEO, struct.pack("ll", 5, 0))
            self.sock = sock
            self.heard = time.monotonic()
            threading.Thread(target=self._alive, args=(sock,), daemon=True).start()
            self.on_link(True)
            while not self.stopping:
                head, got = self._next(f)
                self.heard = time.monotonic()
                kind = head >> 4
                if kind == 3:                              # PUBLISH
                    qos = (head >> 1) & 3
                    n = struct.unpack(">H", got[:2])[0]
                    topic, rest = got[2:2 + n].decode("utf-8", "replace"), got[2 + n:]
                    if qos:
                        with self.wlock:
                            sock.sendall(b"\x40\x02" + rest[:2])
                        rest = rest[2:]
                    try:
                        self.inbox.put_nowait((topic, rest))
                    except queue.Full:                 # the bridge says it all again at its next reading
                        log("message: dropped, too many waiting")
                elif kind == 4 and len(got) == 2:          # PUBACK
                    ev = self.acks.get(struct.unpack(">H", got)[0])
                    if ev:
                        ev.set()
        finally:
            self.sock = None
            self.on_link(False)
            for ev in list(self.acks.values()):
                ev.set()
            try:
                sock.close()
            except OSError:
                pass

    def _alive(self, sock):
        """Ping while this connection lasts; a broker that has said nothing
        for a keepalive and a half is gone, and the reader is woken to see it."""
        while self.sock is sock and not self.stopping:
            time.sleep(self.KEEPALIVE_S / 3)
            if self.sock is not sock:
                return
            try:
                if time.monotonic() - self.heard > self.KEEPALIVE_S * 1.5:
                    sock.shutdown(socket.SHUT_RDWR)
                    return
                with self.wlock:
                    sock.sendall(b"\xc0\x00")
            except OSError:
                return

    def run(self):
        wait = 1
        while not self.stopping:
            started = time.time()
            try:
                self._session()
            except (OSError, ConnectionError, struct.error) as e:
                log(f"broker: {e if isinstance(e, ConnectionError) else type(e).__name__}")
            wait = 1 if time.time() - started > 60 else min(wait * 2, 30)
            if not self.stopping:
                time.sleep(wait)

    def publish(self, topic, payload, wait=5):
        """True once the broker has acknowledged the message; False if it
        never went; None if it went and no acknowledgement came."""
        sock = self.sock
        if sock is None:
            return False
        ev = threading.Event()
        with self.wlock:
            self.next_id = self.next_id % 65535 + 1
            pid = self.next_id
            self.acks[pid] = ev
            try:
                sock.sendall(self._packet(0x32, _field(topic.encode()) + struct.pack(">H", pid)
                                          + payload.encode()))
            except OSError:
                # Not sent, or not all of it: a broker never acts on part of
                # a message. The connection is no use after that.
                self.acks.pop(pid, None)
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                return False
        got = ev.wait(wait)
        self.acks.pop(pid, None)
        return True if got and self.sock is sock else None


# ── the private door (Unix socket) ───────────────────────────────────────

def handler(app):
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

        def _json(self, status, obj):
            body = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _role(self):
            r = (self.headers.get("X-WallE-Role") or "").strip()
            return r if r in ROLES else None

        def _body(self):
            """What the caller sent, unread as yet by anything else. It is
            taken off the socket before any answer is written: a caller who is
            refused while still writing gets a broken pipe where the refusal
            should be. One too long is not read at all."""
            n = int(self.headers.get("Content-Length") or 0)
            if n < 0 or n > MAX_BODY:
                self.close_connection = True
                raise ValueError("bad length")
            return self.rfile.read(n) if n else b""

        def do_GET(self):
            role = self._role()
            if role is None:
                return self._json(403, {"error": "no role"})
            try:
                if self.path in ("/status", "/rooms"):
                    app.may_read(role)
                    return self._json(200, app.reading(role) if self.path == "/status"
                                      else {"rooms": app.rooms()})
                if self.path == "/journal" and role == "owner":
                    return self._json(200, {"journal": app.journal()})
            except Refused as e:
                return self._json(e.status, {"error": "refused", "why": str(e)})
            except Exception as e:
                log(f"door: {type(e).__name__}")
                return self._json(502, {"error": type(e).__name__})
            self._json(404, {"error": "not found"})

        def do_POST(self):
            try:
                raw = self._body()
            except ValueError:
                return self._json(400, {"error": "bad body"})
            role = self._role()
            if role is None:                   # read, never opened
                return self._json(403, {"error": "no role"})
            try:
                req = json.loads(raw or b"{}")
            except (ValueError, RecursionError):
                return self._json(400, {"error": "bad body"})
            if not isinstance(req, dict):
                req = {}
            # Who is speaking, as deck-api passes it on. The owner's side says
            # which screen; Douglas's side says which line and the words.
            who = ({"screen": str(req.get("screen") or "")[:16]} if role == "owner" else
                   {"line": req.get("line", ""), "owner_line": req.get("owner_line", False)})
            try:
                if self.path == "/clean":
                    if role == "douglas":
                        who["words"], who["turn"] = req.get("words", ""), req.get("turn", "")
                    return self._json(200, app.clean(role, req.get("rooms"), req.get("passes", 1), **who))
                if self.path == "/pause":
                    return self._json(200, app.pause(role, **who))
                if self.path == "/dock":
                    return self._json(200, app.dock(role, **who))
                if self.path == "/yes":
                    if role == "douglas":
                        who["words"], who["turn"] = req.get("words", ""), req.get("turn", "")
                    return self._json(200, app.approve(role, req.get("id"), **who))
                if self.path == "/no":
                    return self._json(200, app.deny(role, req.get("id"), **who))
                if role != "owner":
                    return self._json(403, {"error": "the owner's alone"})
                if self.path == "/switch":
                    return self._json(200, {"switches": app.set_switch(req.get("name"), req.get("on"), **who)})
            except Refused as e:
                return self._json(e.status, {"error": "refused", "why": str(e)})
            except Exception as e:
                log(f"door: {type(e).__name__}")
                return self._json(502, {"error": type(e).__name__})
            self._json(404, {"error": "not found"})
    return H


class UnixHTTPServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def get_request(self):
        req, _ = super().get_request()
        return req, ("unix", 0)


def serve(app, socket_path):
    if os.path.exists(socket_path):
        os.unlink(socket_path)
    old = os.umask(0o117)                      # 0660: this user and the group
    door = UnixHTTPServer(socket_path, handler(app))
    os.umask(old)
    log(f"walle {VERSION}: door on {socket_path}")
    door.serve_forever()


def main():
    cred_dir = os.environ.get("CREDENTIALS_DIRECTORY")
    cred = os.path.join(cred_dir, "broker") if cred_dir else os.environ.get("WALLE_BROKER_CREDENTIAL", "")
    if not cred or not os.path.exists(cred):
        raise SystemExit("walle: no broker password (systemd LoadCredential=broker:...)")
    with open(cred, encoding="utf-8") as f:
        password = f.read().strip()
    state_dir = os.environ.get("STATE_DIRECTORY", "/var/lib/walle")
    prefix = os.environ.get("WALLE_PREFIX", PREFIX)
    store = Store(os.path.join(state_dir, "state.json"))
    link = {}
    app = WallE(store, lambda t, p: link["broker"].publish(t, p), prefix=prefix,
                robot=os.environ.get("WALLE_ROBOT", "").strip())
    link["broker"] = Broker(os.environ.get("WALLE_BROKER_HOST", "127.0.0.1"),
                            int(os.environ.get("WALLE_BROKER_PORT", "1883")),
                            os.environ.get("WALLE_BROKER_USER", "walle"), password,
                            app.on_message, app.on_link, prefix=prefix)
    threading.Thread(target=link["broker"].run, daemon=True).start()

    def ticker():                              # a request nobody answers still ends
        while True:
            time.sleep(5)
            with app.lock:
                app._tick()
    threading.Thread(target=ticker, daemon=True).start()
    serve(app, os.environ.get("WALLE_SOCKET", "/run/walle/api.sock"))


if __name__ == "__main__":
    main()
