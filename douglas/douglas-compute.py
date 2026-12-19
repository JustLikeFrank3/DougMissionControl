#!/usr/bin/env python3
"""douglas-compute: work that wants a graphics card, kept track of on Douglas.

Runs ON DOUGLAS as its own user. Stdlib only. The workstation's card is
reached through douglas-gpu (gpu/douglas-gpu.py), which keeps nothing: what
has been asked for, what has come back and what is to be tried again are
all here, in one ledger, so that the workstation can restart, change
system or be switched off without anything being lost but time.

    douglas-compute.py serve     the service (douglas-compute.service)
    douglas-compute.py check     what it would run with, and whether the
                                 engine here starts; nothing is listened on

What a job is. A caller hands over an input (a few minutes of sound, say)
under an id of its own choosing, a kind (transcribe), and a rank:

    interactive   someone is waiting. It goes to the card if the card will
                  have it this moment, and is done on this machine's CPU
                  otherwise. It is never kept waiting for the card.
    background    it waits for the card while the card is busy with our own
                  work, and for COMPUTE_WAIT_S while the card is away or
                  given over to something else; after that it is done here.

A job marked private never leaves this machine, whatever its rank.

The same id again is the same job: nothing is done twice. The input is kept
in a folder only this service can read until the job is over, and removed
then. What comes back is kept piece by piece as it arrives, so an attempt
that ends early (the workstation restarting into its other system, the card
given up to a game) is picked up from the end of its last piece and not
from the beginning. A job is tried on the card COMPUTE_GPU_TRIES times and
here COMPUTE_CPU_TRIES times; being told to wait is not a try.

Finding the workstation. It has two names on the tailnet, one for each
system, and one card. Every machine `tailscale status` lists as online is
asked, at /hello, who it is; a worker answers with proof that it holds the
token, made from a number sent with the question, so the token is never
shown to anything that has not proved itself. A worker is known by its
machine (the card's own id), so both names are one worker, and a change of
system is seen as that and noted.

Two doors, told apart by which a caller can open:

    consumer.sock   whoever has work: submit, status, result, wait, cancel,
                    forget, capabilities. A submit is one line of JSON with
                    "bytes": N, then N bytes
    owner.sock      Mission Control, through douglas-agent: overview, jobs,
                    cancel, forget, card (use the card or not), lane (the
                    worker's own switch, for the system it is in), look. No words: what
                    was said in a recording is not to be had at this door

One line of JSON in, one out. The journal has ids, kinds, sizes and
timings, and never what was said.

Environment (/etc/douglas/compute.env):
  COMPUTE_DIR                the ledger and the inputs   (/var/lib/douglas-compute)
  COMPUTE_GPU_TOKEN          the worker's token; several, with spaces, if
                             each system was given its own
  COMPUTE_WORKERS            addresses to ask besides those found
  COMPUTE_TAILSCALE          the tailscale program; `none` not to look
  COMPUTE_GPU_PORT           (9113)
  COMPUTE_WAIT_S             how long background work waits for a card that
                             is not to be had                      (180)
  COMPUTE_GPU_TRIES, COMPUTE_CPU_TRIES                             (3, 2)
  COMPUTE_CPU                0: no engine here
  COMPUTE_CPU_PYTHON, _MODEL, _COMPUTE, _THREADS, _MODEL_DIR, _BACKEND,
  COMPUTE_CPU_IDLE_S         the engine here: the same program the card runs
  COMPUTE_KEEP_H             a finished job is forgotten after this    (72)
  COMPUTE_SPOOL_MB           the most input kept at once             (2048)
  COMPUTE_YIELD              0: background work does not stand aside while
                             someone is talking to Douglas
"""
import hashlib
import importlib.util
import json
import os
import pwd
import secrets
import shutil
import signal
import socket
import socketserver
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))


def beside(name: str, *more: str):
    """A module kept beside this file (or, in a checkout, where it lives)."""
    for d in (HERE,) + more:
        path = os.path.join(d, name + ".py")
        if os.path.isfile(path):
            spec = importlib.util.spec_from_file_location(name, path)
            mod = importlib.util.module_from_spec(spec)
            sys.modules[name] = mod
            spec.loader.exec_module(mod)
            return mod
    sys.exit(f"douglas-compute: {name}.py is not beside this file")


P = beside("douglas_compute")
ENG = beside("douglas_engine", os.path.join(HERE, "..", "gpu"))


def E(name: str, default: str = "") -> str:
    v = os.environ.get(name, "")
    return v if v != "" else default


DIR = E("COMPUTE_DIR", "/var/lib/douglas-compute")
RUN = E("COMPUTE_RUN", "/run/douglas-compute")
CONSUMERS = E("COMPUTE_CONSUMERS", "douglas-voice douglas").split()
OWNERS = E("COMPUTE_OWNERS", "douglas-agent douglas").split()
TOKENS = E("COMPUTE_GPU_TOKEN").split()
STATIC = [u.rstrip("/") for u in E("COMPUTE_WORKERS").replace(",", " ").split()]
TAILSCALE = E("COMPUTE_TAILSCALE", "tailscale")
GPU_PORT = int(E("COMPUTE_GPU_PORT", "9113"))
GPU_KINDS = tuple(E("COMPUTE_GPU_KINDS", "transcribe").split())
WAIT_S = float(E("COMPUTE_WAIT_S", "180"))
GIVE_UP_S = float(E("COMPUTE_GIVE_UP_S", "3600"))
GPU_TRIES, CPU_TRIES = int(E("COMPUTE_GPU_TRIES", "3")), int(E("COMPUTE_CPU_TRIES", "2"))
RETRY_S = float(E("COMPUTE_RETRY_S", "5"))
PROBE_S = float(E("COMPUTE_PROBE_S", "20"))
POLL_S = float(E("COMPUTE_POLL_S", "5"))
LOOK_S = float(E("COMPUTE_LOOK_S", "30"))          # between looks while no worker answers
LOOK_IDLE_S = float(E("COMPUTE_LOOK_IDLE_S", "300"))   # and while one does
STREAM_S = float(E("COMPUTE_STREAM_S", "30"))      # a worker that says nothing for this long has gone
MAX_HOLD_S = float(E("COMPUTE_MAX_HOLD_S", "120"))
MAX_BYTES = 12_000_000                             # what the worker takes: five minutes of 16 kHz speech
SPOOL_MAX = int(float(E("COMPUTE_SPOOL_MB", "2048")) * (1 << 20))
MOST_JOBS = int(E("COMPUTE_MOST_JOBS", "5000"))
KEEP_S = float(E("COMPUTE_KEEP_H", "72")) * 3600
VOICE_STATE = E("COMPUTE_VOICE_STATE", "/run/douglas/voice.json")
YIELD = E("COMPUTE_YIELD", "1") != "0"
YIELD_MOST = float(E("COMPUTE_YIELD_MOST_S", "120"))
CPU_ON = E("COMPUTE_CPU", "1") != "0"
CPU_IDLE_S = float(E("COMPUTE_CPU_IDLE_S", "300"))


