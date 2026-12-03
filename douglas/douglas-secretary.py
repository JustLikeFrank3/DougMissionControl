#!/usr/bin/env python3
"""douglas-secretary: a meeting recorded, kept and written down, on Douglas.

Runs ON DOUGLAS as its own user. Stdlib only. It is not part of the voice
pipeline, and on purpose: that program holds every key Douglas has, writes
the record his memories are made from and is restarted at every update.
Hours of other people's speech are kept somewhere it cannot open.

    douglas-secretary.py serve     the service (douglas-secretary.service)
    douglas-secretary.py check     what it would run with; nothing is
                                   listened on and nothing is touched

A session is one recording. Its id is made by whoever starts it, so "start"
sent twice is one session. It is started only with `consent: true`: the
screen that asks has put it to the person that everyone present has been
told and agrees, and this service refuses a start that does not say so.
There is one at a time, the whole house over. Nothing here starts one: no
schedule, no calendar, no voice. Only the owner's door can.

Its sound arrives in pieces (16 kHz, 16-bit, mono, some twenty seconds
each), numbered from 0. A piece is taken only at the number expected and
answered with the next one, so a piece sent twice is kept once and one
sent early is asked for again in its turn. It is written through to the
disk before it is answered. A piece says where in the session it begins;
a pause, or sound that never came, is a hole in the timeline, and nothing
after a hole is moved.

Stopped, a session waits for the pieces still on their way: the device
says how many there were (`stop` with `pieces`, or `last: true` on the
last one), and they are waited for for SECRETARY_AWAIT_H, since a phone
out of reach of the house still has them; `finish` says not to wait. If
nobody said how many, it waits until none has come for SECRETARY_SETTLE_S.
Then the sound is cut at quiet places into spans of
at most SECRETARY_SPAN_S and each is asked of douglas-compute as a job,
which does it on the workstation's card or on this machine's own CPU. A
private session's spans are marked private there and never leave Douglas.
What comes back is put on the session's timeline and removed from
douglas-compute. Nothing is transcribed here, and nothing is ever sent to
a service outside the house.

Two doors, told apart by which a caller can open:

    owner.sock     the owner's screens, through douglas-agent: everything
    capture.sock   the voice pipeline: `state`, and `piece` for a session
                   recorded with the house's microphones. It can start
                   nothing, stop nothing and read nothing back

One line of JSON in, one out; a `piece` is its line with "bytes": N, then
N bytes. The journal has ids, counts, sizes and timings, and never a
title, a note or anything that was said. Beside the doors is a small file
any program on Douglas may read (SECRETARY_STATE): whether a recording is
under way, and no more than that. It is how the pipeline knows to be
silent.

What is kept, and for how long: the sound for SECRETARY_KEEP_AUDIO_D days
after its transcript is made (or dropped at once, SECRETARY_DROP_AUDIO=1),
the session for SECRETARY_KEEP_D days after it stopped, a private session
for the shorter of the two. `delete` removes a session's sound, words and
rows at once and leaves one line: the day, and that a session was deleted.
The folder is closed to every other user. It is not encrypted.

Environment (/etc/douglas/secretary.env):
  SECRETARY_DIR              sessions and their sound   (/var/lib/douglas-secretary)
  SECRETARY_RUN              where the doors are        (/run/douglas-secretary)
  SECRETARY_STATE            the file that says a recording is under way
  SECRETARY_COMPUTE          douglas-compute's door for work
                             (/run/douglas-compute/consumer.sock; empty: none)
  SECRETARY_HOUSE            1: a session may be recorded with the house's
                             microphones                              (0)
  SECRETARY_QUOTA_MB         the most sound kept at once              (4096)
  SECRETARY_PIECE_MOST_S     the longest piece taken                  (40)
  SECRETARY_QUIET_S          a recording with no piece for this long is
                             shown as interrupted                     (600)
  SECRETARY_ASK_H            after this long it is asked whether the
                             recording is still wanted                (2)
  SECRETARY_MOST_H           after this long it stops by itself       (4)
  SECRETARY_SETTLE_S         how long a stopped session's last pieces
                             are waited for when nobody said how many
                             there were                               (600)
  SECRETARY_AWAIT_H          and when the device said, and some have
                             not come                                 (24)
  SECRETARY_SPAN_S, SECRETARY_LOOK_S   the longest span, and how far back
                             from its end a quiet place is looked for (300, 30)
  SECRETARY_SPAN_TRIES       how often a span the ledger lost is handed
                             over again                               (3)
  SECRETARY_LANGUAGE         a language to tell the recogniser; empty: it
                             finds out
  SECRETARY_KEEP_AUDIO_D, SECRETARY_KEEP_D, SECRETARY_DROP_AUDIO   (7, 90, 0)
  SECRETARY_OWNERS, SECRETARY_CAPTURERS   who may open each door when it is
                             run by hand (systemd's groups say so otherwise)
"""
import importlib.util
import json
import os
import pwd
import shutil
import signal
import socket
import socketserver
import sqlite3
import struct
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def beside(name: str):
    path = os.path.join(HERE, name + ".py")
    if not os.path.isfile(path):
        sys.exit(f"douglas-secretary: {name}.py is not beside this file")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


P = beside("douglas_secretary")


def E(name: str, default: str = "") -> str:
    v = os.environ.get(name, "")
    return v if v != "" else default


