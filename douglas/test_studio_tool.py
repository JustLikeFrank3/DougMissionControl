#!/usr/bin/env python3
"""Douglas's side of the studio: the tool says what the studio says, a card
that is submitted is never spoken of as made, and a finished round reaches
the person as one picture with the facts beside it.

The studio is the real one, at its real door; the workstation's card and
his eyes are stood in for.

    python3 douglas/test_studio_tool.py
"""
from __future__ import annotations

import base64
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = 0

try:
    import numpy as np
    from PIL import Image, ImageDraw
except ImportError:
    print("SKIP the studio tool: numpy and Pillow are what the studio is made of, and they are not here")
    sys.exit(0)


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
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


os.environ["STUDIO_CARD_WAIT_S"] = "1.0"
os.environ["STUDIO_CARD_AGAIN_S"] = "0.3"
st = load("studio_under_test", "douglas-studio.py")
card = load("douglas_card", "douglas_card.py")
v = load("voice_under_test", "douglas-voice.py")
LOGGED: list = []
st.log = v.log = LOGGED.append
LETTERED = len(card.fonts({})) == 2

W, H = 900, 700
WHERE = {"person-1": ("person", (250, 150, 390, 640)), "person-2": ("person", (470, 170, 610, 640)),
         "dog": ("dog", (130, 500, 240, 640)), "cat": ("cat", (640, 540, 730, 640))}
photo = Image.fromarray(np.random.default_rng(3).integers(0, 255, (H, W, 3), dtype=np.uint8))
for n, (_k, box) in enumerate(WHERE.values()):
    ImageDraw.Draw(photo).rectangle(box, fill=(40 + 50 * n, 90, 200 - 40 * n))
PHOTO = card.encoded(photo, "JPEG", quality=92)


def mask(size, boxes) -> str:
    m = Image.new("L", size, 0)
    for x0, y0, x1, y1 in boxes:
        ImageDraw.Draw(m).rectangle((x0 * size[0] / W, y0 * size[1] / H, x1 * size[0] / W, y1 * size[1] / H), fill=255)
    return base64.b64encode(card.encoded(m, "PNG")).decode()


class Card:
    def __init__(self):
        self.one, self.away, self.fills = threading.Lock(), set(), 0
        self.counts: list = []                    # who the next counts find; then nobody

    def offers(self, kind):
        return kind not in self.away, "a game has it" if kind in self.away else ""

    def run(self, kind, params, body, timeout_s, cancelled=lambda: False, on_start=lambda: None):
        if kind in self.away:
            raise st.Away("a game has it")
        head, rest = body.split(b"\n", 1)
        head = json.loads(head)
        on_start()
        if kind == "outline":
            size = Image.open(io.BytesIO(rest[:head["image"]])).size
            return ([{"part": "cast", "cast": [{"name": n, "kind": k} for n, (k, _b) in WHERE.items()]}]
                    + [{"part": "mask", "name": n, "png": mask(size, [b])} for n, (_k, b) in WHERE.items()]
                    + [{"part": "mask", "name": "all", "png": mask(size, [b for _k, b in WHERE.values()])},
                       {"part": "overlay", "jpeg": base64.b64encode(PHOTO).decode()}]), {}
        if kind == "fill":
            self.fills += 1
            w, h = map(int, params["size"].split("x"))
            plate = Image.new("RGB", (w, h), (30 + params["seed"] % 100, 20, 60))
            return ([{"picture": base64.b64encode(card.encoded(plate, "JPEG", quality=95)).decode()}],
                    {"model": "flux1-fill-dev-Q8_0.gguf", "device": "cuda", "detail": {"steps": 28, "infer_s": 60.0}})
        extras = self.counts.pop(0) if self.counts else []
        return [{"part": "count", "ok": not extras, "extras": extras, "noted": [],
                 "cast_found": {x["name"]: True for x in head["cast"].values()}}], {}


tmp = tempfile.mkdtemp(dir="/tmp")
gpu = Card()
studio = st.Studio(os.path.join(tmp, "studio"), gpu, card)
door = os.path.join(tmp, "assistant.sock")
srv = st.Server(door, st.Door)
srv.role, srv.studio = "assistant", studio
threading.Thread(target=srv.serve_forever, daemon=True).start()

v.STUDIO_SOCKET, v.GALLERY_SOCKET = door, ""
v.PICTURES_DIR = os.path.join(tmp, "pictures")
v.TOOLS["studio"] = (v.tool_studio, "", {}, ["do"])
v.switched_off = lambda: frozenset()
STARTED: list = []
SCENE = "a vast stone hall with a roaring fireplace, golden tinsel everywhere, theatrical haze"
WORDS = "Season's greetings from our pajamas, which have seen things." if LETTERED else ""


