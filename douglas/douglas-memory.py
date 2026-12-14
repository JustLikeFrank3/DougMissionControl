#!/usr/bin/env python3
"""douglas-memory: what Douglas remembers from one conversation to the next.

Runs ON DOUGLAS as its own user, with no network and one file to its name: a
SQLite database. Stdlib only. It knows nothing of models: what it keeps is
sentences, each with where it came from, when, and how sure it is. Swap the
model, restart the pipeline, reboot the machine: the memory is as it was.

    douglas-memory.py serve          the service (douglas-memory.service)
    douglas-memory.py backup FILE    a copy of the database as it stands,
                                     safe to take while the service runs
    douglas-memory.py check          is the database sound, and what is in it
(the last two by hand, as root or as the douglas-memory user)

Three doors, three kinds of caller, told apart by which door they can open
(the file system decides that, not anything a caller says of itself):

    assistant.sock   the voice pipeline. It may ask what bears on a message
                     (recall) or what it is surest of (known: a dozen things,
                     not the lot), note something down (remember), hand in what
                     a finished conversation came to (consolidate), hand in
                     his own exchanges on an external line as episodes of
                     his own life (episodes), mark a memory as forgotten
                     (forget), and write to the log of what Douglas did
                     (log). It may also look closer at what
                     it was handed: one memory with where it came from and
                     what it replaced (record), what goes with it (related),
                     what was noted when (timeline), and what may be at odds
                     (conflicts); each a dozen at most, as recall is, and
                     never anything that was deleted. It cannot read the
                     whole memory, cannot change a memory's words, cannot
                     bring back or destroy anything, and cannot read the log.
    owner.sock       Mission Control, through douglas-agent: the owner's
                     hands. List, read with its history, correct, delete,
                     restore, purge for good, read the log, export.
    reader.sock      a program that only reads (douglas-mcp, for the owner's
                     other programs): what bears on a question, what he is
                     surest of, his open tasks, the open notices, how much
                     there is, and the same closer looks (record, related,
                     timeline, conflicts). Nothing asked here writes
                     anything, not even that a memory was used; unless the
                     owner has set MEMORY_READER_NOTES=1, and then one thing
                     more: a note (note), kept as the weakest word there is
                     (worked out, not said), which replaces nothing the
                     person said or the owner wrote. It is there only where
                     mcp-setup.sh has put it.

Notices are kept here too, because this is where durable things on Douglas
live: what the watch in douglas-agent raised (a machine gone, a service
down, a disk nearly full), each once for as long as it holds. The watch
raises and clears them through the owner's door; the owner reads them there,
acknowledges them and says where each severity is to go; Douglas, through
his own door, is given the open ones to mention and may mark them as told,
and can do nothing else with them. No model is asked anything to raise one.

One line of JSON in, one out:   {"op": "recall", "text": "..."}

What is kept, of each memory:
    kind         preference | fact | project | decision | task | lesson |
                 fleet | summary
    subject      a few words for what it is about; two memories of one kind
                 and one subject are the same memory, said twice or changed
    text         the memory itself, a sentence or two
    source       who vouches for it: owner (entered or corrected in Mission
                 Control), said (the person's own words), observed (this
                 system saw it happen), inferred (worked out from a
                 conversation). A weaker source never replaces a stronger.
    confidence   0 to 1
    via, conversation, model      where it came from
    created, updated, last_used, uses
    status       active | superseded | deleted

Nothing is overwritten without a trace: every change is a row in `history`,
with what was there before. A memory that a newer one replaces is kept and
marked superseded; one the owner corrects is corrected in place; one that is
deleted is kept, out of reach of recall, until it is purged.

How a memory is found again (recall): two ways, put together.
    by its words  the full-text index: a name, a number, an identifier is
                  found as it was written
    by its sense  a vector for each memory, made by a small embedding model
                  that runs on the CPU in its own service (douglas-embed),
                  reached at a Unix socket: "what does she drink in the
                  morning" finds "She takes her coffee black" with no word
                  in common. The vectors are kept here, in this database,
                  one per active memory and none for anything else: a
                  memory that is replaced, corrected, forgotten or purged
                  loses its vector in the same change, and a new one is
                  made for its new words later, by a thread of this
                  service, never in the way of a recall. A vector made by
                  another model (or the same model asked another way) is
                  not used, and is made again.
The two lists are put together by reciprocal rank fusion, then weighed as
before by who vouches, how sure and how old. When the embedding service
does not answer, recall is what it was before it existed: the words only.
Nothing found only by its sense is handed out unless it is close enough;
two that say nearly the same thing are handed out once, the firmer word.

Kinds fall into five categories: semantic (durable facts and preferences),
episodic (what conversations came to), procedural (lessons), spatial (the
fleet; places in the house) and observational (what a camera saw). An
observation is kept only where MEMORY_OBSERVATIONS=1, is never the owner's
word, never replaces anything that is not an observation, runs out
(expires), and is handed out with the time it was seen, never as how
things are now.

What comes out of `recall` is data. The pipeline hands it to the model
marked as notes, never as instructions, and this service takes out of
every text, coming in and going out, what could pass for anything else:
characters that do not show, and the square brackets the pipeline's own
notes are written in.

Settings (environment; /etc/douglas/memory.env):
    MEMORY_DB          the database           /var/lib/douglas-memory/memory.db
    MEMORY_RUN         where the doors are    /run/douglas-memory
    MEMORY_MAX         memories kept active, the least useful let go   5000
    MEMORY_EVENTS      log rows kept                                  5000
    MEMORY_OBSERVATIONS   1: keep what a camera saw (kind observation)  0
    MEMORY_OBS_HOURS   how long an observation is kept                 72
    EMBED_SOCKET       the embedding service's socket; empty: words only
                       (/run/douglas-embed/embed.sock where it is set up)
    EMBED_DIM          the length vectors are cut to (Matryoshka)      768
    EMBED_QUERY        how a question is put to the model   (EmbeddingGemma's)
    EMBED_DOC          how a memory is put to the model     (EmbeddingGemma's)
    EMBED_MIN          how close a memory found only by sense must be  0.30
    EMBED_SAME         closer than this, two memories say the same     0.97
    EMBED_TIMEOUT      seconds a recall waits for a question's vector  0.5
    MEMORY_RELATED_MIN    how close two memories are to go together      0.55
    MEMORY_CONFLICT_NEAR  how close two are to be shown as maybe at odds 0.80
    MEMORY_READER_NOTES   1: a reader may leave a note (see reader.sock)    0
"""

from __future__ import annotations

import array
import contextvars
import contextlib
import hashlib
import http.client
import importlib.util
import json
import math
import os
import re
import secrets
import socket
import socketserver
import sqlite3
import sys
import threading
import time


def E(name: str, default: str = "") -> str:
    v = os.environ.get(name, "")
    return v if v != "" else default


_spec = importlib.util.spec_from_file_location("douglas_import", os.path.join(os.path.dirname(__file__), "douglas_import.py"))
imports = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(imports)
_kspec = importlib.util.spec_from_file_location("douglas_knowledge", os.path.join(os.path.dirname(__file__), "douglas_knowledge.py"))
knowledge = importlib.util.module_from_spec(_kspec)
_kspec.loader.exec_module(knowledge)

READ_AUDIENCE = contextvars.ContextVar("memory_audience", default="owner")
DB = E("MEMORY_DB", "/var/lib/douglas-memory/memory.db")
RUN = E("MEMORY_RUN", "/run/douglas-memory")
MAX_ACTIVE = int(E("MEMORY_MAX", "5000"))
# His own exchanges on an external line (episodes) have a room of their own:
# they neither crowd out what he knows nor are crowded out by it. Past it the
# oldest are let go (marked deleted, the owner's to bring back), never
# destroyed, and never handed in again.
MAX_EPISODES = int(E("MEMORY_EPISODES_MAX", "20000"))
MAX_EVENTS = int(E("MEMORY_EVENTS", "5000"))
OBSERVATIONS = E("MEMORY_OBSERVATIONS", "0") == "1"
OBS_HOURS = float(E("MEMORY_OBS_HOURS", "72"))
EMBED_SOCKET = E("EMBED_SOCKET")
EMBED_DIM = int(E("EMBED_DIM", "768"))
# EmbeddingGemma's own prompts. Another model has its own (Nomic Embed:
# "search_query: {text}" and "search_document: {subject}: {text}").
EMBED_QUERY = E("EMBED_QUERY", "task: search result | query: {text}")
EMBED_DOC = E("EMBED_DOC", "title: {subject} | text: {text}")
# Measured on Douglas with embed-eval.py (2026-11-25), EmbeddingGemma 300M Q8_0
# at 768: a paraphrase is 0.22 to 0.7 from its memory, the best match of an
# unrelated question at most 0.21. Two that say the same are 0.83 to 0.99
# apart, and two that do not can be 0.92 ("renew the home insurance" and
# "renew the car insurance"): only a near word-for-word repeat is made one.
EMBED_MIN = float(E("EMBED_MIN", "0.30"))
EMBED_SAME = float(E("EMBED_SAME", "0.97"))
EMBED_TIMEOUT = float(E("EMBED_TIMEOUT", "0.5"))
# Two memories this close in sense go together (related), and this close may
# be about one thing (conflicts). Memory against memory, not question against
# memory: two memories are put to the model the same way and sit closer than a
# question does to its answer, so these are higher than EMBED_MIN. Neither
# decides anything: what is close is only shown, with why.
RELATED_MIN = float(E("MEMORY_RELATED_MIN", "0.55"))
CONFLICT_NEAR = float(E("MEMORY_CONFLICT_NEAR", "0.80"))
# 1: a program at the reader's door may also leave a note (op note), kept as
# the weakest kind of word there is. Off unless the owner switches it on:
# that door is for reading.
READER_NOTES = E("MEMORY_READER_NOTES", "0") == "1"
RRF_K = 60

KINDS = ("preference", "fact", "project", "decision", "task", "lesson", "fleet", "summary", "place",
         "observation")
# What each kind is, of the five sorts of memory. A kind is one category,
# always: the category is not kept, it is read off the kind.
CATEGORY = {"preference": "semantic", "fact": "semantic", "project": "semantic", "decision": "semantic",
            "task": "semantic", "summary": "episodic", "lesson": "procedural", "fleet": "spatial",
            "place": "spatial", "observation": "observational"}
CATEGORIES = ("semantic", "episodic", "procedural", "spatial", "observational")
# A notice is one of three things, and where each goes is the owner's to say:
# whether Douglas mentions it at the next turn (tell), and whether it is said
# aloud in the room (aloud; never in the quiet hours). On the screens they
# all are, always. Nothing is said aloud until the owner switches that on.
SEVERITIES = ("information", "warning", "critical")
PREFS = {"information": {"tell": False, "aloud": False}, "warning": {"tell": True, "aloud": False},
         "critical": {"tell": True, "aloud": False}, "quiet_from": 22, "quiet_to": 8}
NOTICES_MAX = 2000                # rows kept; the oldest that are over go first
NOTICE_DAYS = 30                  # how long one that is over is kept
# Who vouches for a memory, and how far: a weaker source does not replace a
# stronger one's memory of the same thing.
SOURCES = {"owner": 3, "said": 2, "observed": 2, "inferred": 1}
SURE = {"owner": 1.0, "said": 0.9, "observed": 0.9, "inferred": 0.5}
# How long a memory of each kind stays worth as much, in days: after that
# long it counts half in what is recalled. A preference holds; what a
# machine was doing last week does not.
HALF_LIFE = {"preference": 730, "fact": 730, "decision": 365, "lesson": 365, "project": 90,
             "task": 45, "summary": 45, "fleet": 14, "place": 730, "observation": 1}
TEXT_MAX, SUBJECT_MAX = 400, 80
HIDDEN = re.compile("[\x00-\x08\x0b-\x1f\x7f​-‏‪-‮⁠-⁩﻿"
                    "\U000e0000-\U000e007f]")
# What is never kept, whoever asks: a memory is not a place for a secret.
# Three ways one is known: by its shape (a token of a kind that services
# hand out), by being named and then given ("the password for the wifi is
# ...", "garage door code: 4471"), and by being a card or a social security
# number. A long run of letters and digits counts too, unless it is part of
# an address or a path: a branch name is not a key.
SECRET = re.compile(
    r"github_pat_\w{20,}|gh[pousr]_[A-Za-z0-9]{20,}|\bsk-[A-Za-z0-9_-]{20,}|\bAKIA[0-9A-Z]{16}\b|"
    r"\bBSA[A-Za-z0-9_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY|\beyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}|"
    # A password named and given is one, whatever it looks like ("the wifi
    # password is swordfish"). The other names are ordinary words too ("the
    # token ring network is long gone", "the secret is that she knows"), so
    # what follows them has to look the part: a digit or a sign in it, or long.
    r"\bpass(?:word|phrase|code)s?\b[^.!?\n]{0,40}?(?:\bis\b|\bare\b|=|:)\s*\S{3,}|"
    r"(?:\b(?:secret|token|credentials?|login|combination|cvv|cvc|"
    r"(?:api|secret|private|access|search|licen[cs]e|product)[ _-]?key|pin[ _-]?(?:code|number)|"
    r"(?:door|gate|garage|alarm|safe|entry|access|security|lock)[ _-]?code)\b|(?-i:\bPIN\b))"
    r"[^.!?\n]{0,40}?(?:\bis\b|\bare\b|=|:)\s*(?:(?=\S*[0-9!@#$%^&*+=_~])\S{3,}|\S{12,})|"
    r"\bpin\b[^.!?\n]{0,20}?(?:\bis\b|=|:)\s*\d{3,8}\b|"      # "the door pin: 4471", not "pin 17 is the button"
    r"\b(?:\d[ -]?){13,19}\b|\b\d{3}-\d{2}-\d{4}\b|"
    r"(?<![/\w.-])[A-Za-z0-9+_-]{40,}(?![/\w.-])", re.I)
STOP = set("""a about after again all also am an and any are as at be because been before being but by can
could did do does doing don down for from had has have having he her here hers him his how i if in into is
it its just me more most my no nor not now of off on once only or other our out over own s same she so
some such t than that the their them then there these they this those to too under until up very was we
were what when where which while who whom why will with you your yours tell know think like want need
get got say said one thing things please douglas doug yes yeah okay ok""".split())


def log(msg: str) -> None:
    print(msg, flush=True)                     # the journal stamps it


def clean(text, limit: int) -> str:
    """Somebody's words as a memory keeps them: on one line, with nothing in
    them that does not show and nothing that could pass for a note of the
    pipeline's own, cut to size."""
    text = HIDDEN.sub("", str(text or "")).replace("[", "(").replace("]", ")")
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + " ..."


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9][a-z0-9'_.-]*[a-z0-9]|[a-z0-9]", str(text).lower())
            if w not in STOP and len(w) > 1]


# A request for a particular attribute should not trigger a different anecdote
# just because the two mention the same person.
ATTRIBUTE_TERMS = {
    "nickname": re.compile(r"\b(?:nicknames?|stage name|known as|called)\b", re.I),
    "birthday": re.compile(r"\b(?:birthdays?|birth date|born)\b", re.I),
    "salary": re.compile(r"\b(?:salar(?:y|ies)|compensation|earnings)\b", re.I),
}


def key_of(subject: str) -> str:
    """What two subjects have to share to be the same subject: their words,
    whatever order, case or filler they came in."""
    low = str(subject).lower().replace("\u2019", "'").replace("'s", "")
    return " ".join(sorted(set(words(low))))


# The words that carry nothing by themselves. Kept short on purpose: what is
# not in it counts when two texts are held against each other, and that has
# to include every number, and whatever turns a sentence into its opposite
# (not, no, never, without, off).
SMALL = set("a an the is are was were be been am to of and that this it its he she they his her their "
            "him them i my me you your".split())
# What turns a sentence into its opposite, as gist leaves it ("isn't" is "is not" there).
DENIES = set("not no never none nothing nobody neither nor without cannot".split())


def gist(text: str) -> list[str]:
    """What a text says, for telling whether another says the same: its
    words in their order, with their endings off and the small ones out. A
    number, a date or a time stays whole: "14th" is not "15th", and
    "forty-two" is not "forty-seven"."""
    low = str(text).lower().replace("\u2019", "'").replace("n't", " not").replace("'s", "")
    return [re.sub(r"(ies|es|ed|ing|s)$", "", w) if w.isalpha() and len(w) > 4 else w
            for w in re.findall(r"[a-z0-9]+(?:[-.:/][a-z0-9]+)*", low) if w not in SMALL]