DIR = E("SECRETARY_DIR", "/var/lib/douglas-secretary")
RUN = E("SECRETARY_RUN", "/run/douglas-secretary")
STATE = E("SECRETARY_STATE", os.path.join(RUN, "state.json"))
COMPUTE = os.environ.get("SECRETARY_COMPUTE", "/run/douglas-compute/consumer.sock")
OWNERS = E("SECRETARY_OWNERS", "douglas-agent douglas").split()
CAPTURERS = E("SECRETARY_CAPTURERS", "douglas-voice douglas").split()
HOUSE = E("SECRETARY_HOUSE", "0") == "1"
QUOTA = int(float(E("SECRETARY_QUOTA_MB", "4096")) * (1 << 20))
PIECE_MOST_S = float(E("SECRETARY_PIECE_MOST_S", "40"))
PIECE_MAX = int(PIECE_MOST_S * P.RATE * 2)
QUIET_S = float(E("SECRETARY_QUIET_S", "600"))
ASK_S = float(E("SECRETARY_ASK_H", "2")) * 3600
MOST_S = float(E("SECRETARY_MOST_H", "4")) * 3600
SETTLE_S = float(E("SECRETARY_SETTLE_S", "600"))
AWAIT_S = float(E("SECRETARY_AWAIT_H", "24")) * 3600
SPAN_S = min(float(E("SECRETARY_SPAN_S", "300")), 360.0)      # douglas-compute takes 12 MB: 375 s
LOOK_S = float(E("SECRETARY_LOOK_S", "30"))
SPAN_TRIES = int(E("SECRETARY_SPAN_TRIES", "3"))
LANGUAGE = E("SECRETARY_LANGUAGE")
KEEPS = {"keep_audio_d": float(E("SECRETARY_KEEP_AUDIO_D", "7")), "keep_d": float(E("SECRETARY_KEEP_D", "90")),
         "drop_audio": E("SECRETARY_DROP_AUDIO", "0") == "1"}
TEND_S = float(E("SECRETARY_TEND_S", "2"))
POLL_S = float(E("SECRETARY_POLL_S", "5"))
SWEEP_S = float(E("SECRETARY_SWEEP_S", "3600"))
AUDIO = os.path.join(DIR, "audio")


def log(msg: str) -> None:
    print(msg, flush=True)


def plain(text, most: int) -> str:
    """Something typed, as one line of at most `most` characters."""
    return " ".join("".join(c if c.isprintable() else " " for c in str(text or "")).split())[:most]


SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY, scope TEXT NOT NULL, state TEXT NOT NULL, stage TEXT NOT NULL DEFAULT '',
    why TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '', private INTEGER NOT NULL DEFAULT 0,
    consent TEXT NOT NULL, started REAL NOT NULL, stopped REAL, last REAL NOT NULL,
    next INTEGER NOT NULL DEFAULT 0, expects INTEGER, bytes INTEGER NOT NULL DEFAULT 0,
    audio_s REAL NOT NULL DEFAULT 0, ends REAL, asked INTEGER NOT NULL DEFAULT 0,
    spans INTEGER NOT NULL DEFAULT 0, spans_done INTEGER NOT NULL DEFAULT 0, holes INTEGER NOT NULL DEFAULT 0,
    lines INTEGER NOT NULL DEFAULT 0, transcribed REAL, audio_gone REAL);
CREATE TABLE IF NOT EXISTS pieces (
    session TEXT NOT NULL, n INTEGER NOT NULL, t0 REAL NOT NULL, dur REAL NOT NULL, bytes INTEGER NOT NULL,
    PRIMARY KEY (session, n));