def turn(said: str, **more) -> dict:
    v.TURN.ctx = {"via": "phone", "spoken": False, "picture": "", "said": [said], "chat": "c-1", "sent": False,
                  "guest": False, "unkept": False, "editing": False, "lookups": 0, "called": set(),
                  "later": lambda image, instruction: None,
                  "studio_later": lambda project, rnd: STARTED.append((project, rnd)), **more}
    return v.TURN.ctx


class Line:
    """What a pipeline is to the watcher: a transcript, a floor, a state."""

    def __init__(self):
        self.lines = []
        self.tr, self.st = self, self

    def append(self, who, text, via, *rest, **kw):
        self.lines.append((who, text, rest[0] if rest else ""))

    def update(self, **kw):
        pass

    def _floor(self):
        return contextlib.nullcontext()


def watch() -> tuple:
    line = Line()
    project, rnd = STARTED.pop()
    v.Pipeline._studio(line, project, rnd, "phone", v.CONVO["epoch"], about={"chat": "c-1", "via": "phone"})
    return line.lines[-1]


# ── start: the photograph in the conversation, and who is in it ───────────
v.SEEN.update(image=b"", full=b"")
ctx = turn("make us a christmas card")
check("no photograph, no project", "no photograph" in v.tool_studio(do="start"))
v.SEEN.update(image=PHOTO, full=b"")
ctx = turn("make us a christmas card", guest=True)
check("a guest's conversation keeps nothing, a photograph included", v.tool_studio(do="start").startswith("Not started"))
check("and no project was made", studio.store.projects, {})
ctx = turn("make us a christmas card from this", sent=True)
said = v.tool_studio(do="start", title="Christmas 2026")
check("the tool says who the program found", "2 people, 1 dog, 1 cat" in said)
check("and asks for the person's word before anything is made", "is that everyone" in said and "No card can be made before" in said)
check("the outlined photograph is under the reply", bool(v.PICTURE_ID.fullmatch(ctx["picture"])))
check("he is not told how anything looks", "say nothing about how it looks" in said)
ctx = turn("yes")
said = v.tool_studio(do="make", cards=[{"title": "Too soon", "scene": SCENE}])
check("a card before the cast is agreed is not submitted, and the tool says so",
      (said.count("Not submitted"), STARTED, ctx["editing"]), (1, [], False))
said = v.tool_studio(do="cast", people=2, dogs=1, cats=1)
check("the cast is settled on the person's count", said.startswith("Settled: the cast is 2 people, 1 dog, 1 cat"))

# ── make: submitted, and said as that ─────────────────────────────────────
ctx = turn("go on then")
said = v.tool_studio(do="make", inscription=WORDS, year="2026" if LETTERED else "", cards=[
    {"title": "The Hearth", "scene": SCENE},
    {"title": "The Courtyard", "scene": "a moonlit castle courtyard under falling snow, torches on the walls",
     "snow": "heavy", "flare": "left"}])
check("two cards are submitted, and he is told they are not made",
      ("Submitted, and NOT made yet: A ('The Hearth'), B ('The Courtyard')" in said, "does not exist yet" in said),
      (True, True))
check("the turn knows a picture is coming, and one watcher was started", (ctx["editing"], len(STARTED)), (True, 1))
check("no picture is claimed for this reply", ctx["picture"], "")
ctx2 = turn("and another", studio_later=None)
check("where a finished card could not be delivered, none is submitted",
      v.tool_studio(do="make", cards=[{"title": "x", "scene": SCENE}]), "A card cannot be made from here. Nothing was submitted.")

# ── the round arrives: one picture, the facts, and what his eyes thought ──
v.EYES_URL = "http://127.0.0.1:9"
EYES = {"said": ["No.", "Yes, there is a sign.", "No"], "asked": []}


def eyes(image, words, max_tokens=0):
    EYES["asked"].append(words)
    return EYES["said"].pop(0) if EYES["said"] else "No."


v.eyes_asked = eyes
v.fitted = lambda image, edge=0: image
who, text, pid = watch()
check("the made cards arrive as one line of his, with one picture",
      (who, bool(v.PICTURE_ID.fullmatch(pid)), text.startswith("Here are the cards: A, “The Hearth”; B, “The Courtyard”.")),
      ("douglas", True, True))
check("his eyes looked each plate over once, and again the one painted again", len(EYES["asked"]), 3)
check("the one they saw lettering in was painted again, once", gpu.fills, 3)
news = v.CONVO["news"]
check("he is told which exist, in the studio's words", "A ('The Hearth') is MADE" in news and "B ('The Courtyard') is MADE" in news)
check("and that he has not looked at them", "You have not looked at it" in news)
shown = open(v.picture_path(pid), "rb").read()
check("the picture shown is what look works on now", v.SEEN["image"] == shown)
ctx = turn("make a card from this", sent=True)
check("and a card is not a photograph to start another project from",
      "a card that was made here" in v.tool_studio(do="start"))
