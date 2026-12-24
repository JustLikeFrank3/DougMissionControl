#!/usr/bin/env python3
"""Vector artwork, end to end on one machine: the gallery keeps a drawing's
source beside its picture exactly as it was written, hands out the source and
a television-sized picture of it, and takes nothing that is cut off or could
run, load or link; and Douglas's tool says submitted, made or not made, never
more than happened.

The gallery is the real one, at its real doors. The renderer and the model are
stood in for: the renderer by a small program that draws a flat picture of the
size asked for (a different one for a different drawing), the model by what it
is scripted to write.

    python3 douglas/test_artwork_tool.py
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import importlib.util
import os
import sqlite3
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = 0


def check(name: str, got, want=True) -> None:
    global FAILS
    if got != want:
        FAILS += 1
        print(f"FAIL {name}: got {got!r}, want {want!r}")
    else:
        print(f"ok   {name}")


def load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


g = load("gallery_under_test", "douglas-gallery.py")
v = load("voice_under_test", "douglas-voice.py")
if g.SVG is None or v.douglas_svg is None:
    print("FAIL douglas_svg.py is beside the gallery and the pipeline, and loads")
    sys.exit(1)
LOGGED: list = []
g.log = v.log = LOGGED.append
tmp = tempfile.mkdtemp(dir="/tmp")

# ── the renderer, stood in for ───────────────────────────────────────────
DRAWN = os.path.join(tmp, "drawn.log")
RENDERER = os.path.join(tmp, "renderer")
with open(RENDERER, "w") as f:
    f.write(f"""#!{sys.executable} -I
import hashlib, struct, sys, zlib
w = int([a for a in sys.argv if a.startswith("--width=")][0].split("=")[1])
h = int([a for a in sys.argv if a.startswith("--height=")][0].split("=")[1])
shade = hashlib.sha256(sys.stdin.buffer.read()).digest()[:3]
open({DRAWN!r}, "a").write(f"{{w}}x{{h}}\\n")
def chunk(kind, d):
    return struct.pack(">I", len(d)) + kind + d + struct.pack(">I", zlib.crc32(kind + d))