CREATE TABLE IF NOT EXISTS events (
    k INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT NOT NULL, at REAL NOT NULL, kind TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS spans (
    session TEXT NOT NULL, k INTEGER NOT NULL, first INTEGER NOT NULL, a INTEGER NOT NULL, b INTEGER NOT NULL,
    t0 REAL NOT NULL, dur REAL NOT NULL, job TEXT NOT NULL, tries INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'new', why TEXT NOT NULL DEFAULT '', lane TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (session, k));
CREATE TABLE IF NOT EXISTS lines (
    session TEXT NOT NULL, span INTEGER NOT NULL, i INTEGER NOT NULL, t0 REAL NOT NULL, t1 REAL NOT NULL,
    text TEXT NOT NULL, words TEXT NOT NULL DEFAULT '[]', speaker TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (session, span, i));
CREATE TABLE IF NOT EXISTS gone (at REAL NOT NULL, day TEXT NOT NULL, what TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notes (
    k INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, what TEXT NOT NULL,
    session TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT '');
"""


class Ledger:
    def __init__(self, path: str):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")     # a piece answered is a piece kept
        self.db.executescript(SCHEMA)

    def x(self, sql: str, *args):
        with self.lock:
            return self.db.execute(sql, args)

    def q(self, sql: str, *args) -> list:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def one(self, sql: str, *args):
        rows = self.q(sql, *args)
        return rows[0] if rows else None

    def set(self, session: str, **fields) -> None:
        if fields:
            self.x(f"UPDATE sessions SET {', '.join(k + ' = ?' for k in fields)} WHERE id = ?",
                   *fields.values(), session)


def hours(s: float) -> str:
    h = s / 3600
    return f"{h:g} hours" if h != 1 else "an hour"


class Secretary:
    def __init__(self):
        for d in (DIR, AUDIO):
            os.makedirs(d, mode=0o700, exist_ok=True)
            os.chmod(d, 0o700)
        self.ledger = Ledger(os.path.join(DIR, "secretary.db"))
        self.cv = threading.Condition()
        self.closing = False
        self.polled, self.progress = {}, {}
        self.swept = self.told = 0.0
        self.thread = None
        self.recover()

    now = staticmethod(time.time)

    # -- small things -------------------------------------------------------

    def session(self, ident: str):
        return self.ledger.one("SELECT * FROM sessions WHERE id = ?", ident)

    def live(self):
        return self.ledger.one("SELECT * FROM sessions WHERE state IN ('recording', 'paused')")

    def used(self) -> int:
        return self.ledger.one("SELECT COALESCE(SUM(bytes), 0) AS n FROM sessions WHERE audio_gone IS NULL")["n"]

    def note(self, what: str, session: str = "", detail: str = "") -> None:
        """For the journal and for Mission Control. Never a word that was said or typed."""
        self.ledger.x("INSERT INTO notes (at, what, session, detail) VALUES (?, ?, ?, ?)",
                      self.now(), what, session, detail)
        self.ledger.x("DELETE FROM notes WHERE k <= (SELECT MAX(k) FROM notes) - 200")
        log(f"{what}{' ' + session if session else ''}{': ' + detail if detail else ''}")

    def wake(self) -> None:
        with self.cv:
            self.cv.notify_all()

    def folder(self, ident: str) -> str:
        return os.path.join(AUDIO, ident)

    def piece_path(self, ident: str, n: int) -> str:
        return os.path.join(AUDIO, ident, f"{n:06d}.pcm")

    def short(self, s: dict) -> dict:
        """A session as the screens are told of it."""
        now = self.now()
        live = s["state"] in P.LIVE
        before = not s["stage"] and s["state"] == "stopped"
        if s["stage"] == "transcribing" and s["spans"]:
            progress = self.progress.get(s["id"], round(s["spans_done"] / s["spans"], 3))
        else:
            progress = None
        return {"id": s["id"], "scope": s["scope"], "state": s["state"], "stage": s["stage"], "why": s["why"],
                "title": s["title"], "private": bool(s["private"]), "started": s["started"],
                "stopped": s["stopped"],
                "elapsed_s": round((now if live else s["stopped"] or now) - s["started"], 1),
                "recorded_s": round(s["audio_s"], 1), "pieces": s["next"], "expects": s["expects"],
                "awaited": max(0, s["expects"] - s["next"]) if before and s["expects"] is not None else None,
                "quiet_s": round(now - s["last"], 1) if live else None,
                "interrupted": s["state"] == "recording" and now - s["last"] >= QUIET_S,
                "asked": bool(s["asked"]) and live, "bytes": s["bytes"], "audio": s["audio_gone"] is None,
                "spans": s["spans"], "spans_done": s["spans_done"], "holes": s["holes"], "lines": s["lines"],
                "progress": progress, "transcribed": s["transcribed"]}

    def tell(self) -> None:
        """The file any program here may read: is a recording under way?"""
        s = self.live()
        out = {"ts": round(self.now(), 2), "recording": bool(s)}
        if s:
            out.update(state=s["state"], scope=s["scope"], id=s["id"], started=s["started"],
                       elapsed_s=round(self.now() - s["started"], 1), next=s["next"])
        try:
            os.makedirs(os.path.dirname(STATE), exist_ok=True)
            fd = os.open(STATE + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
            with os.fdopen(fd, "w") as f:
                json.dump(out, f)
            os.chmod(STATE + ".new", 0o644)
            os.replace(STATE + ".new", STATE)
        except OSError:
            pass
        self.told = self.now()

    # -- starting again -----------------------------------------------------

    def recover(self) -> None:
        """After a restart. Sessions and their pieces are rows and files, so
        there is little to do: a piece half written is removed (it was never
        answered, so it will be sent again), and a session that was being
        cut into spans is cut again from the beginning."""
        halves = 0
        for root, _dirs, files in os.walk(AUDIO):
            for name in files:
                if name.endswith(".part"):
                    os.unlink(os.path.join(root, name))
                    halves += 1
        for s in self.ledger.q("SELECT id FROM sessions WHERE stage = 'preparing'"):
            self.ledger.x("DELETE FROM spans WHERE session = ?", s["id"])
            self.ledger.set(s["id"], stage="", spans=0)
        if halves:
            log(f"{halves} half-written piece{'' if halves == 1 else 's'} removed")

    # -- the doors ----------------------------------------------------------

    OWNER = ("overview", "session", "transcript", "start", "piece", "pause", "resume", "bookmark", "stop",
             "finish", "cancel", "delete", "title", "private", "again")
    CAPTURE = ("state", "piece")

    def call(self, a, door: str, body: bytes = b"") -> dict:
        if not isinstance(a, dict):
            return {"ok": False, "text": "One line of JSON, with an op."}
        op = str(a.get("op") or "")
        if op not in (self.OWNER if door == "owner" else self.CAPTURE):
            return {"ok": False, "text": f"There is no {op or 'such'} at this door."}
        if op == "piece":
            return self.op_piece(a, body, door)
        return getattr(self, "op_" + op)(a)

    def known(self, a: dict):
        """(the session asked about, None) or (None, the refusal)."""
        s = self.session(str(a.get("id") or ""))
        if s is None:
            return None, {"ok": False, "why": "unknown", "text": "There is no such session."}
        return s, None

    def op_start(self, a: dict) -> dict:
        ident, scope = str(a.get("id") or ""), str(a.get("scope") or "phone")
        if not P.SESSION_ID.match(ident):
            return {"ok": False, "why": "id", "text": "A session needs an id: 6 to 40 letters, digits and dashes."}
        if scope not in P.SCOPES:
            return {"ok": False, "why": "scope", "text": "A session is recorded by the phone or by the house."}
        with self.ledger.lock:
            old = self.session(ident)
            if old is not None:                    # asked twice is asked once
                return {"ok": True, "again": True, "session": self.short(old)}
            if a.get("consent") is not True:
                return {"ok": False, "why": "consent",
                        "text": "A recording is started only once everyone present has been told and agrees."}
            if scope == "house" and not HOUSE:
                return {"ok": False, "why": "house",
                        "text": "Recording with the house's microphones is not switched on."}
            live = self.live()
            if live is not None:
                return {"ok": False, "why": "busy", "text": "A recording is already under way.",
                        "session": self.short(live)}
            if self.used() >= QUOTA:
                return {"ok": False, "why": "no room", "text": "There is no room for more sound: delete a session."}
            now = self.now()
            consent = {"confirmed": True, "by": plain(a.get("by"), 20), "at": round(now, 2)}
            self.ledger.x("INSERT INTO sessions (id, scope, state, title, private, consent, started, last) "
                          "VALUES (?, ?, 'recording', ?, ?, ?, ?, ?)", ident, scope, plain(a.get("title"), 80),
                          int(bool(a.get("private"))), json.dumps(consent), now, now)
            os.makedirs(self.folder(ident), mode=0o700, exist_ok=True)
            s = self.session(ident)
        self.note("started", ident, f"{scope}{', private' if s['private'] else ''}")
        self.tell()
        return {"ok": True, "session": self.short(s)}

    def op_piece(self, a: dict, body: bytes, door: str) -> dict:
        s, no = self.known(a)
        if no:
            return no
        if (door == "capture") != (s["scope"] == "house"):
            return {"ok": False, "why": "door", "text": "That session's sound does not come by this door."}
        n = a.get("n")
        if not isinstance(n, int) or isinstance(n, bool) or n < 0:
            return {"ok": False, "why": "number", "text": "A piece has a number, from 0."}
        with self.ledger.lock:
            s = self.session(s["id"])
            if s is None:
                return {"ok": False, "why": "unknown", "text": "There is no such session."}
            if n < s["next"]:                      # it is here already
                return {"ok": True, "again": True, "next": s["next"]}
            if s["stage"]:
                return {"ok": False, "why": "over", "next": s["next"],
                        "text": "That session's sound has been closed and is being written down."}
            if n > s["next"]:
                return {"ok": False, "why": "out of order", "next": s["next"],
                        "text": f"Piece {s['next']} is the one wanted."}
            fault = P.piece_fault(len(body), PIECE_MOST_S)
            if fault:
                return {"ok": False, "why": fault, "next": s["next"],
                        "text": f"A piece is 16-bit sound of at most {PIECE_MOST_S:g} seconds."}
            if self.used() + len(body) > QUOTA:
                return {"ok": False, "why": "no room", "next": s["next"],
                        "text": "There is no room for more sound: delete a session."}
            now = self.now()
            end = (now if s["state"] in P.LIVE else s["stopped"]) - s["started"]
            t0 = P.place(s["ends"], a.get("t0"), end)
            dur = P.seconds(len(body))
            path = self.piece_path(s["id"], n)
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            fd = os.open(path + ".part", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(body)
                f.flush()
                os.fsync(f.fileno())
            os.replace(path + ".part", path)
            self.ledger.x("INSERT OR REPLACE INTO pieces (session, n, t0, dur, bytes) VALUES (?, ?, ?, ?, ?)",
                          s["id"], n, t0, dur, len(body))
            self.ledger.set(s["id"], next=n + 1, bytes=s["bytes"] + len(body), audio_s=s["audio_s"] + dur,
                            ends=t0 + dur, last=now)
            if a.get("last") is True and s["state"] == "stopped":
                self.ledger.set(s["id"], expects=n + 1)                # the sender says this is the end of it
                s = dict(s, expects=n + 1)
        if s["expects"] is not None and n + 1 >= s["expects"]:
            self.wake()                            # the last of it: no need to wait
        return {"ok": True, "next": n + 1, "at": round(t0, 2)}

    def mark(self, a: dict, kind: str, state_from: str, state_to: str) -> dict:
        s, no = self.known(a)
        if no:
            return no
        with self.ledger.lock:
            s = self.session(s["id"])
            if s["state"] == state_to:
                return {"ok": True, "again": True, "session": self.short(s)}
            if s["state"] != state_from:
                return {"ok": False, "why": "state", "text": f"That session is {s['state']}.",
                        "session": self.short(s)}
            now = self.now()
            at = P.point(a.get("at"), now - s["started"])
            self.ledger.x("INSERT INTO events (session, at, kind) VALUES (?, ?, ?)", s["id"], at, kind)
            self.ledger.set(s["id"], state=state_to, last=now)
            s = self.session(s["id"])
        self.note(kind + "d" if kind.endswith("e") else kind, s["id"])
        self.tell()
        return {"ok": True, "session": self.short(s)}

    def op_pause(self, a: dict) -> dict:
        return self.mark(a, "pause", "recording", "paused")

    def op_resume(self, a: dict) -> dict:
        return self.mark(a, "resume", "paused", "recording")

    def op_bookmark(self, a: dict) -> dict:
        s, no = self.known(a)
        if no:
            return no
        if s["state"] not in P.LIVE:
            return {"ok": False, "why": "state", "text": "A place is marked while the recording is under way."}
        if self.ledger.one("SELECT COUNT(*) AS n FROM events WHERE session = ? AND kind = 'bookmark'",
                           s["id"])["n"] >= 200:
            return {"ok": False, "why": "many", "text": "That session has 200 places marked already."}
        at = P.point(a.get("at"), self.now() - s["started"])
        self.ledger.x("INSERT INTO events (session, at, kind, note) VALUES (?, ?, 'bookmark', ?)",
                      s["id"], at, plain(a.get("note"), 80))
        self.note("marked", s["id"])
        return {"ok": True, "at": at}

    def halt(self, s: dict, expects=None, why: str = "") -> dict:
        now = self.now()
        with self.ledger.lock:
            self.ledger.x("INSERT INTO events (session, at, kind) VALUES (?, ?, 'stop')",
                          s["id"], round(now - s["started"], 2))
            self.ledger.set(s["id"], state="stopped", stopped=now, last=now, why=why,
                            expects=max(expects, s["next"]) if expects is not None else None)
            s = self.session(s["id"])
        self.note("stopped", s["id"], f"{s['next']} pieces, {s['audio_s']:.0f} s of sound"
                  + (f"; {why}" if why else ""))
        self.tell()
        self.wake()
        return s

    def op_stop(self, a: dict) -> dict:
        """The recording is over. `pieces`: how many the device made, so
        that the ones still on their way are waited for and no longer."""
        s, no = self.known(a)
        if no:
            return no
        n = a.get("pieces")
        n = n if isinstance(n, int) and not isinstance(n, bool) and n >= 0 else None
        with self.ledger.lock:
            s = self.session(s["id"])
            if s["state"] in P.LIVE:
                return {"ok": True, "session": self.short(self.halt(s, n))}
            if n is not None and not s["stage"] and s["expects"] is None:
                self.ledger.set(s["id"], expects=max(n, s["next"]))
                self.wake()
            return {"ok": True, "again": True, "session": self.short(self.session(s["id"]))}

    def op_finish(self, a: dict) -> dict:
        """Write down what is here: whatever has not come is not waited for."""
        s, no = self.known(a)
        if no:
            return no
        with self.ledger.lock:
            s = self.session(s["id"])
            if s["stage"]:
                return {"ok": True, "again": True, "session": self.short(s)}
            if s["state"] in P.LIVE:
                s = self.halt(s, s["next"])
            else:
                self.ledger.set(s["id"], expects=s["next"])
                self.wake()
            return {"ok": True, "session": self.short(self.session(s["id"]))}

    def erase(self, s: dict, what: str) -> None:
        """A session gone: its sound, its words, its rows. One line stays:
        the day, and what became of it."""
        ident = s["id"]
        with self.ledger.lock:
            for table in ("pieces", "events", "spans", "lines"):
                self.ledger.x(f"DELETE FROM {table} WHERE session = ?", ident)
            self.ledger.x("DELETE FROM sessions WHERE id = ?", ident)
            self.ledger.x("DELETE FROM notes WHERE session = ?", ident)
            self.ledger.x("INSERT INTO gone (at, day, what) VALUES (?, ?, ?)", self.now(),
                          time.strftime("%Y-%m-%d", time.localtime(s["started"])), what)
            self.ledger.x("DELETE FROM gone WHERE rowid <= (SELECT MAX(rowid) FROM gone) - 500")
        shutil.rmtree(self.folder(ident), ignore_errors=True)
        self.progress.pop(ident, None)
        self.polled.pop(ident, None)
        if s["stage"]:                             # what douglas-compute holds of it goes too
            self.compute({"op": "forget", "group": "sec." + ident}, timeout=5)
        self.note(what)                            # which one is not said: it is gone
        self.tell()

    def op_cancel(self, a: dict) -> dict:
        """A recording thrown away before anything was made of it."""
        s, no = self.known(a)
        if no:
            return no
        if s["stage"]:
            return {"ok": False, "why": "state", "text": "That session has been written down: delete it instead."}
        self.erase(s, "cancelled")
        return {"ok": True, "gone": True}

    def op_delete(self, a: dict) -> dict:
        s, no = self.known(a)
        if no:
            return no
        self.erase(s, "deleted")
        return {"ok": True, "gone": True}

    def op_title(self, a: dict) -> dict:
        s, no = self.known(a)
        if no:
            return no
        self.ledger.set(s["id"], title=plain(a.get("title"), 80))
        return {"ok": True, "session": self.short(self.session(s["id"]))}

    def op_private(self, a: dict) -> dict:
        """Private: its sound is never sent off Douglas, nothing is proposed
        from it, and it is kept the shorter time. What was sent to the
        workstation before it was marked has been sent."""
        s, no = self.known(a)
        if no:
            return no
        if not isinstance(a.get("on"), bool):
            return {"ok": False, "text": "Private is on or off."}
        with self.ledger.lock:
            self.ledger.set(s["id"], private=int(a["on"]))
            sent = self.ledger.one("SELECT COUNT(*) AS n FROM spans WHERE session = ? AND state != 'new'",
                                   s["id"])["n"]
        out = {"ok": True, "session": self.short(self.session(s["id"]))}
        if a["on"] and not s["private"] and sent:
            out["text"] = "Marked private. Its sound had already been handed over to be written down."
        return out

    def op_again(self, a: dict) -> dict:
        """The parts that could not be written down, tried once more."""
        s, no = self.known(a)
        if no:
            return no
        if s["stage"] not in ("ready", "failed") or not s["holes"]:
            return {"ok": False, "why": "state", "text": "Nothing of that session is waiting to be tried again."}
        if s["audio_gone"] is not None:
            return {"ok": False, "why": "no sound", "text": "Its sound is no longer kept."}
        for sp in self.ledger.q("SELECT job FROM spans WHERE session = ? AND state = 'failed'", s["id"]):
            self.compute({"op": "forget", "id": sp["job"]}, timeout=5)     # an old try may still be in the ledger
        with self.ledger.lock:
            self.ledger.x("UPDATE spans SET state = 'new', tries = 0, why = '' WHERE session = ? "
                          "AND state = 'failed'", s["id"])
            self.ledger.set(s["id"], stage="transcribing", why="", holes=0, transcribed=None)
        self.note("trying again", s["id"], f"{s['holes']} parts")
        self.wake()
        return {"ok": True, "session": self.short(self.session(s["id"]))}

    def op_state(self, a: dict) -> dict:
        """For the pipeline: is there a session it should be feeding?"""
        s = self.live()
        if s is None:
            return {"ok": True, "recording": False}
        return {"ok": True, "recording": True, "state": s["state"], "scope": s["scope"], "id": s["id"],
                "next": s["next"], "elapsed_s": round(self.now() - s["started"], 1)}

    # -- what the owner is shown --------------------------------------------

    def op_overview(self, a: dict) -> dict:
        live = self.live()
        rows = self.ledger.q("SELECT * FROM sessions ORDER BY started DESC LIMIT 30")
        used = self.used()
        out = {"ok": True, "now": round(self.now(), 2),
               "current": self.short(live) if live else None,
               "sessions": [self.short(s) for s in rows],
               "kept": self.ledger.one("SELECT COUNT(*) AS n FROM sessions")["n"],
               "working": [s["id"] for s in rows if s["stage"] in ("preparing", "transcribing")
                           or (s["state"] == "stopped" and not s["stage"])],
               "disk": {"used": used, "quota": QUOTA, "full": used >= QUOTA * 0.9},
               "keeps": dict(KEEPS), "house": HOUSE, "compute": bool(COMPUTE),
               "limits": {"ask_s": ASK_S, "most_s": MOST_S, "quiet_s": QUIET_S, "piece_most_s": PIECE_MOST_S},
               "gone": self.ledger.q("SELECT at, day, what FROM gone ORDER BY rowid DESC LIMIT 5"),
               "events": self.ledger.q("SELECT at, what, session, detail FROM notes ORDER BY k DESC LIMIT 8")}
        out["text"] = self.said(out)
        return out

    @staticmethod
    def said(o: dict) -> str:
        c = o["current"]
        if c:
            mins = int(c["elapsed_s"] // 60)
            head = (f"{'Paused' if c['state'] == 'paused' else 'Recording'}, "
                    f"{mins} minute{'' if mins == 1 else 's'} in.")
            if c["interrupted"]:
                head += " No sound has arrived for some time."
        else:
            head = "Nothing is being recorded."
        n, w = o["kept"], len([i for i in o["working"] if not c or i != c["id"]])
        tail = f" {n} session{'' if n == 1 else 's'} kept" + (f", {w} being written down." if w else ".")
        return head + (tail if n else "")

    def op_session(self, a: dict) -> dict:
        s, no = self.known(a)
        if no:
            return no
        pieces = self.ledger.q("SELECT n, t0, dur, bytes FROM pieces WHERE session = ? ORDER BY n", s["id"])
        events = self.ledger.q("SELECT at, kind, note FROM events WHERE session = ? ORDER BY at, k", s["id"])
        end = (self.now() if s["state"] in P.LIVE else s["stopped"]) - s["started"]
        gaps = P.gaps(pieces, events, end)
        return {"ok": True, "session": self.short(s), "consent": json.loads(s["consent"]),
                "timeline": P.timeline(pieces, events, end),
                "gaps": len(gaps), "gaps_s": round(sum(g["len"] for g in gaps), 1),
                "parts": [{"k": sp["k"], "t0": round(sp["t0"], 2), "len": round(sp["dur"], 2), "state": sp["state"],
                           "why": sp["why"], "lane": sp["lane"]}
                          for sp in self.ledger.q("SELECT * FROM spans WHERE session = ? ORDER BY k", s["id"])]}

    def op_transcript(self, a: dict) -> dict:
        """What was said, with its times. `from` and `limit` page through
        it; `words: true` gives each word its own times as well."""
        s, no = self.known(a)
        if no:
            return no
        try:
            start, limit = max(0, int(a.get("from", 0))), min(1000, max(1, int(a.get("limit", 300))))
        except (TypeError, ValueError):
            start, limit = 0, 300
        rows = self.ledger.q("SELECT l.t0, l.t1, l.text, l.words, l.speaker, p.lane FROM lines l "
                             "JOIN spans p ON p.session = l.session AND p.k = l.span WHERE l.session = ? "
                             "ORDER BY l.t0, l.span, l.i LIMIT ? OFFSET ?", s["id"], limit, start)
        lines = []
        for n, r in enumerate(rows, start):
            line = {"n": n, "t0": r["t0"], "t1": r["t1"], "at": P.stamp(r["t0"]), "text": r["text"],
                    "speaker": r["speaker"], "lane": r["lane"]}
            if a.get("words") is True:
                line["words"] = json.loads(r["words"])
            lines.append(line)
        return {"ok": True, "session": self.short(s), "from": start, "lines": lines, "total": s["lines"],
                "more": start + len(lines) < s["lines"],
                "missing": [{"t0": round(sp["t0"], 2), "len": round(sp["dur"], 2), "why": sp["why"]}
                            for sp in self.ledger.q("SELECT t0, dur, why FROM spans WHERE session = ? "
                                                    "AND state = 'failed' ORDER BY k", s["id"])]}

    # -- writing it down ----------------------------------------------------

    def read(self, ident: str, first: int, a: int, b: int) -> bytes:
        """Samples a to b of the stretch of sound that begins at a piece."""
        out, at = [], 0
        for p in self.ledger.q("SELECT n, bytes FROM pieces WHERE session = ? AND n >= ? ORDER BY n", ident, first):
            n = p["bytes"] // 2
            if at >= b:
                break
            if at + n > a:
                lo, hi = max(a, at) - at, min(b, at + n) - at
                with open(self.piece_path(ident, p["n"]), "rb") as f:
                    f.seek(lo * 2)
                    out.append(f.read((hi - lo) * 2))
            at += n
        return b"".join(out)

    def begin(self, s: dict) -> None:
        """All of a stopped session's sound is here: cut it into spans. From
        here on no piece is taken for it."""
        ident = s["id"]
        with self.ledger.lock:
            s = self.session(ident)
            if s is None or s["stage"] or s["state"] != "stopped":
                return
            self.ledger.set(ident, stage="preparing")
            pieces = self.ledger.q("SELECT n, t0, dur, bytes FROM pieces WHERE session = ? ORDER BY n", ident)
        rows = []
        for run in P.runs(pieces):
            def quiet(lo, hi, first=run["first"]):
                return lo + P.quietest(self.read(ident, first, lo, hi))
            for a, b in P.spans(run["samples"], SPAN_S, LOOK_S, quiet):
                rows.append((ident, len(rows), run["first"], a, b, run["t0"] + a / P.RATE, (b - a) / P.RATE,
                             f"sec.{ident}.{len(rows)}"))
        with self.ledger.lock:
            if self.session(ident) is None:        # deleted meanwhile
                return
            for row in rows:
                self.ledger.x("INSERT OR REPLACE INTO spans (session, k, first, a, b, t0, dur, job) "
                              "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", *row)
            if rows:
                self.ledger.set(ident, stage="transcribing", spans=len(rows), spans_done=0)
            else:
                self.ledger.set(ident, stage="ready", why="nothing was recorded", transcribed=self.now())
        self.note("closed", ident, f"{len(pieces)} pieces in {len(rows)} part{'' if len(rows) == 1 else 's'}")

    def compute(self, msg: dict, body: bytes = b"", timeout: float = 30.0):
        """One question to douglas-compute, or None if it is not to be had."""
        if not COMPUTE:
            return None
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(timeout)
        try:
            s.connect(COMPUTE)
            if body:
                msg = dict(msg, bytes=len(body))
            s.sendall(json.dumps(msg).encode() + b"\n" + body)
            line = s.makefile("rb").readline()
            return json.loads(line) if line else None
        except (OSError, ValueError):
            return None
        finally:
            s.close()

    def waits(self, ident: str, why: str) -> None:
        if (self.session(ident) or {}).get("why") != why:
            self.ledger.set(ident, why=why)

    def fail(self, ident: str, k: int, why: str) -> None:
        self.ledger.x("UPDATE spans SET state = 'failed', why = ? WHERE session = ? AND k = ?", why[:80], ident, k)

    def transcribe(self, s: dict) -> None:
        """One pass over a session that is being written down: hand over
        the spans not yet handed over, ask after the ones that were, keep
        what has come back."""
        ident, group = s["id"], "sec." + s["id"]
        if not COMPUTE or not os.path.exists(COMPUTE):
            return self.waits(ident, "douglas-compute is not installed")
        params = {"language": LANGUAGE} if LANGUAGE else {}
        for sp in self.ledger.q("SELECT * FROM spans WHERE session = ? AND state = 'new' ORDER BY k LIMIT 4", ident):
            if s["audio_gone"] is not None:
                self.fail(ident, sp["k"], "its sound is no longer kept")
                continue
            if sp["tries"]:                        # an earlier try may still be in the ledger under this id
                self.compute({"op": "forget", "id": sp["job"]})
            r = self.compute({"op": "submit", "id": sp["job"], "group": group, "kind": "transcribe",
                              "priority": "background", "private": bool(s["private"]), "params": params},
                             P.wav(self.read(ident, sp["first"], sp["a"], sp["b"])))
            if r is None:
                return self.waits(ident, "douglas-compute did not answer")
            if r.get("ok"):
                self.ledger.x("UPDATE spans SET state = 'asked', tries = tries + 1, why = '' WHERE session = ? "
                              "AND k = ?", ident, sp["k"])
            elif r.get("why") == "no room":
                self.waits(ident, "waiting for room in the queue")
                break
            else:
                self.fail(ident, sp["k"], str(r.get("why") or "refused"))
        now = self.now()
        asked = self.ledger.q("SELECT * FROM spans WHERE session = ? AND state = 'asked' ORDER BY k", ident)
        if asked and now - self.polled.get(ident, 0) >= POLL_S:
            self.polled[ident] = now
            st = self.compute({"op": "status", "group": group})
            if st is None:
                return self.waits(ident, "douglas-compute did not answer")
            jobs = {j["id"]: j for j in st.get("jobs") or []} if st.get("ok") else {}
            part = 0.0
            for sp in asked:
                j = jobs.get(sp["job"])
                if j is None:                      # the ledger no longer has it: handed over again, a few times
                    if sp["tries"] >= SPAN_TRIES:
                        self.fail(ident, sp["k"], "lost")
                    else:
                        self.ledger.x("UPDATE spans SET state = 'new' WHERE session = ? AND k = ?", ident, sp["k"])
                elif j["state"] == "done":
                    res = self.compute({"op": "result", "id": sp["job"]})
                    if res and res.get("ok") and res.get("complete"):
                        self.keep(ident, sp, res.get("segments") or [])
                        self.compute({"op": "forget", "id": sp["job"]})
                elif j["state"] in ("failed", "cancelled"):
                    self.fail(ident, sp["k"], str(j.get("why") or j["state"]))
                    self.compute({"op": "forget", "id": sp["job"]})
                else:
                    part += (j.get("progress") or 0) * sp["dur"]
            tot = self.ledger.one("SELECT COALESCE(SUM(dur), 0) AS d, COALESCE(SUM(CASE WHEN state = 'done' "
                                  "THEN dur ELSE 0 END), 0) AS done FROM spans WHERE session = ?", ident)
            self.progress[ident] = round(min(1.0, (tot["done"] + part) / tot["d"]), 3) if tot["d"] else None
            self.waits(ident, "")
        left = self.ledger.one("SELECT COUNT(*) AS n FROM spans WHERE session = ? AND state IN ('new', 'asked')",
                               ident)["n"]
        if not left:
            self.written(ident)

    def keep(self, ident: str, sp: dict, segments: list) -> None:
        """A span's words, put on the session's timeline."""
        lanes = sorted({str(seg.get("lane") or "") for seg in segments} - {""})
        with self.ledger.lock:
            if self.session(ident) is None:
                return
            self.ledger.x("DELETE FROM lines WHERE session = ? AND span = ?", ident, sp["k"])
            i = 0
            for seg in segments:
                line = P.lifted(seg, sp["t0"])
                if not line["text"]:
                    continue
                self.ledger.x("INSERT INTO lines (session, span, i, t0, t1, text, words) VALUES (?, ?, ?, ?, ?, ?, ?)",
                              ident, sp["k"], i, line["t0"], line["t1"], line["text"], json.dumps(line["words"]))
                i += 1
            self.ledger.x("UPDATE spans SET state = 'done', lane = ?, why = '' WHERE session = ? AND k = ?",
                          "+".join(lanes), ident, sp["k"])
            self.ledger.set(ident,
                            spans_done=self.ledger.one("SELECT COUNT(*) AS n FROM spans WHERE session = ? "
                                                       "AND state = 'done'", ident)["n"],
                            lines=self.ledger.one("SELECT COUNT(*) AS n FROM lines WHERE session = ?", ident)["n"])

    def written(self, ident: str) -> None:
        """Every span is over, one way or the other."""
        with self.ledger.lock:
            s = self.session(ident)
            if s is None or s["stage"] != "transcribing":
                return
            holes = self.ledger.one("SELECT COUNT(*) AS n FROM spans WHERE session = ? AND state = 'failed'",
                                    ident)["n"]
            none = holes and holes == s["spans"]
            why = "" if not holes else ("none of it could be written down" if none else
                                        f"{holes} of its {s['spans']} parts could not be written down")
            self.ledger.set(ident, stage="failed" if none else "ready", holes=holes, why=why, transcribed=self.now())
            s = self.session(ident)
        self.progress.pop(ident, None)
        self.polled.pop(ident, None)
        self.note("written down", ident, f"{s['lines']} lines from {s['spans']} parts"
                  + (f", {holes} not done" if holes else ""))

    # -- keeping house ------------------------------------------------------

    def sweep(self) -> None:
        """What has had its time goes: the sound first, then the session."""
        now = self.now()
        for s in self.ledger.q("SELECT * FROM sessions WHERE state = 'stopped'"):
            what = P.due(s, now, KEEPS)
            if what == "all":
                self.erase(s, "kept its time")
            elif what == "audio":
                shutil.rmtree(self.folder(s["id"]), ignore_errors=True)
                self.ledger.set(s["id"], audio_gone=now)
                self.note("sound removed", s["id"], f"{s['bytes']} bytes")
        self.swept = now

    def step(self) -> None:
        now = self.now()
        live = self.live()
        if live is not None:
            age = now - live["started"]
            if MOST_S > 0 and age >= MOST_S:
                self.halt(live, None, f"stopped by itself after {hours(MOST_S)}")
            elif ASK_S > 0 and age >= ASK_S and not live["asked"]:
                self.ledger.set(live["id"], asked=1)
                self.note("still wanted?", live["id"], f"{hours(ASK_S)} in")
        for s in self.ledger.q("SELECT * FROM sessions WHERE state = 'stopped' AND stage = ''"):
            if P.settled(s, now, SETTLE_S, AWAIT_S):
                self.begin(s)
        for s in self.ledger.q("SELECT * FROM sessions WHERE stage = 'transcribing'"):
            self.transcribe(s)
        if now - self.swept >= SWEEP_S:
            self.sweep()
        if now - self.told >= 5:
            self.tell()

    def tend(self) -> None:
        while True:
            with self.cv:
                if self.closing:
                    return
            try:
                self.step()
            except Exception as e:                 # noqa: BLE001 - one bad pass, not the service
                log(f"keeping house tripped: {type(e).__name__}: {e}")
            with self.cv:
                if self.closing:
                    return
                self.cv.wait(TEND_S)

    def start(self) -> None:
        self.tell()
        self.thread = threading.Thread(target=self.tend, daemon=True)
        self.thread.start()

    def close(self) -> None:
        with self.cv:
            self.closing = True
            self.cv.notify_all()
        if self.thread is not None:
            self.thread.join(timeout=10)


# ── the doors ────────────────────────────────────────────────────────────

class Door(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        try:
            _pid, uid, _gid = struct.unpack("3i", self.request.getsockopt(
                socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))
            if self.server.may is not None and uid not in self.server.may:
                reply = {"ok": False, "text": "douglas-secretary does not answer that caller."}
            else:
                asked = json.loads(self.rfile.readline(65537) or b"null")
                body = b""
                if isinstance(asked, dict) and asked.get("op") == "piece":
                    n = asked.get("bytes")
                    if isinstance(n, int) and 0 < n <= PIECE_MAX:
                        body = self.rfile.read(n)
                        if len(body) != n:
                            raise EOFError("the piece stopped short")
                    elif isinstance(n, int) and n > PIECE_MAX:
                        left = n if n <= 4 * PIECE_MAX else 0          # let the sender finish, if it is not absurd
                        while left > 0:
                            got = self.rfile.read(min(left, 65536))
                            if not got:
                                break
                            left -= len(got)
                        body = b"\0" * (PIECE_MAX + 2)                 # refused there, as too long
                reply = self.server.secretary.call(asked, self.server.role, body)
        except Exception as e:                     # noqa: BLE001 - one bad question, not the service
            log(f"a question tripped it: {type(e).__name__}")
            reply = {"ok": False, "text": f"douglas-secretary tripped over that ({type(e).__name__})."}
        try:
            self.wfile.write(json.dumps(reply).encode() + b"\n")
        except OSError:
            pass


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True


def uids(users: list) -> set:
    out = {0, os.getuid()}
    for user in users:
        try:
            out.add(pwd.getpwnam(user).pw_uid)
        except KeyError:
            pass
    return out


def serve() -> None:
    os.umask(0o077)
    secretary = Secretary()
    servers = []
    names = (os.environ.get("LISTEN_FDNAMES") or "").split(":")
    if os.environ.get("LISTEN_PID") == str(os.getpid()) and int(os.environ.get("LISTEN_FDS") or 0) >= 1:
        for n, name in enumerate(names):           # systemd made the doors, and their groups say who may open them
            if name in ("owner", "capture"):
                srv = Server(os.path.join(RUN, name + ".sock"), Door, bind_and_activate=False)
                srv.socket.close()
                srv.socket = socket.socket(fileno=3 + n)
                srv.role, srv.secretary, srv.may = name, secretary, None
                servers.append(srv)
    else:                                          # run by hand: the doors are made here
        os.makedirs(RUN, exist_ok=True)
        for name, users in (("owner", OWNERS), ("capture", CAPTURERS)):
            path = os.path.join(RUN, name + ".sock")
            try:
                os.unlink(path)
            except OSError:
                pass
            srv = Server(path, Door)
            os.chmod(path, 0o660)
            srv.role, srv.secretary, srv.may = name, secretary, uids(users)
            servers.append(srv)
    if not servers:
        sys.exit("douglas-secretary: no door to answer at")
    secretary.start()
    kept = secretary.ledger.one("SELECT COUNT(*) AS n FROM sessions")["n"]
    live = secretary.live()
    log(f"sessions are in {DIR}: {kept} kept, {'one under way' if live else 'none under way'}; "
        f"written down by: {'douglas-compute' if COMPUTE else 'nothing'}; "
        f"doors: {', '.join(s.role for s in servers)}")
    for srv in servers[1:]:
        threading.Thread(target=srv.serve_forever, daemon=True).start()

    def stop(*_):                                  # systemd's stop
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    try:
        servers[0].serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        secretary.close()


def check() -> None:
    """What it would run with."""
    print(json.dumps({"dir": DIR, "run": RUN, "state": STATE, "compute": COMPUTE,
                      "compute_there": bool(COMPUTE) and os.path.exists(COMPUTE), "house": HOUSE,
                      "quota_bytes": QUOTA, "span_s": SPAN_S, "keeps": KEEPS,
                      "ask_s": ASK_S, "most_s": MOST_S, "quiet_s": QUIET_S, "settle_s": SETTLE_S, "await_s": AWAIT_S},
                     indent=2))


if __name__ == "__main__":
    if sys.argv[1:] == ["serve"]:
        serve()
    elif sys.argv[1:] == ["check"]:
        check()
    else:
        sys.exit("usage: douglas-secretary.py serve | check")