status = v.tool_studio(do="status")
check("status says made, with the checks", status.count("made; the program's checks passed"), 2)

# ── a card that could not be made is said, with no picture of it ──────────
gpu.away.add("fill")
ctx = turn("try B again")
said = v.tool_studio(do="revise", candidate="b", new_look=True)
check("a revision is submitted under the next letter", "NOT made yet: C" in said)
who, text, pid = watch()
check("a card that could not be made is said so, with the reason, and no picture",
      (pid, "Card C could not be made" in text, "graphics card" in text), ("", True, True))
check("and he is told it does not exist", "C FAILED" in v.CONVO["news"] and "it does not exist" in v.CONVO["news"])
gpu.away.clear()

# ── nobody else on a card ─────────────────────────────────────────────────
gpu.counts, before = [[{"kind": "person", "score": 0.9, "box": [1, 2, 30, 90]}]], gpu.fills
ctx = turn("one in the city")
said = v.tool_studio(do="make", cards=[{"title": "The Avenue", "scene": SCENE + ", and a crowd of onlookers in "
                                        "winter coats"}])
check("he is told what the studio left out of his scene, and why",
      ("left these parts out" in said, "D: \u201ca crowd of onlookers in winter coats\u201d" in said,
       "only who is in the photograph" in said), (True, True, True))
who, text, pid = watch()
check("a card found with somebody else in it was painted again before it arrived",
      (gpu.fills - before, bool(v.PICTURE_ID.fullmatch(pid)), "A note on D" in text), (2, True, False))
check("and he is told that it was, as a fact about a card whose checks passed",
      ("D ('The Avenue') is MADE; the program's checks passed; painted 2 times" in v.CONVO["news"],
       "the painting kept has none" in v.CONVO["news"]), (True, True))
ctx = turn("how do they stand")
status = v.tool_studio(do="status")
check("status says the same of it", ("painted 2 times" in status, "left out of its scene" in status), (True, True))

# ── show, final ───────────────────────────────────────────────────────────
ctx = turn("show me A")
said = v.tool_studio(do="show", candidate="A")
check("one card shown by itself", (said.startswith("Done: candidate A is under your reply"), bool(ctx["picture"])), (True, True))
ctx = turn("and C?")
check("a card that does not exist cannot be shown", ("Nothing was shown" in v.tool_studio(do="show", candidate="C"),
                                                      ctx["picture"]), (True, ""))
ctx = turn("we'll take B")
said = v.tool_studio(do="final", candidate="B")
check("the chosen card is marked, and its proof shown: the house's door hands out no print files",
      (said.startswith("Done: candidate B is marked as the final card. A proof of it is under your reply"),
       Image.open(v.picture_path(ctx["picture"])).size), (True, (1000, 1400)))
ctx = turn("and C?")
check("a card that was never made cannot be the final one",
      ("Nothing was marked" in v.tool_studio(do="final", candidate="C"), ctx["picture"]), (True, ""))
owner = os.path.join(tmp, "owner.sock")
srv2 = st.Server(owner, st.Door)
srv2.role, srv2.studio = "owner", studio
threading.Thread(target=srv2.serve_forever, daemon=True).start()
v.STUDIO_SOCKET = owner
ctx = turn("B is the one")
said = v.tool_studio(do="final", candidate="B")
check("at the owner's door the card comes at print size",
      ("The card at print size (5 by 7 inches at 300 dots to the inch) is under your reply" in said,
       Image.open(v.picture_path(ctx["picture"])).size), (True, (1500, 2100)))
v.STUDIO_SOCKET = door

# ── an edit is not how a card is made ─────────────────────────────────────
ctx = turn("turn this photo into a Christmas card for us", sent=True)
check("asked for a card, the editing model is not started", v.tool_edit("make it a christmas card").startswith("Not edited"))
check("a card regex that knows a card from a graphics card",
      [bool(v.STUDIO_CARD.search(x)) for x in ("make our Christmas card", "a birthday card for Mum", "a card for us",
                                                "is the graphics card busy?", "the SD card is full")],
      [True, True, True, False, False])
journal = "\n".join(map(str, LOGGED))
check("nothing that was asked for is in either journal", [w for w in ("fireplace", "Hearth", "pajamas") if w in journal], [])

print()
print("FAILED" if FAILS else "all passed", f"({FAILS} failed)" if FAILS else "")
sys.exit(1 if FAILS else 0)