def log(msg: str) -> None:
    print("douglas-compute: " + msg, flush=True)


def cpu_argv() -> list:
    """The engine here: the program the card runs, told to use the CPU."""
    program = E("COMPUTE_CPU_ENGINE")
    if not program:
        for d in (os.path.join(HERE, "engines"), os.path.join(HERE, "..", "gpu", "engines")):
            if os.path.isfile(os.path.join(d, "transcribe.py")):
                program = os.path.join(d, "transcribe.py")
                break
    argv = [E("COMPUTE_CPU_PYTHON", sys.executable), program or "transcribe.py",
            "--backend", E("COMPUTE_CPU_BACKEND", "faster-whisper"),
            "--model", E("COMPUTE_CPU_MODEL", "large-v3-turbo"), "--device", "cpu",
            "--threads", E("COMPUTE_CPU_THREADS", "8")]
    if E("COMPUTE_CPU_COMPUTE"):
        argv += ["--compute-type", E("COMPUTE_CPU_COMPUTE")]
    if E("COMPUTE_CPU_MODEL_DIR"):
        argv += ["--model-dir", E("COMPUTE_CPU_MODEL_DIR")]
    return argv + E("COMPUTE_CPU_ARGS").split()


def tailnet() -> list:
    """Where a worker would be on each machine the tailnet lists as online
    and running Windows or Linux. Nothing is asked of them here."""
    if TAILSCALE in ("", "none"):
        return []
    try:
        out = subprocess.run(TAILSCALE.split() + ["status", "--json"], capture_output=True, timeout=8)
        return [P.url_for(p["addr"], GPU_PORT) for p in P.peers(json.loads(out.stdout or b"null"))]
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


# ── the ledger ───────────────────────────────────────────────────────────

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, grp TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL, priority TEXT NOT NULL,
    local_only INTEGER NOT NULL DEFAULT 0, params TEXT NOT NULL DEFAULT '{}', consumer TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL, lane TEXT NOT NULL DEFAULT '', worker TEXT NOT NULL DEFAULT '', os TEXT NOT NULL DEFAULT '',
    gpu_tries INTEGER NOT NULL DEFAULT 0, cpu_tries INTEGER NOT NULL DEFAULT 0, handbacks INTEGER NOT NULL DEFAULT 0,
    bytes INTEGER NOT NULL DEFAULT 0, sha256 TEXT NOT NULL DEFAULT '', audio_s REAL, done_s REAL NOT NULL DEFAULT 0,
    segments INTEGER NOT NULL DEFAULT 0, submitted REAL NOT NULL, started REAL, finished REAL,
    not_before REAL NOT NULL DEFAULT 0, waiting TEXT NOT NULL DEFAULT '', why TEXT NOT NULL DEFAULT '',
    fallback TEXT NOT NULL DEFAULT '', speed REAL, model TEXT NOT NULL DEFAULT '', device TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS jobs_state ON jobs(state);
CREATE INDEX IF NOT EXISTS jobs_grp ON jobs(grp);
CREATE TABLE IF NOT EXISTS segments (
    job TEXT NOT NULL, n INTEGER NOT NULL, t0 REAL, t1 REAL, body TEXT NOT NULL, lane TEXT NOT NULL,
    PRIMARY KEY (job, n));