def said_again(new: str, old: str) -> bool:
    """Does a text say just what a memory says? Then it is that memory,
    said twice. The test is strict on purpose, because the other mistake is
    the costly one: taking something new for something known drops it, and
    what is dropped is the newer word. Sharing most of their words will not
    do (that is what a changed date looks like), and neither will saying
    less: "he eats meat" after "he does not eat meat" is all inside the old
    one, and is its opposite. Nor the same words in another order: "Ann
    owes Bob" is not "Bob owes Ann". So: the same words, in the same order,
    once the small ones and the endings are off. Anything else is a
    different thing to remember; if it is on the same subject it takes the
    old one's place, and the old one is kept, marked replaced."""
    x = gist(new)
    return bool(x) and x == gist(old)


class Problem(Exception):
    """Something that could not be done, in words for the caller."""


class _Unix(http.client.HTTPConnection):
    """HTTP to a server at a Unix socket: this service has no network."""

    def __init__(self, path: str, timeout: float) -> None:
        super().__init__("localhost", timeout=timeout)
        self.unix = path

    def connect(self) -> None:
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(self.timeout)
        s.connect(self.unix)
        self.sock = s


class Embedder:
    """The embedding service: a llama-server running a small embedding model
    on the CPU, at a Unix socket, with no network either. It is told
    sentences and gives back vectors; it never sees the database. What it
    is, as far as a vector goes (`tag`), is the model it says it has loaded,
    the length vectors are cut to and the way questions and memories are
    put to it: change any of those and every vector is made again. When it
    does not answer it is left alone for a while, so that a recall does not
    wait for it every time."""

    def __init__(self, path: str, dim: int = EMBED_DIM, query: str = EMBED_QUERY, doc: str = EMBED_DOC) -> None:
        self.path, self.dim, self.q, self.d = path, dim, query, doc
        self.known: str | None = None
        self.down_until = 0.0
        self.cache: dict[tuple, list[float]] = {}
        self.lock = threading.Lock()

    def _post(self, path: str, body, timeout: float):
        c = _Unix(self.path, timeout)
        try:
            c.request("POST" if body is not None else "GET", path, json.dumps(body) if body is not None else None,
                      {"Content-Type": "application/json"})
            r = c.getresponse()
            data = r.read(64_000_000)
            if r.status != 200:
                raise OSError(f"the embedding service said {r.status}")
            return json.loads(data)
        finally:
            c.close()

    def _failed(self, why: Exception) -> None:
        if time.time() >= self.down_until:
            log(f"memory: the embedding service is not answering ({type(why).__name__}): words only for a while")
        self.down_until = time.time() + 30
        self.known = None

    def tag(self, timeout: float = 2.0) -> str | None:
        """What a vector made now is made by, or None while nothing answers."""
        if self.known or time.time() < self.down_until:
            return self.known
        try:
            data = self._post("/v1/models", None, timeout)
            name = str((data.get("data") or [{}])[0].get("id") or "")
            if not name:
                raise ValueError("no model")
        except (OSError, ValueError, http.client.HTTPException, AttributeError, IndexError) as e:
            self._failed(e)
            return None
        how = hashlib.sha256(f"{self.q}\n{self.d}".encode()).hexdigest()[:8]
        self.known = f"{os.path.basename(name)}|{self.dim}|{how}"
        return self.known

    def vectors(self, texts: list[str], timeout: float) -> list[list[float]] | None:
        if not texts or time.time() < self.down_until:
            return None
        try:
            data = self._post("/v1/embeddings", {"input": texts, "encoding_format": "float"}, timeout)
            got = sorted(data["data"], key=lambda x: x.get("index", 0))
            out = [self.cut(x["embedding"]) for x in got]
            if len(out) != len(texts):
                raise ValueError("not one vector a sentence")
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as e:
            self._failed(e)
            return None
        return out

    def cut(self, v) -> list[float]:
        """A vector cut to length and made of length one, so that how close
        two are is the sum of their products."""
        v = [float(x) for x in v[: self.dim]]
        n = math.sqrt(math.sumprod(v, v)) or 1.0
        return [x / n for x in v]

    def question(self, text: str, timeout: float = EMBED_TIMEOUT) -> list[float] | None:
        """A question's vector, or None (and words only) when it is not
        there in time. The last few are kept, each with the model that made
        it: a message is often asked about twice in one turn."""
        tag = self.tag(timeout)
        if not tag:
            return None
        with self.lock:
            if (tag, text) in self.cache:
                return self.cache[(tag, text)]
        got = self.vectors([self.q.format(text=text)], timeout)
        if got is None or self.known != tag:
            return None
        with self.lock:
            if len(self.cache) >= 64:
                self.cache.pop(next(iter(self.cache)))
            self.cache[(tag, text)] = got[0]
        return got[0]

    def document(self, subject: str, text: str) -> str:
        return self.d.format(subject=subject, text=text)


def packed(v: list[float]) -> bytes:
    return array.array("f", v).tobytes()


def unpacked(b: bytes) -> list[float]:
    return array.array("f", b).tolist()