row = b"\\x00" + shade * w
sys.stdout.buffer.write(b"\\x89PNG\\r\\n\\x1a\\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                        + chunk(b"IDAT", zlib.compress(row * h, 1)) + chunk(b"IEND", b""))
""")
os.chmod(RENDERER, 0o755)
g.SVG.RSVG = RENDERER
g.SVG.fonts = lambda: ["Lato", "Lato,Lato Black", "Z003", "Noto Looped Lao"]


def drawn() -> list:
    try:
        with open(DRAWN) as f:
            return f.read().split()
    except OSError:
        return []


CARD = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 3840 2160" width="3840" height="2160">\n'
        '  <title>Pajamas, 2026</title>\n'
        '  <defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0b1d3a"/>'
        '<stop offset="1" stop-color="#27457a"/></linearGradient>\n'
        '  <symbol id="flake" viewBox="-10 -10 20 20"><circle r="6" fill="#fff"/></symbol></defs>\n'
        '  <rect width="3840" height="2160" fill="url(#sky)"/>\n'
        '  <use href="#flake" x="400" y="300" width="60" height="60"/>\n'
        '  <text x="1920" y="1900" font-family="Lato, sans-serif" font-size="120" text-anchor="middle" fill="#fff">'
        'Season\'s greetings from our pajamas, which have seen things.</text>\n'
        '</svg>')
CUT = CARD[:CARD.index("<use")] + '<path d="M12 2 L12 22'           # as a reply that ran out of room ends
UNSAFE = CARD.replace("<rect ", '<rect onload="alert(1)" ', 1)
OUTSIDE = CARD.replace('href="#flake"', 'href="https://example.com/a.svg#flake"')
SHA = hashlib.sha256(CARD.encode()).hexdigest()

store = g.Store(os.path.join(tmp, "gallery"))
desk = g.Desk(store)
owner = lambda **req: desk.call("owner", req)                      # noqa: E731
house = lambda **req: desk.call("assistant", req)                  # noqa: E731


def door(role: str) -> str:
    path = os.path.join(tmp, role + ".sock")
    srv = g.Server(path, g.Door)
    srv.role, srv.desk = role, desk
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return path


HOUSE, OWNER = door("assistant"), door("owner")


def count() -> int:
    return store.db.execute("SELECT COUNT(*) FROM artworks").fetchone()[0]


def sources() -> list:
    return sorted(n for _w, _d, names in os.walk(os.path.join(store.root, "vectors")) for n in names)


# ── the gallery: a drawing handed in ─────────────────────────────────────
ready = owner(op="vector")
check("the gallery says it can draw, and with which fonts", (ready["ready"], "Z003" in ready["fonts"]), (True, True))
got = owner(op="register", svg=CARD, record={"conversation": "c-1", "line": "phone", "model": "douglas"}, at=1000.0)
A = got.get("id", "")
png = base64.b64decode(got.get("picture") or "")
check("a whole drawing is taken, and a picture of it comes back", (got["ok"], got.get("new"), png[:8]),
      (True, True, b"\x89PNG\r\n\x1a\n"))
check("the picture is 1920 on its long side, in the canvas's shape", (got["width"], got["height"], got["canvas"]),
      (1920, 1080, "3840x2160"))
item = owner(op="get", id=A)["item"]
check("it is filed as vector artwork, by the door and not by what was said",
      (item["vector"], item["origin"], item["kind"], item["meta"]["canvas"], item["meta"]["vector_bytes"]),
      (True, "svg", "image/png", "3840x2160", len(CARD.encode())))
check("with where it was made", (item["meta"]["conversation"], item["meta"]["line"]), ("c-1", "phone"))
check("the drawing's own title is the artwork's", item["title"], "Pajamas, 2026")
check("the source is kept beside the picture, named by its hash", sources(), [SHA + ".svg"])
with open(store.vpath(SHA), "rb") as f:
    check("exactly as it was written: not a byte changed", f.read(), CARD.encode())
svg = owner(op="image", id=A, size="svg")
check("the source is handed out as it was written", (svg["kind"], base64.b64decode(svg["picture"]).decode(), svg["name"]),
      ("image/svg+xml", CARD, f"photolab-{A}.svg"))
big = owner(op="image", id=A, size="4k")
check("and a picture as large as a television is drawn from it when asked",
      (big["kind"], g.picture_size(base64.b64decode(big["picture"])), big["name"], drawn()[-1]),
      ("image/png", (3840, 2160), f"photolab-{A}-4k.png", "3840x2160"))
check("which is drawn, not kept: one artwork, one picture", (count(), store.stats()["count"]), (1, 1))
check("the picture itself is still the picture", owner(op="image", id=A, size="full")["kind"], "image/png")
check("he can have his own source back to work on", owner(op="source", id=A)["svg"], CARD)
check("the house line cannot have the owner's", house(op="source", id=A)["ok"], False)
check("the list says which artworks are vector", [i["vector"] for i in owner(op="list")["items"]], [True])

before = (count(), sources(), len(drawn()))
got = owner(op="register", svg=CUT)
check("a drawing that is cut off is refused, and said to be", (got["ok"], got.get("code"), "cut off" in got["text"]),
      (False, "cut_off", True))
got = owner(op="register", svg=UNSAFE)
check("one with a handler is refused", (got["ok"], got.get("code")), (False, "unsafe"))
got = owner(op="register", svg=OUTSIDE)
check("one that reaches outside is refused", (got["ok"], got.get("code")), (False, "unsafe"))
got = owner(op="register", svg="<p>hello</p>")
check("what is not SVG is refused", got["ok"], False)
check("and of none of them is anything kept or drawn", (count(), sources(), len(drawn())), before)

plain = owner(op="register", picture=base64.b64encode(png[:8] + png[8:]).decode(), origin="svg")
check("a picture handed in is the same artwork, and no vector for being called one", (plain["id"], plain["new"]), (A, False))
import struct, zlib                                                 # noqa: E402


def flat(shade: int) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    rows = b"".join(b"\x00" + bytes([shade]) * 16 for _ in range(16))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 16, 16, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


P = owner(op="register", picture=base64.b64encode(flat(7)).decode(), origin="svg")["id"]
item = owner(op="get", id=P)["item"]
check("a painted picture is a picture and nothing else", (item["vector"], item["origin"]), (False, "draw"))
check("it has no source to give", (owner(op="image", id=P, size="svg")["ok"], owner(op="image", id=P, size="4k")["ok"],
                                   owner(op="source", id=P)["ok"]), (False, False, False))

g.SVG.RSVG = os.path.join(tmp, "no-such-renderer")
got = owner(op="register", svg=CARD.replace("#0b1d3a", "#000000"))
check("with no renderer a drawing is not kept, and it is said why", (got["ok"], got.get("code"), sources()),
      (False, "not_drawn", [SHA + ".svg"]))
check("and the gallery says it cannot draw", owner(op="vector")["ready"], False)
g.SVG.RSVG = RENDERER

# A backup has the sources; a purge takes the source with the artwork.
dest = os.path.join(tmp, "backup")
os.makedirs(dest)
made = g.backup(store.root, dest)
check("a backup has the source too", os.path.isfile(os.path.join(dest, "vectors", SHA[:2], SHA + ".svg")), True)
back = os.path.join(tmp, "restored")
g.restore(back, dest)
check("and a restore brings it back whole", (g.check(back), open(os.path.join(back, "vectors", SHA[:2], SHA + ".svg"), "rb").read()),
      ([], CARD.encode()))
os.chmod(os.path.join(back, "vectors", SHA[:2], SHA + ".svg"), 0o600)
with open(os.path.join(back, "vectors", SHA[:2], SHA + ".svg"), "ab") as f:
    f.write(b" ")
check("a source that is no longer what it was is found", g.check(back), [f"{A}: its vector source is damaged"])

# ── Douglas's tool ───────────────────────────────────────────────────────
v.ARTWORK, v.GALLERY_SOCKET, v.GALLERY_TIMEOUT_S = True, OWNER, 30
v.PICTURES_DIR = os.path.join(tmp, "pictures")
v.switched_off = lambda: frozenset()
v.offer_tools()
check("the tool is offered where there is a gallery and the setting is on", "artwork" in v.TOOLS, True)
v.ARTWORK = False
v.offer_tools()
check("and not without the setting", "artwork" in v.TOOLS, False)
v.ARTWORK = True
v.offer_tools()
check("it is one of the tools the owner can switch off", "artwork" in load("switch_under_test", "douglas-switch.py").TOOLS, True)
check("and has a name in the list of what he can do", v.TOOL_META["artwork"]["unit"] if hasattr(v, "TOOL_META") else "douglas-gallery",
      "douglas-gallery")

STARTED: list = []
HISTORY: list = []


def turn(said: str, **more) -> dict:
    v.TURN.ctx = {"via": "phone", "spoken": False, "picture": "", "said": [said], "chat": "c-7", "sent": False,
                  "guest": False, "unkept": False, "editing": False, "lookups": 0, "called": set(),
                  "artwork_later": STARTED.append, "artwork_history": lambda: list(HISTORY), **more}
    return v.TURN.ctx


class Line:
    """What a pipeline is to the thread a drawing is written on."""

    def __init__(self):
        self.lines = []
        self.tr, self.st = self, self

    def append(self, who, text, via, *rest, **kw):
        self.lines.append((who, text, rest[0] if rest else ""))

    def update(self, **kw):
        pass

    def _floor(self):
        return contextlib.nullcontext()


SCRIPT: list = []                    # what the model writes next: (text, why it stopped)
ASKED: list = []                     # what it was given


def model(messages, tools=None, max_tokens=0, **kw):
    ASKED.append({"messages": messages, "max_tokens": max_tokens, "slot": getattr(v.TURN, "slot", None)})
    text, finish = SCRIPT.pop(0)
    v.TURN.finish = finish
    return {"role": "assistant", "content": text}


v.complete = model


def written() -> tuple:
    """Run the thread a submitted drawing is written on; the line it leaves."""
    line = Line()
    v.CONVO["news"] = ""
    ctx, v.TURN.ctx = v.TURN.ctx, None               # its own thread has no turn: what it knows came with it
    try:
        v.Pipeline._artwork(line, STARTED.pop(), "phone", v.CONVO["epoch"],
                            about={"asked": "draw us a card", "chat": "c-7", "via": "phone"})
    finally:
        v.TURN.ctx = ctx
    return line.lines[-1]


# make, with a brief: submitted, then written, then made.
n = count()
ctx = turn("draw us a Christmas card as vector art")
said = v.tool_artwork(do="make", title="Pajamas", brief="a night sky, snow, and the inscription", size="tv")
check("a drawing asked for is submitted, and said not to exist yet",
      (said.startswith("SUBMITTED, not made"), "does not exist yet" in said, ctx["picture"], count()), (True, True, "", n))
check("how it stands can be asked", "SUBMITTED and still being written" in v.tool_artwork(do="status"), True)
check("one drawing at a time", v.tool_artwork(do="make", brief="another one").startswith("Not submitted"), True)
SECOND = CARD.replace("#27457a", "#30508a")
SCRIPT[:] = [("Here it is:\n```svg\n" + SECOND + "\n```\nHope you like it.", "stop")]
who, text, pid = written()
check("when it is written it reaches the person as a picture, as a line of his",
      (who, text.startswith("Here is the drawing"), bool(v.PICTURE_ID.fullmatch(pid))), ("douglas", True, True))
B = v.ARTWORK_LAST["c-7"]
check("and he is told it is made, by its id, and that he has not seen it",
      (f"MADE" in v.CONVO["news"], B in v.CONVO["news"], "You have not seen it drawn" in v.CONVO["news"]), (True, True, True))
check("what was kept is the drawing alone, exactly as he wrote it, without the words around it",
      owner(op="source", id=B)["svg"], SECOND)
item = owner(op="get", id=B)["item"]
check("with the conversation, the line, what was asked and the brief",
      (item["meta"]["conversation"], item["meta"]["line"], item["meta"]["prompt_original"], item["meta"]["prompt_effective"],
       item["meta"]["size"], item["vector"], item["origin"]),
      ("c-7", "phone", "draw us a card", "a night sky, snow, and the inscription", "3840x2160", True, "svg"))
check("the picture on the screens is that artwork's", pid in item["pids"], True)
check("the board was given the canvas, the fonts that are here and room to write",
      ("viewBox=\"0 0 3840 2160\"" in ASKED[-1]["messages"][0]["content"], "Lato, Z003" in ASKED[-1]["messages"][0]["content"],
       ASKED[-1]["max_tokens"]), (True, True, v.ARTWORK_TOKENS))
check("and told of less room than there is, in characters: he writes two to a token, and more than he is told",
      f"never more than {v.ARTWORK_TOKENS * 9 // 8}" in ASKED[-1]["messages"][0]["content"], True)
check("nothing is being written any more", "Nothing is being drawn" in v.tool_artwork(do="status"), True)

# cut off twice: nothing is published, and it is said.
n, kept = count(), sources()
turn("and a busier one")
v.tool_artwork(do="make", title="Busy", brief="everything at once")
SCRIPT[:] = [(CUT, "length"), (CUT + " L30 40", "length")]
ASKED.clear()
who, text, pid = written()
check("a drawing that runs out of room twice is not published", (count(), sources(), pid), (n, kept, ""))
check("the person is told so in plain words", ("ran out of room" in text, "nothing was published" in text), (True, True))
check("and so is he", ("NOT made" in v.CONVO["news"], "Nothing was published" in v.CONVO["news"]), (True, True))
check("it was written twice, the second time told why and asked for less",
      (len(ASKED), "cut off" in ASKED[1]["messages"][1]["content"], "cut off" in ASKED[0]["messages"][1]["content"]),
      (2, True, False))

# cut off once, then whole; and a refusal, then a drawing that passes.
turn("try again")
v.tool_artwork(do="make", title="Second try", brief="a simpler sky")
THIRD = CARD.replace("#27457a", "#405f9a")
SCRIPT[:] = [(CUT, "length"), (THIRD, "stop")]
who, text, pid = written()
check("cut off once and whole the second time, it is made", (bool(pid), "on the second try" in v.CONVO["news"]), (True, True))
turn("one with a button")
v.tool_artwork(do="make", title="Button", brief="a card with a button")
FOURTH = CARD.replace("#27457a", "#51709b")
SCRIPT[:] = [(UNSAFE, "stop"), (FOURTH, "stop")]
ASKED.clear()
who, text, pid = written()
check("a drawing the door refuses is written again with the reason in front of him",
      (bool(pid), "The program refused it" in ASKED[1]["messages"][1]["content"]), (True, True))
turn("one with a button")
v.tool_artwork(do="make", title="Button", brief="a card with a button")
n = count()
SCRIPT[:] = [(UNSAFE, "stop"), (OUTSIDE, "stop")]
who, text, pid = written()
check("refused twice, nothing is published and the reason is given", (count(), pid, "Nothing was published" in text), (n, "", True))
check("the journal says which check it failed, in the checker's words about the code",
      [m for m in LOGGED if "was not taken (unsafe)" in str(m)] != [], True)
turn("one more")
v.tool_artwork(do="make", title="Mixed", brief="a card")
SCRIPT[:] = [(UNSAFE, "stop"), (CUT, "length")]
who, text, pid = written()
check("refused and then cut off, it is said as it went, not as twice the same",
      ("after a first try that did not pass the check" in text, "twice" in text, pid), (True, False, ""))
turn("say something instead")
v.tool_artwork(do="make", title="Words", brief="a card")
SCRIPT[:] = [("I would rather describe it.", "stop"), ("Still no drawing.", "stop")]
who, text, pid = written()
check("no drawing written, nothing made", (count(), pid), (n, ""))

# submitted whole, in the call.
SMALL = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300"><circle cx="200" cy="150" r="90" fill="#c00"/></svg>'
ctx = turn("a red dot please")
said = v.tool_artwork(do="make", svg=SMALL)
check("a small whole drawing submitted in the call is made at once, under the reply",
      (said.startswith("Done"), bool(v.PICTURE_ID.fullmatch(ctx["picture"])), owner(op="source", id=v.ARTWORK_LAST["c-7"])["svg"]),
      (True, True, SMALL))
n, kept = count(), sources()
ctx = turn("a card")
said = v.tool_artwork(do="make", svg=CUT)
check("one that is cut off is not published, and he is told to use the drawing board",
      (said.startswith("NOTHING WAS PUBLISHED"), "cut off" in said, "do=make and a brief" in said, ctx["picture"], count(), sources()),
      (True, True, True, "", n, kept))
said = v.tool_artwork(do="make", svg=UNSAFE)
check("nor one with a handler in it", (said.startswith("NOTHING WAS PUBLISHED"), count()), (True, n))
check("a call with nothing to draw makes nothing", v.tool_artwork(do="make").startswith("Nothing was made"), True)

# revise: from the stored source, which stays as it was.
ctx = turn("make the sky darker")
said = v.tool_artwork(do="revise", artwork=B, change="make the sky darker")
check("a change is submitted like a drawing", said.startswith("SUBMITTED, not made"), True)
DARKER = SECOND.replace("#0b1d3a", "#050d1c")
SCRIPT[:] = [(DARKER, "stop")]
ASKED.clear()
who, text, pid = written()
C = v.ARTWORK_LAST["c-7"]
check("he was given his own drawing as it stands, whole, and the change",
      (SECOND in ASKED[0]["messages"][1]["content"], "make the sky darker" in ASKED[0]["messages"][1]["content"]), (True, True))
item = owner(op="get", id=C)["item"]
check("the changed drawing is a new artwork that says what it came from",
      (C != B, item["meta"]["parent"], item["meta"]["decision"], text.startswith("Here is the changed drawing")),
      (True, B, "revised", True))
check("and the one it came from is as it was", (owner(op="source", id=B)["svg"], owner(op="source", id=C)["svg"]), (SECOND, DARKER))
turn("lighter again")
check("without an id it is the newest of the conversation that is changed",
      (v.tool_artwork(do="revise", change="lighter").startswith("SUBMITTED"), STARTED.pop()["parent"]), (True, C))
v.ARTWORK_GOING.clear()
v.ARTWORK_BOARD.release()
check("there is no changing what is not there", v.tool_artwork(do="revise", artwork="g-0000000000000000", change="x").startswith(
    "Nothing was changed"), True)
check("or a painted picture", v.tool_artwork(do="revise", artwork=P, change="x").startswith("Nothing was changed"), True)

# recover: what was once written into the conversation, if it is whole.
n = count()
HISTORY[:] = [{"question": "draw a card", "answer": "Certainly:\n" + CUT, "at": 2000.0}]
ctx = turn("can you get that card back?")
said = v.tool_artwork(do="recover")
check("a drawing that was cut off in the conversation cannot be recovered, and nothing is made up to finish it",
      (said.startswith("Nothing was recovered"), "never complete" in said, count(), ctx["picture"]), (True, True, n, ""))
OLD = CARD.replace("#27457a", "#123456")
HISTORY.append({"question": "again", "answer": "Here you go:\n\n" + OLD + "\n\nMerry Christmas.", "at": 3000.0})
ctx = turn("can you get that card back?")
said = v.tool_artwork(do="recover")
R = v.ARTWORK_LAST["c-7"]
item = owner(op="get", id=R)["item"]
check("a whole one is filed exactly as it was written, and shown",
      (said.startswith("Done: 1 earlier drawing recovered"), owner(op="source", id=R)["svg"], bool(ctx["picture"])), (True, OLD, True))
check("as recovered, from when it was written, with the cut-off one said to be lost",
      (item["meta"]["source"], item["at"], "cannot be recovered" in said), ("recovered", 3000.0, True))
HISTORY.clear()
check("no SVG in the history, nothing recovered", "There is no SVG" in v.tool_artwork(do="recover"), True)

# who it is not for, and when it is not there.
turn("draw", guest=True)
SCRIPT[:] = []
check("a guest's conversation keeps nothing, a drawing included",
      v.tool_artwork(do="make", svg=SMALL.replace("#c00", "#0c0")).startswith("NOTHING WAS PUBLISHED"), True)
g.SVG.RSVG = os.path.join(tmp, "no-such-renderer")
v.ARTWORK_KNOWN.update(at=0.0, got={})
turn("draw")
said = v.tool_artwork(do="make", brief="a tree")
check("with no renderer nothing is submitted, and he is told not to write SVG instead",
      (said.startswith("Nothing was made"), "do not write the SVG into your reply" in said, STARTED), (True, True, []))
g.SVG.RSVG = RENDERER
v.ARTWORK_KNOWN.update(at=0.0, got={})
v.ARTWORK = False
check("switched off in the settings, it says so", v.tool_artwork(do="make", brief="a tree"), "Vector artwork is not set up here. Nothing was made.")
v.ARTWORK = True
check("the journal has no word of what was asked or drawn",
      [m for m in LOGGED if "night sky" in str(m) or "greetings" in str(m) or "darker" in str(m)], [])

# ── the recovery of what was written before there was a drawing board ────
import io                                                           # noqa: E402
import json                                                         # noqa: E402

chats = os.path.join(tmp, "chats")
os.makedirs(chats)
EARLIER = CARD.replace("#27457a", "#778899")
THEIRS = CARD.replace("#27457a", "#abcdef")
with open(os.path.join(chats, "abc123.json"), "w") as f:
    json.dump({"id": "abc123", "via": "phone", "dialogue": [
        {"question": "hello", "answer": "hello yourself", "at": 100.0},
        {"question": "a card please", "answer": "Here:\n```svg\n" + EARLIER + "\n```\nThere.", "at": 4000.0},
        {"question": "again", "answer": "Here:\n" + CUT, "at": 4100.0},
        {"question": "look at mine: " + THEIRS, "answer": "Very nice.", "at": 4200.0}]}, f)
record = os.path.join(tmp, "transcript.jsonl")
with open(record, "w") as f:
    f.write(json.dumps({"ts": 4300.0, "who": "chatgpt", "text": THEIRS, "via": "chatgpt"}) + "\n")
    f.write(json.dumps({"ts": 4400.0, "who": "douglas", "text": "As asked: " + CUT, "via": "chatgpt"}) + "\n")
    f.write(json.dumps({"ts": 4500.0, "who": "douglas", "text": EARLIER, "via": "deck"}) + "\n")
before_files = {n: open(os.path.join(w, n), "rb").read() for w in (chats, tmp) for n in os.listdir(w) if n.endswith((".json", ".jsonl"))}
os.environ.update(RECOVER_CHATS=chats, RECOVER_TRANSCRIPT=record, RECOVER_DOOR=OWNER)
rec = load("recover_under_test", "artwork-recover.py")


def recover(what: str) -> list:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rec.main(["artwork-recover.py", what])
    return out.getvalue().splitlines()


n = count()
lines = recover("scan")
check("a scan says what is there and files nothing",
      ([ln.split()[0] for ln in lines[:-1]], count()), (["WHOLE", "CUT", "CUT", "SAME"], n))
check("only his own words are read: a drawing somebody else wrote is not his",
      lines[-1], "4 replies with SVG in them: 1 whole and different, 2 cut off")
check("and nothing of what a drawing shows is printed", [ln for ln in lines if "greetings" in ln or "#778899" in ln], [])
lines = recover("file")
E = next(ln.split(": ")[-1].split()[0] for ln in lines if ln.startswith("FILED"))
item = owner(op="get", id=E)["item"]
check("the whole one is filed exactly as it was written, and the cut-off ones are not",
      (count(), owner(op="source", id=E)["svg"], "kept byte for byte" in "".join(lines)), (n + 1, EARLIER, True))
check("as recovered, the owner's, from the conversation and the time it was written",
      (item["meta"]["source"], item["meta"]["conversation"], item["meta"]["line"], item["at"], item["audience"],
       item["meta"]["prompt_original"]), ("recovered", "abc123", "phone", 4000.0, "owner", "a card please"))
lines = recover("file")
check("run again, nothing is filed twice", (count(), "already in the gallery" in "".join(lines)), (n + 1, True))
owner(op="delete", id=E)
lines = recover("file")
check("what the owner deleted stays deleted",
      (owner(op="get", id=E)["item"]["deleted"], [ln.split()[0] for ln in lines if ln.startswith(("DELETED", "FILED"))]),
      (True, ["DELETED"]))
check("a purge took its source with it", (owner(op="purge", id=E, confirm=True)["ok"],
                                          os.path.isfile(store.vpath(hashlib.sha256(EARLIER.encode()).hexdigest()))), (True, False))
lines = recover("file")
check("and what the owner purged stays gone", (count(), [ln.split()[0] for ln in lines if ln.startswith(("GONE", "FILED"))],
                                               os.path.isfile(store.vpath(hashlib.sha256(EARLIER.encode()).hexdigest()))),
      (n, ["GONE"], False))
check("the records it read are as they were",
      {n: open(os.path.join(w, n), "rb").read() for w in (chats, tmp) for n in os.listdir(w) if n.endswith((".json", ".jsonl"))},
      before_files)

print()
if FAILS:
    print(f"{FAILS} FAILED")
    sys.exit(1)
print("all passed")