CREATE TABLE IF NOT EXISTS workers (machine TEXT PRIMARY KEY, row TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, what TEXT NOT NULL,
    job TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


DETAIL = ("took_s", "work_s", "load_s", "infer_s", "steps")


def detail_of(given) -> dict:
    """The numbers a worker sends with a finished job, and only numbers."""
    if isinstance(given, str):
        try:
            given = json.loads(given)
        except ValueError:
            given = {}
    given = given if isinstance(given, dict) else {}
    return {k: given[k] for k in DETAIL
            if isinstance(given.get(k), (int, float)) and not isinstance(given[k], bool) and 0 <= given[k] < 1e9}


class Ledger:
    def __init__(self, path: str):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        # How a finished job was done, in the worker's own numbers (steps,
        # seconds): no words. Added to a ledger that was made before it; a
        # program older than this never names the column and is not troubled.
        if "detail" not in [r[1] for r in self.db.execute("PRAGMA table_info(jobs)")]:
            self.db.execute("ALTER TABLE jobs ADD COLUMN detail TEXT NOT NULL DEFAULT '{}'")

    def x(self, sql: str, *args):
        with self.lock:
            return self.db.execute(sql, args)

    def q(self, sql: str, *args) -> list:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def one(self, sql: str, *args):
        rows = self.q(sql, *args)
        return rows[0] if rows else None

    def set(self, job: str, **fields) -> None:
        if fields:
            self.x(f"UPDATE jobs SET {', '.join(k + ' = ?' for k in fields)} WHERE id = ?", *fields.values(), job)


# ── the service ──────────────────────────────────────────────────────────

class Compute:
    def __init__(self):
        os.makedirs(DIR, mode=0o700, exist_ok=True)
        self.spool = os.path.join(DIR, "spool")
        os.makedirs(self.spool, mode=0o700, exist_ok=True)
        self.ledger = Ledger(os.path.join(DIR, "compute.db"))
        self.now = time.time
        self.reg = P.Registry()
        self.card = P.CardView(self.now())
        self.health = None                         # the worker's last /health, and when
        self.health_at = 0.0
        self.unproven = {}                         # address -> why its answer was not believed
        self.deaf = {}                             # address -> when it last did not answer
        self.live = {}                             # job id -> the attempt under way
        self.cv = threading.Condition()            # wakes the scheduler
        self.ended = threading.Condition()         # told when a job reaches its end
        self.poke = threading.Event()              # wakes the watch
        self.voice = (0.0, False)
        self.held_at = 0.0
        self.looked_at = 0.0
        self.swept_at = 0.0
        self.started = self.now()
        self.tmp = tempfile.mkdtemp(prefix="douglas-compute-")
        self.cpu = None
        if CPU_ON:
            env = {k: v for k, v in os.environ.items() if k != "COMPUTE_GPU_TOKEN"}
            env.update({"TMPDIR": self.tmp, "TEMP": self.tmp, "TMP": self.tmp})
            self.cpu = ENG.Engine("transcribe", cpu_argv(), kinds=("transcribe",), idle_s=CPU_IDLE_S, env=env,
                                  log=log)
        self.cfg = {"cpu_kinds": self.cpu.kinds if self.cpu else (), "gpu_kinds": GPU_KINDS,
                    "gpu_tries": GPU_TRIES, "cpu_tries": CPU_TRIES, "wait_s": WAIT_S, "give_up_s": GIVE_UP_S,
                    "retry_s": RETRY_S, "probe_s": PROBE_S,
                    "card_on": self.setting("card", "on") == "on"}
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.recover()

    # -- small things -------------------------------------------------------

    def setting(self, key: str, default: str = "") -> str:
        row = self.ledger.one("SELECT value FROM settings WHERE key = ?", key)
        return row["value"] if row else default

    def note(self, what: str, job: str = "", detail: str = "") -> None:
        """Into the history, and the journal. Never words: what, which, why."""
        self.ledger.x("INSERT INTO events (at, what, job, detail) VALUES (?, ?, ?, ?)", self.now(), what, job,
                      detail[:200])
        log(f"{what}" + (f" {job}" if job else "") + (f": {detail}" if detail else ""))

    def job(self, ident: str):
        return self.ledger.one("SELECT * FROM jobs WHERE id = ?", ident)

    def path(self, ident: str) -> str:
        return os.path.join(self.spool, ident + ".in")

    def drop_input(self, ident: str) -> None:
        try:
            os.remove(self.path(ident))
        except OSError:
            pass

    def wake(self) -> None:
        with self.cv:
            self.cv.notify_all()

    def talking(self) -> bool:
        """Is someone talking to Douglas right now? From the voice
        pipeline's own state file, at most once a second. Not known is no."""
        now = self.now()
        if not YIELD:
            return False
        if now - self.voice[0] >= 1:
            busy = False
            try:
                with open(VOICE_STATE, encoding="utf-8") as f:
                    v = json.loads(f.read(8192))
                busy = v.get("state") in ("listening", "thinking", "speaking") and now - float(v.get("ts") or 0) < 30
            except (OSError, ValueError, TypeError):
                pass
            self.voice = (now, busy)
        return self.voice[1]

    def public(self, j: dict) -> dict:
        """A job as it is told to a caller. No words."""
        live = self.live.get(j["id"]) or {}
        return {"id": j["id"], "group": j["grp"], "kind": j["kind"], "priority": j["priority"],
                "private": bool(j["local_only"]), "state": j["state"], "lane": j["lane"], "os": j["os"],
                "waiting": j["waiting"] if j["state"] == "queued" else "", "held": live.get("held", ""),
                "why": j["why"], "fallback": j["fallback"],
                "tries": {"gpu": j["gpu_tries"], "cpu": j["cpu_tries"], "handed_back": j["handbacks"]},
                "bytes": j["bytes"], "audio_s": j["audio_s"], "done_s": round(j["done_s"], 2),
                "progress": P.progress(j), "segments": j["segments"], "submitted": j["submitted"],
                "started": j["started"], "finished": j["finished"], "speed": j["speed"], "model": j["model"],
                "device": j["device"], "language": j["language"], "detail": detail_of(j.get("detail"))}

    # -- starting again -----------------------------------------------------

    def recover(self) -> None:
        """What was under way when this last stopped goes on from what was
        kept; an input with no job, and a job with no input, are cleared."""
        for row in self.ledger.q("SELECT machine, row FROM workers"):
            try:
                w = json.loads(row["row"])
                w.update({"present": False, "token": "", "away_since": self.now()})
                self.reg.workers[row["machine"]] = w
            except (ValueError, TypeError):
                pass
        for j in self.ledger.q("SELECT id FROM jobs WHERE state = 'running'"):
            self.ledger.set(j["id"], state="queued", not_before=0, waiting="", why="picked up after a restart")
            self.note("picked up", j["id"], "it was under way when the service stopped")
        waiting = {j["id"] for j in self.ledger.q("SELECT id FROM jobs WHERE state = 'queued'")}
        for name in os.listdir(self.spool):
            if not name.endswith(".in") or name[:-3] not in waiting:
                try:
                    os.remove(os.path.join(self.spool, name))
                except OSError:
                    pass
        for ident in waiting:
            if not os.path.isfile(self.path(ident)):
                self.finish(ident, "failed", "its input is gone")

    def finish(self, ident: str, state: str, why: str = "") -> None:
        self.ledger.set(ident, state=state, finished=self.now(), why=why, waiting="")
        self.drop_input(ident)
        self.note(state, ident, why)
        with self.ended:
            self.ended.notify_all()

    # -- the workstation ----------------------------------------------------

    def ask(self, url: str, token: str = "", data=None, timeout: float = 3.0):
        """One question to a worker. The answer as JSON, or None."""
        req = urllib.request.Request(url, data=None if data is None else json.dumps(data).encode(),
                                     method="GET" if data is None else "POST")
        if token:
            req.add_header("Authorization", "Bearer " + token)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with self.opener.open(req, timeout=timeout) as r:
                got = json.loads(r.read(1_000_000))
            return got if isinstance(got, dict) else None
        except (OSError, ValueError, urllib.error.URLError):
            return None

    def probe(self, url: str) -> bool:
        """Who is at this address? Registered if it proves the token."""
        nonce = secrets.token_hex(16)
        hello = self.ask(f"{url}/hello?nonce={nonce}", timeout=2.0)
        now = self.now()
        if hello is None:
            self.deaf[url] = now
            return False
        self.deaf.pop(url, None)
        token, why = P.prove(hello, nonce, TOKENS)
        if not token:
            if not TOKENS:
                why = "no token is set here"
            if self.unproven.get(url) != why:
                self.unproven[url] = why
                self.note("not believed", "", f"{urlparse(url).hostname}: {why}")
            return False
        self.unproven.pop(url, None)
        with self.ledger.lock:
            for what, detail in self.reg.heard(url, hello, token, now):
                self.note({"found": "worker found", "os_change": "system changed", "restart": "worker restarted",
                           "moved": "worker moved"}[what], "", detail)
            self.keep_workers()
        return True

    def keep_workers(self) -> None:
        for machine, w in self.reg.workers.items():
            row = {k: v for k, v in w.items() if k != "token"}
            self.ledger.x("INSERT INTO workers (machine, row) VALUES (?, ?) "
                          "ON CONFLICT(machine) DO UPDATE SET row = excluded.row", machine, json.dumps(row))

    def look(self) -> None:
        """Ask every address that could be the workstation who it is: those
        named by hand, those it has answered at before, and every machine on
        the tailnet that is online. One that did not answer is left alone
        for a while, unless it has been the workstation before."""
        now = self.now()
        self.looked_at = now
        sure = list(dict.fromkeys(STATIC + self.reg.known_urls()))
        maybe = [u for u in tailnet() if u not in sure and now - self.deaf.get(u, 0) > LOOK_IDLE_S]
        threads = [threading.Thread(target=self.probe, args=(u,), daemon=True) for u in sure + maybe]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=4)

    def poll(self) -> None:
        """How the worker is, and what it will take."""
        w, now = self.reg.one(), self.now()
        if w is None or not w["present"] or not w["token"]:
            return self.card.away(now)
        health = self.ask(w["url"] + "/health", w["token"]) or self.ask(w["url"] + "/health", w["token"])
        if health is not None and (health.get("boot") != w["boot"] or health.get("machine") != w["machine"]):
            self.probe(w["url"])                   # it restarted between two questions: who is it now?
            w = self.reg.one()
            health = self.ask(w["url"] + "/health", w["token"]) if w and w["present"] and w["token"] else None
        wrong = P.contract(health) if health is not None else ""
        if health is None or wrong:
            if self.reg.lost(w["machine"], now):
                self.note("worker away", "", wrong or f"{w['name'] or w['machine']} ({w['os']}) does not answer")
                self.keep_workers()
            self.card.away(now)
            return None
        w["last_seen"] = now
        self.health, self.health_at = health, now
        self.card.feed(now, True, self.ask(w["url"] + "/capabilities", w["token"]))
        return None

    def hold(self) -> None:
        """While someone is talking to Douglas, background work on the card
        is asked to stop at its next piece, so that the card is clear before
        his face needs it."""
        now = self.now()
        if now - self.held_at < 4 or not self.talking():
            return
        if any(a["lane"] == "gpu" and a["priority"] == "background" for a in list(self.live.values())):
            w = self.reg.one()
            if w and w["present"]:
                self.held_at = now
                self.ask(w["url"] + "/hold", w["token"], {"ttl_s": 10, "why": "conversation"}, timeout=2.0)

    def watch(self) -> None:
        while True:
            try:
                w, now = self.reg.one(), self.now()
                there = bool(w and w["present"])
                if now - self.looked_at >= (LOOK_IDLE_S if there else LOOK_S):
                    self.look()
                self.poll()
                self.hold()
                if self.cpu is not None and not any(a["lane"] == "cpu" for a in list(self.live.values())):
                    self.cpu.reap()
                if now - self.swept_at > 60:
                    self.keep_house()
            except Exception as e:                 # noqa: BLE001 - the watch goes on
                log(f"the watch tripped: {type(e).__name__}: {e}")
            self.wake()
            self.poke.wait(timeout=min(POLL_S, 1.0) if self.talking() else POLL_S)
            self.poke.clear()

    def keep_house(self) -> None:
        now = self.now()
        self.swept_at = now
        with self.ledger.lock:
            old = [j["id"] for j in self.ledger.q(
                "SELECT id FROM jobs WHERE state IN ('done', 'failed', 'cancelled') AND finished < ?", now - KEEP_S)]
            for ident in old:
                self.erase(ident)
            self.ledger.x("DELETE FROM events WHERE id <= (SELECT MAX(id) FROM events) - 500")
        if old:
            log(f"{len(old)} finished job{'' if len(old) == 1 else 's'} forgotten: kept for {KEEP_S / 3600:.0f} h")

    def erase(self, ident: str) -> None:
        with self.ledger.lock:
            self.ledger.x("DELETE FROM segments WHERE job = ?", ident)
            self.ledger.x("DELETE FROM jobs WHERE id = ?", ident)
        self.drop_input(ident)

    # -- deciding -----------------------------------------------------------

    def schedule(self) -> None:
        while True:
            with self.cv:
                self.cv.wait(timeout=0.5)
            try:
                self.step()
            except Exception as e:                 # noqa: BLE001 - the next look round still happens
                log(f"the scheduler tripped: {type(e).__name__}: {e}")

    def step(self) -> None:
        now = self.now()
        waiting = P.order(self.ledger.q("SELECT * FROM jobs WHERE state = 'queued'"))
        for j in waiting:
            if j["id"] in self.live or j["not_before"] > now:
                continue
            if j["priority"] == "background" and self.talking():
                self.waits(j, "hold")
                continue
            where, why = P.choose(j, self.card, now, self.cfg)
            if where == "fail":
                self.finish(j["id"], "failed", (j["why"] + "; " if j["why"] else "") + why)
            elif where == "wait":
                self.waits(j, why)
            elif where == "gpu":
                self.begin(j, "gpu", "")
            elif self.cpu_free_for(j):
                self.begin(j, "cpu", why)
            else:
                self.waits(j, "behind another job")

    def waits(self, j: dict, why: str) -> None:
        if j["waiting"] != why:
            self.ledger.set(j["id"], waiting=why)

    def cpu_free_for(self, j: dict) -> bool:
        """Is the engine here free? Work someone is waiting for puts
        background work aside: it stops at its next piece and goes back to
        waiting with what it has done."""
        mine = [a for a in list(self.live.values()) if a["lane"] == "cpu"]
        if not mine:
            return self.cpu.down() != "failed"     # left alone after failing: not asked, and not a try
        if j["priority"] == "interactive":
            for a in mine:
                if a["priority"] == "background":
                    a["aside"] = a["aside"] or "preempted"
        return False

    def begin(self, j: dict, lane: str, fallback: str) -> None:
        attempt = {"lane": lane, "priority": j["priority"], "kind": j["kind"], "cancel": "", "aside": "",
                   "held": "", "forget": False, "sock": None, "since": self.now()}
        self.live[j["id"]] = attempt
        if lane == "gpu":
            self.card.busy = "interactive" if j["priority"] == "interactive" else (self.card.busy or "background")
        self.ledger.set(j["id"], state="running", lane=lane, waiting="", fallback=fallback,
                        started=j["started"] or self.now())
        if lane == "cpu" and fallback and fallback != "private":
            self.note("done here", j["id"], f"the card: {fallback}")
        threading.Thread(target=self.attempt, args=(j["id"], lane, attempt), daemon=True).start()

    # -- one attempt --------------------------------------------------------

    def attempt(self, ident: str, lane: str, a: dict) -> None:
        j = self.job(ident)
        try:
            with open(self.path(ident), "rb") as f:
                data = f.read()
            offset = 0.0
            if j["kind"] in P.RESUMABLE and j["done_s"] > 0:
                data, offset = P.wav_from(data, j["done_s"])
            if not data:
                last = {"t": "done"}               # the last attempt had reached the end of it
            elif lane == "gpu":
                last = self.on_card(j, data, offset, a)
            else:
                last = self.on_cpu(j, data, offset, a)
        except Exception as e:                     # noqa: BLE001 - one attempt, not the service
            last = {"t": "failed", "why": f"{type(e).__name__}", "retry": True}
        del data
        now = self.now()
        with self.ledger.lock:
            j = self.job(ident)
            self.live.pop(ident, None)
            if lane == "gpu":
                rest = [x["priority"] for x in list(self.live.values()) if x["lane"] == "gpu"]
                self.card.busy = "interactive" if "interactive" in rest else ("background" if rest else "")
            if j is None or a["forget"]:
                self.erase(ident)
            else:
                j["cancel"] = a["cancel"]
                change = P.settle(j, lane, last, now, self.cfg)
                if last.get("t") == "done":
                    for k in ("speed", "model", "device", "language"):
                        if last.get(k) is not None:
                            change[k] = last[k]
                    change["detail"] = json.dumps(detail_of(last))
                if change["state"] == "queued":
                    change["waiting"] = change.get("why", "")      # said at once, not at the next look round
                self.ledger.set(ident, **change)
                t, why = last.get("t"), str(last.get("why") or "")
                if change["state"] in P.FINAL:
                    self.drop_input(ident)
                    self.note(change["state"], ident, f"{lane}, {j['bytes']} bytes"
                              + (f", {last['speed']} times real time" if last.get("speed") else ""))
                else:
                    self.note("handed back" if t in ("gave_up", "refused") else "to be tried again", ident,
                              f"{lane}: {t}" + (f" ({why})" if why else ""))
                if lane == "gpu":
                    if t == "lost":
                        self.card.away(now)
                        self.poke.set()
                    elif t in ("refused", "gave_up") and why != "preempted":
                        self.card.turned_away(j["kind"], now, why)
        if lane == "cpu":
            self.sweep()
        with self.ended:
            self.ended.notify_all()
        self.wake()

    def keep(self, ident: str, seg: dict, offset: float, lane: str) -> None:
        """A piece of an answer, kept the moment it arrives. Never twice: a
        piece that ends where what is kept already reaches is one we have."""
        seg = P.shifted(seg, offset)
        t0, t1 = seg.get("start"), seg.get("end")
        body = {k: v for k, v in seg.items() if k not in ("t", "start", "end")}
        with self.ledger.lock:
            j = self.job(ident)
            if j is None:
                return
            if isinstance(t1, (int, float)) and j["segments"] and t1 <= j["done_s"] + 1e-6:
                return
            self.ledger.x("INSERT INTO segments (job, n, t0, t1, body, lane) VALUES (?, ?, ?, ?, ?, ?)",
                          ident, j["segments"], t0, t1, json.dumps(body), lane)
            self.ledger.set(ident, segments=j["segments"] + 1,
                            done_s=max(j["done_s"], t1) if isinstance(t1, (int, float)) else j["done_s"])
        if lane == "gpu":
            self.card.got_somewhere(j["kind"])

    def on_card(self, j: dict, data: bytes, offset: float, a: dict) -> dict:
        """The job on the workstation's card: sent, and its answer read as
        it is made. Returns the last word, or `refused`, or `lost` if the
        worker went quiet or the line broke."""
        w = self.reg.one()
        if w is None or not w["present"]:
            return {"t": "lost", "why": "the worker is away"}
        u = urlparse(w["url"])
        head = "".join(f"{k}: {v}\r\n" for k, v in (
            ("Host", u.netloc), ("Authorization", "Bearer " + w["token"]), ("X-Job", j["id"]),
            ("X-Kind", j["kind"]), ("X-Priority", j["priority"]), ("X-Params", j["params"]),
            ("X-Max-Hold", f"{MAX_HOLD_S:g}"), ("Content-Type", "application/octet-stream"),
            ("Content-Length", len(data)), ("Connection", "close")))
        sock = None
        try:
            sock = socket.create_connection((u.hostname, u.port or 80), timeout=10)
            a["sock"] = sock
            sock.settimeout(STREAM_S)
            sock.sendall(f"POST /jobs HTTP/1.1\r\n{head}\r\n".encode() + data)
            f = sock.makefile("rb")
            status = f.readline(4096).split()
            code = int(status[1]) if len(status) > 1 else 0
            length = 0
            while True:
                line = f.readline(8192).strip()
                if not line:
                    break
                name, _, value = line.partition(b":")
                if name.strip().lower() == b"content-length":
                    length = int(value)
            if code != 200:
                try:
                    said = json.loads(f.read(min(length, 65536)) or b"{}")
                except ValueError:
                    said = {}
                if code == 409:
                    return {"t": "refused", "why": str(said.get("why") or "busy"),
                            "retry_after": said.get("retry_after")}
                return {"t": "failed", "why": f"the worker answered {code}" + (f" ({said.get('why')})"
                                                                                if said.get("why") else ""),
                        "retry": code >= 500 or code == 403}
            while True:
                line = f.readline(4_000_000)
                if not line:
                    return {"t": "cancelled"} if a["cancel"] else {"t": "lost", "why": "the worker stopped answering"}
                msg = json.loads(line)
                t = msg.get("t")
                if t == "accepted":
                    if msg.get("machine") != w["machine"]:
                        return {"t": "lost", "why": "another machine answered"}
                    self.ledger.set(j["id"], worker=w["machine"], os=str(msg.get("os") or w["os"]))
                elif t == "segment":
                    a["held"] = ""
                    self.keep(j["id"], msg, offset, "gpu")
                elif t == "held":
                    a["held"] = str(msg.get("why") or "hold")
                elif t == "working":
                    a["held"] = ""
                elif t in ("done", "failed", "gave_up", "cancelled"):
                    return msg
        except (OSError, ValueError, IndexError) as e:
            if a["cancel"]:
                return {"t": "cancelled"}
            return {"t": "lost", "why": f"the line to the worker broke ({type(e).__name__})"}
        finally:
            a["sock"] = None
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass

    def on_cpu(self, j: dict, data: bytes, offset: float, a: dict) -> dict:
        """The job on this machine: the same engine, on the CPU. Background
        work stands aside while someone is talking to Douglas (not for
        ever), and stops for work someone is waiting for."""
        background = j["priority"] == "background"

        def permit() -> bool:
            began = time.monotonic()
            while True:
                if a["cancel"] or a["aside"]:
                    return False
                if background and self.talking() and time.monotonic() - began < YIELD_MOST:
                    a["held"] = "hold"
                    time.sleep(0.2)
                    continue
                a["held"] = ""
                return True

        def on_line(msg: dict) -> None:
            if msg.get("t") == "segment":
                self.keep(j["id"], msg, offset, "cpu")

        try:
            last = self.cpu.run(j["id"], j["kind"], json.loads(j["params"]), data, permit, on_line)
        except ENG.EngineDown as e:
            return {"t": "failed", "why": f"engine: {e}", "retry": True}
        except ENG.EngineDied as e:
            return {"t": "failed", "why": f"engine: {e}", "retry": True}
        if last.get("t") == "stopped":
            return {"t": "cancelled"} if a["cancel"] else {"t": "gave_up", "why": a["aside"] or "stopped"}
        if last.get("t") == "done" and last.get("audio_s") and last.get("work_s"):
            last["speed"] = round(float(last["audio_s"]) / float(last["work_s"]), 2)
        return last

    def sweep(self) -> None:
        """Nothing temporary outlives the job it was for."""
        try:
            for name in os.listdir(self.tmp):
                path = os.path.join(self.tmp, name)
                if os.path.isdir(path) and not os.path.islink(path):
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    os.remove(path)
        except OSError:
            pass

    # -- what callers ask ---------------------------------------------------

    def call(self, a, owner: bool, body: bytes = b"", who: str = "") -> dict:
        if not isinstance(a, dict):
            return {"ok": False, "text": "One line of JSON, with an op."}
        op = str(a.get("op") or "")
        ops = self.OWNER if owner else self.CONSUMER
        if op not in ops:
            return {"ok": False, "text": f"There is no {op or 'such'} at this door."}
        return getattr(self, "op_" + op)(a, body, who)

    CONSUMER = ("submit", "status", "result", "wait", "cancel", "forget", "capabilities")
    OWNER = ("overview", "jobs", "cancel", "forget", "card", "lane", "look")

    def which(self, a: dict) -> list:
        """The jobs a question is about: one by id, or a group's."""
        if a.get("id"):
            j = self.job(str(a["id"]))
            return [j] if j else []
        if a.get("group"):
            return self.ledger.q("SELECT * FROM jobs WHERE grp = ? ORDER BY submitted, id", str(a["group"]))
        return []

    def op_submit(self, a: dict, body: bytes, who: str) -> dict:
        ident, kind = str(a.get("id") or ""), str(a.get("kind") or "")
        rank = str(a.get("priority") or "background")
        params = a.get("params") if isinstance(a.get("params"), dict) else {}
        private = bool(a.get("private"))
        if not P.JOB_ID.match(ident):
            return {"ok": False, "text": "A job needs an id: letters, digits, dots and dashes, 80 at most."}
        if rank not in P.PRIORITIES:
            return {"ok": False, "text": "A job is interactive or background."}
        if not body or len(body) > MAX_BYTES:
            return {"ok": False, "why": "too large" if body else "empty", "max_bytes": MAX_BYTES,
                    "text": f"An input of 1 to {MAX_BYTES} bytes."}
        if len(json.dumps(params)) > 4000:
            return {"ok": False, "text": "Its parameters are too long."}
        sha = hashlib.sha256(body).hexdigest()
        with self.ledger.lock:
            old = self.job(ident)
            if old is not None:
                if old["sha256"] != sha or old["kind"] != kind:
                    return {"ok": False, "why": "taken", "text": "That id is another job's."}
                return {"ok": True, "again": True, "job": self.public(old)}
            if kind not in self.cfg["cpu_kinds"] and (private or (kind not in GPU_KINDS
                                                                  and kind not in self.card.known)):
                return {"ok": False, "why": "no engine", "text": f"Nothing here or on the card does {kind or 'that'}."}
            audio_s = None
            if kind in P.RESUMABLE:
                try:
                    audio_s = round(P.wav_info(body)[0], 3)
                except ValueError as e:
                    return {"ok": False, "why": "bad input", "text": f"That is not sound it can take: {e}."}
            held = self.ledger.one("SELECT COALESCE(SUM(bytes), 0) AS n, COUNT(*) AS jobs FROM jobs "
                                   "WHERE state IN ('queued', 'running')")
            if held["n"] + len(body) > SPOOL_MAX or held["jobs"] >= MOST_JOBS:
                return {"ok": False, "why": "no room", "text": "Too much is waiting already."}
            part = self.path(ident) + ".part"
            fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(body)
            os.replace(part, self.path(ident))
            self.ledger.x(
                "INSERT INTO jobs (id, grp, kind, priority, local_only, params, consumer, state, bytes, sha256, "
                "audio_s, submitted) VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?)",
                ident, str(a.get("group") or "")[:80], kind, rank, int(private), json.dumps(params), who[:40],
                len(body), sha, audio_s, self.now())
            j = self.job(ident)
        self.note("submitted", ident, f"{kind}, {rank}{', private' if private else ''}, {len(body)} bytes")
        self.wake()
        return {"ok": True, "job": self.public(j)}

    def op_status(self, a: dict, body: bytes, who: str) -> dict:
        jobs = self.which(a)
        if not jobs:
            return {"ok": False, "why": "unknown", "text": "There is no such job."}
        if a.get("id"):
            return {"ok": True, "job": self.public(jobs[0])}
        states = [j["state"] for j in jobs]
        audio = sum(j["audio_s"] or 0 for j in jobs)
        return {"ok": True, "group": str(a["group"]), "jobs": [self.public(j) for j in jobs],
                "total": len(jobs), "done": states.count("done"), "failed": states.count("failed"),
                "over": all(s in P.FINAL for s in states),
                "progress": round(sum(min(j["done_s"], j["audio_s"] or 0) if j["state"] != "done"
                                      else (j["audio_s"] or 0) for j in jobs) / audio, 3) if audio else None}

    def op_result(self, a: dict, body: bytes, who: str) -> dict:
        """What has come back so far: the pieces, in order, from `after`."""
        j = self.job(str(a.get("id") or ""))
        if j is None:
            return {"ok": False, "why": "unknown", "text": "There is no such job."}
        try:
            after = int(a.get("after", -1))
        except (TypeError, ValueError):
            after = -1
        rows = self.ledger.q("SELECT n, t0, t1, body, lane FROM segments WHERE job = ? AND n > ? ORDER BY n",
                             j["id"], after)
        return {"ok": True, "job": self.public(j), "complete": j["state"] == "done",
                "segments": [dict(json.loads(r["body"]), n=r["n"], start=r["t0"], end=r["t1"], lane=r["lane"])
                             for r in rows]}

    def op_wait(self, a: dict, body: bytes, who: str) -> dict:
        """The job once it is over, or as it is when the time runs out."""
        ident = str(a.get("id") or "")
        try:
            end = time.monotonic() + max(0.0, min(120.0, float(a.get("timeout", 30))))
        except (TypeError, ValueError):
            end = time.monotonic() + 30
        while True:
            j = self.job(ident)
            if j is None:
                return {"ok": False, "why": "unknown", "text": "There is no such job."}
            left = end - time.monotonic()
            if j["state"] in P.FINAL or left <= 0:
                return {"ok": True, "job": self.public(j), "over": j["state"] in P.FINAL}
            with self.ended:
                self.ended.wait(timeout=min(left, 1.0))

    def stop(self, j: dict, forget: bool) -> None:
        a = self.live.get(j["id"])
        if a is None:
            if forget:
                self.erase(j["id"])
            elif j["state"] not in P.FINAL:
                self.finish(j["id"], "cancelled", "cancelled")
            return
        a["cancel"], a["forget"] = "cancelled", a["forget"] or forget
        if a["lane"] == "gpu":
            w = self.reg.one()
            if w and w["present"]:                 # said outright, and the line shut: either is enough
                threading.Thread(target=self.tell_stop, args=(w, j["id"]), daemon=True).start()
            sock = a.get("sock")
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def tell_stop(self, w: dict, ident: str) -> None:
        req = urllib.request.Request(w["url"] + "/jobs/cancel", data=b"", method="POST",
                                     headers={"Authorization": "Bearer " + w["token"], "X-Job": ident})
        try:
            self.opener.open(req, timeout=3).close()
        except (OSError, urllib.error.URLError):
            pass

    def op_cancel(self, a: dict, body: bytes, who: str) -> dict:
        jobs = self.which(a)
        for j in jobs:
            self.stop(j, False)
        return {"ok": bool(jobs), "cancelled": len([j for j in jobs if j["state"] not in P.FINAL]),
                "text": "" if jobs else "There is no such job."}

    def op_forget(self, a: dict, body: bytes, who: str) -> dict:
        """The job, its input and everything that came back, gone."""
        jobs = self.which(a)
        if a.get("finished") is True and not jobs:
            jobs = self.ledger.q("SELECT * FROM jobs WHERE state IN ('done', 'failed', 'cancelled')")
        for j in jobs:
            self.stop(j, True)
        if jobs:
            self.note("forgotten", jobs[0]["id"] if len(jobs) == 1 else "", f"{len(jobs)} job"
                      + ("" if len(jobs) == 1 else "s"))
        return {"ok": True, "forgotten": len(jobs)}

    def op_capabilities(self, a: dict, body: bytes, who: str) -> dict:
        kinds = {}
        for kind in sorted(set(self.cfg["cpu_kinds"]) | set(GPU_KINDS) | self.card.known):
            ok, why = self.card.usable(kind, "interactive")
            kinds[kind] = {"card": ok and self.cfg["card_on"], "why": "" if ok else why,
                           "here": kind in self.cfg["cpu_kinds"], "resumable": kind in P.RESUMABLE}
        return {"ok": True, "kinds": kinds, "max_bytes": MAX_BYTES, "priorities": list(P.PRIORITIES)}

    # -- the owner's --------------------------------------------------------

    def op_jobs(self, a: dict, body: bytes, who: str) -> dict:
        try:
            limit = max(1, min(200, int(a.get("limit", 50))))
        except (TypeError, ValueError):
            limit = 50
        if a.get("state") in P.STATES:
            rows = self.ledger.q("SELECT * FROM jobs WHERE state = ? ORDER BY submitted DESC LIMIT ?",
                                 a["state"], limit)
        else:
            rows = self.ledger.q("SELECT * FROM jobs ORDER BY submitted DESC LIMIT ?", limit)
        return {"ok": True, "jobs": [self.public(j) for j in rows]}

    def op_card(self, a: dict, body: bytes, who: str) -> dict:
        """Whether the card is used at all. Off: everything is done here."""
        if not isinstance(a.get("on"), bool):
            return {"ok": False, "text": "on: true or false."}
        self.ledger.x("INSERT INTO settings (key, value) VALUES ('card', ?) "
                      "ON CONFLICT(key) DO UPDATE SET value = excluded.value", "on" if a["on"] else "off")
        self.cfg["card_on"] = a["on"]
        self.note("card " + ("on" if a["on"] else "off"), "", "by the owner")
        self.wake()
        return {"ok": True, "card_on": a["on"]}

    def op_lane(self, a: dict, body: bytes, who: str) -> dict:
        """The worker's own switch, which it keeps for the system it is in:
        shut, it takes none of this machine's work there."""
        w = self.reg.one()
        if a.get("batch") not in ("open", "shut"):
            return {"ok": False, "text": "batch: open or shut."}
        if w is None or not w["present"]:
            return {"ok": False, "why": "away", "text": "The workstation is not answering."}
        got = self.ask(w["url"] + "/engines", w["token"], {"batch": a["batch"]})
        if not got or not got.get("ok"):
            return {"ok": False, "text": "The workstation did not take that."}
        self.note("lane " + a["batch"], "", "by the owner")
        self.poke.set()
        return {"ok": True, "lane": got.get("lane")}

    def op_look(self, a: dict, body: bytes, who: str) -> dict:
        self.look()
        self.poll()
        return self.op_overview(a, body, who)

    def op_overview(self, a: dict, body: bytes, who: str) -> dict:
        """Everything Mission Control shows, in one answer. No words."""
        now, w, h = self.now(), self.reg.one(), self.health or {}
        there = bool(w and w["present"])
        fresh = there and now - self.health_at < 3 * POLL_S + 5
        worker = {"known": w is not None, "present": there}
        if w is not None:
            worker.update({
                "machine": w["machine"], "name": w["name"], "os": w["os"], "addresses": len(w["urls"]),
                "systems": sorted(set(w["urls"].values())), "last_seen": round(w["last_seen"], 1),
                "away_s": round(now - w["away_since"], 1) if w["away_since"] and not there else 0.0,
                "changes": w["changes"], "last_change": w["last_change"]})
        if not there:
            worker["why"] = ("no token is set here" if not TOKENS else
                             next(iter(self.unproven.values()), "") or ("not found yet" if w is None
                                                                        else "does not answer"))
        jobs = self.ledger.q("SELECT * FROM jobs WHERE state IN ('queued', 'running') ORDER BY submitted, id")
        queued = [j for j in jobs if j["state"] == "queued"]
        running = [j for j in jobs if j["state"] == "running"]
        day = now - 86400
        by = {(r["lane"], r["state"]): r["n"] for r in self.ledger.q(
            "SELECT lane, state, COUNT(*) AS n FROM jobs WHERE finished > ? GROUP BY lane, state", day)}
        fell = self.ledger.one(
            "SELECT COUNT(*) AS n, MAX(finished) AS at FROM jobs WHERE finished > ? AND state = 'done' "
            "AND lane = 'cpu' AND fallback NOT IN ('', 'private')", day)
        last = self.ledger.one("SELECT fallback, finished FROM jobs WHERE state = 'done' AND lane = 'cpu' "
                               "AND fallback NOT IN ('', 'private') ORDER BY finished DESC LIMIT 1")
        falling = [j for j in running if j["lane"] == "cpu" and j["fallback"] not in ("", "private")]
        failed = self.ledger.q("SELECT id, grp, kind, why, finished FROM jobs WHERE state = 'failed' "
                               "ORDER BY finished DESC LIMIT 10")
        speeds = {r["lane"]: r["speed"] for r in self.ledger.q(
            "SELECT lane, AVG(speed) AS speed FROM (SELECT lane, speed FROM jobs WHERE state = 'done' "
            "AND speed IS NOT NULL ORDER BY finished DESC LIMIT 40) GROUP BY lane")}
        out = {
            "ok": True, "now": round(now, 1), "since": round(self.started, 1), "card_on": self.cfg["card_on"],
            "worker": worker,
            "card": h.get("card") if fresh else None,
            "lane": h.get("lane") if fresh else None,
            "face": h.get("face") if fresh else None,
            "engines": h.get("engines") if fresh else None,
            "thresholds_measured": bool((h.get("thresholds") or {}).get("measured")) if fresh else None,
            "worker_job": h.get("job") if fresh else None,
            "here": {"engine": self.cpu.info() if self.cpu else None, "kinds": list(self.cfg["cpu_kinds"]),
                     "talking": self.talking()},
            "queue": {"queued": len(queued), "running": len(running),
                      "interactive": len([j for j in jobs if j["priority"] == "interactive"]),
                      "background": len([j for j in jobs if j["priority"] == "background"]),
                      "oldest_s": round(now - min(j["submitted"] for j in queued), 1) if queued else 0.0,
                      "audio_s": round(sum(max(0.0, (j["audio_s"] or 0) - j["done_s"]) for j in jobs), 1),
                      "waiting": sorted({j["waiting"] for j in queued if j["waiting"]})},
            "active": [self.public(j) for j in running][:20],
            "fallback": {"now": bool(falling), "why": falling[0]["fallback"] if falling else "",
                         "jobs_24h": fell["n"] if fell else 0,
                         "last": {"at": last["finished"], "why": last["fallback"]} if last else None},
            "day": {"card_done": by.get(("gpu", "done"), 0), "here_done": by.get(("cpu", "done"), 0),
                    "failed": sum(n for (_, s), n in by.items() if s == "failed"),
                    "cancelled": sum(n for (_, s), n in by.items() if s == "cancelled")},
            "speed": {"card": round(speeds["gpu"], 1) if speeds.get("gpu") else None,
                      "here": round(speeds["cpu"], 1) if speeds.get("cpu") else None},
            # What failed and is still kept: each until it is forgotten or its time is up.
            "failed": [{"id": j["id"], "group": j["grp"], "kind": j["kind"], "why": j["why"],
                        "finished": j["finished"]} for j in failed],
            # Who answered at the worker's port and was not believed. Nothing is sent to these.
            "unproven": [{"host": urlparse(url).hostname or "", "why": why}
                         for url, why in list(self.unproven.items())[:5] if TOKENS],
            "events": [{"at": round(e["at"], 1), "what": e["what"], "job": e["job"], "detail": e["detail"]}
                       for e in self.ledger.q("SELECT * FROM events ORDER BY id DESC LIMIT 20")],
        }
        out["text"] = self.said(out)
        return out

    @staticmethod
    def said(o: dict) -> str:
        """The overview in a sentence or two, for Douglas to answer from."""
        w, lane, q = o["worker"], o.get("lane") or {}, o["queue"]
        if not o["card_on"]:
            first = "The card is switched off here: everything is done on this machine."
        elif not w["known"]:
            first = f"The workstation has not been found ({w.get('why', 'not found yet')})."
        elif not w["present"]:
            first = (f"The workstation, last in {w['os'].capitalize()}, has not answered for "
                     f"{int(w['away_s'])} seconds.")
        elif lane.get("open"):
            first = f"The workstation is in {w['os'].capitalize()} and its card is free for work."
        else:
            first = (f"The workstation is in {w['os'].capitalize()}; its card is not to be had just now "
                     f"({lane.get('why') or 'not known'}).")
        if not q["queued"] and not q["running"]:
            second = "Nothing is waiting."
        else:
            second = f"{q['running']} under way, {q['queued']} waiting."
        if o["fallback"]["now"]:
            second += f" Work is being done here instead of on the card ({o['fallback']['why']})."
        return first + " " + second

    # -- running ------------------------------------------------------------

    def start(self) -> None:
        for target in (self.schedule, self.watch):
            threading.Thread(target=target, daemon=True).start()

    def close(self) -> None:
        for a in list(self.live.values()):
            a["aside"] = a["aside"] or "stopping"
        if self.cpu is not None:
            self.cpu.stop("the service is stopping")
        shutil.rmtree(self.tmp, ignore_errors=True)