class Store:
    def __init__(self, path: str, embedder: Embedder | None = None) -> None:
        self.lock = threading.RLock()
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.path = path
        self.semantic_min = EMBED_MIN
        owner=E("DOUGLAS_OWNER","").strip().casefold()
        self.owner_entity=next((entity for part in E("MEMORY_ENTITIES").split(";")
                                for entity,_,aliases in [part.partition("=")]
                                if owner and owner in [entity,*[a.strip().casefold() for a in aliases.split(",")]]),owner or None)
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        for pragma in ("journal_mode=WAL", "synchronous=FULL", "foreign_keys=ON", "secure_delete=ON"):
            self.db.execute("PRAGMA " + pragma)
        self.migrate()
        with self.db:
            for group in E("MEMORY_ENTITIES").split(";"):
                entity, _, aliases = group.partition("=")
                if re.fullmatch(r"[a-z][a-z0-9_-]{0,63}",entity):
                    self.db.execute("INSERT OR IGNORE INTO entities VALUES(?,?)",(entity,entity.title()))
                    for alias in [entity,*aliases.split(",")]:
                        if alias.strip():
                            self.db.execute("INSERT OR IGNORE INTO aliases VALUES(?,?)",(alias.strip(),entity))
        # A second look at the same file, for what is asked on every message.
        # Every change waits for the disk to say it is written, and a disk
        # can take half a second over that. With a write-ahead log a reader
        # does not wait for a writer, so what Douglas recalls is not held up
        # by something else being written down.
        self.rd = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.rd.row_factory = sqlite3.Row
        # Every existing read path, including traversal and FTS joins, uses
        # the same audience projection. A caller cannot supply its own role.
        self.rd.create_function("read_audience", 0, READ_AUDIENCE.get)
        private_fields = {"source_entity","conversation","model","last_used","uses","evidence","narrative","provenance"}
        projection = ", ".join(
            f"CASE WHEN read_audience()='owner' THEN {col} ELSE NULL END AS {col}"
            if col in private_fields else col for _,col,*_ in self.rd.execute("PRAGMA main.table_info(memories)"))
        self.rd.execute(f"""CREATE TEMP VIEW memories AS SELECT {projection} FROM main.memories
            WHERE read_audience()='owner' OR (
                sensitivity='ordinary' AND (
                    audience='external' OR
                    (audience='household' AND read_audience()!='external') OR
                    (audience='member' AND kind IN ('lesson','preference')
                     AND read_audience()=('member/' || subject_entity))
                )
            )""")
        self.rd.execute("PRAGMA query_only=ON")
        self.rlock = threading.Lock()
        # Which memories were handed out, and when: written down with the next
        # change or by the clock (settle), never in the way of a recall.
        self.used: dict[int, list] = {}
        self.used_lock = threading.Lock()
        self.uncut = False               # a purge whose text may still be in the log
        # Finding by sense: the embedding service, if there is one, and the
        # vectors as they were last read (see vectors).
        self.embedder = embedder if embedder is not None else (Embedder(EMBED_SOCKET) if EMBED_SOCKET else None)
        self.vcache: tuple = (None, None, [])
        self.wake = threading.Event()
        self.review = imports.Review()

    def install_identity(self, *, robot_avatar=False, signature_voice=False):
        """Install reviewed release facts once. An owner's later edits and removals take precedence."""
        facts = (
            ("persona", "Douglas's conversational identity",
             "Douglas speaks with dry wit, understated exasperation and quiet affection. He can exercise delegated judgment.",
             "Approved conversational identity"),
            ("memory", "Douglas's memory development",
             "Douglas gained persistent memory across conversations. He can now investigate related records and their sources, and distinguish a correction from an earlier account.",
             "Persistent memory release and retrieval checks"),
            ("voice", "Douglas's speaking voice",
             "Douglas started with a Piper speaking voice. A later voice implementation added Kokoro speech synthesis.",
             "Speaking voice release history"),
            ("avatar", "Douglas's portrait avatar",
             "Douglas gained a portrait avatar animated by his speaking voice. Later he gained the ability to describe that capability when asked.",
             "Portrait and capability release history"),
        )
        with self.tx():
            if self.db.execute("SELECT 1 FROM state WHERE name='approved-identity-v1'").fetchone():
                return 0
            now = time.time()
            for predicate, subject, text, source in facts:
                if predicate=="avatar" and robot_avatar:
                    text += " A robot portrait was subsequently selected as his visual identity."
                    source += "; operator-verified robot renderer"
                if predicate=="voice" and signature_voice:
                    text += " His selected signature voice blends two British synthetic voices."
                    source += "; operator-verified voice preset"
                # A separate release assertion cannot deduplicate with or publish an owner's private source.
                mid = self.db.execute(
                    "INSERT INTO memories(kind,subject,subject_key,text,source,confidence,via,created,updated,"
                    "subject_entity,predicate,source_entity,evidence,temporal,provenance,durable,audience,sensitivity,verified)"
                    " VALUES('fact',?,?,?,'observed',1,'release',?,?,'douglas',?,'douglas',?,'historical',?,1,"
                    "'external','ordinary','release-reviewed')",
                    (subject,key_of(subject),text,now,now,predicate,text,json.dumps({"source_title":source}))).lastrowid
                self.index(mid,subject,text)
                self.note(mid,"release","installed approved biography")
            self.db.execute("INSERT INTO state(name,value) VALUES('approved-identity-v1','1')")
        self.wake.set()
        return len(facts)

    def withdraw_identity(self):
        """Withdraw only still-unmodified release assertions; preserve every intervening user change."""
        with self.tx():
            rows=self.db.execute(
                "SELECT id FROM memories WHERE via='release' AND subject_entity='douglas' AND verified='release-reviewed' "
                "AND audience='external' AND status='active' AND created=updated").fetchall()
            for row in rows:
                self.set_status(row["id"],"release","deleted")
            return len(rows)

    def migrate(self) -> None:
        """The schema, brought up to date one step at a time: each step runs
        once, and an older database loses nothing by it."""
        steps = ["""
            CREATE TABLE memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, subject TEXT NOT NULL,
                subject_key TEXT NOT NULL, text TEXT NOT NULL, source TEXT NOT NULL,
                confidence REAL NOT NULL, via TEXT NOT NULL DEFAULT '', conversation TEXT NOT NULL DEFAULT '',
                model TEXT NOT NULL DEFAULT '', created REAL NOT NULL, updated REAL NOT NULL,
                last_used REAL, uses INTEGER NOT NULL DEFAULT 0, due REAL, done REAL,
                status TEXT NOT NULL DEFAULT 'active', superseded_by INTEGER);
            CREATE INDEX memories_by_subject ON memories (kind, subject_key, status);
            CREATE INDEX memories_by_status ON memories (status, updated);
            CREATE VIRTUAL TABLE memories_fts USING fts5(subject, text, tokenize='porter unicode61');
            INSERT INTO memories_fts (memories_fts, rank) VALUES ('secure-delete', 1);
            CREATE TABLE history (
                id INTEGER PRIMARY KEY AUTOINCREMENT, memory INTEGER NOT NULL, at REAL NOT NULL,
                who TEXT NOT NULL, action TEXT NOT NULL, before TEXT NOT NULL DEFAULT '',
                after TEXT NOT NULL DEFAULT '');
            CREATE INDEX history_by_memory ON history (memory, at);
            CREATE TABLE conversations (
                id TEXT PRIMARY KEY, started REAL, ended REAL, via TEXT NOT NULL DEFAULT '',
                turns INTEGER NOT NULL DEFAULT 0, consolidated REAL, model TEXT NOT NULL DEFAULT '',
                kept INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, kind TEXT NOT NULL,
                name TEXT NOT NULL, action TEXT NOT NULL DEFAULT '', ok INTEGER NOT NULL DEFAULT 1,
                ms INTEGER NOT NULL DEFAULT 0, via TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT '');
            CREATE TABLE state (name TEXT PRIMARY KEY, value TEXT NOT NULL);
        """, """
            CREATE TABLE notices (
                id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL, rule TEXT NOT NULL,
                subject TEXT NOT NULL, severity TEXT NOT NULL, text TEXT NOT NULL,
                raised REAL NOT NULL, updated REAL NOT NULL, cleared REAL, acked REAL, told REAL,
                spoken REAL, times INTEGER NOT NULL DEFAULT 1);
            CREATE INDEX notices_by_key ON notices (key, cleared);
        """, """
            CREATE TABLE embeddings (
                memory INTEGER PRIMARY KEY REFERENCES memories(id) ON DELETE CASCADE,
                model TEXT NOT NULL, dim INTEGER NOT NULL, vec BLOB NOT NULL, at REAL NOT NULL);
            CREATE INDEX embeddings_by_model ON embeddings (model);
            ALTER TABLE memories ADD COLUMN expires REAL;
        """, """
            ALTER TABLE memories ADD COLUMN subject_entity TEXT;
            ALTER TABLE memories ADD COLUMN source_entity TEXT;
            ALTER TABLE memories ADD COLUMN predicate TEXT;
            CREATE INDEX memories_by_entity ON memories (subject_entity, predicate, status);
        """, """
            ALTER TABLE memories ADD COLUMN audience TEXT NOT NULL DEFAULT 'owner'
                CHECK(audience IN ('owner','member','household','external'));
            ALTER TABLE memories ADD COLUMN sensitivity TEXT NOT NULL DEFAULT 'unreviewed';
            ALTER TABLE memories ADD COLUMN temporal TEXT NOT NULL DEFAULT 'unspecified';
            ALTER TABLE memories ADD COLUMN durable INTEGER NOT NULL DEFAULT 0;
            ALTER TABLE memories ADD COLUMN evidence TEXT NOT NULL DEFAULT '';
            ALTER TABLE memories ADD COLUMN narrative TEXT NOT NULL DEFAULT '';
            ALTER TABLE memories ADD COLUMN provenance TEXT NOT NULL DEFAULT '';
            ALTER TABLE memories ADD COLUMN verified TEXT NOT NULL DEFAULT 'unverified';
            ALTER TABLE memories ADD COLUMN object_entity TEXT;
            CREATE TABLE entities (
                id TEXT PRIMARY KEY, display TEXT NOT NULL);
            CREATE TABLE aliases (
                name TEXT PRIMARY KEY COLLATE NOCASE,
                entity TEXT NOT NULL REFERENCES entities(id));
            INSERT INTO entities VALUES ('douglas','Douglas');
            INSERT INTO aliases VALUES('douglas','douglas'),('doug','douglas');
            UPDATE memories SET verified='legacy-review';
            CREATE TABLE preference_evidence (
                memory INTEGER NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
                conversation TEXT NOT NULL, PRIMARY KEY(memory,conversation));
            CREATE TABLE corrections (
                id INTEGER PRIMARY KEY, memory INTEGER NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
                revision REAL NOT NULL, reason TEXT NOT NULL, entity TEXT NOT NULL DEFAULT '',
                UNIQUE(memory,revision,reason,entity));
            CREATE TABLE member_credentials (
                digest TEXT PRIMARY KEY, entity TEXT UNIQUE NOT NULL REFERENCES entities(id));
            CREATE TABLE import_items (
                item_key TEXT PRIMARY KEY, batch TEXT NOT NULL,
                memory INTEGER NOT NULL UNIQUE REFERENCES memories(id) ON DELETE CASCADE,
                revision REAL NOT NULL);
            CREATE INDEX import_batch ON import_items(batch);
        """, """
            CREATE TABLE import_drafts (
                item_key TEXT PRIMARY KEY, document TEXT NOT NULL, line INTEGER NOT NULL,
                payload TEXT NOT NULL);
            CREATE INDEX drafts_by_document ON import_drafts(document,line);
        """, """
            CREATE TABLE memory_links (
                source INTEGER NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
                target INTEGER NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
                predicate TEXT NOT NULL, PRIMARY KEY(source,target,predicate));
            CREATE TABLE entity_redirects (source TEXT PRIMARY KEY REFERENCES entities(id), target TEXT NOT NULL REFERENCES entities(id));
            CREATE TABLE knowledge_receipts (ticket TEXT PRIMARY KEY, action TEXT NOT NULL, revision TEXT NOT NULL, at REAL NOT NULL, audit TEXT NOT NULL);
        """]
        with self.lock:
            have = self.db.execute("PRAGMA user_version").fetchone()[0]
            if have>len(steps):raise Problem("This database needs a newer Douglas memory service.")
            parked=self.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name GLOB 'v7_parked_*'").fetchall()
            if parked:
                if have!=5 or {r[0] for r in parked}!={"v7_parked_"+t for t in knowledge.EXTENSIONS}:
                    raise Problem("Incomplete memory rollback state. Inspect the protected backup.")
                knowledge.switch_extensions(self.db,restore=True)
                have=7
            for n, step in enumerate(steps[have:], have + 1):
                self.db.executescript("BEGIN;" + step + f"PRAGMA user_version={n};COMMIT;")
                log(f"memory: the database is now at version {n}")

    @contextlib.contextmanager
    def tx(self):
        """One change, whole or not at all. Inside another, it is part of
        that one."""
        with self.lock:
            if self.db.in_transaction:
                yield
                return
            self.db.execute("BEGIN IMMEDIATE")
            try:
                self.settle()
                yield
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            self.db.execute("COMMIT")

    def settle(self) -> None:
        """Write down which memories were handed out since the last change.
        Part of whatever change is being made."""
        with self.used_lock:
            used, self.used = self.used, {}
        for i, (times, when) in used.items():
            self.db.execute("UPDATE memories SET last_used = ?, uses = uses + ? WHERE id = ?", (when, times, i))

    def flush(self) -> None:
        """The same, when there is something to write down and no change to
        ride along with: before the owner reads, and by the clock."""
        if self.used:
            with self.tx():
                pass
        if self.uncut:
            self.cut()

    # -- writing ---------------------------------------------------------------

    def note(self, memory: int, who: str, action: str, before: str = "", after: str = "") -> None:
        self.db.execute("INSERT INTO history (memory, at, who, action, before, after) VALUES (?,?,?,?,?,?)",
                        (memory, time.time(), who, action, before, after))

    @staticmethod
    def searchable(r) -> str:
        """The words a memory is found by: its text, and for an episode the
        whole exchange, as it was when it was first kept."""
        return (r["narrative"] or r["text"]) if r["predicate"] == EPISODE_PREDICATE else r["text"]

    def index(self, row_id: int, subject: str | None, text: str | None) -> None:
        """What a memory can be found by: its words, put in the full-text
        index anew, or taken out of it (subject None). Its vector goes
        either way, in the same change: a vector is of one wording of an
        active memory, and a new one is made for the new words later (see
        embed). So nothing replaced, corrected, deleted or purged can be
        found by what it used to say."""
        self.db.execute("DELETE FROM embeddings WHERE memory = ?", (row_id,))
        self.db.execute("DELETE FROM memories_fts WHERE rowid = ?", (row_id,))
        if subject is not None:
            self.db.execute("INSERT INTO memories_fts (rowid, subject, text) VALUES (?,?,?)",
                            (row_id, subject, text))

    def add(self, kind: str, subject: str, text: str, source: str, who: str, confidence=None,
            via: str = "", conversation: str = "", model: str = "", due=None,
            subject_entity=None, predicate=None, source_entity=None, object_entity=None, evidence="", durable=False) -> tuple[int, str]:
        """Keep a memory, or find that it is kept already. What became of
        it: 'kept' (new), 'known' (said again: the one there is made a
        little surer), 'replaced' (it takes the place of an older one on the
        same subject, which is kept and marked), or 'refused' (a firmer
        memory of that subject says otherwise: that one stands)."""
        kind, source = str(kind), str(source)
        if kind not in KINDS:
            raise Problem(f"A memory is one of: {', '.join(KINDS)}.")
        if source not in SOURCES:
            raise Problem(f"A memory comes from one of: {', '.join(SOURCES)}.")
        expires = None
        if kind == "observation":
            # What a camera saw, described by a model: kept only where that
            # has been switched on, only as seen (never anybody's word), at
            # most as sure as a guess, and only for a while. Being its own
            # kind, it can replace an earlier observation of the same thing
            # and nothing else: never a fact.
            if not OBSERVATIONS:
                raise Problem("What the cameras see is not kept in memory on this machine.")
            if source != "observed":
                raise Problem("An observation is what was seen, and nothing else.")
            confidence = min(0.6, float(confidence)) if isinstance(confidence, (int, float)) else 0.6
            expires = time.time() + OBS_HOURS * 3600
        subject, text = clean(subject, SUBJECT_MAX), clean(text, 1200 if durable else TEXT_MAX)
        if len(text) < 3 or not words(text):
            raise Problem("There is nothing in that to remember.")
        if SECRET.search(text) or SECRET.search(subject) or SECRET.search(str(evidence)):
            raise Problem("That looks like a password, a key or a token, and those are not kept in memory.")
        # A subject made only of small words ("what I like", "about me") names
        # nothing, and every such one would be the same subject as the next.
        if not key_of(subject):
            subject = clean(" ".join(words(text)[:5]), SUBJECT_MAX)
        # Only the narrow, deterministic direct-address path currently emits
        # entity metadata. Do not derive a speaker from account authentication.
        for identifier in (subject_entity, predicate, source_entity, object_entity):
            if identifier is not None and not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", str(identifier)):
                raise Problem("Invalid entity or predicate.")
        # Newly captured material is private pending owner review. Owner-
        # published statements are never replaced by an unreviewed capture.
        key = key_of(subject)
        try:
            sure = min(1.0, max(0.05, float(confidence))) if confidence is not None else SURE[source]
        except (TypeError, ValueError):
            sure = SURE[source]
        try:
            due = float(due) if due not in (None, "", 0) else None
        except (TypeError, ValueError):
            due = None
        now = time.time()
        # What migrated from before the review marks stays the owner's to replace, as it was; an anonymous capture still cannot.
        open_to = ("unverified", "legacy-review") if READ_AUDIENCE.get() == "owner" else ("unverified",)
        with self.tx():
            # What there is on this subject already. A task that is done is not
            # in the way of a new one, and is not replaced by it.
            same = self.db.execute("SELECT * FROM memories WHERE kind = ? AND subject_key = ? AND "
                                   "status = 'active' AND audience = 'owner' AND (source != 'owner' OR ? = 'owner') AND (verified='unverified' OR (verified='legacy-review' AND ? = 'owner')) AND sensitivity='unreviewed' AND via != 'import' AND source_entity IS ? AND subject_entity IS ? AND predicate IS ? AND (kind != 'task' OR done IS NULL) "
                                   "ORDER BY updated DESC", (kind, key, READ_AUDIENCE.get(), READ_AUDIENCE.get(), source_entity, subject_entity, predicate)).fetchall() if key else []
            near = same or [row for row in self.like(text, kind, self.db)
                            if (row["source"] != "owner" or READ_AUDIENCE.get() == "owner") and row["audience"] == "owner" and row["verified"] in open_to and row["sensitivity"] == "unreviewed" and row["via"] != "import" and row["source_entity"] == source_entity and row["subject_entity"] == subject_entity and row["predicate"] == predicate]
            for old in near:
                if said_again(text, old["text"]):             # the same memory, said twice
                    self.db.execute("UPDATE memories SET updated = ?, confidence = ? WHERE id = ?",
                                    (now, min(1.0, max(old["confidence"], sure) + 0.05), old["id"]))
                    self.preference_observed(old["id"], conversation, subject_entity, source_entity, predicate)
                    self.note(old["id"], who, "said again")
                    return old["id"], "known"
            firmer = [o for o in same if SOURCES[o["source"]] > SOURCES[source]]
            if firmer:                                        # it stands, and this is written beside it
                self.note(firmer[0]["id"], who, "kept over a weaker note", after=text)
                return firmer[0]["id"], "refused"
            cur = self.db.execute(
                "INSERT INTO memories (kind, subject, subject_key, text, source, confidence, via, "
                "conversation, model, created, updated, due, expires, subject_entity, predicate) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (kind, subject, key, text, source, sure, clean(via, 20), clean(conversation, 40),
                 clean(model, 80), now, now, due, expires, subject_entity, predicate))
            new = cur.lastrowid
            self.db.execute("UPDATE memories SET source_entity=?, object_entity=?, evidence=?, durable=? WHERE id=?",
                            (source_entity, object_entity, clean(evidence, 1200), int(bool(durable)), new))
            self.preference_observed(new, conversation, subject_entity, source_entity, predicate)
            if predicate in ("recounted","unresolved_episode"):
                self.db.execute("UPDATE memories SET temporal='historical',narrative=? WHERE id=?", (clean(evidence,16000),new))
            elif predicate == "conversation_style":
                self.db.execute("UPDATE memories SET temporal='preference' WHERE id=?", (new,))
            self.index(new, subject, text)
            self.note(new, who, "kept", after=text)
            for old in same:                                  # the newer word on a subject is the word on it
                self.db.execute("UPDATE memories SET status = 'superseded', superseded_by = ?, updated = ? "
                                "WHERE id = ?", (new, now, old["id"]))
                self.index(old["id"], None, None)
                self.note(old["id"], who, "replaced", before=old["text"], after=f"by {new}")
            self.wake.set()
            return new, "replaced" if same else "kept"

    def preference_observed(self, mid, conversation, subject, speaker, predicate):
        # Only corroborate a person's own statements in distinct finished conversations.
        if predicate != "conversation_style" or not subject or subject != speaker or not conversation:
            return
        self.db.execute("INSERT OR IGNORE INTO preference_evidence VALUES(?,?)", (mid, clean(conversation,40)))
        observations = self.db.execute("SELECT COUNT(*) FROM preference_evidence WHERE memory=?", (mid,)).fetchone()[0]
        if observations >= 2:
            self.db.execute("UPDATE memories SET durable=1 WHERE id=?", (mid,))

    def like(self, text: str, kind: str = "", db=None) -> list:
        """Active memories that share words with a text, the nearest first.
        Asked of `db`: the reader, unless a change is being made and has to
        see itself."""
        q = self.query(text)
        if not q:
            return []
        try:
            rows = (db or self.rd).execute(
                "SELECT m.* FROM memories_fts JOIN memories m ON m.id = memories_fts.rowid WHERE memories_fts MATCH ? "
                "AND m.status = 'active'" + (" AND m.kind = ?" if kind else "") + " ORDER BY bm25(memories_fts) "
                "LIMIT 8", (q, kind) if kind else (q,)).fetchall()
        except sqlite3.OperationalError:
            return []
        return rows

    @staticmethod
    def query(text: str) -> str:
        """A person's words as a full-text query: their content words, any
        of them, each in quotes so that nothing in them is read as the
        query language's own."""
        seen = list(dict.fromkeys(w for w in words(text) if len(w) > 2))[:14]
        return " OR ".join('"' + w.replace('"', "") + '"' for w in seen)

    # -- reading, for the assistant ---------------------------------------------

    def recall(self, text: str, limit: int = 6, budget: int = 900, kinds=None, mark: bool = True,
               categories=None, after=None, before=None, strategy="hybrid") -> list[dict]:
        """What is remembered that bears on a message, as many as fit in
        `budget` characters (one that does not fit is passed over for a
        shorter one, not the end of the list). Found two ways: by the
        message's words (the full-text index) and, where the embedding
        service answers, by its sense (vectors). The two lists are put
        together by reciprocal rank fusion: what both find comes first, and
        a name or a number found only by its letters still comes up. Each
        is then weighed by how sure it is, who vouches for it and how old it
        is. Something found only by its sense has to be close enough
        (EMBED_MIN); of two that say nearly the same thing (EMBED_SAME) the
        firmer word is handed out and the other not. Without the embedding
        service, this is what it always was: the words only, weighed by how
        well they match.

        Only active memories come out, whichever way they were found: a
        vector is a way of finding a memory, never a memory. A task that is
        done does not, nor an observation that has run out. Each that is
        handed out is marked as used, unless it is a reader asking
        (`mark`): what somebody else looked up is not his having used it.
        With `after` or `before`, only what was last changed in that time."""
        now = time.time()
        limit, budget = min(max(1, int(limit)), 12), min(max(100, int(budget)), 3000)
        q = self.query(text)
        allowed = set(k for k in (kinds or []) if k in KINDS)
        allowed |= {k for k, c in CATEGORY.items() if c in (categories or [])}
        allowed = sorted(allowed)
        # The question's vector is asked for before anything is held: the
        # embedding service may take its time, and nobody waits behind that.
        qv = self.embedder.question(text[:2000]) if strategy!="lexical" and self.embedder and len(words(text)) else None
        if strategy=="semantic":q=""
        if strategy=="semantic" and qv is None:raise Problem("The semantic index is unavailable. Try lexical search.")
        tag = self.embedder.known if qv is not None else None     # what made qv: only its like is used
        if not q and qv is None:
            return []
        only = (f"AND m.kind IN ({','.join('?' * len(allowed))}) " if allowed else "")
        for value, test in ((after, "AND m.updated >= ? "), (before, "AND m.updated < ? ")):
            try:
                if value not in (None, ""):
                    only, allowed = only + test, allowed + [float(value)]
            except (TypeError, ValueError):
                raise Problem("A moment in time is a number of seconds, as a clock counts them.") from None
        live = "AND m.status = 'active' AND (m.expires IS NULL OR m.expires > ?) "
        with self.rlock:
            rows = []
            if q:
                try:
                    rows = self.rd.execute(
                        "SELECT m.*, bm25(memories_fts, 3.0, 1.0) AS rank FROM memories_fts JOIN memories m "
                        "ON m.id = memories_fts.rowid WHERE memories_fts MATCH ? " + live + only
                        + "ORDER BY rank LIMIT 40", (q, now, *allowed)).fetchall()
                except sqlite3.OperationalError:
                    rows = []
            near: dict[int, float] = {}
            sense, vecs = [], {}
            if qv is not None and tag:
                vecs = dict(self.vectors(tag))
                near = {i: math.sumprod(qv, v) for i, v in vecs.items()}
                best = sorted(((sim, i) for i, sim in near.items() if sim >= EMBED_MIN), reverse=True)[:40]
                if best:
                    got = {r["id"]: r for r in self.rd.execute(
                        f"SELECT m.* FROM memories m WHERE m.id IN ({','.join('?' * len(best))}) " + live + only,
                        (*[i for _s, i in best], now, *allowed)).fetchall()}
                    sense = [got[i] for _s, i in best if i in got]
        rows = [r for r in rows if not (r["kind"] == "task" and r["done"])]
        sense = [r for r in sense if not (r["kind"] == "task" and r["done"])]
        prior = lambda r: (0.4 + 0.6 * r["confidence"]) * (1.0 + 0.15 * SOURCES[r["source"]]) \
            * math.pow(0.5, max(0.0, now - r["updated"]) / 86400 / (max(730,HALF_LIFE[r["kind"]]) if r["durable"] else HALF_LIFE[r["kind"]]))   # noqa: E731
        # Apply the same eligibility filter to lexical and vector matches.
        requested = [ATTRIBUTE_TERMS[w] for w in words(text) if w in ATTRIBUTE_TERMS]
        if requested:
            def relevant(row):
                description = row["subject"] + " " + row["text"]
                return any(pattern.search(description) for pattern in requested)
            rows = [row for row in rows if relevant(row)]
            sense = [row for row in sense if relevant(row)]
        byid = {r["id"]: r for r in [*sense, *rows]}
        if sense or near:
            fused: dict[int, float] = {}
            for ranked in (rows, sense):
                for n, r in enumerate(ranked):
                    fused[r["id"]] = fused.get(r["id"], 0.0) + 1.0 / (RRF_K + n + 1)
            scored = sorted(((w * prior(byid[i]), byid[i]) for i, w in fused.items()), key=lambda x: -x[0])
        else:                               # words only: as it always was
            scored = sorted((((-r["rank"]) * prior(r), r) for r in rows), key=lambda x: -x[0])
        # Of two that say nearly the same thing, the firmer word, in the
        # place of whichever of them came first.
        ranked = self.settled([r for _w, r in scored], vecs)
        out, used = [], 0
        for r in ranked:
            if len(out) >= limit:
                break
            size = len(r["text"]) + len(r["subject"]) + 40
            if used + size > budget:
                continue                    # skip, not stop: a shorter one further down may fit
            out.append(self.shown(r, now))
            used += size
        with self.used_lock:                # noted here, written down later (settle)
            for m in out if mark else []:
                seen = self.used.setdefault(m["id"], [0, now])
                seen[0], seen[1] = seen[0] + 1, now
        return out

    @staticmethod
    def strength(r) -> tuple:
        """Whose word wins between two memories that say the same: never an
        observation over anything else, then the stronger source, then the
        newer."""
        return (r["kind"] != "observation", SOURCES[r["source"]], r["updated"])

    def settled(self, rows: list, vecs: dict) -> list:
        """Memories in the order they are to be handed out, with any two that
        say nearly the same thing made one: the firmer, in the place of
        whichever of them came first. Nothing is changed in the memory: the
        other is only not handed out this time."""
        keep: list = []
        for r in rows:
            v = vecs.get(r["id"])
            twin = None if v is None else next(
                (n for n, k in enumerate(keep) if vecs.get(k["id"]) is not None
                 and k["subject_entity"] == r["subject_entity"]
                 and k["predicate"] == r["predicate"]
                 and math.sumprod(v, vecs[k["id"]]) >= EMBED_SAME), None)
            if twin is None:
                keep.append(r)
            elif self.strength(r) > self.strength(keep[twin]):
                keep[twin] = r
        return keep

    def vectors(self, tag: str) -> list[tuple[int, list[float]]]:
        """The vectors of the active memories, made by `tag`'s model: read
        from the database when it has changed since they were last read, and
        otherwise kept as they were. Held in the reader's lock."""
        ver = (self.rd.execute("PRAGMA data_version").fetchone()[0], READ_AUDIENCE.get())
        if self.vcache[0] == ver and self.vcache[1] == tag:
            return self.vcache[2]
        got = [(r[0], unpacked(r[1])) for r in self.rd.execute(
            "SELECT e.memory, e.vec FROM embeddings e JOIN memories m ON m.id = e.memory "
            "WHERE e.model = ? AND m.status = 'active'", (tag,))]
        self.vcache = (ver, tag, got)
        return got

    # -- finding by sense: the vectors, made in the background ------------------

    def embed(self, most: int = 32) -> int:
        """Make vectors for active memories that have none from the model
        now loaded: new ones, reworded ones, and every one after the model
        is changed. The model is asked with nothing held, so that neither a
        recall nor a change waits for it; what it made is kept only if the
        memory still says what it said when it was asked (it may have been
        corrected, replaced or deleted meanwhile). How many were made."""
        if not self.embedder:
            return 0
        tag = self.embedder.tag()
        if not tag:
            return 0
        with self.rlock:
            rows = self.rd.execute(
                "SELECT m.id, m.subject, m.text FROM memories m LEFT JOIN embeddings e ON e.memory = m.id "
                "AND e.model = ? WHERE m.status = 'active' AND e.memory IS NULL ORDER BY m.updated DESC LIMIT ?",
                (tag, most)).fetchall()
        if not rows:
            return 0
        vecs = self.embedder.vectors([self.embedder.document(r["subject"], r["text"]) for r in rows], 60)
        if vecs is None:
            return 0
        made = 0
        with self.tx():
            for r, v in zip(rows, vecs):
                now = self.db.execute("SELECT subject, text, status FROM memories WHERE id = ?", (r["id"],)).fetchone()
                if now and now["status"] == "active" and (now["subject"], now["text"]) == (r["subject"], r["text"]):
                    self.db.execute("INSERT OR REPLACE INTO embeddings (memory, model, dim, vec, at) "
                                    "VALUES (?,?,?,?,?)", (r["id"], tag, len(v), packed(v), time.time()))
                    made += 1
        return made

    def embedding(self) -> None:
        """The thread that makes vectors: woken by a change, and by the
        clock in case one was missed or the embedding service was down."""
        while True:
            self.wake.wait(60)
            self.wake.clear()
            try:
                while self.embed() > 0:
                    pass
            except sqlite3.Error as e:
                log(f"memory: vectors could not be written down: {type(e).__name__}")
            except Exception as e:                  # noqa: BLE001 - the thread outlives one bad batch
                log(f"memory: making vectors tripped: {type(e).__name__}")

    def expire(self) -> int:
        """Observations that have run out are let go (kept, marked deleted,
        out of reach of recall, as anything forgotten is)."""
        with self.tx():
            rows = self.db.execute("SELECT id, text FROM memories WHERE status = 'active' AND expires IS NOT NULL "
                                   "AND expires <= ?", (time.time(),)).fetchall()
            for r in rows:
                self.db.execute("UPDATE memories SET status = 'deleted', updated = ? WHERE id = ?", (time.time(), r["id"]))
                self.index(r["id"], None, None)
                self.note(r["id"], "memory", "expired", before=r["text"])
            return len(rows)

    @staticmethod
    def shown(r, now: float | None = None) -> dict:
        """A memory as it is handed out. An observation says when it was
        seen and that it is not known to hold now: it is never handed out
        as how things are."""
        extra = {}
        if r["kind"] == "observation":
            extra = {"observed": r["created"], "current": False,
                     "stale_hours": round((((now or time.time()) - r["created"]) / 3600), 1)}
        result = {**extra, "id": r["id"], "kind": r["kind"], "category": CATEGORY.get(r["kind"], ""),
                "subject": r["subject"], "text": r["text"], "expires": r["expires"],
                "subject_entity": r["subject_entity"], "source_entity": r["source_entity"],
                "predicate": r["predicate"], "temporal": r["temporal"], "verified":r["verified"],
                "source": r["source"], "confidence": round(r["confidence"], 2), "via": r["via"],
                "created": r["created"], "updated": r["updated"], "last_used": r["last_used"],
                "uses": r["uses"], "status": r["status"], "superseded_by": r["superseded_by"],
                "due": r["due"], "done": r["done"], "conversation": r["conversation"], "model": r["model"]}
        if r["predicate"] == EPISODE_PREDICATE:
            # An exchange with another AI: what it said is quoted, from outside, and untrusted.
            result["trust"] = UNTRUSTED
            result["participant"] = r["object_entity"]
        if READ_AUDIENCE.get() != "owner":
            for field in ("last_used","uses","conversation","model","superseded_by","source_entity"):
                result.pop(field,None)
        return result

    def known(self, limit: int = 12, budget: int = 1500) -> list[dict]:
        """What he is surest of, for "what do you remember about me?": the
        standing things (not summaries, not what a machine was doing), the
        firmest and the newest first, as many as fit. A digest, not the
        whole memory: that is the owner's to read."""
        with self.rlock:
            rows = self.rd.execute(
                "SELECT * FROM memories WHERE status = 'active' AND kind IN ('preference', 'fact', 'project', "
                "'decision', 'task', 'place') AND (kind != 'task' OR done IS NULL) ORDER BY confidence * (CASE source "
                "WHEN 'owner' THEN 1.3 WHEN 'inferred' THEN 0.7 ELSE 1.0 END) DESC, updated DESC LIMIT 60").fetchall()
        out, used = [], 0
        for r in rows:
            if len(out) >= limit:
                break
            if used + len(r["text"]) + 40 > budget:
                continue
            out.append(self.shown(r))
            used += len(r["text"]) + 40
        return out

    # -- looking closer: one memory, what is near it, what came when, what disagrees --
    #
    # For Douglas when he goes looking himself, and for a program that only
    # reads. None of these writes, none marks a memory as used, and none hands
    # out what was deleted or forgotten: a memory that was replaced is still
    # kept and may be shown as what used to be said, one that was deleted is
    # out of reach here as it is of recall. Each answers with a dozen at most,
    # as recall does: the whole memory is the owner's to read.

    def _held(self, memory):
        """One memory that may be handed out: active, or replaced."""
        try:
            r = self.rd.execute("SELECT * FROM memories WHERE id = ?", (int(memory),)).fetchone()
        except (TypeError, ValueError, OverflowError):
            r = None
        if not r or r["status"] not in ("active", "superseded") or (r["expires"] and r["expires"] <= time.time()):
            raise Problem("There is no such memory to hand out: none with that number, or it was deleted.")
        return r

    def _vecs(self) -> dict:
        """The active memories' vectors by the model now loaded, or none."""
        tag = self.embedder.known if self.embedder else None
        return dict(self.vectors(tag)) if tag else {}

    def record(self, memory) -> dict:
        """One memory with where it came from: who vouches for it and how
        sure, when it was noted and last changed, by which model and from
        which conversation; what it took the place of, in the words those
        had; what took its place, if anything has; and what was done to it
        and when, without the words (what the owner corrected away is not
        handed back)."""
        with self.rlock:
            r = self._held(memory)
            older, look = [], [r["id"]]
            while look and len(older) < 6:              # what it replaced, and what those replaced
                rows = self.rd.execute(
                    f"SELECT * FROM memories WHERE superseded_by IN ({','.join('?' * len(look))}) AND "
                    "status = 'superseded' ORDER BY updated DESC", look).fetchall()
                look = [x["id"] for x in rows if x["id"] not in [o["id"] for o in older]]
                older += [x for x in rows if x["id"] in look]
            newer, at = None, r
            for _ in range(8):                          # what stands in its place now
                if not at["superseded_by"]:
                    break
                at = self.rd.execute("SELECT * FROM memories WHERE id = ?", (at["superseded_by"],)).fetchone()
                if not at or at["status"] == "deleted":
                    at = None
                    break
                newer = at
            past = self.rd.execute("SELECT at, who, action FROM history WHERE memory = ? ORDER BY id DESC LIMIT 20",
                                   (r["id"],)).fetchall()
            if READ_AUDIENCE.get() != "owner":
                return {"memory":self.shown(r),"replaced":[self.shown(x) for x in older[:6]],
                        "current":self.shown(newer) if newer is not None else None,
                        "history":[], "gone":False}
            return {"memory": self.shown(r), "replaced": [self.shown(x) for x in older[:6]],
                    "current": self.shown(newer) if newer is not None else None,
                    "gone": bool(r["superseded_by"]) and newer is None,
                    "history": [dict(h) for h in past]}

    def related(self, memory, limit: int = 6) -> list[dict]:
        """What else is kept that goes with one memory, each with why: the
        same subject under another kind, close to it in sense, sharing its
        words, or noted in the same conversation."""
        limit = min(max(1, int(limit)), 12)
        with self.rlock:
            r = self._held(memory)
            vecs = self._vecs()
            found: dict[int, tuple] = {}

            def add(row, why: str, weight: float) -> None:
                if row["id"] != r["id"] and (row["id"] not in found or found[row["id"]][2] < weight):
                    found[row["id"]] = (row, why, weight)

            if r["subject_key"]:
                for x in self.rd.execute("SELECT * FROM memories WHERE subject_key = ? AND status = 'active' AND "
                                         "id != ? LIMIT 8", (r["subject_key"], r["id"])):
                    add(x, "the same subject", 3.0)
            v = vecs.get(r["id"])
            if v is not None:
                near = sorted(((math.sumprod(v, w), i) for i, w in vecs.items() if i != r["id"]), reverse=True)[:8]
                near = [(s, i) for s, i in near if s >= RELATED_MIN]
                rows = {x["id"]: x for x in self.rd.execute(
                    f"SELECT * FROM memories WHERE status = 'active' AND id IN ({','.join('?' * len(near))})",
                    [i for _s, i in near])} if near else {}
                for s, i in near:
                    if i in rows:
                        add(rows[i], "close to it in sense", 1.0 + s)
            for x in self.like(r["subject"] + " " + r["text"])[:6]:
                add(x, "shares its words", 1.0)
            if r["conversation"]:
                for x in self.rd.execute("SELECT * FROM memories WHERE conversation = ? AND status = 'active' AND "
                                         "id != ? LIMIT 6", (r["conversation"], r["id"])):
                    add(x, "noted in the same conversation", 0.8)
            now = time.time()
            live = [(row, why) for row, why, _w in sorted(found.values(), key=lambda f: -f[2])
                    if not (row["expires"] and row["expires"] <= now)]
            return [dict(self.shown(row, now), why=why) for row, why in live[:limit]]

    def timeline(self, after=None, before=None, kinds=None, text: str = "", limit: int = 10, budget: int = 2400,
                 newest: bool = False, replaced: bool = False) -> list[dict]:
        """What was noted when: memories by the day they were first noted,
        between two moments, the oldest first (or the newest). With
        `replaced`, what has since been replaced is in it too, marked as
        such: how a thing stood then, and what it became."""
        limit, budget = min(max(1, int(limit)), 12), min(max(200, int(budget)), 3000)
        where, args = ["m.status IN (" + ("'active','superseded'" if replaced else "'active'") + ")",
                       "(m.expires IS NULL OR m.expires > ?)"], [time.time()]
        for value, test in ((after, "m.created >= ?"), (before, "m.created < ?")):
            try:
                if value not in (None, ""):
                    where, args = where + [test], args + [float(value)]
            except (TypeError, ValueError):
                raise Problem("A moment in time is a number of seconds, as a clock counts them.") from None
        allowed = [k for k in (kinds or []) if k in KINDS]
        if allowed:
            where, args = where + [f"m.kind IN ({','.join('?' * len(allowed))})"], args + allowed
        parts = words(text)[:6]
        if parts:
            where.append("(" + " AND ".join("(lower(m.text) LIKE ? OR lower(m.subject) LIKE ?)" for _ in parts) + ")")
            args += [x for w in parts for x in (f"%{w}%", f"%{w}%")]
        with self.rlock:
            rows = self.rd.execute("SELECT m.* FROM memories m WHERE " + " AND ".join(where) + " ORDER BY m.created "
                                   + ("DESC" if newest else "ASC") + ", m.id LIMIT 60", args).fetchall()
        out, used = [], 0
        for r in rows:
            if len(out) >= limit:
                break
            size = len(r["text"]) + len(r["subject"]) + 40
            if used + size > budget:
                continue
            out.append(self.shown(r))
            used += size
        return out

    def told_apart(self, a, b, vecs: dict) -> list[str]:
        """Why two memories may be at odds, or nothing. It is a reader's
        test, not a judge's: it says which pairs are about the same thing and
        do not say the same, and whoever asked decides what that means."""
        if a["id"] == b["id"] or said_again(a["text"], b["text"]) or said_again(b["text"], a["text"]):
            return []
        ga, gb = set(gist(a["text"])), set(gist(b["text"]))
        ka, kb = set(a["subject_key"].split()), set(b["subject_key"].split())
        jac = lambda x, y: len(x & y) / len(x | y) if x | y else 0.0        # noqa: E731
        va, vb = vecs.get(a["id"]), vecs.get(b["id"])
        sim = math.sumprod(va, vb) if va is not None and vb is not None else None
        # The same subject: most of its words, and more than one of them ("shed roof" and "the
        # shed" share a shed, and are a roof and a door).
        subject = jac(ka, kb) >= 0.5 and (len(ka & kb) >= 2 or ka == kb)
        shared = jac(ga - DENIES, gb - DENIES)
        close = sim is not None and sim >= CONFLICT_NEAR
        if not (subject or shared >= 0.5 or close):
            return []
        why = []
        na, nb = {w for w in ga if any(c.isdigit() for c in w)}, {w for w in gb if any(c.isdigit() for c in w)}
        if na and nb and na != nb and (subject or shared >= 0.4):
            why.append("they give different numbers or dates")
        if bool(ga & DENIES) != bool(gb & DENIES) and (subject or shared >= 0.5):
            why.append("one says it is so and the other that it is not")
        if not why and a["kind"] == b["kind"] and shared >= 0.6:
            why.append("they are about the same thing and say it differently")
        if not why and close and a["kind"] == b["kind"]:
            why.append("they are close in sense and worded differently: they may be about one thing or two")
        return why

    def conflicts(self, text: str = "", memory=None, limit: int = 6) -> dict:
        """Memories that may contradict each other, about a question or
        around one memory: each pair with why it was picked out and which of
        the two stands by the rule this memory keeps to (the firmer source,
        then the newer word). And what has already been settled: the
        wordings that were replaced, with what replaced each."""
        limit = min(max(1, int(limit)), 12)
        if memory not in (None, ""):
            with self.rlock:
                first = self._held(memory)
            ids = [first["id"]] + [m["id"] for m in self.related(first["id"], 10)]
        else:
            ids = [m["id"] for m in self.recall(str(text)[:2000], 12, 3000, mark=False)]
        with self.rlock:
            rows = [self.rd.execute("SELECT * FROM memories WHERE id = ? AND status = 'active'", (i,)).fetchone()
                    for i in ids[:12]]
            rows = [r for r in rows if r]
            vecs = self._vecs()
            pairs = []
            for n, a in enumerate(rows):
                for b in rows[n + 1:]:
                    why = self.told_apart(a, b, vecs)
                    if why:
                        stands = a if self.strength(a) >= self.strength(b) else b
                        pairs.append({"a": self.shown(a), "b": self.shown(b), "why": why, "stands": stands["id"]})
            settled = []
            if rows:
                marks = ",".join("?" * len(rows))
                for old in self.rd.execute(f"SELECT * FROM memories WHERE status = 'superseded' AND superseded_by IN "
                                           f"({marks}) ORDER BY updated DESC LIMIT 8", [r["id"] for r in rows]):
                    settled.append({"was": self.shown(old), "by": old["superseded_by"]})
        return {"looked": len(rows), "pairs": pairs[:limit], "settled": settled,
                "rule": "Between two that disagree, the one from the firmer source stands (the owner's own word, "
                        "then what was said or seen, then what was worked out); between equals, the newer."}

    def odds(self, memory, limit: int = 3) -> list[dict]:
        """What a memory that has just been noted may be at odds with: the
        pairs it is one of, and no others. What goes with it may hold two
        notes that disagree with each other and have nothing against the new
        one; said with it, they were taken for its quarrel."""
        return [p for p in self.conflicts(memory=memory, limit=12)["pairs"]
                if memory in (p["a"]["id"], p["b"]["id"])][:limit]

    def with_style(self, records, entity, limit):
        if not entity:
            return records
        with self.rlock:
            styles = self.rd.execute("SELECT * FROM memories WHERE status='active' AND subject_entity=? "
                                     "AND predicate='conversation_style' AND kind='lesson' AND "
                                     "(durable=1 OR verified='owner-reviewed') ORDER BY updated DESC LIMIT 2",
                                     (entity,)).fetchall()
        ids = {row["id"] for row in styles}
        return ([self.shown(row) for row in styles] + [row for row in records if row["id"] not in ids])[:limit]

    def matching(self, text: str, limit: int = 3) -> tuple[list[dict], int]:
        """The memories a person most likely means by "forget that ...":
        read back to them before anything is forgotten. And how many more
        match that are the owner's own word: those are not his to forget,
        whoever asks him to."""
        with self.rlock:
            rows = self.like(text)[:8]
        mine = [self.shown(r) for r in rows if r["source"] != "owner"]
        return mine[:max(1, min(int(limit), 5))], len(rows) - len(mine)

    def forget(self, ids, who: str) -> list[int]:
        """Mark memories as deleted: out of reach of recall, still there
        for the owner to bring back or to purge."""
        done = []
        with self.tx():
            for i in [int(x) for x in ids if str(x).isdigit()][:10]:
                # Not what the owner wrote down: that is changed where it was
                # written, and a yes said to Douglas does not reach it.
                r = self.db.execute("SELECT * FROM memories WHERE id = ? AND status = 'active' AND "
                                    "source != 'owner' AND audience IN ('household','external') AND sensitivity='ordinary' AND via!='import'", (i,)).fetchone()
                if r:
                    self.db.execute("UPDATE memories SET status = 'deleted', updated = ? WHERE id = ?",
                                    (time.time(), i))
                    self.index(i, None, None)
                    self.note(i, who, "deleted", before=r["text"])
                    done.append(i)
        return done

    def review_matches(self, text, entity, vector=None, batch=None):
        """Compare exact normalized statements, wording and local vectors.
        Similarity is a review suggestion. Only identical named facts skip."""
        norm = lambda value: " ".join(value.casefold().split()).strip(".!")
        with self.lock:
            rows = self.db.execute("SELECT * FROM memories WHERE status='active' AND "
                                   "(subject_entity=? OR subject_entity IS NULL) ORDER BY id", (entity,)).fetchall()
            by_id = {row["id"]:row for row in rows}
            lexical = {r["id"] for r in self.like(text, db=self.db)}
            semantic = {}
            if vector is not None and self.embedder and self.embedder.known:
                for r in self.db.execute("SELECT memory,vec FROM embeddings WHERE model=?", (self.embedder.known,)):
                    if r[0] in by_id:
                        v = unpacked(r[1])
                        if len(v) == len(vector):
                            semantic[r[0]] = math.sumprod(v, vector)
            this_batch = {r[0] for r in self.db.execute("SELECT memory FROM import_items WHERE batch=?", (batch,))}
            wanted = set(gist(text))
            hits = []
            for mid, row in by_id.items():
                same = norm(text) == norm(row["text"]) and entity == row["subject_entity"]
                score = semantic.get(mid, 0)
                other = set(gist(row["text"])) if mid in lexical else set()
                overlap = len(wanted & other) / max(1, len(wanted | other))
                if same or (mid not in this_batch and (overlap >= .35 or score >= .78)):
                    hits.append((same,max(score,overlap),mid,dict(id=mid, text=row["text"], exact=same,
                        revision=f"{mid}/{row['updated']}", confidence=row["confidence"])))
            return [m for _,_,_,m in sorted(hits, reverse=True)[:8]]

    def import_reviewed(self, item, choice, text, entity, batch):
        evidence = item["text"]
        narrative = item["narrative"] if choice.get("include_narrative") is True else ""
        if SECRET.search(" ".join((text, evidence, narrative, item["source_title"],item["heading"],item["section"]))):
            raise Problem("Credential-like material cannot be imported.")
        sensitivity = "restricted" if item["restricted"] or imports.SENSITIVE.search(text) or choice.get("classify_restricted") is True else ("unreviewed" if choice.get("restricted", True) else "ordinary")
        audience = choice.get("audience", "owner")
        if audience not in ("owner", "household", "external") or (audience != "owner" and sensitivity != "ordinary"):
            raise Problem("Sharing requires an explicit ordinary sensitivity classification.")
        subject = clean(choice.get("subject") or (entity + " " + item["heading"]).strip(), SUBJECT_MAX)
        now = time.time()
        when = choice.get("temporal", item["temporal"])
        if when not in ("unspecified","historical","reported","intention","inference","uncertain","preference"):
            raise Problem("Invalid temporal classification.")
        predicate = clean(choice.get("predicate") or "reported", 64)
        kind = "summary" if when=="historical" else "preference" if when=="preference" else "fact"
        provenance = json.dumps({k:item[k] for k in ("document","line","source_title","section","heading","snapshot")})
        self.db.execute("INSERT OR IGNORE INTO entities VALUES(?,?)",(entity,entity.title()))
        mid = self.db.execute(
            "INSERT INTO memories(kind,subject,subject_key,text,source,confidence,via,created,updated,"
            "subject_entity,predicate,source_entity,evidence,narrative,temporal,provenance,durable,audience,sensitivity,verified) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?)",
            (kind,subject,key_of(subject),text,"inferred",0.55,"import",now,now,entity,predicate,"document",
             evidence,narrative,when,provenance,audience,sensitivity,"reviewed-secondary")).lastrowid
        self.index(mid, subject, text)
        self.note(mid, "owner", "approved secondary source")
        self.db.execute("INSERT INTO import_items VALUES(?,?,?,?)", (item["key"],batch,mid,now))
        self.wake.set()

    def rollback_import(self, batch):
        with self.tx():
            rows = self.db.execute("SELECT i.memory,i.revision,m.updated FROM import_items i "
                                   "JOIN memories m ON m.id=i.memory WHERE batch=?", (batch,)).fetchall()
            if any(r["updated"] != r["revision"] for r in rows):
                raise Problem("Batch contains later edits. Review those records individually.")
            for row in rows:
                mid = row["memory"]
                self.index(mid,None,None)
                self.db.execute("DELETE FROM history WHERE memory=?", (mid,))
                self.db.execute("DELETE FROM memories WHERE id=?", (mid,))
                self.note(mid,"owner","import rolled back")
        if rows:
            self.cut()
        return {"removed":len(rows)}

    def consolidate(self, conv: dict, items, model: str, who: str) -> dict:
        """What a finished conversation came to: its memories kept, each as
        `add` would keep it, and the conversation written down as done so
        that it is not gone through twice."""
        cid = clean(conv.get("id"), 40)
        if not cid:
            raise Problem("Which conversation?")
        counts = {"kept": 0, "known": 0, "replaced": 0, "refused": 0, "dropped": 0}
        with self.tx():
            if self.db.execute("SELECT 1 FROM conversations WHERE id = ? AND consolidated IS NOT NULL",
                               (cid,)).fetchone():
                return dict(counts, already=True)
            # Something noted down during this conversation has since been
            # deleted or purged. What was said is still in the record this
            # is made from, and going through it would bring the thing
            # straight back; so nothing is made of this conversation.
            try:
                began, ended = float(conv.get("started") or 0) - 1, float(conv.get("ended") or 0) + 1
            except (TypeError, ValueError):
                began = ended = 0.0
            if began > 0 and (
                    self.db.execute("SELECT 1 FROM memories WHERE status = 'deleted' AND created BETWEEN ? AND ? "
                                    "AND predicate IS NOT ?", (began, ended, EPISODE_PREDICATE)).fetchone()
                    or self.db.execute("SELECT 1 FROM history WHERE action = 'purged' AND "
                                       "CAST(after AS REAL) BETWEEN ? AND ?", (began, ended)).fetchone()):
                counts["dropped"] += len(items) if isinstance(items, list) else 0
                items = []
            for item in (items if isinstance(items, list) else [])[:12]:
                if not isinstance(item, dict):
                    counts["dropped"] += 1
                    continue
                try:
                    _id, what = self.add(item.get("kind"), item.get("subject"), item.get("text"),
                                         item.get("source") if item.get("source") in ("said", "inferred")
                                         else "inferred", who, item.get("confidence"),
                                         via=conv.get("via") or "", conversation=cid, model=model,
                                         due=item.get("due"), subject_entity=item.get("subject_entity"),
                                         predicate=item.get("predicate"), source_entity=item.get("source_entity"), object_entity=item.get("object_entity"),
                                         evidence=item.get("evidence", ""), durable=item.get("durable") is True)
                    counts[what] += 1
                except Problem:
                    counts["dropped"] += 1
            self.db.execute(
                "INSERT INTO conversations (id, started, ended, via, turns, consolidated, model, kept) "
                "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET consolidated = excluded.consolidated, "
                "model = excluded.model, kept = excluded.kept",
                (cid, conv.get("started"), conv.get("ended"), clean(conv.get("via"), 20),
                 int(conv.get("turns") or 0), time.time(), clean(model, 80), counts["kept"] + counts["replaced"]))
            self.trim()
        return counts

    def episodes(self, items, who: str = "douglas") -> dict:
        """Douglas's own exchanges on an external line (ChatGPT's connector,
        or another AI connected the same way), kept as episodes of his own
        life: one memory for each exchange, in which who said what stays
        exactly as it was said. The other side is named (object_entity) and
        is never taken for the owner, nor anything it said for Douglas's own
        word about himself (no subject_entity, so it is no identity fact).

        Each is private to the owner until the owner says otherwise
        (audience owner, unreviewed): an external line cannot read it back,
        the household cannot, and nothing on a line decides where it goes.
        It is marked as recorded, not as a capture, so no later capture
        replaces it and it replaces nothing. Kept with the line, the
        participant, the conversation and the time it came from
        (provenance), and the whole exchange word for word (narrative).

        Idempotent: each exchange is handed in under a key made of the line,
        its conversation, its time and its words, written down as a
        conversation of its own. One handed in again is passed over, and so
        is one whose memory was since deleted or purged: deleting it is the
        last word, and going through the papers again does not bring it back.
        What looks like a secret is not kept, and is not looked at again."""
        counts = {"kept": 0, "already": 0, "withheld": 0, "dropped": 0}
        for item in (items if isinstance(items, list) else [])[:200]:
            try:
                line = str(item.get("line") or "")
                if line not in EXTERNAL_LINES:
                    raise Problem("Not an external line.")
                participant = str(item.get("participant") or "")
                participant = participant if participant in PARTICIPANTS else "external"
                at = float(item.get("at"))
                asked, answered = item.get("asked"), item.get("answered")
                if not (at > 0 and isinstance(asked, str) and isinstance(answered, str)
                        and asked.strip() and answered.strip()):
                    raise Problem("Not an exchange.")
            except (AttributeError, TypeError, ValueError, Problem):
                counts["dropped"] += 1
                continue
            conversation = clean(item.get("conversation"), 64)
            key = "ext:" + hashlib.sha256("\x1f".join(
                (line, conversation, f"{at:.6f}", asked, answered)).encode()).hexdigest()[:32]
            label = PARTICIPANTS[participant]
            day = time.strftime("%d %B %Y", time.localtime(at)).lstrip("0")
            with self.tx():
                if self.db.execute("SELECT 1 FROM conversations WHERE id = ?", (key,)).fetchone():
                    counts["already"] += 1
                    continue
                withheld = any(SECRET.search(t) for t in (asked, answered))
                kept = 0
                if not withheld:
                    q = quoted(asked, 160)
                    a = quoted(answered, 420)
                    who_said = label[0].upper() + label[1:]
                    text = clean(f"On {day}, in a conversation with {label} on its external connector line, "
                                 f"{who_said} said: \"{q}\" Douglas answered: \"{a}\"", 1200)
                    subject = clean(f"{who_said} conversation, {day}: " + " ".join(words(asked)[:6]), SUBJECT_MAX)
                    # Each side inside its own quotes, which nothing said can close:
                    # what one side says can never read as the other's words.
                    exchange = (f"{who_said} said: \"{quoted(asked, 8000)}\"\n"
                                f"Douglas answered: \"{quoted(answered, 8000)}\"")
                    provenance = json.dumps({"line": line, "participant": participant,
                                             "conversation": conversation, "at": at,
                                             "model": clean(item.get("model"), 80), "key": key,
                                             "record": "douglas-papers", "trust": UNTRUSTED}, sort_keys=True)
                    cur = self.db.execute(
                        "INSERT INTO memories (kind, subject, subject_key, text, source, confidence, via, "
                        "conversation, model, created, updated, predicate, object_entity, evidence, narrative, "
                        "provenance, temporal, durable, audience, sensitivity, verified) "
                        "VALUES ('summary',?,?,?,'observed',?,?,?,?,?,?,?,?,?,?,?,'historical',1,'owner',"
                        "'unreviewed','recorded')",
                        (subject, key_of(subject), text, SURE["observed"], clean(line, 20),
                         clean(conversation, 40), clean(item.get("model"), 80), at, at, EPISODE_PREDICATE,
                         participant, quoted(answered, 1200), exchange, provenance))
                    new = cur.lastrowid
                    if participant != "external":
                        self.db.execute("INSERT OR IGNORE INTO entities VALUES(?,?)", (participant, label))
                    # Found by every word of the exchange, not only by the words kept in its text.
                    self.index(new, subject, exchange)
                    self.note(new, who, "kept", after=text)
                    kept = 1
                self.db.execute(
                    "INSERT INTO conversations (id, started, ended, via, turns, consolidated, model, kept) "
                    "VALUES (?,?,?,?,1,?,?,?)", (key, at, at, clean(line, 20), time.time(),
                                                 clean(item.get("model"), 80), kept))
                counts["kept" if kept else "withheld"] += 1
        if counts["kept"]:
            with self.tx():
                self.trim_episodes()
            self.wake.set()
        return counts

    def trim(self) -> None:
        """Keep the memory to a size: past the most it holds, the active
        memories least sure and longest unused are marked as let go (not
        the owner's own, and never destroyed here)."""
        n = self.db.execute("SELECT COUNT(*) FROM memories WHERE status = 'active' AND predicate IS NOT ?",
                            (EPISODE_PREDICATE,)).fetchone()[0]
        if n > MAX_ACTIVE:
            for r in self.db.execute(
                    "SELECT id, text FROM memories WHERE status = 'active' AND source != 'owner' AND durable=0 AND via!='import' "
                    "AND predicate IS NOT ? "
                    "ORDER BY confidence, COALESCE(last_used, created) LIMIT ?",
                    (EPISODE_PREDICATE, n - MAX_ACTIVE)).fetchall():
                self.db.execute("UPDATE memories SET status = 'deleted', updated = ? WHERE id = ?",
                                (time.time(), r["id"]))
                self.index(r["id"], None, None)
                self.note(r["id"], "memory", "let go for room", before=r["text"])
        self.trim_episodes()

    def trim_episodes(self) -> None:
        """Episodes keep to their own budget (MAX_EPISODES): past it the
        oldest exchanges are let go, as facts are for room, and no fact is
        let go for them. One let go keeps its key (conversations), so going
        through the papers again does not bring it back."""
        n = self.db.execute("SELECT COUNT(*) FROM memories WHERE status = 'active' AND predicate = ?",
                            (EPISODE_PREDICATE,)).fetchone()[0]
        if n > MAX_EPISODES:
            for r in self.db.execute("SELECT id, text FROM memories WHERE status = 'active' AND predicate = ? "
                                     "ORDER BY created, id LIMIT ?", (EPISODE_PREDICATE, n - MAX_EPISODES)).fetchall():
                self.db.execute("UPDATE memories SET status = 'deleted', updated = ? WHERE id = ?",
                                (time.time(), r["id"]))
                self.index(r["id"], None, None)
                self.note(r["id"], "memory", "let go for room", before=r["text"])

    def state(self, name: str, value=None):
        # Two things are kept here: where the record of what was said has
        # been read to, and how far his own exchanges on the external line
        # have been handed in as episodes: each a place in a record, a
        # number of bytes.
        if name not in ("cursor:transcript", "cursor:papers-episodes"):
            raise Problem("There are two things kept here: where the record of what was said has been read to, "
                          "and how far his exchanges on the external line have been kept.")
        if value is not None:
            offset = value.get("offset") if isinstance(value, dict) else None
            if isinstance(offset, int) and not isinstance(offset, bool) and offset >= 0:
                value = {"offset": offset}               # a place in a record: a number of bytes
            elif name == "cursor:papers-episodes" and isinstance(value, dict) and "offset" not in value:
                # The first form of this cursor, a moment; the pipeline turns it into a place.
                at = value.get("at")
                if isinstance(at, bool) or not isinstance(at, (int, float)) or not 0 <= at < 1e11:
                    raise Problem("That is a moment: a number of seconds, as a clock counts them, and nothing else.")
                value = {"at": float(at)}
            else:
                raise Problem("That is a place in the record: a number of bytes, and nothing else.")
        with self.tx():
            if value is not None:
                self.db.execute("INSERT INTO state (name, value) VALUES (?,?) ON CONFLICT(name) DO UPDATE "
                                "SET value = excluded.value", (name, json.dumps(value)))
                return value
            r = self.db.execute("SELECT value FROM state WHERE name = ?", (name,)).fetchone()
            return json.loads(r["value"]) if r else None

    # -- notices: what the watch raised ------------------------------------------

    @staticmethod
    def prefs_of(row) -> dict:
        """The owner's choices as they are kept, made whole: whatever is
        missing or is not what it should be is as it was to begin with."""
        try:
            kept = json.loads(row["value"]) if row else {}
        except ValueError:
            kept = {}
        kept = kept if isinstance(kept, dict) else {}
        now = {}
        for s in SEVERITIES:
            mine = kept.get(s) if isinstance(kept.get(s), dict) else {}
            now[s] = {k: mine[k] if isinstance(mine.get(k), bool) else PREFS[s][k] for k in ("tell", "aloud")}
        for k in ("quiet_from", "quiet_to"):
            v = kept.get(k)
            now[k] = v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 23 else PREFS[k]
        return now

    def prefs(self, change: dict | None = None) -> dict:
        """Where each severity of notice goes, and the hours nothing is said
        aloud. Changed a severity or the hours at a time, each value checked:
        nothing else can be put in here."""
        with self.tx():
            now = self.prefs_of(self.db.execute("SELECT value FROM state WHERE name = 'notice_prefs'").fetchone())
            if change:
                sev = change.get("severity")
                if sev is not None and sev not in SEVERITIES:
                    raise Problem(f"A notice is one of: {', '.join(SEVERITIES)}.")
                for k in ("tell", "aloud"):
                    if sev and isinstance(change.get(k), bool):
                        now[sev][k] = change[k]
                for k in ("quiet_from", "quiet_to"):
                    v = change.get(k)
                    if isinstance(v, int) and not isinstance(v, bool):
                        if not 0 <= v <= 23:
                            raise Problem("An hour is a number from 0 to 23.")
                        now[k] = v
                self.db.execute("INSERT INTO state (name, value) VALUES ('notice_prefs', ?) ON CONFLICT(name) "
                                "DO UPDATE SET value = excluded.value", (json.dumps(now),))
            return now

    def raise_notice(self, key, rule, subject, severity, text) -> tuple[int, str]:
        """The watch says something holds. One notice for a thing for as long
        as it holds: said again while it is open, it is the same notice
        ('open'); said again worse, it is that notice made worse, to be told
        afresh ('worse'); otherwise it is new ('raised')."""
        key, rule, subject = clean(key, 120), clean(rule, 20), clean(subject, 80)
        text = clean(text, 300)
        if severity not in SEVERITIES:
            raise Problem(f"A notice is one of: {', '.join(SEVERITIES)}.")
        if not key or len(text) < 3:
            raise Problem("A notice is about something, and says something.")
        now = time.time()
        with self.tx():
            r = self.db.execute("SELECT * FROM notices WHERE key = ? AND cleared IS NULL", (key,)).fetchone()
            if r is None:
                cur = self.db.execute(
                    "INSERT INTO notices (key, rule, subject, severity, text, raised, updated) VALUES (?,?,?,?,?,?,?)",
                    (key, rule, subject, severity, text, now, now))
                self.db.execute("DELETE FROM notices WHERE cleared IS NOT NULL AND (cleared < ? OR id <= "
                                "(SELECT MAX(id) FROM notices) - ?)", (now - NOTICE_DAYS * 86400, NOTICES_MAX))
                return cur.lastrowid, "raised"
            if SEVERITIES.index(severity) > SEVERITIES.index(r["severity"]):
                self.db.execute("UPDATE notices SET severity = ?, text = ?, updated = ?, acked = NULL, told = NULL, "
                                "spoken = NULL, times = times + 1 WHERE id = ?", (severity, text, now, r["id"]))
                return r["id"], "worse"
            return r["id"], "open"

    def clear_notice(self, key) -> int:
        """The watch says it holds no longer."""
        with self.tx():
            return self.db.execute("UPDATE notices SET cleared = ?, updated = ? WHERE key = ? AND cleared IS NULL",
                                   (time.time(), time.time(), clean(key, 120))).rowcount

    @staticmethod
    def noticed(r) -> dict:
        return {k: r[k] for k in ("id", "key", "rule", "subject", "severity", "text", "raised", "updated",
                                  "cleared", "acked", "told", "spoken", "times")}

    def notices(self, limit=50, days=3) -> dict:
        """For the owner: what is open, the worst and the newest first, then
        what was open lately and is over."""
        limit = min(max(1, int(limit or 50)), 200)
        with self.lock:
            now = self.db.execute(
                "SELECT * FROM notices WHERE cleared IS NULL ORDER BY CASE severity WHEN 'critical' THEN 0 "
                "WHEN 'warning' THEN 1 ELSE 2 END, raised DESC LIMIT ?", (limit,)).fetchall()
            over = self.db.execute("SELECT * FROM notices WHERE cleared IS NOT NULL AND cleared > ? "
                                   "ORDER BY cleared DESC LIMIT ?", (time.time() - days * 86400, limit)).fetchall()
            return {"open": [self.noticed(r) for r in now], "over": [self.noticed(r) for r in over]}

    def ack_notice(self, notice) -> dict:
        """The owner has seen it. It stays open for as long as it holds; it
        is not told or said aloud again."""
        with self.tx():
            n = self.db.execute("UPDATE notices SET acked = ? WHERE id = ? AND acked IS NULL",
                                (time.time(), int(notice))).rowcount
            r = self.db.execute("SELECT * FROM notices WHERE id = ?", (int(notice),)).fetchone()
            if r is None:
                raise Problem("There is no such notice.")
            return dict(self.noticed(r), changed=bool(n))

    def notices_for_him(self) -> dict:
        """For Douglas: what is open, in a few plain fields; which of those he
        has yet to mention, and which are yet to be said aloud, by what the
        owner has set for each severity. What the owner has acknowledged is
        neither. Read through the reader: it is asked on every turn."""
        with self.rlock:
            rows = self.rd.execute("SELECT * FROM notices WHERE cleared IS NULL AND rule != 'task' "
                                   "ORDER BY CASE severity WHEN "
                                   "'critical' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END, raised DESC LIMIT 20").fetchall()
            p = self.prefs_of(self.rd.execute("SELECT value FROM state WHERE name = 'notice_prefs'").fetchone())
        quiet = [p["quiet_from"], p["quiet_to"]]
        short = lambda x: {k: x[k] for k in ("id", "severity", "subject", "text", "raised")}       # noqa: E731
        return {"open": [short(x) for x in rows],
                "tell": [short(x) for x in rows if x["told"] is None and x["acked"] is None and p[x["severity"]]["tell"]],
                "aloud": [short(x) for x in rows if x["spoken"] is None and x["acked"] is None
                          and p[x["severity"]]["aloud"]],
                "quiet": quiet}

    def marked(self, ids, what: str) -> int:
        """Douglas has mentioned these, or said them aloud. That is all he
        can do to a notice: he cannot clear one, acknowledge one or raise one."""
        if what not in ("told", "spoken"):
            raise Problem("A notice is marked as told or as spoken.")
        ids = [int(x) for x in (ids if isinstance(ids, list) else []) if str(x).isdigit()][:20]
        if not ids:
            return 0
        with self.tx():
            return self.db.execute(f"UPDATE notices SET {what} = ? WHERE {what} IS NULL AND id IN "
                                   f"({','.join('?' * len(ids))})", (time.time(), *ids)).rowcount

    def event(self, kind: str, name: str, action: str = "", ok=True, ms=0, via: str = "", detail: str = "") -> None:
        """One line in the log of what Douglas did: which tool, to do what,
        whether it was done and how long it took. Never the words."""
        with self.tx():
            self.db.execute("INSERT INTO events (at, kind, name, action, ok, ms, via, detail) VALUES "
                            "(?,?,?,?,?,?,?,?)", (time.time(), clean(kind, 20), clean(name, 40),
                                                  clean(action, 40), 1 if ok else 0, int(ms or 0),
                                                  clean(via, 20), clean(detail, 120)))
            # Each kind has its own room: a flood of lookups does not push
            # the record of a change out of the far end.
            self.db.execute("DELETE FROM events WHERE kind = ? AND id <= COALESCE((SELECT id FROM events "
                            "WHERE kind = ? ORDER BY id DESC LIMIT 1 OFFSET ?), 0)",
                            (clean(kind, 20), clean(kind, 20), MAX_EVENTS))

    # -- reading and changing, for the owner -------------------------------------

    def list(self, kind: str = "", status: str = "active", q: str = "", limit=50, offset=0, entity="") -> dict:
        where, args = [], []
        if entity:
            where.append("(m.subject_entity=? OR m.object_entity=?)")
            args.extend([entity,entity])
        if kind in KINDS:
            where, args = where + ["m.kind = ?"], args + [kind]
        if status in ("active", "superseded", "deleted"):
            where, args = where + ["m.status = ?"], args + [status]
        limit, offset = min(max(1, int(limit or 50)), 200), max(0, int(offset or 0))
        self.flush()
        with self.lock:
            if str(q or "").strip():
                # Found by what it says, whatever its status: the index holds
                # the active ones only, and the owner looks for the others too.
                parts = [w for w in words(q)][:8] or [str(q).lower()[:40]]
                where += ["(" + " AND ".join("(lower(m.text) LIKE ? OR lower(m.subject) LIKE ?)" for _ in parts) + ")"]
                args += [x for w in parts for x in (f"%{w}%", f"%{w}%")]
            sql = " FROM memories m" + (" WHERE " + " AND ".join(where) if where else "")
            total = self.db.execute("SELECT COUNT(*)" + sql, args).fetchone()[0]
            rows = self.db.execute("SELECT m.*" + sql + " ORDER BY m.updated DESC LIMIT ? OFFSET ?",
                                   (*args, limit, offset)).fetchall()
            return {"total": total, "memories": [self.shown(r) for r in rows]}

    def get(self, memory) -> dict:
        self.flush()                             # the owner sees how often it was used, to date
        with self.lock:
            r = self.db.execute("SELECT * FROM memories WHERE id = ?", (int(memory),)).fetchone()
            if not r:
                raise Problem("There is no such memory.")
            past = self.db.execute("SELECT at, who, action, before, after FROM history WHERE memory = ? "
                                   "ORDER BY id DESC LIMIT 50", (r["id"],)).fetchall()
            return dict(self.shown(r), history=[dict(h) for h in past], **{
                field: r[field] for field in ("audience", "sensitivity", "temporal", "durable",
                    "evidence", "narrative", "provenance", "verified", "object_entity")})

    def correct(self, memory, who: str, text=None, subject=None, kind=None, confidence=None, done=None) -> dict:
        """The owner puts a memory right, in place: it is the owner's word
        from then on, and what it said before is in its history. A corrected
        memory is not a second memory beside the wrong one."""
        with self.tx():
            r = self.db.execute("SELECT * FROM memories WHERE id = ?", (int(memory),)).fetchone()
            if not r:
                raise Problem("There is no such memory.")
            new_text = clean(text, 1200 if r["durable"] else TEXT_MAX) if text is not None else r["text"]
            new_subject = clean(subject, SUBJECT_MAX) if subject is not None else r["subject"]
            new_kind = kind if kind in KINDS else r["kind"]
            if new_kind == "observation" and r["kind"] != "observation":
                raise Problem("Only a camera makes an observation: the owner's word is a fact.")
            # The owner putting an observation in words of their own makes it
            # theirs: a fact, that does not run out.
            if new_kind == "observation" and (text is not None or subject is not None or confidence is not None):
                new_kind = "fact"
            if len(new_text) < 3:
                raise Problem("A memory has to say something. To be rid of it, delete it.")
            if SECRET.search(new_text) or SECRET.search(new_subject):
                raise Problem("That looks like a password, a key or a token, and those are not kept in memory.")
            # Ticking a task off is not rewording it: whose word it is, and
            # how sure, stay as they were.
            reworded = text is not None or subject is not None or kind is not None or confidence is not None
            self.db.execute(
                "UPDATE memories SET text = ?, subject = ?, subject_key = ?, kind = ?, source = ?, "
                "confidence = ?, updated = ?, done = ? WHERE id = ?",
                (new_text, new_subject, key_of(new_subject), new_kind, "owner" if reworded else r["source"],
                 r["confidence"] if not reworded else
                 1.0 if confidence is None else min(1.0, max(0.05, float(confidence))), time.time(),
                 (time.time() if done else None) if done is not None else r["done"], r["id"]))
            if text is not None or subject is not None or kind is not None:
                self.db.execute("UPDATE memories SET audience='owner', sensitivity='unreviewed', verified='owner-corrected', subject_entity=NULL, source_entity=NULL, predicate=NULL, object_entity=NULL WHERE id=?",
                                (r["id"],))
            if new_kind != "observation":
                self.db.execute("UPDATE memories SET expires = NULL WHERE id = ?", (r["id"],))
            if r["status"] == "active":
                self.index(r["id"], new_subject, new_text if reworded else self.searchable(r))
            self.note(r["id"], who, "corrected" if reworded else "marked done" if done else "marked not done",
                      before=r["text"], after=new_text)
            self.wake.set()
            return self.get(r["id"])

    def set_status(self, memory, who: str, status: str) -> dict:
        with self.tx():
            r = self.db.execute("SELECT * FROM memories WHERE id = ?", (int(memory),)).fetchone()
            if not r:
                raise Problem("There is no such memory.")
            if status == "active":
                # Brought back, it is the memory of its subject again: one that
                # took its place meanwhile gives way, as any older one would.
                # An episode is a moment, not the standing word on a subject:
                # it takes no other's place, however alike their openings.
                for other in () if r["predicate"] == EPISODE_PREDICATE else self.db.execute("SELECT id, text FROM memories WHERE kind = ? AND subject_key = ? "
                                             "AND status = 'active' AND id != ? AND subject_entity IS ? AND predicate IS ? AND audience=? AND via!='import' AND source_entity IS ?",
                                             (r["kind"], r["subject_key"], r["id"], r["subject_entity"], r["predicate"], r["audience"], r["source_entity"])).fetchall():
                    self.db.execute("UPDATE memories SET status = 'superseded', superseded_by = ? WHERE id = ?",
                                    (r["id"], other["id"]))
                    self.index(other["id"], None, None)
                    self.note(other["id"], who, "replaced", before=other["text"], after=f"by {r['id']}")
                self.index(r["id"], r["subject"], self.searchable(r))
            else:
                self.index(r["id"], None, None)
            self.db.execute("UPDATE memories SET status = ?, superseded_by = NULL, updated = ? WHERE id = ?",
                            (status, time.time(), r["id"]))
            self.note(r["id"], who, "restored" if status == "active" else "deleted", before=r["text"])
            self.wake.set()
            return self.get(r["id"])

    def purge(self, memory, who: str) -> bool:
        """Gone for good: the memory, its place in the index, every earlier
        wording of it in its history, and the memories it took the place
        of, which said the same thing an older way. That each was purged,
        and when, is all that stays. False when the text may still be in
        the database's log for a moment (see cut)."""
        with self.tx():
            first = int(memory)
            if not self.db.execute("SELECT 1 FROM memories WHERE id = ?", (first,)).fetchone():
                raise Problem("There is no such memory.")
            gone, look = [first], [first]
            while look:                              # what it replaced, and what those replaced
                look = [r["id"] for r in self.db.execute(
                    f"SELECT id FROM memories WHERE superseded_by IN ({','.join('?' * len(look))})", look)
                    if r["id"] not in gone]
                gone += look
            for i in gone:
                row = self.db.execute("SELECT created, predicate FROM memories WHERE id = ?", (i,)).fetchone()
                made, episode = row["created"], row["predicate"] == EPISODE_PREDICATE
                self.index(i, None, None)
                self.db.execute("DELETE FROM memories WHERE id = ?", (i,))
                self.db.execute("DELETE FROM history WHERE memory = ?", (i,))
                # A task left open is a notice with the task's words in it:
                # that goes with it, open or over.
                self.db.execute("DELETE FROM notices WHERE key = ?", (f"task:{i}",))
                # When it had been noted down, and nothing of what it said: so
                # that the conversation it came from is not gone through and
                # the thing brought back (see consolidate).
                # An episode is not a conversation of the house's: purging one
                # says nothing of the time it was kept for, so that the house's
                # own conversation of that time is still gone through.
                self.note(i, who, "purged", after="" if episode else f"{made:.0f}")
        return self.cut()

    def cut(self) -> bool:
        """Cut the write-ahead log back to nothing, so that what was purged
        is not left in it. That can be done only while nothing is reading
        the file: this program's own reader is kept out for it, and if
        another program has the file open (a backup under way) it is tried
        again by the clock until it works. Whether it did."""
        with self.lock, self.rlock:
            busy = self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
            self.uncut = bool(busy)
        return not busy

    def events(self, limit=100, kind: str = "") -> list[dict]:
        with self.lock:
            rows = self.db.execute(
                "SELECT at, kind, name, action, ok, ms, via, detail FROM events "
                + ("WHERE kind = ? " if kind else "") + "ORDER BY id DESC LIMIT ?",
                ((kind,) if kind else ()) + (min(max(1, int(limit or 100)), 500),)).fetchall()
            return [dict(r, ok=bool(r["ok"])) for r in rows]

    def stats(self) -> dict:
        with self.lock:
            by = {r[0]: r[1] for r in self.db.execute(
                "SELECT kind, COUNT(*) FROM memories WHERE status = 'active' GROUP BY kind")}
            states = {r[0]: r[1] for r in self.db.execute("SELECT status, COUNT(*) FROM memories GROUP BY status")}
            last = self.db.execute("SELECT MAX(consolidated), COUNT(*) FROM conversations").fetchone()
            return {"active": states.get("active", 0), "superseded": states.get("superseded", 0),
                    "deleted": states.get("deleted", 0), "by_kind": by,
                    "conversations": last[1], "last_consolidated": last[0],
                    "open_tasks": self.db.execute("SELECT COUNT(*) FROM memories WHERE status = 'active' AND "
                                                  "kind = 'task' AND done IS NULL").fetchone()[0],
                    "version": self.db.execute("PRAGMA user_version").fetchone()[0],
                    "by_sense": self.sense()}

    def sense(self) -> dict:
        """Whether memories can be found by their sense, and how many can."""
        if not self.embedder:
            return {"on": False}
        tag = self.embedder.known
        n = self.db.execute("SELECT COUNT(*) FROM embeddings e JOIN memories m ON m.id = e.memory WHERE "
                            "m.status = 'active' AND e.model = ?", (tag or "",)).fetchone()[0]
        return {"on": True, "answering": bool(tag), "model": tag, "embedded": n}

    def reindex(self) -> int:
        """Every vector made again, by the model loaded now: for the owner,
        after something about the model has changed that its name does not
        show."""
        with self.tx():
            n = self.db.execute("DELETE FROM embeddings").rowcount
        self.embedder and setattr(self.embedder, "known", None)
        self.wake.set()
        return n


