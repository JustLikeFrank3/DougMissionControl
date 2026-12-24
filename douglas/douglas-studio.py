#!/usr/bin/env python3
"""douglas-studio - cards made from a photograph, as projects: what was asked, what exists, what passed.

Runs ON DOUGLAS as its own user. Pillow and numpy (douglas_card.py, beside
this file, is the recipe). It has no network: the workstation's card is
asked through douglas-compute's door, like every other piece of work that
wants a card, and the pictures it makes are handed to whoever asked.

    douglas-studio.py serve     the service (douglas-studio.service)
    douglas-studio.py check     what it would run with: the fonts, the
                                card's kinds; nothing is listened on
    douglas-studio.py ask DOOR  one question from standard input, as JSON,
                                at a door of the running service (by hand)

What a project is. One photograph, kept whole under its sha256, and the
cast found in it: the people and animals, each with an outline. A person
says once that the cast is right. After that any number of candidates: each
a brief (the scene in words, the shape, the lettering, the effects) and a
seed, and each in exactly one state, which this program keeps and nobody
can talk it out of:

    submitted   asked for, and not made yet: waiting for the card, being
                painted, or being finished. Nothing is known of how it looks
    made        the card exists, as files, with the checks it passed
    failed      it could not be made, and why, in this program's own words
    cancelled   taken back before it was made

Douglas owns the idea (the brief is his); this program owns the facts. He
is told a state and never a picture he has not been handed.

How a candidate is made (the recipe, card.v1): the cast is put on the card
at the place the layout gives; the image model (FLUX.1 Fill, on the
workstation's card) paints everything outside their outline; their own
pixels are put back over whatever it made of them; snow, flare and grade
are added here from the seed; the inscription and the year are set as
type; and the card is written out at 5 x 7 in, 300 dots to the inch.
Checked on the way: that every pixel of the cast is the photograph's, that
a detector finds each of them where they stand and nobody else anywhere,
that the lettering set is the lettering asked for, and the export's size.

Two doors, told apart by which a caller can open:
    assistant.sock   the house line's pipeline: its own projects only
    owner.sock       the owner's conversation and Mission Control: every
                     project, and what only the owner does (the print
                     files, deleting a project, an outline made by hand)
One line of JSON in, one out; a picture travels inside it, in base64.

The journal has ids, letters, sizes and timings. Never a scene, a title,
an inscription or anything else that was asked for.

Environment (/etc/douglas/studio.env):
  STUDIO_DIR                 projects and their files   (/var/lib/douglas-studio)
  STUDIO_COMPUTE             douglas-compute's door     (/run/douglas-compute/consumer.sock)
  STUDIO_CARD_WAIT_S         how long a candidate waits for a card that is
                             somebody else's just now                 (600)
  STUDIO_FILL_TIMEOUT_S, STUDIO_OUTLINE_TIMEOUT_S, STUDIO_COUNT_TIMEOUT_S
                             the longest each piece of work may take
                                                             (300, 150, 90)
  STUDIO_FONT_DISPLAY, STUDIO_FONT_SERIF
                             the faces the lettering is set in, if not the
                             ones found under /usr/share/fonts
  STUDIO_OUTLINE_SIDE        the photograph is outlined at this size (2048)
"""
import base64
import hashlib
import importlib.util
import io
import json
import os
import queue
import re
import shutil
import socket
import socketserver
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def beside(name: str):
    path = os.path.join(HERE, name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def E(name: str, default: str = "") -> str:
    v = os.environ.get(name, "")
    return v if v != "" else default


DIR = E("STUDIO_DIR", "/var/lib/douglas-studio")
RUN = E("STUDIO_RUN", "/run/douglas-studio")
COMPUTE = E("STUDIO_COMPUTE", "/run/douglas-compute/consumer.sock")
CARD_WAIT_S = float(E("STUDIO_CARD_WAIT_S", "600"))
CARD_AGAIN_S = float(E("STUDIO_CARD_AGAIN_S", "20"))
START_S = float(E("STUDIO_START_S", "20"))
FILL_TIMEOUT_S = float(E("STUDIO_FILL_TIMEOUT_S", "300"))
OUTLINE_TIMEOUT_S = float(E("STUDIO_OUTLINE_TIMEOUT_S", "150"))
COUNT_TIMEOUT_S = float(E("STUDIO_COUNT_TIMEOUT_S", "90"))
OUTLINE_SIDE = int(E("STUDIO_OUTLINE_SIDE", "2048"))
LINE_MAX = 40_000_000
PICTURE_MAX = 24_000_000                           # bytes of a photograph handed in
MOST_PROJECTS = 40                                 # a door
MOST_CANDIDATES = 60                               # a project
MOST_WAITING = 4                                   # candidates of one project not yet made
MOST_ATTEMPTS = 3                                  # paintings of one candidate
OTHERS_IN_IT = "others in the painting"            # why a candidate was painted again unasked
PROJECT_ID = re.compile(r"s-[0-9a-f]{12}")
LETTER = re.compile(r"[A-Z]{1,2}")
NAME = re.compile(r"[a-z]{2,12}(?:-[0-9]{1,2})?")
KINDS = ("person", "dog", "cat")
FINAL = ("made", "failed", "cancelled")
DOORS = ("assistant", "owner")
PRINT_FILES = ("card-5x7.pdf", "card-5x7.png", "card-bleed.png")

# What a card that was not to be had is called, for a person.
CARD_AWAY = ("the workstation's graphics card was not to be had: it is switched off, in its other system, or a "
             "game has it")
NO_ROOM = ("the workstation had too little memory free for the image model: other programs there were using it")


def away_words(why) -> str:
    """Why the card was not to be had, for a person."""
    return f"{NO_ROOM if 'no room' in str(why) else CARD_AWAY} ({why})"


class Problem(Exception):
    """Said back to the caller, in words a person can be told."""


class Away(Exception):
    """The card is not to be had just now. Asking again later may work."""


class Failed(Exception):
    """It was tried and went wrong, and asking the same again will too."""


class Over(Exception):
    """A candidate that ends here, and how: its state and the reason."""

    def __init__(self, state: str, why: str = ""):
        super().__init__(why)
        self.state, self.why = state, why


class Cancelled(Exception):
    pass


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def written(path: str, data: bytes) -> None:
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.part"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def read(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def letter_for(n: int) -> str:
    """0 is A, 25 is Z, 26 is AA."""
    return (chr(64 + n // 26) if n >= 26 else "") + chr(65 + n % 26)


# ── the card, through douglas-compute ────────────────────────────────────

class Compute:
    """Work for the workstation's card, handed in at douglas-compute's door
    as someone-is-waiting work: taken at once or not at all, so nothing of
    ours is ever started and then stopped for a conversation. Whatever
    becomes of a job, it is taken out of the ledger again, input and all."""

    def __init__(self, path: str):
        self.path = path
        self.one = threading.Lock()                # the card does one thing of ours at a time

    def asked(self, msg: dict, body: bytes = b"", timeout: float = 10.0) -> dict:
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(timeout)
        try:
            s.connect(self.path)
            if body:
                msg = dict(msg, bytes=len(body))
            s.sendall(json.dumps(msg).encode() + b"\n" + body)
            with s.makefile("rb") as f:
                got = json.loads(f.readline(LINE_MAX) or b"{}")
            return got if isinstance(got, dict) else {}
        except (OSError, ValueError):
            return {}
        finally:
            s.close()

    def offers(self, kind: str) -> tuple:
        lane = (self.asked({"op": "capabilities"}, timeout=5).get("kinds") or {}).get(kind)
        if lane is None:
            return False, "nothing on the card does that"
        return bool(lane.get("card")), str(lane.get("why") or "")

    def run(self, kind: str, params: dict, body: bytes, timeout_s: float, cancelled=lambda: False,
            on_start=lambda: None) -> tuple:
        """One job, to its end: (what came back, piece by piece; the job as
        the ledger tells it). Away if the card would not have it, Failed if
        it went wrong there, Cancelled if we were told to stop."""
        ok, why = self.offers(kind)
        if not ok:
            raise Away(why or "the card is not offering it")
        ident = f"studio-{kind}-{os.urandom(8).hex()}"
        with self.one:
            got = self.asked({"op": "submit", "id": ident, "kind": kind, "priority": "interactive",
                              "params": params}, body, timeout=30)
            if not got.get("ok"):
                raise Away(str(got.get("why") or "douglas-compute gave no answer")[:120])
            began, started = time.monotonic(), False
            try:
                while True:
                    if cancelled():
                        raise Cancelled()
                    job = self.asked({"op": "wait", "id": ident, "timeout": 2.0}, timeout=8).get("job") or {}
                    state = job.get("state")
                    if state == "done":
                        pieces = self.asked({"op": "result", "id": ident}, timeout=60).get("segments")
                        if not isinstance(pieces, list) or not pieces:
                            raise Failed("nothing came back")
                        return pieces, job
                    if state == "running":
                        if not started:
                            started = True
                            on_start()
                    elif state == "failed" and started:
                        raise Failed(str(job.get("why") or "it failed on the card")[:160])
                    elif state != "queued" or started:
                        # Refused, given up for a game, or gone: the card's, not the work's.
                        raise Away(str(job.get("why") or job.get("waiting") or state or "no answer")[:120])
                    waited = time.monotonic() - began
                    if waited >= (timeout_s if started else START_S):
                        if started:
                            raise Failed("it was not finished in time")
                        raise Away(f"not started ({job.get('waiting') or 'waiting'})"[:120])
            finally:
                self.asked({"op": "forget", "id": ident}, timeout=5)      # stops it too, if it is still going


# ── what is kept ─────────────────────────────────────────────────────────

class Store:
    def __init__(self, root: str):
        self.root = os.path.join(root, "p")
        os.makedirs(self.root, mode=0o700, exist_ok=True)
        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)
        self.projects: dict = {}
        for name in sorted(os.listdir(self.root)):
            if not PROJECT_ID.fullmatch(name):
                continue
            try:
                p = json.loads(read(os.path.join(self.root, name, "project.json")))
                if p.get("id") == name:
                    self.projects[name] = p
            except (OSError, ValueError):
                log(f"studio: project {name} cannot be read and is left alone")

    def at(self, pid: str, *more: str) -> str:
        return os.path.join(self.root, pid, *more)

    def save(self, p: dict) -> None:
        """Called with the lock held."""
        p["updated"] = time.time()
        written(self.at(p["id"], "project.json"), json.dumps(p, indent=1).encode())
        self.changed.notify_all()

    def visible(self, role: str) -> list:
        return sorted((p for p in self.projects.values() if role == "owner" or p["door"] == role),
                      key=lambda p: -p["updated"])

    def find(self, role: str, req: dict) -> dict:
        """The project a question is about: the one named, or else the
        newest one of that conversation, or of that door."""
        pid = req.get("project")
        if pid:
            p = self.projects.get(pid) if isinstance(pid, str) else None
            if p is None or (role != "owner" and p["door"] != role):
                raise Problem("There is no such project.")
            return p
        mine = self.visible(role)
        chat = req.get("chat")
        same = [p for p in mine if chat and p.get("chat") == chat]
        if not (same or mine):
            raise Problem("There is no card project yet. One is started from a photograph: do=start.")
        return (same or mine)[0]

    def candidate(self, p: dict, letter) -> dict:
        letter = str(letter or "").strip().upper()
        if letter not in p["candidates"]:
            have = ", ".join(p["order"]) or "none yet"
            raise Problem(f"There is no candidate {letter or '(none named)'} in this project. There are: {have}.")
        return p["candidates"][letter]


# ── the work ─────────────────────────────────────────────────────────────

class Studio:
    def __init__(self, root: str, compute: Compute, card):
        self.card, self.compute, self.store = card, compute, Store(root)
        self.faces = card.fonts({"display": E("STUDIO_FONT_DISPLAY"), "serif": E("STUDIO_FONT_SERIF")})
        self.todo: "queue.Queue" = queue.Queue()
        self.plate_s = 85.0                            # how long a plate took, last time
        with self.store.lock:
            for p in self.store.projects.values():     # what was under way when this last stopped
                for letter in p["order"]:
                    if p["candidates"][letter]["state"] == "submitted":
                        p["candidates"][letter]["sub"] = "waiting"
                        self.todo.put((p["id"], letter))
        threading.Thread(target=self.bench, daemon=True, name="bench").start()

    # -- the photograph and its cast ----------------------------------------

    def outlined(self, pid: str, cast: dict | None = None, points: dict | None = None) -> dict:
        """Have the photograph outlined, and keep what comes back: who was
        found, an outline each, one of everyone, and a picture of the
        outlines for a person to look at."""
        Image = self.card.Image
        reference = Image.open(self.store.at(pid, "reference.png")).convert("RGB")
        small, _k = self.card.reduced(reference, OUTLINE_SIDE)
        head = {"image": len(small)}
        if cast:
            head["cast"] = cast
        if points:
            head["points"] = points
        pieces, job = self.compute.run("outline", {}, json.dumps(head).encode() + b"\n" + small, OUTLINE_TIMEOUT_S)
        info, masks, overlay = {}, {}, b""
        for piece in pieces:
            part = piece.get("part")
            if part == "cast":
                info = piece
            elif part == "mask" and isinstance(piece.get("png"), str):
                masks[str(piece.get("name"))] = Image.open(io.BytesIO(base64.b64decode(piece["png"]))).convert("L")
            elif part == "overlay" and isinstance(piece.get("jpeg"), str):
                overlay = base64.b64decode(piece["jpeg"])
        members = []
        for m in info.get("cast") if isinstance(info.get("cast"), list) else []:
            name, kind = str(m.get("name") or ""), str(m.get("kind") or "")
            if NAME.fullmatch(name) and kind in KINDS and name in masks and name != "all":
                members.append({"name": name, "kind": kind, "score": m.get("score"), "pixels": m.get("pixels"),
                                **({"taken_for": str(m["taken_for"])[:12]} if m.get("taken_for") else {})})
        if "all" not in masks and members:
            raise Failed("the outline of everyone did not come back")
        os.makedirs(self.store.at(pid, "cast"), mode=0o700, exist_ok=True)
        for old in os.listdir(self.store.at(pid, "cast")):
            os.remove(self.store.at(pid, "cast", old))
        for name in [m["name"] for m in members] + (["all"] if members else []):
            full = self.card.hard(masks[name].resize(reference.size, Image.BILINEAR))
            written(self.store.at(pid, "cast", f"{name}.png"), self.card.encoded(full.convert("1"), "PNG"))
        if overlay:
            written(self.store.at(pid, "cast", "overlay.jpg"), overlay)
        found = {k: sum(1 for m in members if m["kind"] == k) for k in KINDS}
        short = {k: int(v) for k, v in (info.get("short") or {}).items() if k in KINDS and isinstance(v, int) and v > 0}
        log(f"studio: {pid} outlined: {found['person']} people, {found['dog']} dogs, {found['cat']} cats"
            + (f", short of {sum(short.values())}" if short else ""))
        return {"state": "found", "members": members, "found": found, "short": short,
                "left_out": len(info.get("left_out") or []), "by": "outline", "why": "",
                "took_s": (job.get("detail") or {}).get("outline_s")}

    def op_start(self, role: str, req: dict) -> dict:
        try:
            data = base64.b64decode(str(req.get("picture") or ""), validate=True)
        except ValueError:
            data = b""
        if not data or len(data) > PICTURE_MAX:
            raise Problem("A card is started from a photograph, and none came with this (or it is too large).")
        try:
            reference = self.card.opened(data)
        except Exception:                          # noqa: BLE001 - whatever it is, it is not a photograph
            raise Problem("That is not a picture that can be opened.") from None
        if min(reference.size) < 480:
            raise Problem("That photograph is too small to print: it needs to be at least 480 dots on its short side.")
        digest = sha(data)
        with self.store.lock:
            again = next((p for p in self.store.visible(role) if p["door"] == role
                          and p["reference"]["sha256"] == digest), None)
            if again is None and len([p for p in self.store.projects.values() if p["door"] == role]) >= MOST_PROJECTS:
                raise Problem("There are as many card projects kept as there is room for. The owner can delete one.")
            if again is None:
                pid = "s-" + os.urandom(6).hex()
                os.makedirs(self.store.at(pid), mode=0o700)
                written(self.store.at(pid, "reference.orig"), data)
                written(self.store.at(pid, "reference.png"), self.card.encoded(reference, "PNG"))
                p = {"id": pid, "title": " ".join(str(req.get("title") or "").split())[:60], "door": role,
                     "line": str(req.get("line") or "")[:20], "chat": str(req.get("chat") or "")[:80],
                     "created": time.time(), "updated": time.time(),
                     "reference": {"sha256": digest, "bytes": len(data), "size": list(reference.size)},
                     "cast": {"state": "pending", "members": [], "found": {}, "why": ""},
                     "candidates": {}, "order": [], "final": None}
                self.store.projects[pid] = p
                self.store.save(p)
                log(f"studio: {pid} started at the {role}'s door, a photograph of {reference.width}x{reference.height}")
            else:
                p = again
        if p["cast"]["state"] == "pending":
            self.outline_now(p)
        return self.cast_said(p, started=again is None)

    def outline_now(self, p: dict, cast: dict | None = None, points: dict | None = None) -> None:
        try:
            got = self.outlined(p["id"], cast, points)
        except Away as e:
            got = {"state": "pending", "members": [], "found": {}, "why": away_words(e)}
        except Failed as e:
            got = {"state": "pending", "members": [], "found": {}, "why": f"the outlining failed ({e})"}
        with self.store.lock:
            p["cast"] = got
            self.store.save(p)

    def cast_said(self, p: dict, **more) -> dict:
        c = p["cast"]
        out = {"project": p["id"], "title": p["title"], "cast": {k: c.get(k) for k in
                                                               ("state", "members", "found", "short", "why", "by")},
               **more}
        path = self.store.at(p["id"], "cast", "overlay.jpg")
        if c["state"] != "pending" and os.path.isfile(path):
            out["overlay"] = b64(read(path))
        return out

    def op_cast(self, role: str, req: dict) -> dict:
        """The person has said who is in the photograph: so many people,
        dogs and cats, or simply that what was found is right."""
        p = self.store.find(role, req)
        said = {}
        for k, field in (("person", "people"), ("dog", "dogs"), ("cat", "cats")):
            v = req.get(field)
            if v is not None:
                if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 12:
                    raise Problem("How many of each is a whole number.")
                said[k] = v
        c = p["cast"]
        if c["state"] == "pending" or (said and any(said.get(k, c["found"].get(k, 0)) != c["found"].get(k, 0)
                                                    for k in KINDS)):
            want = {k: said.get(k, (c.get("found") or {}).get(k, 0)) for k in KINDS} if said else None
            if p["order"] and c["state"] == "confirmed":
                raise Problem("This project's cast is settled and cards have been made from it. A different cast "
                              "is a new project: start one from the photograph.")
            self.outline_now(p, want)
            c = p["cast"]
            if c["state"] == "pending":
                return self.cast_said(p, confirmed=False)
            if said and any(c["found"].get(k, 0) != want[k] for k in KINDS):
                return self.cast_said(p, confirmed=False)
        if not c["members"]:
            raise Problem("Nobody was found in the photograph, so there is no one to put on a card.")
        if req.get("confirm") is True or said:
            with self.store.lock:
                c.update(state="confirmed", confirmed_at=time.time())
                self.store.save(p)
            log(f"studio: {p['id']} cast confirmed, {len(c['members'])} in it")
        return self.cast_said(p, confirmed=c["state"] == "confirmed")

    def op_adopt(self, role: str, req: dict) -> dict:
        """Owner only: outlines made by hand, in place of the outliner's.
        {"masks": {name: {"kind", "png"}}, "all": png}"""
        p = self.store.find(role, req)
        Image = self.card.Image
        size = tuple(p["reference"]["size"])
        given = req.get("masks") if isinstance(req.get("masks"), dict) else {}
        members, pictures = [], {}
        for name, m in given.items():
            if not (NAME.fullmatch(str(name)) and isinstance(m, dict) and m.get("kind") in KINDS and name != "all"):
                raise Problem("Each outline has a name and a kind (person, dog or cat).")
            pictures[name] = self.card.hard(Image.open(io.BytesIO(base64.b64decode(m["png"]))).resize(size, Image.BILINEAR))
            members.append({"name": name, "kind": m["kind"], "score": None,
                            "pixels": int((self.card.np.asarray(pictures[name]) > 0).sum())})
        if not members or not isinstance(req.get("all"), str):
            raise Problem("Outlines by hand: one for each of the cast, and one of everyone together.")
        pictures["all"] = self.card.hard(Image.open(io.BytesIO(base64.b64decode(req["all"]))).resize(size, Image.BILINEAR))
        with self.store.lock:
            if p["order"]:
                raise Problem("Cards have been made from this project's cast already.")
            os.makedirs(self.store.at(p["id"], "cast"), mode=0o700, exist_ok=True)
            for old in os.listdir(self.store.at(p["id"], "cast")):
                os.remove(self.store.at(p["id"], "cast", old))
            for name, picture in pictures.items():
                written(self.store.at(p["id"], "cast", f"{name}.png"), self.card.encoded(picture.convert("1"), "PNG"))
            p["cast"] = {"state": "confirmed", "members": members, "by": "hand", "why": "", "short": {},
                         "found": {k: sum(1 for m in members if m["kind"] == k) for k in KINDS},
                         "confirmed_at": time.time()}
            self.store.save(p)
        log(f"studio: {p['id']} cast adopted by hand, {len(members)} in it")
        return self.cast_said(p, confirmed=True)

    # -- candidates ---------------------------------------------------------

    def waiting(self, p: dict) -> list:
        return [x for x in p["order"] if p["candidates"][x]["state"] == "submitted"]

    def eta(self, ahead: int) -> int:
        return int((ahead + 1) * (self.plate_s + 25))

    def submit(self, p: dict, brief: dict, parent: str | None, rnd: str, plate_from: str | None = None) -> dict:
        """Called with the lock held."""
        if p["cast"]["state"] != "confirmed":
            raise Problem("Not submitted. The person has not yet said that the outline of who is in the photograph "
                          "is right. Ask them, then say so with do=cast.")
        if len(p["order"]) >= MOST_CANDIDATES:
            raise Problem("This project has as many candidates as it can hold.")
        if len(self.waiting(p)) >= MOST_WAITING:
            raise Problem(f"Not submitted: {MOST_WAITING} candidates of this project are still being made. "
                          "Wait for those first.")
        if (brief["inscription"] or brief["year"]) and len(self.faces) < 2:
            raise Problem("Not submitted: the fonts the lettering is set in are not installed on Douglas.")
        letter = letter_for(len(p["order"]))
        if brief["seed"] is None:
            brief["seed"] = self.card.seed_of(p["id"], letter, brief["scene"])
        ahead = self.todo.qsize()
        c = {"letter": letter, "brief": brief, "parent": parent, "round": rnd, "state": "submitted",
             "sub": "waiting", "why": "", "submitted": time.time(), "attempts": [], "checks": {}, "files": {},
             "plate_from": plate_from}
        p["candidates"][letter] = c
        p["order"].append(letter)
        os.makedirs(self.store.at(p["id"], "c", letter), mode=0o700, exist_ok=True)
        self.store.save(p)
        self.todo.put((p["id"], letter))
        log(f"studio: {p['id']} {letter} submitted" + (f", from {parent}" if parent else "")
            + (", plate kept" if plate_from else ""))
        return {"project": p["id"], "candidate": letter, "state": "submitted", "ahead": ahead,
                "eta_s": 25 if plate_from else self.eta(ahead), "title": brief["title"],
                "left_out": list(brief.get("left_out") or [])}

    def op_make(self, role: str, req: dict) -> dict:
        p = self.store.find(role, req)
        try:
            brief = self.card.brief_from(req.get("brief") if isinstance(req.get("brief"), dict) else {})
        except self.card.Refused as e:
            raise Problem(f"Not submitted. {e}") from None
        with self.store.lock:
            return self.submit(p, brief, None, str(req.get("round") or os.urandom(4).hex())[:40])

    def op_revise(self, role: str, req: dict) -> dict:
        p = self.store.find(role, req)
        with self.store.lock:
            old = self.store.candidate(p, req.get("candidate"))
            asked = dict(req.get("brief") if isinstance(req.get("brief"), dict) else {})
            asked.pop("seed", None)
            try:
                brief = self.card.brief_from(asked, before=old["brief"])
            except self.card.Refused as e:
                raise Problem(f"Not submitted. {e}") from None
            same_plate = all(brief[k] == old["brief"][k] for k in ("scene", "orientation", "layout"))
            if req.get("new_look") is True or not same_plate:
                # Another painting: of other words, or of the same words again.
                brief["seed"] = None if not same_plate else (old["brief"]["seed"] + 1) % 2 ** 31
                keep = None
            else:
                keep = old["letter"] if old["state"] == "made" else None
            if brief == {"left_out": [], **old["brief"]}:
                raise Problem("Not submitted: nothing was changed from candidate " + old["letter"]
                              + ". Say what should be different, or ask for a new look of the same scene.")
            return self.submit(p, brief, old["letter"], str(req.get("round") or os.urandom(4).hex())[:40], keep)

    def op_redo(self, role: str, req: dict) -> dict:
        """The same candidate, painted again from another seed: for a plate
        that came back with something nobody asked for in it."""
        p = self.store.find(role, req)
        with self.store.lock:
            c = self.store.candidate(p, req.get("candidate"))
            if c["state"] != "made":
                raise Problem(f"Candidate {c['letter']} is {c['state']}, so there is nothing to paint again.")
            if len(c["attempts"]) >= MOST_ATTEMPTS:
                raise Problem(f"Candidate {c['letter']} has been painted {len(c['attempts'])} times. That is the "
                              "most: it goes to the person as it is, with what is wrong with it said.")
            last = c["attempts"][-1]["seed"] if c["attempts"] else c["brief"]["seed"]
            c["brief"]["seed"] = (last + 1) % 2 ** 31
            c.update(state="submitted", sub="waiting", why="", plate_from=None,
                     redo=str(req.get("why") or "")[:80], round=str(req.get("round") or c["round"])[:40])
            ahead = self.todo.qsize()
            self.store.save(p)
            self.todo.put((p["id"], c["letter"]))
            log(f"studio: {p['id']} {c['letter']} to be painted again (attempt {len(c['attempts']) + 1})")
            return {"project": p["id"], "candidate": c["letter"], "state": "submitted", "ahead": ahead,
                    "eta_s": self.eta(ahead)}

    def op_cancel(self, role: str, req: dict) -> dict:
        p = self.store.find(role, req)
        with self.store.lock:
            which = self.waiting(p) if req.get("candidate") in (None, "", "all") \
                else [self.store.candidate(p, req.get("candidate"))["letter"]]
            done = []
            for letter in which:
                c = p["candidates"][letter]
                if c["state"] == "submitted":
                    c["cancel"] = True
                    if c["sub"] == "waiting":
                        c.update(state="cancelled", why="taken back before it was made")
                    done.append(letter)
            self.store.save(p)
        return {"project": p["id"], "cancelled": done}

    def told(self, p: dict, c: dict) -> dict:
        """A candidate as it is told: its state and the facts, no pictures."""
        out = {"candidate": c["letter"], "title": c["brief"]["title"], "state": c["state"], "parent": c["parent"],
               "orientation": c["brief"]["orientation"], "layout": c["brief"]["layout"],
               "snow": c["brief"]["snow"], "flare": c["brief"]["flare"], "round": c["round"]}
        if c["brief"].get("left_out"):
            out["left_out"] = list(c["brief"]["left_out"])
        if c["state"] == "submitted":
            out["doing"] = c["sub"]
        if c["why"]:
            out["why"] = c["why"]
        if c["state"] == "made":
            out["checks"] = {k: v.get("ok") for k, v in c["checks"].items()}
            out["notes"] = self.notes(c)
            out["attempts"] = len(c["attempts"])
            if self.repainted(c):
                out["repainted"] = self.repainted(c)
            out["took_s"] = c.get("took_s")
            out["final"] = p["final"] == c["letter"]
            out["shown_as"] = c.get("shown_as")
        return out

    @staticmethod
    def repainted(c: dict) -> str:
        """That a candidate was painted again by the program itself because
        of who the detector found in it, and what came of that: a fact for
        whoever tells the person, not a fault of the card."""
        tries = c.get("attempts") or []
        if not any(a.get("redone_for") == OTHERS_IN_IT for a in tries):
            return ""
        kept = next((a for a in tries if a.get("kept")), tries[-1])
        most = max(int(a.get("others") or 0) for a in tries)
        return (f"painted {len(tries)} times, because the detector found others in a painting who are not in the "
                f"cast ({most} at the most); the painting kept has "
                + ("none" if not kept.get("others") else f"{kept['others']}, the fewest of them"))

    @staticmethod
    def notes(c: dict) -> list:
        """What the checks found that a person should hear, in words."""
        out, ch = [], c["checks"]
        count = ch.get("count") or {}
        if count.get("ok") is False:
            missing = [n for n, there in (count.get("cast_found") or {}).items() if not there]
            if missing:
                out.append("the detector did not find " + ", ".join(missing) + " where they stand")
            if count.get("extras"):
                kinds = ", ".join(sorted({str(x.get("kind")) for x in count["extras"]}))
                out.append(f"the detector found someone who is not in the cast ({kinds}): the image model may have "
                           "painted a figure into the scene")
                if c.get("not_again"):
                    out.append("it could not be painted again (" + str(c["not_again"])[:120] + ")")
        elif count.get("ok") is None:
            out.append("who is in the picture was not counted (" + str(count.get("why") or "the counter was away") + ")")
        if (ch.get("lock") or {}).get("ok") is False:
            out.append("the cast's own pixels did not all come through unchanged")
        if (ch.get("lettering") or {}).get("ok") is False:
            out.append("the lettering set is not the lettering asked for")
        if (ch.get("export") or {}).get("ok") is False:
            out.append("the print file is not the right size")
        seen = ch.get("unasked_lettering") or {}
        if seen.get("ok") is False:
            out.append("his eyes think the image model painted lettering of its own into the scene (they can be wrong)")
        return out

    def op_status(self, role: str, req: dict) -> dict:
        p = self.store.find(role, req)
        with self.store.lock:
            which = [x for x in p["order"] if not req.get("round") or p["candidates"][x]["round"] == req["round"]]
            return {"project": p["id"], "title": p["title"], "cast": {k: p["cast"].get(k) for k in ("state", "found", "by")},
                    "candidates": [self.told(p, p["candidates"][x]) for x in which], "final": p["final"],
                    "over": all(p["candidates"][x]["state"] in FINAL for x in which)}

    def op_wait(self, role: str, req: dict) -> dict:
        """The round once every candidate in it is over, or as it stands
        when the time runs out."""
        p = self.store.find(role, req)
        try:
            end = time.monotonic() + max(0.0, min(100.0, float(req.get("timeout", 30))))
        except (TypeError, ValueError):
            end = time.monotonic() + 30
        with self.store.changed:
            while True:
                got = self.op_status(role, dict(req, project=p["id"]))
                left = end - time.monotonic()
                if got["over"] or left <= 0 or p["id"] not in self.store.projects:
                    return got
                self.store.changed.wait(timeout=min(left, 5.0))

    def made(self, p: dict, req: dict) -> dict:
        c = self.store.candidate(p, req.get("candidate"))
        if c["state"] != "made":
            raise Problem(f"Candidate {c['letter']} is {c['state']}: there is no picture of it.")
        return c

    def record(self, p: dict, c: dict) -> dict:
        """How it was made, in the words the gallery keeps."""
        plate, parent = c.get("plate") or {}, p["candidates"].get(c["parent"] or "") or {}
        return {k: v for k, v in {
            "origin": "edit", "prompt_effective": plate.get("prompt") or c["brief"]["scene"],
            "model": plate.get("model"),
            "device": plate.get("device"), "backend": "card", "size": "x".join(map(str, self.card.TRIM[c["brief"]["orientation"]])),
            "seed": c["brief"]["seed"], "steps": plate.get("steps"), "guidance": plate.get("guidance"),
            "load_s": plate.get("load_s"), "infer_s": plate.get("infer_s"), "total_s": c.get("took_s"),
            "decision": "card", "parent": parent.get("shown_as")}.items() if v is not None}

    def op_proof(self, role: str, req: dict) -> dict:
        p = self.store.find(role, req)
        with self.store.lock:
            c = self.made(p, req)
            return {"project": p["id"], "candidate": c["letter"], "title": c["brief"]["title"],
                    "picture": b64(read(self.store.at(p["id"], "c", c["letter"], "proof.jpg"))),
                    "record": self.record(p, c), "notes": self.notes(c)}

    def op_plate(self, role: str, req: dict) -> dict:
        """What the image model painted, before anything was laid over it:
        for whoever looks it over for things nobody asked for."""
        p = self.store.find(role, req)
        with self.store.lock:
            c = self.made(p, req)
            return {"project": p["id"], "candidate": c["letter"],
                    "picture": b64(read(self.store.at(p["id"], "c", c["letter"], "plate.jpg")))}

    def op_sheet(self, role: str, req: dict) -> dict:
        """Several made candidates side by side, as one picture."""
        p = self.store.find(role, req)
        with self.store.lock:
            asked = req.get("candidates") if isinstance(req.get("candidates"), list) else \
                [x for x in p["order"] if p["candidates"][x]["round"] == req.get("round")]
            which = [self.store.candidate(p, x) for x in asked]
            which = [c for c in which if c["state"] == "made"][:6]
            if not which:
                raise Problem("None of those candidates is made, so there is nothing to show.")
            items = [(c["letter"], c["brief"]["title"], read(self.store.at(p["id"], "c", c["letter"], "proof.jpg")))
                     for c in which]
            return {"project": p["id"], "candidates": [c["letter"] for c in which],
                    "picture": b64(self.card.sheet(items, self.faces) if len(items) > 1 else items[0][2]),
                    "record": self.record(p, which[0]) if len(which) == 1 else {"origin": "edit", "backend": "card"}}

    def op_note(self, role: str, req: dict) -> dict:
        """Something learned about a made candidate outside this program:
        the id it was shown under, or what somebody's eyes made of it."""
        p = self.store.find(role, req)
        with self.store.lock:
            c = self.made(p, req)
            shown = req.get("shown_as")
            if isinstance(shown, str) and re.fullmatch(r"[pg]-[0-9a-f]{6,40}", shown):
                c["shown_as"] = shown
            check = req.get("check")
            if check == "unasked_lettering":
                said = str(req.get("said") or "")[:12].lower()
                c["checks"]["unasked_lettering"] = {"by": str(req.get("by") or "eyes")[:20], "said": said,
                                                    "ok": {"no": True, "yes": False}.get(said)}
            self.store.save(p)
            return {"project": p["id"], "candidate": c["letter"], "notes": self.notes(c)}

    def op_final(self, role: str, req: dict) -> dict:
        """The person has chosen. The print files are set apart under names
        that say what they are."""
        p = self.store.find(role, req)
        with self.store.lock:
            c = self.made(p, req)
            where = self.store.at(p["id"], "final")
            shutil.rmtree(where, ignore_errors=True)
            os.makedirs(where, mode=0o700)
            stem = re.sub(r"[^a-z0-9]+", "-", (p["title"] or "card").lower()).strip("-")[:40] or "card"
            files = []
            for name in PRINT_FILES:
                data = read(self.store.at(p["id"], "c", c["letter"], name))
                kept = f"{stem}-{c['letter']}-{name.split('-', 1)[1]}"
                written(os.path.join(where, kept), data)
                files.append({"name": kept, "bytes": len(data), "sha256": sha(data)})
            p["final"] = c["letter"]
            c["approved"] = time.time()
            self.store.save(p)
            log(f"studio: {p['id']} final is {c['letter']}")
            size = self.card.TRIM[c["brief"]["orientation"]]
            return {"project": p["id"], "candidate": c["letter"], "title": c["brief"]["title"], "files": files,
                    "inches": [size[0] / self.card.DPI, size[1] / self.card.DPI], "dpi": self.card.DPI,
                    "folder": where, "notes": self.notes(c)}

    # -- the owner's --------------------------------------------------------

    def op_projects(self, role: str, req: dict) -> dict:
        with self.store.lock:
            return {"projects": [{"id": p["id"], "title": p["title"], "door": p["door"], "line": p["line"],
                                  "created": p["created"], "updated": p["updated"], "cast": p["cast"]["state"],
                                  "candidates": len(p["order"]), "waiting": len(self.waiting(p)), "final": p["final"]}
                                 for p in self.store.visible(role)]}

    def op_export(self, role: str, req: dict) -> dict:
        p = self.store.find(role, req)
        with self.store.lock:
            c = self.made(p, dict(req, candidate=req.get("candidate") or p["final"]))
            name = str(req.get("file") or "card-5x7.pdf")
            if name not in (*PRINT_FILES, "proof.jpg", "provenance.json"):
                raise Problem("The files of a card are: " + ", ".join(PRINT_FILES) + ", proof.jpg, provenance.json.")
            data = read(self.store.at(p["id"], "c", c["letter"], name))
            return {"project": p["id"], "candidate": c["letter"], "file": name, "bytes": len(data),
                    "sha256": sha(data), "data": b64(data)}

    def op_forget(self, role: str, req: dict) -> dict:
        """The project, its photograph and every card made from it, gone."""
        if req.get("confirm") is not True:
            raise Problem("Confirmation required: a deleted project cannot be brought back.")
        if not isinstance(req.get("project"), str):
            raise Problem("Which project? Deleting needs its id.")
        p = self.store.find(role, req)
        with self.store.lock:
            for letter in self.waiting(p):
                p["candidates"][letter]["cancel"] = True
            del self.store.projects[p["id"]]
            shutil.rmtree(self.store.at(p["id"]), ignore_errors=True)
            self.store.changed.notify_all()
        log(f"studio: {p['id']} deleted")
        return {"deleted": p["id"]}

    # -- the bench: one candidate at a time ---------------------------------

    def bench(self) -> None:
        while True:
            pid, letter = self.todo.get()
            try:
                self.make(pid, letter)
            except Exception as e:                 # noqa: BLE001 - one candidate, not the service
                log(f"studio: {pid} {letter} tripped the bench: {type(e).__name__}")
                self.over(pid, letter, "failed", f"the studio tripped over it ({type(e).__name__})")

    def over(self, pid: str, letter: str, state: str, why: str = "", **more) -> None:
        with self.store.lock:
            p = self.store.projects.get(pid)
            if p is None:
                return
            c = p["candidates"][letter]
            c.update(state=state, why=why, sub="", **more)
            c.pop("cancel", None)
            self.store.save(p)
        if state != "made":                        # a made card's own line says more
            log(f"studio: {pid} {letter} {state}" + (f" ({why[:80]})" if why else ""))

    def stage(self, pid: str, letter: str, sub: str) -> bool:
        """Say what is being done now. False if it was taken back meanwhile."""
        with self.store.lock:
            p = self.store.projects.get(pid)
            c = (p or {}).get("candidates", {}).get(letter)
            if c is None or c["state"] != "submitted" or c.get("cancel"):
                return False
            c["sub"] = sub
            self.store.save(p)
            return True

    def gone(self, pid: str, letter: str) -> bool:
        p = self.store.projects.get(pid)
        c = (p or {}).get("candidates", {}).get(letter)
        return c is None or bool(c.get("cancel")) or c["state"] != "submitted"

    def make(self, pid: str, letter: str) -> None:
        try:
            self.work(pid, letter)
        except Over as e:
            self.over(pid, letter, e.state, e.why)

    def painted(self, pid: str, letter: str, init, paint, words: str, seed: int, orientation: str,
                again: bool = False) -> tuple:
        """One plate from the image model: (its bytes, how it was made). The
        first painting waits for a card that is away; a second does not,
        since there is a plate already and whatever has the card keeps it."""
        card = self.card
        a, b = card.encoded(init, "JPEG", quality=95), card.encoded(paint, "PNG")
        body = json.dumps({"prompt": words, "image": len(a), "mask": len(b)}).encode() + b"\n" + a + b
        size = "x".join(map(str, card.RENDER[orientation]))
        until, pieces, job = time.monotonic() + (0 if again else CARD_WAIT_S), None, {}
        while pieces is None:
            if not self.stage(pid, letter, "waiting to be painted again" if again else "waiting"):
                raise Over("cancelled", "taken back before it was made")
            try:
                pieces, job = self.compute.run(
                    "fill", {"size": size, "seed": seed}, body, FILL_TIMEOUT_S,
                    cancelled=lambda: self.gone(pid, letter),
                    on_start=lambda: self.stage(pid, letter, "painting again" if again else "painting"))
            except Cancelled:
                raise Over("cancelled", "taken back while it was being painted") from None
            except Failed as e:
                raise Over("failed", f"the image model did not make the picture ({e})") from None
            except Away as e:
                if time.monotonic() >= until:
                    raise Over("failed", away_words(e)) from None
                time.sleep(CARD_AGAIN_S)
        detail = job.get("detail") if isinstance(job.get("detail"), dict) else {}
        how = {"model": job.get("model"), "device": job.get("device"), "seed": seed, "size": size,
               **{k: detail.get(k) for k in ("steps", "guidance", "load_s", "infer_s")}}
        if isinstance(detail.get("infer_s"), (int, float)):
            self.plate_s = float(detail["infer_s"]) + float(detail.get("load_s") or 0)
        return base64.b64decode(str(pieces[0].get("picture") or "")), how

    def work(self, pid: str, letter: str) -> None:
        """One candidate, from submitted to made. A plate the count finds
        somebody else in is painted again by itself, from the next seed and
        with the scene saying that nobody else is there: only the places
        they were found in, over the painting with the fewest of them, if
        those places are a small part of it, and otherwise all of it.
        MOST_ATTEMPTS paintings of a candidate at most, and the card is
        made of the one with the fewest others in it. What each painting
        was is written down. A detector can be wrong both ways, so a card
        it still finds somebody in is made all the same, and says so."""
        card, Image = self.card, self.card.Image
        with self.store.lock:
            p = self.store.projects.get(pid)
            c = (p or {}).get("candidates", {}).get(letter)
            if c is None or c["state"] != "submitted":
                return
            if c.get("cancel"):
                raise Over("cancelled", "taken back before it was made")
            brief, plate_from = dict(c["brief"]), c.get("plate_from")
            cast = [dict(m) for m in p["cast"]["members"]]
            ref_size = tuple(p["reference"]["size"])
            before, asked_again = [dict(a) for a in c["attempts"]], c.get("redo")
        began = time.time()
        here = self.store.at(pid, "c", letter)
        reference = Image.open(self.store.at(pid, "reference.png")).convert("RGB")
        everyone = Image.open(self.store.at(pid, "cast", "all.png")).convert("L")
        try:
            picture, outline, where = card.placed(reference, everyone, brief)
        except card.Refused as e:
            raise Over("failed", str(e)) from None

        # A plate kept from the candidate this one revises is the one the
        # person has seen: it is never painted again here.
        kept_from = plate_from if plate_from and os.path.isfile(self.store.at(pid, "c", plate_from, "plate.jpg")) else None
        init, paint = (None, None) if kept_from else card.plate_inputs(picture, outline, brief["orientation"])
        nobody = any(a.get("others") for a in before)  # found with others in it before: said from the start
        seed, best, tried, stopped = brief["seed"], None, [], ""
        over = None                                    # the plate and the places the next painting goes over
        while True:
            if kept_from:
                plate_bytes = read(self.store.at(pid, "c", kept_from, "plate.jpg"))
                with self.store.lock:
                    how = dict(p["candidates"][kept_from].get("plate") or {}, reused_from=kept_from)
            else:
                words = brief["scene"] + (" " + card.NOBODY_ELSE if nobody else "")
                try:
                    plate_bytes, how = self.painted(pid, letter, *((over["plate"], over["spots"]) if over
                                                                   else (init, paint)),
                                                    words, seed, brief["orientation"], again=bool(tried))
                except Over as e:
                    if best is None or e.state != "failed":
                        raise
                    stopped = e.why                    # the plate there is stands
                    break
                if nobody:
                    how["prompt"] = words
                if over:
                    how["over"] = {"plate_sha256": over["sha256"], "share": round(over["share"], 4)}
            try:
                plate = Image.open(io.BytesIO(plate_bytes)).convert("RGB")
                wrong = "" if plate.size == card.RENDER[brief["orientation"]] \
                    else "the picture that came back is not the size asked for"
            except Exception:                          # noqa: BLE001
                wrong = "what came back from the card is not a picture"
            if wrong and best is None:
                raise Over("failed", wrong)
            if wrong:
                stopped = wrong
                break
            if not self.stage(pid, letter, "checking"):
                raise Over("cancelled", "taken back before it was finished")
            # Why this is not the first painting, if it is not: the program's
            # own doing (also when a restart came between), or somebody's asking.
            why_again = OTHERS_IN_IT if tried or (before and before[-1].get("others") and not asked_again) \
                else (asked_again or "")
            as_painted = dict(brief, seed=seed)
            state = card.lock(plate, picture, outline, as_painted)
            count = self.counted(card.u8(state["img"]), cast, where, as_painted, ref_size, pid)
            others = len(count.get("extras") or []) if count.get("ok") is False else 0
            how["sha256"] = sha(plate_bytes)
            this = {"seed": seed, "plate_sha256": how["sha256"], "at": time.time(),
                    **({"others": others} if count.get("ok") is not None else {}),
                    **({"over": how["over"]} if how.get("over") else {}),
                    **({"redone_for": why_again} if why_again else {})}
            tried.append(this)
            if best is None or others < best["others"]:
                best = {"others": others, "brief": as_painted, "state": state, "count": count, "how": how,
                        "plate": plate_bytes, "try": this}
            if kept_from or not others or len(before) + len(tried) >= MOST_ATTEMPTS:
                break
            nobody, seed = True, (seed + 1) % 2 ** 31
            found = best["count"]
            where_they_are, share = card.spots([x.get("box") for x in found.get("extras") or []
                                                if isinstance(x, dict)], found.get("counted"), paint)
            over = {"plate": Image.open(io.BytesIO(best["plate"])).convert("RGB"), "spots": where_they_are,
                    "share": share, "sha256": best["how"]["sha256"]} if 0 < share <= card.OVER_MOST else None
            with self.store.lock:                      # so that a restart goes on from here, not from the start
                p = self.store.projects.get(pid)
                if p is None:
                    return
                p["candidates"][letter]["attempts"] = before + tried
                p["candidates"][letter]["brief"]["seed"] = seed
                self.store.save(p)
            log(f"studio: {pid} {letter}: {others} found in it not of the cast, to be painted again "
                + (f"where they are ({share:.1%} of it)" if over else "whole")
                + f" (painting {len(before) + len(tried) + 1} of {MOST_ATTEMPTS} at most)")
        if not self.stage(pid, letter, "finishing"):
            raise Over("cancelled", "taken back before it was finished")

        brief, state, how, plate_bytes = best["brief"], best["state"], best["how"], best["plate"]
        best["try"]["kept"] = True
        checks = {"lock": state["check"], "count": best["count"]}
        try:
            final, set_as = card.finish(state, brief, self.faces)
        except card.Refused as e:
            raise Over("failed", str(e)) from None
        files = card.exports(final, brief["orientation"])
        checks["lettering"] = {"asked": {"inscription": brief["inscription_asked"], "year": brief["year"]},
                               "set": set_as, "rule": "typewriter quotes set as printer's",
                               "ok": set_as["inscription"] == brief["inscription"] and set_as["year"] == brief["year"]}
        checks["export"] = card.export_check(files, brief["orientation"])
        written(os.path.join(here, "plate.jpg"), plate_bytes)
        for name, data in files.items():
            written(os.path.join(here, name), data)
        with self.store.lock:
            p = self.store.projects.get(pid)
            if p is None:
                return
            c = p["candidates"][letter]
            attempts = [{k: v for k, v in a.items() if k != "kept"} for a in before] + tried
            prov = {"recipe": card.RECIPE, "project": pid, "candidate": letter, "parent": c["parent"],
                    "brief": brief, "geometry": card.geometry(brief), "placed": where,
                    "reference_sha256": p["reference"]["sha256"],
                    "outline_sha256": sha(read(self.store.at(pid, "cast", "all.png"))), "cast": cast,
                    "plate": how, "attempts": attempts, "checks": checks,
                    "files": {n: {"bytes": len(d), "sha256": sha(d)} for n, d in files.items()},
                    "made": time.time()}
            written(os.path.join(here, "provenance.json"), json.dumps(prov, indent=1).encode())
        took = round(time.time() - began, 1)
        self.over(pid, letter, "made", plate=how, attempts=attempts, checks=checks, made=time.time(), took_s=took,
                  files=prov["files"], plate_from=None, brief=brief, not_again=stopped)
        log(f"studio: {pid} {letter} made in {took:.0f} s"
            + (f", of painting {len(before) + tried.index(best['try']) + 1} of {len(attempts)}" if len(tried) > 1 else "")
            + "; checks "
            + ", ".join(f"{k} {'ok' if v.get('ok') else ('not run' if v.get('ok') is None else 'NOT OK')}"
                        for k, v in checks.items())
            + (f"; not painted again: {stopped[:80]}" if stopped else ""))

    def counted(self, locked, cast: list, where: dict, brief: dict, ref_size: tuple, pid: str) -> dict:
        """Who a detector finds in the card, held against where the cast
        stands. Not being able to ask is not a failure of the card: it is
        said, and the card is made."""
        card, Image = self.card, self.card.Image
        try:
            masks = {m["name"]: Image.open(self.store.at(pid, "cast", f"{m['name']}.png")).convert("L") for m in cast}
            standing = card.placed_cast(masks, where, brief["orientation"], ref_size)
            order = [m["name"] for m in cast]
            labels = card.encoded(card.label_map(standing, order), "PNG")
            picture, _k = card.reduced(locked, 1400, quality=90)
            head = {"image": len(picture), "labels": len(labels),
                    "cast": {str(n): {"name": m["name"], "kind": m["kind"]} for n, m in enumerate(cast, 1)}}
            pieces, _job = self.compute.run("count", {}, json.dumps(head).encode() + b"\n" + picture + labels,
                                            COUNT_TIMEOUT_S)
            got = next((x for x in pieces if x.get("part") == "count"), None)
            if not isinstance(got, dict) or not isinstance(got.get("ok"), bool):
                return {"ok": None, "why": "the counter's answer could not be read"}
            return {"ok": got["ok"], "cast_found": got.get("cast_found") or {}, "extras": got.get("extras") or [],
                    "counted": list(card.opened(picture).size),      # what a found one's box is measured in
                    "noted": [str(x)[:80] for x in (got.get("noted") or [])][:8],
                    "wanted": {k: sum(1 for m in cast if m["kind"] == k) for k in KINDS}}
        except (Away, Failed, Cancelled) as e:
            return {"ok": None, "why": f"the counter was not to be had ({e})"[:160]}
        except Exception as e:                     # noqa: BLE001
            return {"ok": None, "why": f"the count could not be made ({type(e).__name__})"}


# ── the doors ────────────────────────────────────────────────────────────

ASSISTANT = ("start", "cast", "make", "revise", "redo", "cancel", "status", "wait", "proof", "plate", "sheet",
             "note", "final")
OWNER = (*ASSISTANT, "adopt", "projects", "export", "forget")


class Door(socketserver.StreamRequestHandler):
    timeout = 180                                # a wait is answered within 100 s; an outline within 150

    def handle(self) -> None:
        studio, role = self.server.studio, self.server.role
        try:
            line = self.rfile.readline(LINE_MAX)
            req = json.loads(line or b"null")
            op = str(req.get("op") or "") if isinstance(req, dict) else ""
            if len(line) >= LINE_MAX and not line.endswith(b"\n"):
                reply = {"ok": False, "text": "That is more than the studio takes at once."}
            elif op not in (OWNER if role == "owner" else ASSISTANT):
                reply = {"ok": False, "text": f"There is no {op or 'such thing'} at this door."}
            else:
                reply = {"ok": True, **getattr(studio, "op_" + op)(role, req)}
        except Problem as e:
            reply = {"ok": False, "text": str(e)}
        except Exception as e:                   # noqa: BLE001 - one bad question, not the service
            log(f"studio: a question tripped it: {type(e).__name__}")
            reply = {"ok": False, "text": f"The studio tripped over that ({type(e).__name__})."}
        try:
            self.wfile.write(json.dumps(reply).encode() + b"\n")
        except OSError:
            pass


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True


def serve() -> None:
    os.umask(0o077)
    card = beside("douglas_card")
    studio = Studio(DIR, Compute(COMPUTE), card)
    servers = []
    names = (os.environ.get("LISTEN_FDNAMES") or "").split(":")
    if os.environ.get("LISTEN_PID") == str(os.getpid()) and int(os.environ.get("LISTEN_FDS") or 0) >= 1:
        for n, name in enumerate(names):          # systemd made the doors, and says which is which
            if name in DOORS:
                srv = Server(os.path.join(RUN, name + ".sock"), Door, bind_and_activate=False)
                srv.socket.close()
                srv.socket = socket.socket(fileno=3 + n)
                srv.role, srv.studio = name, studio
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
            srv.role, srv.studio = name, studio
            servers.append(srv)
    if not servers:
        sys.exit("douglas-studio: no door to listen at")
    log(f"douglas-studio: {len(studio.store.projects)} projects, {studio.todo.qsize()} candidates to go on with, "
        f"doors: {', '.join(s.role for s in servers)}; fonts: "
        + (", ".join(sorted(studio.faces)) if len(studio.faces) == 2 else "NOT ALL FOUND: no lettering can be set"))
    for srv in servers[1:]:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    servers[0].serve_forever()


def check() -> None:
    card = beside("douglas_card")
    faces = card.fonts({"display": E("STUDIO_FONT_DISPLAY"), "serif": E("STUDIO_FONT_SERIF")})
    print(f"recipe {card.RECIPE}; Pillow {card.Image.__version__}, numpy {card.np.__version__}")
    for role in ("display", "serif"):
        print(f"font, {role}: {faces.get(role) or 'NOT FOUND'}")
    print(f"projects in {DIR}")
    compute = Compute(COMPUTE)
    for kind in ("fill", "outline", "count"):
        ok, why = compute.offers(kind)
        print(f"card, {kind}: {'offered' if ok else 'not to be had (' + (why or 'no answer') + ')'}")


def ask(door: str) -> None:
    """One question at a door of the running service, from standard input."""
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(200)
    s.connect(os.path.join(RUN, door + ".sock"))
    s.sendall(json.dumps(json.loads(sys.stdin.read())).encode() + b"\n")
    with s.makefile("rb") as f:
        sys.stdout.write(f.readline(LINE_MAX).decode())


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "serve":
        serve()
    elif what == "check":
        check()
    elif what == "ask" and len(sys.argv) == 3 and sys.argv[2] in DOORS:
        ask(sys.argv[2])
    else:
        sys.exit(__doc__.split("\n\n")[1])