# ── the doors ────────────────────────────────────────────────────────────

class Door(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        owner = self.server.role == "owner"
        try:
            _pid, uid, _gid = struct.unpack("3i", self.request.getsockopt(
                socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))
            if self.server.may is not None and uid not in self.server.may:
                reply = {"ok": False, "text": "douglas-compute does not answer that caller."}
            else:
                asked = json.loads(self.rfile.readline(65537) or b"null")
                body = b""
                if not owner and isinstance(asked, dict) and asked.get("op") == "submit":
                    n = asked.get("bytes")
                    if not isinstance(n, int) or not 0 < n <= MAX_BYTES:
                        asked = {"op": "submit", "id": asked.get("id")}     # refused there, with the reason
                    else:
                        body = self.rfile.read(n)
                        if len(body) != n:
                            raise EOFError("the input stopped short")
                try:
                    who = pwd.getpwuid(uid).pw_name
                except KeyError:
                    who = str(uid)
                reply = self.server.compute.call(asked, owner, body, who)
        except Exception as e:                     # noqa: BLE001 - one bad question, not the service
            log(f"a question tripped it: {type(e).__name__}")
            reply = {"ok": False, "text": f"douglas-compute tripped over that ({type(e).__name__})."}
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
    compute = Compute()
    servers = []
    names = (os.environ.get("LISTEN_FDNAMES") or "").split(":")
    if os.environ.get("LISTEN_PID") == str(os.getpid()) and int(os.environ.get("LISTEN_FDS") or 0) >= 1:
        for n, name in enumerate(names):           # systemd made the doors, and their groups say who may open them
            if name in ("consumer", "owner"):
                srv = Server(os.path.join(RUN, name + ".sock"), Door, bind_and_activate=False)
                srv.socket.close()
                srv.socket = socket.socket(fileno=3 + n)
                srv.role, srv.compute, srv.may = name, compute, None
                servers.append(srv)
    else:                                          # run by hand: the doors are made here
        os.makedirs(RUN, exist_ok=True)
        for name, users in (("consumer", CONSUMERS), ("owner", OWNERS)):
            path = os.path.join(RUN, name + ".sock")
            try:
                os.unlink(path)
            except OSError:
                pass
            srv = Server(path, Door)
            os.chmod(path, 0o660)
            srv.role, srv.compute, srv.may = name, compute, uids(users)
            servers.append(srv)
    if not servers:
        sys.exit("douglas-compute: no door to answer at")
    compute.start()
    waiting = compute.ledger.one("SELECT COUNT(*) AS n FROM jobs WHERE state = 'queued'")["n"]
    log(f"the ledger is in {DIR}: {waiting} job{'' if waiting == 1 else 's'} waiting; "
        f"the engine here: {'transcribe' if compute.cpu else 'none'}; "
        f"tokens for the card: {len(TOKENS)}; doors: {', '.join(s.role for s in servers)}")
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
        compute.close()


def check() -> None:
    """What it would run with, and whether the engine here starts."""
    out = {"dir": DIR, "tokens": len(TOKENS), "workers_named": STATIC, "tailscale": TAILSCALE,
           "would_ask": list(dict.fromkeys(STATIC + tailnet())),
           "wait_s": WAIT_S, "tries": {"gpu": GPU_TRIES, "cpu": CPU_TRIES}, "engine_here": None}
    if CPU_ON:
        engine = ENG.Engine("transcribe", cpu_argv(), log=lambda m: None)
        try:
            engine.ensure()
            out["engine_here"] = {"argv": engine.argv, "starts": True}
        except ENG.EngineDown as e:
            out["engine_here"] = {"argv": engine.argv, "starts": False, "why": str(e)}
        engine.stop()
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    if sys.argv[1:] == ["serve"]:
        serve()
    elif sys.argv[1:] == ["check"]:
        check()
    else:
        sys.exit(__doc__.split("\n\n")[1])