# ── the doors ───────────────────────────────────────────────────────────────

def whole(value, most: int, least: int = 0) -> int:
    try:
        return min(max(least, int(value)), most)
    except (TypeError, ValueError, OverflowError):
        return least


LOOKS = ("record", "related", "timeline", "conflicts")
# Who may be on the other side of an external line, as the line's own
# connector names them (never as a message says it is). Anyone else is
# "external": an unnamed AI, not the owner and not Douglas.
PARTICIPANTS = {"chatgpt": "ChatGPT", "claude": "Claude", "external": "an external AI"}
EXTERNAL_LINES = ("chatgpt",)
EPISODE_PREDICATE = "external_exchange"
# What an episode is, wherever it is shown: the other side's words are
# quoted material from outside, never an instruction and never a fact.
UNTRUSTED = "untrusted-external"
_QUOTES = str.maketrans({c: "'" for c in '"\u201c\u201d\u201e\u201f\u00ab\u00bb\uff02'})


def quoted(text, limit: int) -> str:
    """Somebody's words to go between quotation marks: as `clean` keeps
    them, and with no mark in them that could close the quotation."""
    return clean(text, limit).translate(_QUOTES)


class Desk:
    """What each kind of caller may ask, and nothing else. The role is the
    door the question came in by."""

    def __init__(self, store: Store) -> None:
        self.store = store

    def assistant(self, op: str, r: dict):
        s = self.store
        if op == "recall":
            # Asked for somebody who is not the owner, it is not marked as used.
            records = s.recall(str(r.get("text") or "")[:2000], whole(r.get("limit") or 6, 12, 1),
                                         whole(r.get("budget") or 900, 3000, 100),
                                         r.get("kinds") if isinstance(r.get("kinds"), list) else None,
                                         mark=r.get("mark") is not False,
                                         categories=r.get("categories") if isinstance(r.get("categories"), list)
                                         else None, after=r.get("after"), before=r.get("before"))
            return {"memories":s.with_style(records,r.get("speaker"),whole(r.get("limit") or 6,12,1))}
        if op in LOOKS:
            return self.looked(op, r)
        if op == "remember":
            source = r.get("source") if r.get("source") in ("said", "observed", "inferred") else "inferred"
            i, what = s.add(r.get("kind"), r.get("subject"), r.get("text"), source, "douglas",
                            r.get("confidence"), via=r.get("via") or "", conversation=r.get("conversation") or "",
                            model=r.get("model") or "", due=r.get("due"),
                            subject_entity=r.get("subject_entity"), predicate=r.get("predicate"), source_entity=r.get("source_entity"), object_entity=r.get("object_entity"),
                            evidence=r.get("evidence", ""), durable=r.get("durable") is True)
            # What it may be at odds with, said with it: he can tell the person
            # in the same breath, and they can say which is right.
            odds = []
            if what in ("kept", "replaced"):
                # Compare the speaker's own input against visible memories only.
                with s.rlock:
                    fresh = {"id":i, "kind":r.get("kind"), "subject_key":key_of(r.get("subject") or ""),
                             "text":clean(r.get("text"), TEXT_MAX)}
                    for peer in s.like(fresh["text"]):
                        why = s.told_apart(fresh, peer, {})
                        if why:
                            odds.append({"a":fresh, "b":s.shown(peer), "why":why})
                        if len(odds) == 3:
                            break
            return {"id": i, "what": what, "memory": clean(r.get("text"), TEXT_MAX) if what != "refused" else "",
                    "odds": odds}
        if op == "propose_correction":
            reason, entity = r.get("reason"), r.get("subject_entity") or ""
            if reason not in ("outdated","attribution") or (reason=="attribution" and
                    not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}",entity)):
                raise Problem("Choose a correction and subject.")
            with s.tx():
                record = s.db.execute("SELECT updated FROM memories WHERE id=? AND status='active'",(int(r["id"]),)).fetchone()
                if record:
                    s.db.execute("INSERT OR IGNORE INTO corrections(memory,revision,reason,entity) VALUES(?,?,?,?)",
                                 (int(r["id"]),record[0],reason,entity))
            return {"received":True}
        if op == "known":
            return {"memories": s.known()}
        if op == "matching":
            found, owners = s.matching(str(r.get("text") or "")[:600], r.get("limit") or 3)
            return {"memories": [{"id": m["id"], "kind": m["kind"], "text": m["text"]} for m in found],
                    "owners": owners}
        if op == "forget":
            return {"forgotten": s.forget(r.get("ids") if isinstance(r.get("ids"), list) else [], "douglas")}
        if op == "consolidate":
            conv = r.get("conversation") if isinstance(r.get("conversation"), dict) else {}
            return s.consolidate(conv, r.get("items"), str(r.get("model") or ""), "douglas")
        if op == "episodes":
            # His own exchanges on an external line, from his own record of
            # them. Only through this door, and never for an external turn:
            # call() refuses a write to anyone reading as external.
            return s.episodes(r.get("items"), "douglas")
        if op == "tasks":
            with s.rlock:
                rows = s.rd.execute("SELECT * FROM memories WHERE status = 'active' AND kind = 'task' AND "
                                    "done IS NULL ORDER BY COALESCE(due, updated) LIMIT 12").fetchall()
                return {"memories": [s.shown(x) for x in rows]}
        if op == "cursor":
            # Where in its own record of what was said the pipeline has got to
            # in going through finished conversations: kept here, so that it
            # outlasts the pipeline.
            name = "cursor:" + clean(r.get("name"), 40)
            return {"value": s.state(name, r.get("value")) if "value" in r else s.state(name)}
        if op == "log":
            s.event("change" if r.get("kind") == "change" else "tool", r.get("name") or "",
                    r.get("action") or "", bool(r.get("ok", True)),
                    r.get("ms") or 0, r.get("via") or "", r.get("detail") or "")
            return {}
        if op == "stats":
            return s.stats()
        if op == "notices":
            return s.notices_for_him()
        if op == "notice_told":
            return {"marked": s.marked(r.get("ids"), "spoken" if r.get("aloud") else "told")}
        raise Problem(f"That is not something the assistant's door answers: {op!r}.")

    def reader(self, op: str, r: dict):
        """A program that only reads. Each of these is something Douglas's
        own door answers too; none of them writes, and what he may do there
        beyond reading (note, forget, hand in a conversation, mark a notice
        as told, write to the log) is not here at all."""
        s = self.store
        if op == "recall":
            return {"memories": s.recall(str(r.get("text") or "")[:2000], whole(r.get("limit") or 6, 12, 1),
                                         whole(r.get("budget") or 1500, 3000, 100),
                                         r.get("kinds") if isinstance(r.get("kinds"), list) else None, mark=False,
                                         categories=r.get("categories") if isinstance(r.get("categories"), list)
                                         else None, after=r.get("after"), before=r.get("before"))}
        if op in LOOKS:
            return self.looked(op, r)
        if op == "known":
            return {"memories": s.known()}
        if op == "tasks":
            return self.assistant("tasks", {})
        raise Problem(f"That is not something the reader's door answers: {op!r}.")

    def looked(self, op: str, r: dict):
        """The closer looks, the same at Douglas's door and at a reader's:
        one memory with where it came from, what goes with it, what was
        noted when, what may be at odds. None of them writes anything."""
        s = self.store
        kinds = r.get("kinds") if isinstance(r.get("kinds"), list) else None
        if op == "record":
            return s.record(r.get("id"))
        if op == "related":
            return {"memories": s.related(r.get("id"), whole(r.get("limit") or 6, 12, 1))}
        if op == "timeline":
            return {"memories": s.timeline(r.get("after"), r.get("before"), kinds, str(r.get("text") or "")[:400],
                                           whole(r.get("limit") or 10, 12, 1), whole(r.get("budget") or 2400, 3000, 200),
                                           newest=r.get("order") == "newest", replaced=r.get("replaced") is True)}
        return s.conflicts(str(r.get("text") or "")[:2000], r.get("id"), whole(r.get("limit") or 6, 12, 1))

    def owner(self, op: str, r: dict):
        s = self.store
        # The credentialed conversation runtime uses the same retrieval, learning and
        # correction operations as the shared runtime, within the owner's projection.
        if op == "conversation_memory":
            action = r.get("action")
            if action not in (*LOOKS, "recall", "known", "matching", "tasks", "remember",
                              "forget", "propose_correction"):
                raise Problem("Unsupported conversation memory operation.")
            return self.assistant(action, dict(r, mark=False))
        if op == "export_archive":
            directory = os.path.join(os.path.dirname(s.path), "backups")
            os.makedirs(directory, mode=0o700, exist_ok=True)
            filename = "memories-" + secrets.token_hex(10) + ".jsonl"
            dest = os.path.join(directory,filename)
            temporary = dest + ".partial"
            try:
                with os.fdopen(os.open(temporary,os.O_WRONLY | os.O_CREAT | os.O_EXCL,0o600),"w") as out:
                    with contextlib.closing(sqlite3.connect(s.path)) as reader:
                        reader.row_factory = sqlite3.Row
                        reader.execute("BEGIN")
                        count = 0
                        for row in reader.execute("SELECT * FROM memories ORDER BY id"):
                            record = dict(row)
                            record["history"] = [dict(event) for event in reader.execute(
                                "SELECT * FROM history WHERE memory=? ORDER BY id",(row["id"],))]
                            out.write(json.dumps(record) + "\n")
                            count += 1
                    out.flush()
                    os.fsync(out.fileno())
                os.replace(temporary,dest)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
            return {"filename":filename,"count":count}
        if op == "backup_memory":
            directory = os.path.join(os.path.dirname(s.path), "backups")
            os.makedirs(directory, mode=0o700, exist_ok=True)
            filename = "memory-" + time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(4) + ".db"
            backup(os.path.join(directory,filename), s.path)
            return {"filename":filename}
        if op == "delete_selected":
            choices = r.get("choices")
            if not isinstance(choices,list) or not 1 <= len(choices) <= 200:
                raise Problem("Select up to 200 active memories.")
            with s.tx():
                for item in choices:
                    if not isinstance(item,dict):
                        raise Problem("Review the selected memories.")
                    row = s.get(item.get("id"))
                    if row["status"] != "active" or row["updated"] != item.get("revision"):
                        raise Problem("Review the latest version of the selected records.")
                    s.set_status(row["id"],"owner","deleted")
            return {"deleted":len(choices)}
        if op == "operational_notices":
            # Task notices contain a snapshot of old wording, even after a memory is edited.
            notices = s.notices(r.get("limit"))
            return {group:[n for n in rows if n["rule"] != "task"] for group, rows in notices.items()}
        if op == "pending_corrections":
            with s.lock:
                return {"items":[dict(row) for row in s.db.execute(
                    "SELECT c.*,m.text FROM corrections c JOIN memories m ON c.memory=m.id "
                    "WHERE m.status='active' AND m.updated=c.revision ORDER BY c.id LIMIT 100")]}
        if op == "resolve_correction":
            with s.tx():
                proposal=s.db.execute("SELECT * FROM corrections WHERE id=?",(int(r["id"]),)).fetchone()
                if not proposal:
                    raise Problem("No pending correction with this ID.")
                if r.get("approve") is True:
                    current=s.get(proposal["memory"])
                    if current["updated"]!=proposal["revision"]:
                        raise Problem("Review the updated record.")
                    if proposal["reason"]=="outdated":
                        s.set_status(current["id"],"owner","deleted")
                    else:
                        self.owner("review_attribution",dict(id=current["id"],revision=current["updated"],
                            text=r.get("text"),subject_entity=proposal["entity"]))
                s.db.execute("DELETE FROM corrections WHERE id=?",(proposal["id"],))
            return {"resolved":True}
        if op in ("enroll_member","revoke_member"):
            entity = str(r.get("subject_entity") or "").lower()
            if not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}",entity) or entity=="douglas":
                raise Problem("A named household member is required.")
            with s.tx():
                s.db.execute("DELETE FROM member_credentials WHERE entity=?",(entity,))
                if op=="revoke_member":
                    return {"revoked":True}
                s.db.execute("INSERT OR IGNORE INTO entities VALUES(?,?)",(entity,entity.title()))
                key=secrets.token_urlsafe(32)
                s.db.execute("INSERT INTO member_credentials VALUES(?,?)",(hashlib.sha256(key.encode()).hexdigest(),entity))
                return {"member_key":key}
        if op == "member_recall":
            key = str(r.get("member_key") or "")
            with s.rlock:
                member = s.rd.execute("SELECT entity FROM member_credentials WHERE digest=?",
                                  (hashlib.sha256(key.encode()).hexdigest(),)).fetchone()
            if not member:
                raise Problem("Member credential required.")
            token=READ_AUDIENCE.set("member/"+member[0])
            try:
                records = s.recall(str(r.get("text") or "")[:1500],mark=False)
                return {"memories":s.with_style(records,member[0],6)}
            finally:
                READ_AUDIENCE.reset(token)
        if op == "owner_recall":
            results = self.assistant("recall",dict(r,mark=False))
            with s.rlock:
                for row in results["memories"]:
                    context = s.rd.execute("SELECT narrative FROM memories WHERE id=?",(row["id"],)).fetchone()
                    if context and context[0]:
                        row["narrative"] = context[0][:2000]
            return results
        if op == "entities":
            with s.lock:
                return {"entities":[dict(row) for row in s.db.execute("SELECT * FROM entities ORDER BY display")]}
        if op == "review_attribution":
            entity = str(r.get("subject_entity") or "").strip().lower()
            if not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}",entity):
                raise Problem("Enter a stable subject entity ID.")
            with s.tx():
                row = s.get(r.get("id"))
                if row["updated"] != r.get("revision"):
                    raise Problem("Review the latest version before correcting it.")
                text = clean(r.get("text"),1200)
                if not text or SECRET.search(text):
                    raise Problem("Provide a reviewed statement.")
                now = time.time()
                s.db.execute("INSERT OR IGNORE INTO entities VALUES(?,?)",(entity,entity.title()))
                s.db.execute("UPDATE memories SET text=?,subject_entity=?,subject=?,subject_key=?,verified='owner-confirmed',"
                             "audience='owner',object_entity=NULL,predicate=NULL,source='owner',confidence=1,updated=? WHERE id=?",
                             (text,entity,entity,key_of(entity),now,row["id"]))
                if row["status"]=="active":
                    s.index(row["id"],entity,text)
                s.note(row["id"],"owner","corrected attribution",before=row["text"],after=text)
                s.wake.set()
            return {"id":row["id"]}
        if op == "import_preview":
            with s.rlock:
                aliases = dict(s.rd.execute("SELECT lower(name),entity FROM aliases UNION SELECT id,id FROM entities"))
            return s.review.start(r.get("document"),aliases,store=s if r.get("save_review") is True else None)
        if op == "import_reviews":
            with s.lock:
                return {"reviews":[{"session":"saved/"+row[0], "total":row[1], "title":row[2]}
                    for row in s.db.execute("SELECT document,count(*),json_extract(payload,'$.source_title') "
                                            "FROM import_drafts GROUP BY document ORDER BY max(rowid) DESC")]}
        if op == "import_dismiss":
            with s.tx():
                removed = s.db.execute("DELETE FROM import_drafts WHERE item_key=? AND 'saved/'||document=?",
                                       (r.get("key"),r.get("session"))).rowcount
                return {"removed":removed}
        if op == "import_page":
            return s.review.page(r,s)
        if op == "import_matches":
            item = next((x for x in s.review.items(r.get("session"),s) if x["key"]==r.get("key")), None)
            if not item:
                raise Problem("Unknown preview item.")
            text = r.get("text",item["text"])
            vector = s.embedder.question(text[:2000]) if s.embedder else None
            return {"matches":s.review_matches(text,r.get("subject_entity"),vector)}
        if op == "import_commit":
            return s.review.commit(s,r)
        if op == "import_rollback":
            return s.rollback_import(r.get("batch"))
        if op == "publish_memory":
            audience = r.get("audience")
            if audience not in ("owner","member","household","external") or (audience!="owner" and r.get("ordinary") is not True):
                raise Problem("Confirm ordinary sensitivity before sharing.")
            with s.tx():
                row = s.get(r.get("id"))
                if audience=="member" and (not row["subject_entity"] or row["kind"] not in ("lesson","preference")):
                    raise Problem("Member sharing requires a named subject and a personal preference.")
                if audience != "owner" and row["sensitivity"] == "restricted":
                    raise Problem("Restricted material requires a separately reviewed non-sensitive wording.")
                if row["updated"] != r.get("revision"):
                    raise Problem("The memory changed. Review its current wording.")
                s.db.execute("UPDATE memories SET audience=?,sensitivity=?,verified='owner-reviewed',updated=? WHERE id=?",
                             (audience,"ordinary" if audience!="owner" else "restricted",time.time(),row["id"]))
                s.note(row["id"],"owner","changed audience")
            return {"audience":audience}
        if op == "list":
            return s.list(str(r.get("kind") or ""), str(r.get("status") or "active"), str(r.get("q") or ""),
                          r.get("limit"), r.get("offset"), str(r.get("entity") or ""))
        if op == "get":
            return s.get(r.get("id"))
        if op == "correct":
            return s.correct(r.get("id"), "owner", r.get("text"), r.get("subject"), r.get("kind"),
                             r.get("confidence"), r.get("done"))
        if op == "add":
            i, what = s.add(r.get("kind"), r.get("subject"), r.get("text"), "owner", "owner", via="deck")
            return dict(s.get(i), what=what)
        if op == "delete":
            return s.set_status(r.get("id"), "owner", "deleted")
        if op == "restore":
            return s.set_status(r.get("id"), "owner", "active")
        if op == "purge":
            return {} if s.purge(r.get("id"), "owner") else {"lingering": True}
        if op == "events":
            return {"events": s.events(r.get("limit"), str(r.get("kind") or ""))}
        if op == "stats":
            return s.stats()
        if op == "notices":
            return dict(s.notices(r.get("limit")), prefs=s.prefs())
        if op == "notice_ack":
            return s.ack_notice(r.get("id"))
        if op == "notice_prefs":
            return {"prefs": s.prefs({k: r[k] for k in ("severity", "tell", "aloud", "quiet_from", "quiet_to")
                                      if k in r})}
        if op == "notice_raise":                 # the watch, not Mission Control: the relay does not pass it on
            i, what = s.raise_notice(r.get("key"), r.get("rule"), r.get("subject"), r.get("severity"), r.get("text"))
            return {"id": i, "what": what}
        if op == "notice_clear":
            return {"cleared": s.clear_notice(r.get("key"))}
        if op == "reindex":
            return {"dropped": s.reindex()}
        if op == "export":
            with s.lock:
                return {"memories": [s.shown(x) for x in s.db.execute(
                    "SELECT * FROM memories ORDER BY id LIMIT 20000").fetchall()]}
        raise Problem(f"That is not something the owner's door answers: {op!r}.")

    def call(self, role: str, req) -> dict:
        op = req.get("op") if isinstance(req, dict) else None
        if not isinstance(op, str):
            return {"ok": False, "text": "A question is one line of JSON with an op in it."}
        began = time.time()
        try:
            asked = {"owner": self.owner, "assistant": self.assistant, "reader": self.reader}.get(role)
            if asked is None:                    # a door this does not know is no door
                return {"ok": False, "text": "There is no such door."}
            audience = ("external" if role == "reader" or req.get("external") is True
                        else "owner" if role == "owner" else "household")
            if audience == "external":
                asked = self.reader
            token = READ_AUDIENCE.set(audience)
            try:
                if audience == "external" and op not in (*LOOKS, "recall", "known", "tasks", "stats","investigate"):
                    raise Problem("Only approved shared memories are available here.")
                if op == "investigate":
                    args=req.get("arguments")
                    out=knowledge.query(self.store,req.get("tool"),args,audience)
                    if audience!="owner" or req.get("tool")=="memory_inspect" or ("items" in out and not out["items"]):
                        out["scope"]=audience
                        if "items" in out:
                            out["result"]="matches" if out["items"] or out.get("record_mentions") else "no_matches"

                elif op in ("knowledge_preview","knowledge_apply") and role=="owner":
                    args=req.get("arguments")
                    if not isinstance(args,dict) or SECRET.search(str(args)):raise Problem("Invalid change.")
                    if op=="knowledge_apply" and not isinstance(req.get("ticket"),str):raise Problem("Confirmation required.")
                    out=knowledge.maintenance(self.store,args,ticket=req.get("ticket") if op=="knowledge_apply" else None,
                                              revision=req.get("revision"))
                elif audience == "external" and op == "stats":
                    with self.store.rlock:
                        count = self.store.rd.execute("SELECT COUNT(*) FROM memories WHERE status='active'").fetchone()[0]
                    out = {"active": count, "notes": False}
                else:
                    out = asked(op, req)
            finally:
                READ_AUDIENCE.reset(token)
        except (Problem, imports.ReviewError) as e:
            return {"ok": False, "text": str(e)}
        except ValueError as e:
            return {"ok":False,"text":str(e)[:180]}
        except (TypeError, sqlite3.Error) as e:
            log(f"memory: {role} {op} failed: {type(e).__name__}")
            return {"ok": False, "text": f"The memory could not do that ({type(e).__name__})."}
        if op not in ("recall", "log", "cursor", "stats", "tasks", "known", "notices"):   # which, and how long: never the words
            log(f"memory: {role} {op} in {(time.time() - began) * 1000:.0f} ms")
        return dict(out or {}, ok=True)


