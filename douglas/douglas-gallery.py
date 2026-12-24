#!/usr/bin/env python3
"""douglas-gallery: the pictures Douglas has made, kept for good.

A picture he makes used to be a file in a folder of the newest sixty, found
only through the conversation it was made in. Here it is an artwork: the
picture itself, named by its content, and a record of how it was made, in
a store of its own that no conversation's ending touches.

One program, the standard library only, no network at all. Run by systemd
as its own user, with two doors that systemd makes:

    assistant   douglas-voice: hand in a picture made on the house line,
                find and fetch artwork the household may see. Nothing else.
    owner       douglas-agent, for Mission Control and for the owner's own
                conversation: everything.

Who a caller is is the door it came in by, which is a matter of its unit's
group. Nothing a caller says changes it.

What is kept (GALLERY_DIR, /var/lib/douglas-gallery, this user's alone):

    gallery.db                     the record: SQLite, versioned
    originals/<aa>/<sha256>.<ext>  the pictures, written once, read-only
    thumbs/<aa>/<sha256>.jpg       a smaller copy, where Pillow is installed
    backup.json                    when the last backup ran, and how it went

Deleting has three words, the same as his memory's. Delete takes an artwork
out of the gallery and out of his reach, and is kept. Restore puts it back.
Purge removes the picture and its record and remembers its hash, so that
nothing hands it in again. The gallery deletes nothing by itself.

The journal has ids, sizes, counts and timings. It never has a word of a
prompt, a title or a caption.

    douglas-gallery.py serve
    douglas-gallery.py backup [DIR]     originals, the database, a manifest
    douglas-gallery.py restore DIR      into an empty gallery only
    douglas-gallery.py check            the database and every original

Settings (/etc/douglas/gallery.env):

    GALLERY_DIR          where it is all kept
    GALLERY_RUN          where the doors are, run by hand
    GALLERY_BACKUP_DIR   where `backup` writes when given no DIR. A mount
                         of the archive machine, or another disk. Unset: no
                         backup is made, and the gallery says so.
    GALLERY_THUMB        the long side of a thumbnail, in pixels (512)
    GALLERY_FLEET        the fleet's names that have no "doug" in them, '|'
                         between them: a picture asked for by one of them
                         goes into Fleet Portraits
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
import re
import shutil
import socket
import socketserver
import sqlite3
import sys
import threading
import time

try:                                     # optional: without it there are no thumbnails
    from PIL import Image as PILImage
    PILImage.MAX_IMAGE_PIXELS = 40_000_000
except ImportError:                      # pragma: no cover - depends on the machine
    PILImage = None


def beside(name: str):
    """A module from beside this file, or None: this runs isolated (-I), so
    its own folder is not where imports are looked for."""
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), name + ".py")
    if not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Vector artwork: an SVG he wrote, checked and drawn on the processor. Without
# the library, or without a renderer on this machine, none is taken, and
# everything else is as it was.
try:
    SVG = beside("douglas_svg")
except Exception:                        # noqa: BLE001 - a broken file beside this one is not this one's end
    SVG = None


def E(name: str, default: str) -> str:
    return os.environ.get(name, default)


DIR = E("GALLERY_DIR", "/var/lib/douglas-gallery")
RUN = E("GALLERY_RUN", "/run/douglas-gallery")
BACKUP_DIR = E("GALLERY_BACKUP_DIR", "")
THUMB = max(64, min(2048, int(E("GALLERY_THUMB", "512") or 512)))
# The fleet's names that do not have "doug" in them. One that does (Douglas,
# DougVoice, MiniDoug, Old Man Doug, and whichever is named next) needs no
# place here.
FLEET = E("GALLERY_FLEET", "silent partner|mission control|the stomach|photolab|retro lab")
SITTING_S = 30 * 60                      # how long after a portrait another go at it is still that portrait

PICTURE_MAX = 12 * 1024 * 1024           # the most one picture may be, in bytes
LINE_MAX = 24 * 1024 * 1024              # the most one question may be: a picture, in base64, and its record
KINDS = {"image/jpeg": "jpg", "image/png": "png"}
ART_ID = re.compile(r"g-[0-9a-f]{16}")
PICTURE_ID = re.compile(r"p-[0-9a-f]{12}")
COLLECTION_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
SHA = re.compile(r"[0-9a-f]{64}")
SORTS = {"newest": "COALESCE(a.made, a.registered) DESC, a.registered DESC",
         "oldest": "COALESCE(a.made, a.registered) ASC, a.registered ASC",
         "largest": "a.bytes DESC, a.registered DESC",
         "title": "CASE WHEN a.title='' THEN 1 ELSE 0 END, a.title COLLATE NOCASE ASC, a.registered DESC"}
# The record of how a picture was made. Every one of these may be missing,
# and a missing one is NULL: never a guess.
WORDS = {"prompt_original": 4000, "prompt_effective": 4000, "model": 200, "size": 20, "backend": 10,
         "device": 80, "decision": 80, "fallback": 200, "conversation": 80, "line": 20, "parent": 20,
         "source": 12}
NUMBERS = ("steps", "guidance", "seed", "queue_s", "load_s", "infer_s", "total_s")
META = (*WORDS, *NUMBERS)
BACKENDS = ("card", "local")
ORIGINS = ("draw", "edit", "import", "svg")
VECTOR_SIDE = max(256, min(3840, int(E("GALLERY_VECTOR_SIDE", "1920") or 1920)))   # the picture kept of a vector artwork
VECTOR_EXPORT = 3840                     # and the one drawn when "4k" is asked for
SOURCES = ("recorded", "recovered")
AUDIENCES = ("owner", "household")


def log(msg: str) -> None:
    print(msg, flush=True)


class Problem(Exception):
    """Something to say to the caller, in words that can be shown. `code`,
    where there is one, is why a drawing was not taken (douglas_svg's)."""

    def __init__(self, words: str, code: str = "") -> None:
        super().__init__(words)
        self.code = code


def picture_type(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return ""


def picture_size(data: bytes) -> tuple[int, int]:
    """Width and height of a JPEG or PNG, read from its header; (0, 0) if
    they are not where they should be."""
    try:
        if picture_type(data) == "image/png":
            return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
        at = 2
        while at + 9 < len(data):
            if data[at] != 0xFF:
                at += 1
                continue
            mark = data[at + 1]
            if mark in (0xD8, 0x01) or 0xD0 <= mark <= 0xD7:
                at += 2
                continue
            length = int.from_bytes(data[at + 2:at + 4], "big")
            if mark in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                return int.from_bytes(data[at + 7:at + 9], "big"), int.from_bytes(data[at + 5:at + 7], "big")
            at += 2 + length
    except (IndexError, ValueError):
        pass
    return 0, 0


def clean(text, most: int) -> str | None:
    """A word or a sentence as it is kept: one run of text, no control
    characters, cut to its length; None for nothing."""
    if text is None or isinstance(text, (dict, list, bool)):
        return None
    text = "".join(c if c == "\n" or ord(c) >= 32 else " " for c in str(text))
    text = re.sub(r"[ \t]+", " ", text).strip()[:most]
    return text or None


def number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and 0 <= value < 1e12 else None


def record_of(given) -> dict:
    """What a caller said about how a picture was made, as it may be kept:
    known fields only, of the right kind, and nothing else."""
    given = given if isinstance(given, dict) else {}
    out: dict = {k: clean(given.get(k), most) for k, most in WORDS.items()}
    for k in NUMBERS:
        out[k] = number(given.get(k))
    for k in ("steps", "seed"):
        out[k] = int(out[k]) if out[k] is not None else None
    if out["backend"] not in BACKENDS:
        out["backend"] = None
    if out["source"] not in SOURCES:
        out["source"] = "recorded"
    if out["parent"] and not (ART_ID.fullmatch(out["parent"]) or PICTURE_ID.fullmatch(out["parent"])):
        out["parent"] = None
    return out


# How he is called, where it is only that: at the start of what was said, or
# set off by commas ("…a cat, Douglas?"). His name there is not what the
# picture is of.
CALLED = re.compile(r"^\W*(?:(?:hey|hi|ok(?:ay)?|so|now|please|thanks|thank\s+you)\W+)*"
                    r"(?:douglas\b(?!['’]s)\W*|doug\s*[,:.!?;]\W*)"
                    r"|(?<=[,.!?;])\s*doug(?:las)?\s*(?=[,.!?;]|$)", re.I)
OF_THE_FLEET = re.compile(
    r"\b\w*doug(?!h(?:s|y|nuts?|boys?)?\b)\w*\b(?!\s+firs?\b)"   # Douglas, DougVoice, MiniDoug, Old Man Doug: no dough, no fir
    r"|\bfleet(?:['’]s)?\s+portraits?\b"                    # "the existing fleet portraits"
    r"|\b(?:your|my|our|the)\s+fleet\b(?!\s+of\b)"          # "of your fleet"; not "the fleet of ships"
    r"|\bself[-\s]?portraits?\b|\b(?:of|draw|paint|sketch)\s+yourself\b", re.I)
AGAIN = re.compile(r"^\W*(?:yes|yeah|yep|ok(?:ay)?|sure|please|go\s+ahead|do\s+it|try\s+again|again|once\s+more|"
                   r"one\s+more|redo)\b", re.I)
ROBOT = re.compile(r"\brobot(?:s|ic)?\b", re.I)


def fleet_named(record: dict) -> bool:
    """Whether what was asked for is one of the fleet: by a name, or as one
    of "your fleet" or of "the fleet portraits". Both the person's own
    words, without the name they called him by, and the words given to the
    image model are read: either may be the one that says it."""
    text = CALLED.sub(" ", record.get("prompt_original") or "") + "\n" + (record.get("prompt_effective") or "")
    names = [n.strip() for n in FLEET.split("|") if n.strip()]
    return bool(OF_THE_FLEET.search(text) or names and re.search(
        r"\b(?:" + "|".join(re.escape(n).replace(r"\ ", r"\s+") for n in names) + r")\b", text, re.I))


def another_go(record: dict) -> bool:
    """Whether what was asked reads as another go at the picture before it:
    a bare yes to his offer of one, or a robot described again without his
    name. It names nobody, so it is only ever read beside that picture."""
    said = record.get("prompt_original") or ""
    bare = len(re.findall(r"\w+", said)) <= 4 and AGAIN.match(said)
    return bool(bare or ROBOT.search(said + "\n" + (record.get("prompt_effective") or "")))


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40]


STEPS = [
    # 1: an artwork, the ids it has gone by, what was purged, and what was done.
    """
    CREATE TABLE artworks (
        id TEXT PRIMARY KEY, sha256 TEXT NOT NULL UNIQUE, kind TEXT NOT NULL, ext TEXT NOT NULL,
        bytes INTEGER NOT NULL, width INTEGER NOT NULL DEFAULT 0, height INTEGER NOT NULL DEFAULT 0,
        made REAL, registered REAL NOT NULL,
        audience TEXT NOT NULL DEFAULT 'owner', origin TEXT NOT NULL DEFAULT 'draw',
        status TEXT NOT NULL DEFAULT 'active', deleted_at REAL, thumb INTEGER NOT NULL DEFAULT 0,
        prompt_original TEXT, prompt_effective TEXT, model TEXT, steps INTEGER, guidance REAL,
        seed INTEGER, size TEXT, backend TEXT, device TEXT, decision TEXT, fallback TEXT,
        queue_s REAL, load_s REAL, infer_s REAL, total_s REAL,
        conversation TEXT, line TEXT, parent TEXT, source TEXT NOT NULL DEFAULT 'recorded');
    CREATE INDEX artworks_made ON artworks (status, made);
    CREATE TABLE aliases (pid TEXT PRIMARY KEY, artwork TEXT NOT NULL REFERENCES artworks(id) ON DELETE CASCADE,
                          at REAL NOT NULL);
    CREATE INDEX aliases_artwork ON aliases (artwork);
    CREATE TABLE gone (sha256 TEXT PRIMARY KEY, at REAL NOT NULL);
    CREATE TABLE events (id INTEGER PRIMARY KEY, at REAL NOT NULL, what TEXT NOT NULL, artwork TEXT,
                         detail TEXT NOT NULL DEFAULT '');
    """,
    # 2: what the owner adds to an artwork, and collections.
    """
    ALTER TABLE artworks ADD COLUMN favorite INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE artworks ADD COLUMN featured INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE artworks ADD COLUMN title TEXT NOT NULL DEFAULT '';
    ALTER TABLE artworks ADD COLUMN caption TEXT NOT NULL DEFAULT '';
    CREATE TABLE collections (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                              system INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL);
    CREATE TABLE collection_items (
        collection TEXT NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
        artwork TEXT NOT NULL REFERENCES artworks(id) ON DELETE CASCADE,
        added REAL NOT NULL, PRIMARY KEY (collection, artwork));
    INSERT INTO collections (id, name, system, created) VALUES ('fleet-portraits', 'Fleet Portraits', 1, 0);
    """,
    # 3: vector artwork: the SVG a picture was drawn from (its sha256; the
    # file is vectors/<aa>/<sha256>.svg), how long it is, and its canvas.
    """
    ALTER TABLE artworks ADD COLUMN vector TEXT;
    ALTER TABLE artworks ADD COLUMN vector_bytes INTEGER;
    ALTER TABLE artworks ADD COLUMN canvas TEXT;
    """,
]
EVENTS_KEPT = 5000


class Store:
    """The record and the files. One writer at a time."""

    def __init__(self, root: str, steps: list[str] | None = None) -> None:
        self.root = root
        self.lock = threading.RLock()
        os.makedirs(root, mode=0o700, exist_ok=True)
        for d in ("originals", "thumbs", "vectors"):
            os.makedirs(os.path.join(root, d), mode=0o700, exist_ok=True)
        self.db = sqlite3.connect(os.path.join(root, "gallery.db"), isolation_level=None,
                                  check_same_thread=False, timeout=30)
        self.db.row_factory = sqlite3.Row
        for pragma in ("journal_mode=WAL", "synchronous=FULL", "foreign_keys=ON", "secure_delete=ON"):
            self.db.execute("PRAGMA " + pragma)
        self.migrate(STEPS if steps is None else steps)
        self.sweep()

    # ── the schema ───────────────────────────────────────────────────────
    def migrate(self, steps: list[str]) -> None:
        have = self.db.execute("PRAGMA user_version").fetchone()[0]
        if have > len(steps):
            raise SystemExit("This database needs a newer Douglas gallery service.")
        for n, step in enumerate(steps[have:], have + 1):
            self.db.executescript("BEGIN;" + step + f"PRAGMA user_version={n};COMMIT;")
            log(f"gallery: the database is now at version {n}")
        self.version = self.db.execute("PRAGMA user_version").fetchone()[0]

    def sweep(self) -> None:
        """A write that was cut short leaves a .part file and nothing else:
        the row is written only after its picture is in place."""
        for d in ("originals", "thumbs"):
            for where, _dirs, names in os.walk(os.path.join(self.root, d)):
                for n in names:
                    if n.endswith(".part"):
                        try:
                            os.remove(os.path.join(where, n))
                        except OSError:
                            pass

    # ── files ────────────────────────────────────────────────────────────
    def path(self, sha: str, ext: str, thumb: bool = False) -> str:
        return os.path.join(self.root, "thumbs" if thumb else "originals", sha[:2],
                            f"{sha}.{'jpg' if thumb else ext}")

    def vpath(self, sha: str) -> str:
        return os.path.join(self.root, "vectors", sha[:2], f"{sha}.svg")

    def _write(self, path: str, data: bytes) -> None:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        part = path + ".part"
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(part, 0o400)                    # written once
        os.replace(part, path)

    def _thumb(self, sha: str, ext: str, data: bytes) -> bool:
        if PILImage is None:
            return False
        try:
            with PILImage.open(io.BytesIO(data)) as im:
                im = im.convert("RGB")
                im.thumbnail((THUMB, THUMB))
                out = io.BytesIO()
                im.save(out, "JPEG", quality=82, optimize=True)
            self._write(self.path(sha, ext, thumb=True), out.getvalue())
            return True
        except Exception as e:                   # noqa: BLE001 - a thumbnail is a kindness, not the picture
            log(f"gallery: no thumbnail for {sha[:16]}: {type(e).__name__}")
            return False

    def _note(self, what: str, artwork: str | None = None, detail: str = "") -> None:
        self.db.execute("INSERT INTO events (at, what, artwork, detail) VALUES (?,?,?,?)",
                        (time.time(), what, artwork, detail[:200]))
        self.db.execute("DELETE FROM events WHERE id <= (SELECT MAX(id) FROM events) - ?", (EVENTS_KEPT,))

    def _after_portrait(self, ident: str, record: dict, made: float | None, audience: str) -> bool:
        """Whether the picture made just before this one, in the same
        conversation and for the same audience, is a fleet portrait made a
        short while ago."""
        chat, at = record.get("conversation"), made if made is not None else time.time()
        if not chat:
            return False
        row = self.db.execute(
            "SELECT a.made, EXISTS(SELECT 1 FROM collection_items i WHERE i.collection='fleet-portraits' "
            "AND i.artwork=a.id) FROM artworks a WHERE a.conversation=? AND a.audience=? AND a.id<>? "
            "AND a.made IS NOT NULL AND a.made<=? ORDER BY a.made DESC, a.registered DESC LIMIT 1",
            (chat, audience, ident, at)).fetchone()
        return bool(row and row[1] and at - row[0] <= SITTING_S)

    # ── handing in ───────────────────────────────────────────────────────
    def register(self, data: bytes, record: dict, audience: str, origin: str, made: float | None,
                 pid: str | None, vector: dict | None = None) -> dict:
        """vector: {"svg", "sha256", "bytes", "canvas"} for a picture that
        was drawn from an SVG: the source is kept beside it, as it came."""
        kind = picture_type(data)
        if kind not in KINDS:
            raise Problem("That is not a picture the gallery keeps (JPEG or PNG).")
        if len(data) > PICTURE_MAX:
            raise Problem("That picture is too large for the gallery.")
        sha = hashlib.sha256(data).hexdigest()
        ident, ext = "g-" + sha[:16], KINDS[kind]
        with self.lock:
            if self.db.execute("SELECT 1 FROM gone WHERE sha256=?", (sha,)).fetchone():
                return {"gone": True}            # purged: it stays gone
            row = self.db.execute("SELECT * FROM artworks WHERE sha256=?", (sha,)).fetchone()
            if row is None and self.db.execute("SELECT 1 FROM artworks WHERE id=?", (ident,)).fetchone():
                raise Problem("Two different pictures would share an id: not kept.")
            if row is None:
                if not os.path.isfile(self.path(sha, ext)):
                    self._write(self.path(sha, ext), data)
                thumb = self._thumb(sha, ext, data)
                w, h = picture_size(data)
                if vector and not os.path.isfile(self.vpath(vector["sha256"])):
                    self._write(self.vpath(vector["sha256"]), vector["svg"].encode("utf-8"))
                self.db.execute("BEGIN IMMEDIATE")
                try:
                    cols = ["id", "sha256", "kind", "ext", "bytes", "width", "height", "made", "registered",
                            "audience", "origin", "thumb", "vector", "vector_bytes", "canvas", *META]
                    vals = [ident, sha, kind, ext, len(data), w, h, made, time.time(), audience, origin,
                            int(thumb), *((vector["sha256"], vector["bytes"], vector["canvas"]) if vector
                                          else (None, None, None)), *(record[k] for k in META)]
                    self.db.execute(f"INSERT INTO artworks ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)
                    if fleet_named(record) or another_go(record) and self._after_portrait(ident, record, made, audience):
                        self.db.execute("INSERT OR IGNORE INTO collection_items VALUES ('fleet-portraits',?,?)",
                                        (ident, time.time()))
                    self._note("imported" if origin == "import" else "registered", ident,
                               f"{len(data)} bytes, {w}x{h}, {audience}, {record.get('backend') or 'backend not recorded'}")
                    self.db.execute("COMMIT")
                except BaseException:
                    self.db.execute("ROLLBACK")
                    raise
                new = True
            else:
                # The same picture again: nothing is stored twice. What was
                # not known about it and is now, is filled in; what was known
                # stays as it was.
                ident, new = row["id"], False
                fills = {k: record[k] for k in META if record[k] is not None and row[k] is None and k != "source"}
                if made is not None and row["made"] is None:
                    fills["made"] = made
                if not row["thumb"] and self._thumb(sha, row["ext"], data):
                    fills["thumb"] = 1
                if vector and not row["vector"]:
                    if not os.path.isfile(self.vpath(vector["sha256"])):
                        self._write(self.vpath(vector["sha256"]), vector["svg"].encode("utf-8"))
                    fills.update(vector=vector["sha256"], vector_bytes=vector["bytes"], canvas=vector["canvas"])
                if fills:
                    self.db.execute(f"UPDATE artworks SET {','.join(k + '=?' for k in fills)} WHERE id=?",
                                    (*fills.values(), ident))
            if pid and PICTURE_ID.fullmatch(pid):
                self.db.execute("INSERT OR IGNORE INTO aliases (pid, artwork, at) VALUES (?,?,?)",
                                (pid, ident, time.time()))
        return {"id": ident, "new": new}

    # ── reading ──────────────────────────────────────────────────────────
    def resolve(self, ident) -> sqlite3.Row:
        ident = str(ident or "")
        row = None
        if ART_ID.fullmatch(ident):
            row = self.db.execute("SELECT * FROM artworks WHERE id=?", (ident,)).fetchone()
        elif PICTURE_ID.fullmatch(ident):
            row = self.db.execute("SELECT a.* FROM artworks a JOIN aliases s ON s.artwork=a.id WHERE s.pid=?",
                                  (ident,)).fetchone()
        if row is None:
            raise Problem("There is no artwork by that id.")
        return row

    def item(self, row: sqlite3.Row, meta: bool = False) -> dict:
        out = {"id": row["id"], "at": row["made"], "registered": row["registered"], "kind": row["kind"],
               "bytes": row["bytes"], "width": row["width"], "height": row["height"],
               "title": row["title"], "caption": row["caption"], "favorite": bool(row["favorite"]),
               "featured": bool(row["featured"]), "deleted": row["status"] == "deleted",
               "audience": row["audience"], "origin": row["origin"], "thumb": bool(row["thumb"]),
               "vector": bool(row["vector"]),
               "collections": [r[0] for r in self.db.execute(
                   "SELECT collection FROM collection_items WHERE artwork=? ORDER BY collection", (row["id"],))],
               "pids": [r[0] for r in self.db.execute(
                   "SELECT pid FROM aliases WHERE artwork=? ORDER BY at", (row["id"],))]}
        if meta:
            out["meta"] = {k: row[k] for k in META}
            out["meta"].update(canvas=row["canvas"], vector_bytes=row["vector_bytes"])
            out["sha256"] = row["sha256"]
        return out

    def collections(self, audience: str = "owner") -> list[dict]:
        seen = "" if audience == "owner" else " AND a.audience='household'"
        return [{"id": r["id"], "name": r["name"], "system": bool(r["system"]), "count": r["n"]}
                for r in self.db.execute(
                    "SELECT c.*, (SELECT COUNT(*) FROM collection_items i JOIN artworks a ON a.id=i.artwork "
                    f"WHERE i.collection=c.id AND a.status='active'{seen}) AS n "
                    "FROM collections c ORDER BY c.system DESC, c.name COLLATE NOCASE")]

    def listing(self, q: str = "", sort: str = "newest", collection: str = "", favorites: bool = False,
                deleted: bool = False, limit: int = 60, offset: int = 0, audience: str = "owner") -> tuple[int, list]:
        where, args = ["a.status=?"], ["deleted" if deleted else "active"]
        if audience != "owner":
            where.append("a.audience='household'")
        if favorites:
            where.append("a.favorite=1")
        if collection:
            where.append("a.id IN (SELECT artwork FROM collection_items WHERE collection=?)")
            args.append(collection)
        for word in (q or "").split()[:8]:
            like = "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            where.append("(a.title LIKE ? ESCAPE '\\' OR a.caption LIKE ? ESCAPE '\\' OR "
                         "COALESCE(a.prompt_original,'') LIKE ? ESCAPE '\\' OR "
                         "COALESCE(a.prompt_effective,'') LIKE ? ESCAPE '\\' OR a.id IN (SELECT i.artwork FROM "
                         "collection_items i JOIN collections c ON c.id=i.collection WHERE c.name LIKE ? ESCAPE '\\'))")
            args += [like] * 5
        cond = " AND ".join(where)
        with self.lock:
            total = self.db.execute(f"SELECT COUNT(*) FROM artworks a WHERE {cond}", args).fetchone()[0]
            rows = self.db.execute(f"SELECT a.* FROM artworks a WHERE {cond} ORDER BY {SORTS.get(sort, SORTS['newest'])} "
                                   "LIMIT ? OFFSET ?", (*args, limit, offset)).fetchall()
            return total, [self.item(r) for r in rows]

    def featured(self) -> dict | None:
        row = self.db.execute("SELECT * FROM artworks WHERE featured=1 AND status='active'").fetchone()
        return self.item(row) if row else None

    def stats(self) -> dict:
        one = lambda sql, *a: self.db.execute(sql, a).fetchone()[0]          # noqa: E731
        day = time.time() - 86400
        speed = {b: one("SELECT AVG(total_s) FROM artworks WHERE backend=? AND total_s IS NOT NULL", b)
                 for b in BACKENDS}
        return {"count": one("SELECT COUNT(*) FROM artworks WHERE status='active'"),
                "favorites": one("SELECT COUNT(*) FROM artworks WHERE status='active' AND favorite=1"),
                "deleted": one("SELECT COUNT(*) FROM artworks WHERE status='deleted'"),
                "bytes": one("SELECT COALESCE(SUM(bytes),0) FROM artworks"),
                "newest": one("SELECT MAX(COALESCE(made, registered)) FROM artworks WHERE status='active'"),
                "made_24h": one("SELECT COUNT(*) FROM artworks WHERE origin!='import' AND registered>=?", day),
                "card": one("SELECT COUNT(*) FROM artworks WHERE backend='card'"),
                "local": one("SELECT COUNT(*) FROM artworks WHERE backend='local'"),
                "unrecorded": one("SELECT COUNT(*) FROM artworks WHERE backend IS NULL"),
                "card_s": round(speed["card"], 1) if speed["card"] is not None else None,
                "local_s": round(speed["local"], 1) if speed["local"] is not None else None}

    def health(self) -> dict:
        backup = {"configured": bool(BACKUP_DIR), "last": None, "why": "" if BACKUP_DIR else "no backup place is set"}
        try:
            with open(os.path.join(self.root, "backup.json"), encoding="utf-8") as f:
                seen = json.load(f)
            backup["last"] = seen.get("at") if seen.get("ok") else None
            if BACKUP_DIR and not seen.get("ok"):
                backup["why"] = str(seen.get("why") or "the last backup failed")[:120]
        except (OSError, ValueError):
            pass
        return {"ok": True, "version": self.version, "thumbnails": PILImage is not None, "backup": backup}

    def read(self, row: sqlite3.Row, thumb: bool = False) -> tuple[bytes, str]:
        """The bytes of a picture, checked against its name when it is the
        original: a file that is no longer what it was is not handed out."""
        if thumb and row["thumb"]:
            try:
                with open(self.path(row["sha256"], row["ext"], thumb=True), "rb") as f:
                    return f.read(PICTURE_MAX), "image/jpeg"
            except OSError:
                pass                             # the original will do
        try:
            with open(self.path(row["sha256"], row["ext"]), "rb") as f:
                data = f.read(PICTURE_MAX + 1)
        except OSError:
            raise Problem("That artwork's picture is missing from the gallery.") from None
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            log(f"gallery: {row['id']} is not the picture it was")
            raise Problem("That artwork's picture is damaged.")
        return data, row["kind"]

    def source(self, row: sqlite3.Row) -> str:
        """The SVG a vector artwork was drawn from, exactly as it came in,
        checked against its name like a picture is."""
        if not row["vector"]:
            raise Problem("That artwork has no vector source: it is a picture and nothing else.")
        try:
            with open(self.vpath(row["vector"]), "rb") as f:
                data = f.read(4_000_000)
        except OSError:
            raise Problem("That artwork's source is missing from the gallery.") from None
        if hashlib.sha256(data).hexdigest() != row["vector"]:
            log(f"gallery: {row['id']}'s source is not what it was")
            raise Problem("That artwork's source is damaged.")
        return data.decode("utf-8")

    # ── the owner's changes ──────────────────────────────────────────────
    def update(self, ident, req: dict) -> dict:
        with self.lock:
            row = self.resolve(ident)
            sets: dict = {}
            if "title" in req:
                sets["title"] = clean(req["title"], 120) or ""
            if "caption" in req:
                sets["caption"] = clean(req["caption"], 500) or ""
            if "favorite" in req:
                sets["favorite"] = int(req["favorite"] is True)
            self.db.execute("BEGIN IMMEDIATE")
            try:
                if "featured" in req:
                    if req["featured"] is True:
                        if row["status"] != "active":
                            raise Problem("A deleted artwork cannot be featured.")
                        self.db.execute("UPDATE artworks SET featured=0 WHERE featured=1")
                    sets["featured"] = int(req["featured"] is True)
                if sets:
                    self.db.execute(f"UPDATE artworks SET {','.join(k + '=?' for k in sets)} WHERE id=?",
                                    (*sets.values(), row["id"]))
                    self._note("changed", row["id"], ", ".join(sorted(sets)))
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            return self.item(self.resolve(row["id"]))

    def collect(self, ident, collection, on: bool) -> dict:
        with self.lock:
            row = self.resolve(ident)
            if not self.db.execute("SELECT 1 FROM collections WHERE id=?", (str(collection),)).fetchone():
                raise Problem("There is no collection by that name.")
            if on:
                self.db.execute("INSERT OR IGNORE INTO collection_items VALUES (?,?,?)",
                                (collection, row["id"], time.time()))
            else:
                self.db.execute("DELETE FROM collection_items WHERE collection=? AND artwork=?",
                                (collection, row["id"]))
            return self.item(row)

    def collection_new(self, name) -> dict:
        name = clean(name, 60)
        ident = slug(name or "")
        if not name or not COLLECTION_ID.fullmatch(ident):
            raise Problem("A collection needs a name with a letter or a number in it.")
        with self.lock:
            if self.db.execute("SELECT 1 FROM collections WHERE id=? OR name=?", (ident, name)).fetchone():
                raise Problem("There is already a collection by that name.")
            self.db.execute("INSERT INTO collections (id, name, system, created) VALUES (?,?,0,?)",
                            (ident, name, time.time()))
        return {"id": ident, "name": name, "system": False, "count": 0}

    def collection_rename(self, ident, name) -> dict:
        name = clean(name, 60)
        with self.lock:
            row = self.db.execute("SELECT * FROM collections WHERE id=?", (str(ident),)).fetchone()
            if row is None:
                raise Problem("There is no collection by that name.")
            if row["system"]:
                raise Problem("That collection is the gallery's own and keeps its name.")
            if not name or self.db.execute("SELECT 1 FROM collections WHERE name=? AND id!=?", (name, ident)).fetchone():
                raise Problem("That name is empty or already used.")
            self.db.execute("UPDATE collections SET name=? WHERE id=?", (name, ident))
        return next(c for c in self.collections() if c["id"] == ident)

    def collection_delete(self, ident) -> None:
        with self.lock:
            row = self.db.execute("SELECT * FROM collections WHERE id=?", (str(ident),)).fetchone()
            if row is None:
                raise Problem("There is no collection by that name.")
            if row["system"]:
                raise Problem("That collection is the gallery's own and stays.")
            self.db.execute("DELETE FROM collections WHERE id=?", (ident,))      # the artwork stays

    def delete(self, ident, restore: bool = False) -> dict:
        with self.lock:
            row = self.resolve(ident)
            self.db.execute("BEGIN IMMEDIATE")
            try:
                if restore:
                    self.db.execute("UPDATE artworks SET status='active', deleted_at=NULL WHERE id=?", (row["id"],))
                else:
                    self.db.execute("UPDATE artworks SET status='deleted', deleted_at=?, featured=0 WHERE id=?",
                                    (time.time(), row["id"]))
                self._note("restored" if restore else "deleted", row["id"])
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            log(f"gallery: {'restored' if restore else 'deleted'} {row['id']}")
            return self.item(self.resolve(row["id"]))

    def purge(self, ident) -> None:
        """Gone for good: the row, the picture, its smaller copy and its
        ids. Its hash is remembered, and nothing else about it."""
        with self.lock:
            row = self.resolve(ident)
            if row["status"] != "deleted":
                raise Problem("Only a deleted artwork can be purged: delete it first.")
            self.db.execute("BEGIN IMMEDIATE")
            try:
                self.db.execute("INSERT OR REPLACE INTO gone (sha256, at) VALUES (?,?)", (row["sha256"], time.time()))
                self.db.execute("DELETE FROM events WHERE artwork=?", (row["id"],))
                self.db.execute("DELETE FROM artworks WHERE id=?", (row["id"],))
                self._note("purged")             # that one was: not which
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            for thumb in (False, True):
                try:
                    os.remove(self.path(row["sha256"], row["ext"], thumb))
                except OSError:
                    pass
            # Its source too, unless another artwork was drawn from the same one.
            if row["vector"] and not self.db.execute("SELECT 1 FROM artworks WHERE vector=?", (row["vector"],)).fetchone():
                try:
                    os.remove(self.vpath(row["vector"]))
                except OSError:
                    pass
            try:
                self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error:
                pass
            log(f"gallery: purged {row['id']}")


class Desk:
    """What each door may ask, and the answer."""

    OWNER = ("register", "list", "get", "image", "update", "collect", "collection_new", "collection_rename",
             "collection_delete", "delete", "restore", "purge", "stats", "find", "fetch", "source", "vector")
    ASSISTANT = ("register", "find", "fetch", "stats", "source", "vector")

    def __init__(self, store: Store) -> None:
        self.store = store

    def call(self, role: str, req) -> dict:
        began = time.time()
        op = req.get("op") if isinstance(req, dict) else None
        owner = role == "owner"
        if not isinstance(op, str) or op not in (self.OWNER if owner else self.ASSISTANT):
            return {"ok": False, "text": "The gallery does not do that at this door."}
        try:
            out = getattr(self, "op_" + op)(req, owner)
        except Problem as e:
            return {"ok": False, "text": str(e), **({"code": e.code} if e.code else {})}
        except (TypeError, ValueError, KeyError, sqlite3.Error, OSError) as e:
            log(f"gallery: {role} {op} failed: {type(e).__name__}")
            return {"ok": False, "text": f"The gallery could not do that ({type(e).__name__})."}
        if op not in ("list", "get", "image", "stats", "find", "vector"):      # which, and how long: never the words
            log(f"gallery: {role} {op} in {(time.time() - began) * 1000:.0f} ms")
        return dict(out or {}, ok=True)

    # Each door's own.
    def vector_of(self, source) -> tuple[bytes, dict]:
        """An SVG handed in: checked here, whoever checked it before (this
        is the door), and drawn here, on the processor. The picture that is
        kept of it, and what is kept beside the picture. A drawing that is
        cut off, is not SVG, or holds anything that could run, load or link
        is refused with the reason, and nothing of it is kept."""
        if SVG is None:
            raise Problem("Vector artwork is not set up on this machine.", "not_set_up")
        try:
            facts = SVG.checked(source)
        except SVG.Refused as e:
            raise Problem(str(e), getattr(e, "code", "") or "refused") from None
        began = time.time()
        try:
            data, w, h = SVG.rendered(facts["svg"], VECTOR_SIDE)
        except SVG.Refused as e:
            raise Problem(str(e), getattr(e, "code", "") or "refused") from None
        except SVG.Failed as e:
            raise Problem(f"The drawing was accepted and could not be drawn ({e}). Nothing was kept.", "not_drawn") from None
        log(f"gallery: a vector of {facts['bytes']} bytes, {facts['elements']} elements, canvas "
            f"{facts['width']}x{facts['height']}, drawn {w}x{h} in {(time.time() - began) * 1000:.0f} ms")
        return data, {"svg": facts["svg"], "sha256": facts["sha256"], "bytes": facts["bytes"],
                      "canvas": f"{facts['width']}x{facts['height']}", "title": facts.get("title") or ""}

    def op_register(self, req: dict, owner: bool) -> dict:
        vector = None
        if isinstance(req.get("svg"), str):
            data, vector = self.vector_of(req["svg"])
        else:
            try:
                data = base64.b64decode(str(req.get("picture") or ""), validate=True)
            except ValueError:
                raise Problem("That picture could not be read.") from None
        # The house line's door makes household artwork, whatever it says.
        # The owner's door makes the owner's unless it says the household's:
        # that is the import, handing in what the house line made.
        audience = req.get("audience") if owner and req.get("audience") in AUDIENCES else (
            "owner" if owner else "household")
        origin = req.get("origin") if req.get("origin") in ORIGINS and (owner or req.get("origin") != "import") else "draw"
        if vector:
            origin = "svg"
        elif origin == "svg":
            origin = "draw"                      # a picture handed in is not a vector for being called one
        got = self.store.register(data, record_of(req.get("record")), audience, origin, number(req.get("at")),
                                  req.get("pid") if isinstance(req.get("pid"), str) else None, vector)
        if got.get("id") and owner and req.get("featured") is True and not self.store.featured():
            self.store.update(got["id"], {"featured": True})
        if vector and got.get("id"):
            # A title the drawing carries is the artwork's, where it has none yet.
            if vector["title"] and not self.store.resolve(got["id"])["title"]:
                self.store.update(got["id"], {"title": vector["title"]})
            w, h = picture_size(data)
            got.update(kind="image/png", picture=base64.b64encode(data).decode(), width=w, height=h,
                       canvas=vector["canvas"], vector_bytes=vector["bytes"])
        return got

    def _brief(self, it: dict, row) -> dict:
        return {"id": it["id"], "at": it["at"], "title": it["title"], "caption": it["caption"],
                "asked": row["prompt_original"], "drawn": row["prompt_effective"], "origin": it["origin"],
                "width": it["width"], "height": it["height"], "pids": it["pids"]}

    def op_find(self, req: dict, owner: bool) -> dict:
        audience = "owner" if owner else "household"
        total, items = self.store.listing(q=clean(req.get("q"), 200) or "", limit=8, audience=audience)
        names = {c["id"]: c["name"] for c in self.store.collections(audience)}
        out = []
        for it in items:
            brief = self._brief(it, self.store.resolve(it["id"]))
            brief["collections"] = [names[c] for c in it["collections"] if c in names]
            out.append(brief)
        return {"total": total, "items": out}

    def op_fetch(self, req: dict, owner: bool) -> dict:
        row = self.store.resolve(req.get("id"))
        if row["status"] != "active" or (not owner and row["audience"] != "household"):
            raise Problem("There is no artwork by that id.")      # the same words as for one that is not there
        data, kind = self.store.read(row)
        return {"item": self._brief(self.store.item(row), row), "kind": kind,
                "picture": base64.b64encode(data).decode()}

    def op_stats(self, req: dict, owner: bool) -> dict:
        with self.store.lock:
            stats = self.store.stats()
        if not owner:
            return {"stats": {"count": stats["count"]}}
        return {"stats": stats, "health": self.store.health()}

    # The owner's alone.
    def op_list(self, req: dict, owner: bool) -> dict:
        limit = req.get("limit", 60)
        offset = req.get("offset", 0)
        if not (isinstance(limit, int) and isinstance(offset, int)) or isinstance(limit, bool) or isinstance(offset, bool):
            raise Problem("Invalid page.")
        collection = req.get("collection") or ""
        if collection and not (isinstance(collection, str) and COLLECTION_ID.fullmatch(collection)):
            raise Problem("There is no collection by that name.")
        total, items = self.store.listing(
            q=clean(req.get("q"), 200) or "", sort=str(req.get("sort") or "newest"), collection=collection,
            favorites=req.get("favorites") is True, deleted=req.get("deleted") is True,
            limit=max(1, min(200, limit)), offset=max(0, offset))
        with self.store.lock:
            return {"total": total, "items": items, "collections": self.store.collections(),
                    "featured": self.store.featured(), "stats": self.store.stats()}

    def op_get(self, req: dict, owner: bool) -> dict:
        return {"item": self.store.item(self.store.resolve(req.get("id")), meta=True)}

    def op_image(self, req: dict, owner: bool) -> dict:
        row = self.store.resolve(req.get("id"))
        size = req.get("size")
        if size == "svg":                        # the source, as it was written: to be saved, never shown as a page
            return {"id": row["id"], "kind": "image/svg+xml", "name": f"photolab-{row['id']}.svg",
                    "picture": base64.b64encode(self.store.source(row).encode("utf-8")).decode()}
        if size == "4k":                         # drawn again from the source, as large as a television
            source = self.store.source(row)
            if SVG is None:
                raise Problem("Vector artwork is not set up on this machine.")
            try:
                data, _w, _h = SVG.rendered(source, VECTOR_EXPORT)
            except (SVG.Refused, SVG.Failed) as e:
                raise Problem(f"It could not be drawn that large ({e}).") from None
            if len(data) > PICTURE_MAX:
                raise Problem("Drawn that large it is more than can be sent at once.")
            return {"id": row["id"], "kind": "image/png", "name": f"photolab-{row['id']}-4k.png",
                    "picture": base64.b64encode(data).decode()}
        data, kind = self.store.read(row, thumb=size == "thumb")
        return {"id": row["id"], "kind": kind, "name": f"photolab-{row['id']}.{KINDS[kind]}",
                "picture": base64.b64encode(data).decode()}

    def op_vector(self, req: dict, owner: bool) -> dict:
        """Whether vector artwork can be taken here, and the fonts a
        drawing may name: what is on this machine is all that is drawn with."""
        ready = bool(SVG is not None and SVG.renderer())
        # A family by its first name, once: a machine has a thousand entries, most of them weights of a few.
        fonts = sorted({f.split(",")[0].strip() for f in SVG.fonts()} - {""})[:2000] if ready else []
        return {"ready": ready, "fonts": fonts, "side": VECTOR_SIDE,
                "export": VECTOR_EXPORT, "most_bytes": SVG.MOST_BYTES if SVG is not None else 0}

    def op_source(self, req: dict, owner: bool) -> dict:
        """The SVG of a vector artwork, for him to work on: a revision is
        made from what he wrote, not from a picture of it."""
        row = self.store.resolve(req.get("id"))
        if row["status"] != "active" or (not owner and row["audience"] != "household"):
            raise Problem("There is no artwork by that id.")
        return {"id": row["id"], "title": row["title"], "canvas": row["canvas"], "svg": self.store.source(row)}

    def op_update(self, req: dict, owner: bool) -> dict:
        return {"item": self.store.update(req.get("id"), req)}

    def op_collect(self, req: dict, owner: bool) -> dict:
        return {"item": self.store.collect(req.get("id"), req.get("collection"), req.get("on") is not False)}

    def op_collection_new(self, req: dict, owner: bool) -> dict:
        return {"collection": self.store.collection_new(req.get("name"))}

    def op_collection_rename(self, req: dict, owner: bool) -> dict:
        return {"collection": self.store.collection_rename(req.get("collection"), req.get("name"))}

    def op_collection_delete(self, req: dict, owner: bool) -> dict:
        self.store.collection_delete(req.get("collection"))
        return {}

    def op_delete(self, req: dict, owner: bool) -> dict:
        return {"item": self.store.delete(req.get("id"))}

    def op_restore(self, req: dict, owner: bool) -> dict:
        return {"item": self.store.delete(req.get("id"), restore=True)}

    def op_purge(self, req: dict, owner: bool) -> dict:
        if req.get("confirm") is not True:
            raise Problem("Confirmation required: a purge cannot be undone.")
        self.store.purge(req.get("id"))
        return {}


class Door(socketserver.StreamRequestHandler):
    timeout = 30                                 # a caller that opens the door and says nothing

    def handle(self) -> None:
        try:
            line = self.rfile.readline(LINE_MAX)
            if len(line) >= LINE_MAX and not line.endswith(b"\n"):
                reply = {"ok": False, "too_large": True, "text": "That is more than the gallery takes at once."}
            else:
                reply = self.server.desk.call(self.server.role, json.loads(line or b"null"))
        except Exception as e:                   # noqa: BLE001 - one bad question, not the service
            log(f"gallery: a question tripped it: {type(e).__name__}")
            reply = {"ok": False, "text": f"The gallery tripped over that ({type(e).__name__})."}
        try:
            self.wfile.write(json.dumps(reply).encode() + b"\n")
        except OSError:
            pass


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True


DOORS = ("assistant", "owner")


def serve() -> None:
    os.umask(0o077)
    desk = Desk(Store(DIR))
    servers = []
    names = (os.environ.get("LISTEN_FDNAMES") or "").split(":")
    if os.environ.get("LISTEN_PID") == str(os.getpid()) and int(os.environ.get("LISTEN_FDS") or 0) >= 1:
        for n, name in enumerate(names):          # systemd made the doors, and says which is which
            if name in DOORS:
                srv = Server(os.path.join(RUN, name + ".sock"), Door, bind_and_activate=False)
                srv.socket.close()
                srv.socket = socket.socket(fileno=3 + n)
                srv.role, srv.desk = name, desk
                servers.append(srv)
    else:                                         # run by hand: the doors are made here
        os.makedirs(RUN, exist_ok=True)
        for name in DOORS:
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
        sys.exit("douglas-gallery: no door to listen at")
    st = desk.store.stats()
    log(f"douglas-gallery: {st['count']} artworks ({st['deleted']} deleted), {st['bytes']} bytes, doors: "
        + ", ".join(s.role for s in servers) + f"; database version {desk.store.version}; thumbnails "
        + ("on" if PILImage is not None else "off (no Pillow)"))
    for srv in servers[1:]:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    servers[0].serve_forever()


# ── a backup that stands by itself ───────────────────────────────────────

def sha_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for piece in iter(lambda: f.read(1 << 20), b""):
            h.update(piece)
    return h.hexdigest()


def backup(root: str, dest: str) -> dict:
    """Every original, checked against its name, a snapshot of the database,
    and a manifest, into `dest`. What was purged here is taken out of the
    backup too: a purge that a backup undoes is not a purge."""
    if not os.path.isdir(dest):
        raise Problem("the backup place is not there (not mounted?)")
    src = sqlite3.connect(f"file:{os.path.join(root, 'gallery.db')}?mode=ro", uri=True, timeout=30)
    src.row_factory = sqlite3.Row
    rows = src.execute("SELECT id, sha256, ext, bytes FROM artworks ORDER BY id").fetchall()
    gone = {r[0] for r in src.execute("SELECT sha256 FROM gone")}
    copied, sums = 0, []
    try:                                         # a gallery from before vector artwork has no such column
        vectors = sorted({r[0] for r in src.execute("SELECT vector FROM artworks WHERE vector IS NOT NULL")})
    except sqlite3.Error:
        vectors = []
    for sha in vectors:
        rel = os.path.join("vectors", sha[:2], f"{sha}.svg")
        here, there = os.path.join(root, rel), os.path.join(dest, rel)
        if not (os.path.isfile(there) and sha_of(there) == sha):
            if sha_of(here) != sha:
                raise Problem(f"a vector source ({sha[:16]}) is not what it was: not backed up")
            os.makedirs(os.path.dirname(there), exist_ok=True)
            shutil.copyfile(here, there + ".part")
            os.replace(there + ".part", there)
            copied += 1
        sums.append(f"{sha}  vectors/{sha[:2]}/{sha}.svg")
    for where, _dirs, names in os.walk(os.path.join(dest, "vectors")):
        for n in names:                          # a source nothing is drawn from any more: its artwork was purged
            if n.split(".")[0] not in vectors:
                os.remove(os.path.join(where, n))
    for r in rows:
        here = os.path.join(root, "originals", r["sha256"][:2], f"{r['sha256']}.{r['ext']}")
        there = os.path.join(dest, "originals", r["sha256"][:2], f"{r['sha256']}.{r['ext']}")
        if not (os.path.isfile(there) and os.path.getsize(there) == r["bytes"]):
            if sha_of(here) != r["sha256"]:
                raise Problem(f"{r['id']} is not the picture it was: not backed up")
            os.makedirs(os.path.dirname(there), exist_ok=True)
            shutil.copyfile(here, there + ".part")
            if sha_of(there + ".part") != r["sha256"]:
                os.remove(there + ".part")
                raise Problem(f"{r['id']} did not arrive whole")
            os.replace(there + ".part", there)
            copied += 1
        sums.append(f"{r['sha256']}  originals/{r['sha256'][:2]}/{r['sha256']}.{r['ext']}")
    removed = 0
    for where, _dirs, names in os.walk(os.path.join(dest, "originals")):
        for n in names:
            if n.split(".")[0] in gone:
                os.remove(os.path.join(where, n))
                removed += 1
    part = os.path.join(dest, "gallery.db.part")
    if os.path.exists(part):
        os.remove(part)
    out = sqlite3.connect(part)
    src.backup(out)
    out.close()
    os.replace(part, os.path.join(dest, "gallery.db"))
    version = src.execute("PRAGMA user_version").fetchone()[0]
    src.close()
    with open(os.path.join(dest, "SHA256SUMS"), "w", encoding="utf-8") as f:
        f.write("\n".join(sums) + ("\n" if sums else ""))
    manifest = {"what": "douglas-gallery backup", "at": time.time(), "version": version,
                "artworks": len(rows), "copied": copied, "purged_removed": removed}
    with open(os.path.join(dest, "MANIFEST.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=1)
    return manifest


def restore(root: str, src: str) -> int:
    """A backup, into a gallery that has nothing in it yet."""
    if os.path.exists(os.path.join(root, "gallery.db")):
        raise Problem("there is a gallery here already: a backup is restored only into an empty one")
    with open(os.path.join(src, "MANIFEST.json"), encoding="utf-8") as f:
        if json.load(f).get("what") != "douglas-gallery backup":
            raise Problem("that is not a gallery backup")
    os.makedirs(root, mode=0o700, exist_ok=True)
    n = 0
    with open(os.path.join(src, "SHA256SUMS"), encoding="utf-8") as f:
        for line in f:
            sha, rel = line.split()
            if not SHA.fullmatch(sha) or os.path.normpath(rel).startswith(("..", "/")):
                raise Problem("the backup's list of pictures cannot be trusted")
            if sha_of(os.path.join(src, rel)) != sha:
                raise Problem(f"{rel} in the backup is damaged: nothing restored")
            n += 1
    with open(os.path.join(src, "SHA256SUMS"), encoding="utf-8") as f:
        for line in f:
            sha, rel = line.split()
            os.makedirs(os.path.dirname(os.path.join(root, rel)), mode=0o700, exist_ok=True)
            shutil.copyfile(os.path.join(src, rel), os.path.join(root, rel))
            os.chmod(os.path.join(root, rel), 0o400)
    shutil.copyfile(os.path.join(src, "gallery.db"), os.path.join(root, "gallery.db"))
    os.chmod(os.path.join(root, "gallery.db"), 0o600)
    return n


def check(root: str) -> list[str]:
    """What is wrong with the gallery, in lines; none if nothing is."""
    db = sqlite3.connect(f"file:{os.path.join(root, 'gallery.db')}?mode=ro", uri=True)
    wrong = [r[0] for r in db.execute("PRAGMA integrity_check") if r[0] != "ok"]
    for ident, sha, ext in db.execute("SELECT id, sha256, ext FROM artworks"):
        path = os.path.join(root, "originals", sha[:2], f"{sha}.{ext}")
        if not os.path.isfile(path):
            wrong.append(f"{ident}: its picture is missing")
        elif sha_of(path) != sha:
            wrong.append(f"{ident}: its picture is damaged")
    try:
        sources = db.execute("SELECT id, vector FROM artworks WHERE vector IS NOT NULL").fetchall()
    except sqlite3.Error:
        sources = []
    for ident, sha in sources:
        path = os.path.join(root, "vectors", sha[:2], f"{sha}.svg")
        if not os.path.isfile(path):
            wrong.append(f"{ident}: its vector source is missing")
        elif sha_of(path) != sha:
            wrong.append(f"{ident}: its vector source is damaged")
    db.close()
    return wrong


def main(argv: list[str]) -> int:
    what = argv[1] if len(argv) > 1 else "serve"
    if what == "serve":
        serve()
        return 0
    os.umask(0o077)
    if what == "backup":
        dest = argv[2] if len(argv) > 2 else BACKUP_DIR
        seen = {"at": time.time(), "ok": False, "why": ""}
        try:
            if not dest:
                raise Problem("no backup place is set (GALLERY_BACKUP_DIR)")
            got = backup(DIR, dest)
            seen.update(ok=True, artworks=got["artworks"])
            print(f"backed up {got['artworks']} artworks to {dest} ({got['copied']} new)")
        except (Problem, OSError, sqlite3.Error) as e:
            seen["why"] = str(e)[:120]
            print(f"not backed up: {e}")
        try:
            with open(os.path.join(DIR, "backup.json"), "w", encoding="utf-8") as f:
                json.dump(seen, f)
        except OSError:
            pass
        # No place set is the usual state of things, not a failure of the timer.
        return 0 if seen["ok"] or not dest else 1
    if what == "restore" and len(argv) > 2:
        try:
            print(f"restored {restore(DIR, argv[2])} artworks into {DIR}")
            return 0
        except (Problem, OSError, ValueError) as e:
            print(f"not restored: {e}")
            return 1
    if what == "check":
        wrong = check(DIR)
        print("\n".join(wrong) if wrong else "the gallery is whole")
        return 1 if wrong else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