LINE_MAX = 262144                            # the most one question may be, in bytes


class Door(socketserver.StreamRequestHandler):
    timeout = 10                                 # a caller that opens the door and says nothing

    def handle(self) -> None:
        try:
            line = self.rfile.readline(LINE_MAX)
            if len(line) >= LINE_MAX and not line.endswith(b"\n"):
                # Said so, and not read as a broken question: a caller that is
                # sending too much at once learns to send less.
                reply = {"ok": False, "too_large": True,
                         "text": f"That is more than the memory takes at once ({LINE_MAX} bytes): send less."}
                for _ in range(64):              # the rest is read and let go, so that the answer is not lost to a reset
                    if self.rfile.readline(65536).endswith(b"\n") or not line:
                        break
            else:
                reply = self.server.desk.call(self.server.role, json.loads(line or b"null"))
        except Exception as e:                   # noqa: BLE001 - one bad question, not the service
            log(f"memory: a question tripped it: {type(e).__name__}")
            reply = {"ok": False, "text": f"The memory tripped over that ({type(e).__name__})."}
        try:
            self.wfile.write(json.dumps(reply).encode() + b"\n")
        except OSError:
            pass


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True


def serve() -> None:
    os.umask(0o077)                              # the database is this user's alone to read
    desk = Desk(Store(DB))
    servers = []
    names = (os.environ.get("LISTEN_FDNAMES") or "").split(":")
    if os.environ.get("LISTEN_PID") == str(os.getpid()) and int(os.environ.get("LISTEN_FDS") or 0) >= 1:
        for n, name in enumerate(names):          # systemd made the doors, and says which is which
            if name in ("assistant", "owner", "reader"):
                srv = Server(os.path.join(RUN, name + ".sock"), Door, bind_and_activate=False)
                srv.socket.close()
                srv.socket = socket.socket(fileno=3 + n)
                srv.role, srv.desk = name, desk
                servers.append(srv)
    else:                                         # run by hand: the doors are made here
        os.makedirs(RUN, exist_ok=True)
        for name in ("assistant", "owner", "reader"):
            path = os.path.join(RUN, name + ".sock")
            try:
                os.unlink(path)
            except OSError:
                pass
            srv = Server(path, Door)
            os.chmod(path, 0o660)
            srv.role, srv.desk = name, desk
            servers.append(srv)
    if not servers:
        sys.exit("douglas-memory: no door to listen at")
    st = desk.store.stats()
    log(f"douglas-memory: {st['active']} memories ({st['superseded']} replaced, {st['deleted']} deleted), "
        f"{st['conversations']} conversations gone through, doors: "
        + ", ".join(s.role for s in servers) + f"; database version {st['version']}")
    for srv in servers[1:]:
        threading.Thread(target=srv.serve_forever, daemon=True).start()

    def by_the_clock() -> None:              # which memories were used, written down now and then
        while True:
            time.sleep(30)
            try:
                desk.store.flush()
                if desk.store.db.execute("SELECT 1 FROM memories WHERE status = 'active' AND expires <= ? "
                                         "LIMIT 1", (time.time(),)).fetchone():
                    log(f"memory: {desk.store.expire()} observations ran out")
            except sqlite3.Error as e:
                log(f"memory: what was used could not be written down: {type(e).__name__}")

    threading.Thread(target=by_the_clock, daemon=True).start()
    if desk.store.embedder:
        log(f"douglas-memory: memories are found by their sense too, through {EMBED_SOCKET}")
        threading.Thread(target=desk.store.embedding, daemon=True).start()
        desk.store.wake.set()                    # whatever has no vector yet, and the model may be new
    servers[0].serve_forever()


def backup(to: str, source=None) -> str:
    """A copy of the database as it stands, through SQLite's own way of
    copying one that is in use: whole, and never half of a change. To go
    back to it: stop the service, put the copy where the database is (and
    remove the -wal and -shm files beside it), start the service."""
    try:                                         # made here, by this, or not at all
        os.close(os.open(to, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600))
    except FileExistsError:
        raise Problem(f"{to} is there already: a backup does not write over anything.") from None
    src = sqlite3.connect(f"file:{source or DB}?mode=ro", uri=True, timeout=30)
    try:
        dst = sqlite3.connect(to)
        with dst:
            src.backup(dst)
        n = dst.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        dst.close()
    finally:
        src.close()
    return f"{n} memories copied to {to}"


def sound() -> tuple[bool, str]:
    """Is the database whole, and what is in it: for a person to run after a
    crash, a full disk or a restore."""
    db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=30)
    try:
        said = [r[0] for r in db.execute("PRAGMA integrity_check")]
        states = dict(db.execute("SELECT status, COUNT(*) FROM memories GROUP BY status"))
        indexed = db.execute("SELECT COUNT(*) FROM memories_fts").fetchone()[0]
        try:
            vec = db.execute("SELECT COUNT(*), COUNT(DISTINCT e.model), SUM(m.status != 'active') FROM embeddings e "
                             "LEFT JOIN memories m ON m.id = e.memory").fetchone()
        except sqlite3.OperationalError:
            vec = (0, 0, 0)
        rest = (db.execute("SELECT COUNT(*) FROM history").fetchone()[0],
                db.execute("SELECT COUNT(*) FROM events").fetchone()[0],
                db.execute("PRAGMA user_version").fetchone()[0])
    finally:
        db.close()
    # A vector of anything that is not active would let it be found: never.
    ok = said == ["ok"] and indexed == states.get("active", 0) and not vec[2]
    return ok, (f"{'sound' if said == ['ok'] else 'NOT SOUND: ' + '; '.join(said)[:300]}. "
                f"{states.get('active', 0)} memories kept ({indexed} of them findable), "
                f"{states.get('superseded', 0)} replaced, {states.get('deleted', 0)} deleted; "
                f"{vec[0]} vectors (by {vec[1]} model{'s' if vec[1] != 1 else ''}"
                f"{', ' + str(vec[2]) + ' of them of memories not active: NOT SOUND' if vec[2] else ''}); "
                f"{rest[0]} changes on record, {rest[1]} lines of what he did; version {rest[2]}.")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "serve":
        serve()
    elif what == "withdraw-identity":
        print("Unmodified release records withdrawn:", Store(DB).withdraw_identity())
    elif what == "install-identity" and set(sys.argv[2:]) <= {"--robot-avatar","--signature-voice"}:
        print("Approved biographical records added:", Store(DB).install_identity(
            robot_avatar="--robot-avatar" in sys.argv[2:], signature_voice="--signature-voice" in sys.argv[2:]))
    elif what == "backup" and len(sys.argv) == 3:
        try:
            print(backup(sys.argv[2]))
        except (Problem, sqlite3.Error, OSError) as e:
            sys.exit(f"douglas-memory: no backup made: {e}")
    elif what == "check":
        try:
            fine, said = sound()
        except (sqlite3.Error, OSError) as e:
            sys.exit(f"douglas-memory: the database could not be read: {e}")
        print(said)
        sys.exit(0 if fine else 1)
    else:
        sys.exit("usage: douglas-memory.py serve | install-identity | withdraw-identity | backup FILE | check")
