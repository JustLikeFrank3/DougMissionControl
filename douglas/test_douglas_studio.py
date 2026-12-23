#!/usr/bin/env python3
"""The studio keeps the facts of a card: what was asked, what exists, what
passed. A card is never said to be made before its files are, the cast's own
pixels come through unchanged, and one door never sees another's project.

The workstation's card is stood in for; the recipe (douglas_card.py) is the
real one, at print size, so this takes a minute.

    python3 douglas/test_douglas_studio.py
"""
from __future__ import annotations

import base64
import importlib.util
import io
import json
import os
import socket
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
    print("SKIP the studio: numpy and Pillow are what it is made of, and they are not here")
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


os.environ["STUDIO_CARD_WAIT_S"] = "1.2"          # how long a candidate waits for a card that is away
os.environ["STUDIO_CARD_AGAIN_S"] = "0.3"
st = load("studio_under_test", "douglas-studio.py")
card = load("douglas_card", "douglas_card.py")
LOGGED: list = []
st.log = LOGGED.append
FACES = card.fonts({})
LETTERED = len(FACES) == 2
if not LETTERED:
    print("SKIP the lettering: the card's fonts are not installed here, so the cards in this run have none")

# ── a photograph of four, and where each of them is ──────────────────────
W, H = 900, 700
WHERE = {"person-1": ("person", (250, 150, 390, 640)), "person-2": ("person", (470, 170, 610, 640)),
         "dog": ("dog", (130, 500, 240, 640)), "cat": ("cat", (640, 540, 730, 640))}
rng = np.random.default_rng(7)
photo = Image.fromarray(rng.integers(0, 255, (H, W, 3), dtype=np.uint8))
draw = ImageDraw.Draw(photo)
for n, (_kind, box) in enumerate(WHERE.values()):
    draw.rectangle(box, fill=(40 + 50 * n, 90, 200 - 40 * n))
    draw.line((box[0], box[1], box[2], box[3]), fill=(255, 255, 255), width=3)
PHOTO = card.encoded(photo, "PNG")
SCENE = "a vast stone hall with a roaring fireplace, golden tinsel everywhere, theatrical haze"
WORDS = "Season's greetings from our pajamas, which have seen things." if LETTERED else ""
YEAR = "2026" if LETTERED else ""


def mask(size, boxes) -> str:
    m = Image.new("L", size, 0)
    d = ImageDraw.Draw(m)
    kx, ky = size[0] / W, size[1] / H
    for x0, y0, x1, y1 in boxes:
        d.rectangle((x0 * kx, y0 * ky, x1 * kx, y1 * ky), fill=255)
    return base64.b64encode(card.encoded(m, "PNG")).decode()


class Card:
    """douglas-compute and the worker behind it, stood in for."""

    def __init__(self):
        self.one = threading.Lock()
        self.calls, self.away, self.broken = [], set(), set()
        self.extras, self.finds, self.slow = [], None, 0.0
        self.counts: list = []                    # who the next counts find, one answer a count; then self.extras
        self.fills_left = None                    # after this many more paintings the card is away
        self.hold_at = None                       # the painting (counted from now) that waits at the gate
        self.gate = threading.Event()
        self.gate.set()

    def offers(self, kind):
        return kind not in self.away, "a game has it" if kind in self.away else ""

    def run(self, kind, params, body, timeout_s, cancelled=lambda: False, on_start=lambda: None):
        if kind in self.away:
            raise st.Away("a game has it")
        head, rest = body.split(b"\n", 1)
        head = json.loads(head)
        if kind == "fill" and self.fills_left is not None:
            if self.fills_left <= 0:
                raise st.Away("a game has it")
            self.fills_left -= 1
        more = {}
        if kind == "fill":                        # what it was asked to paint, and how much of the plate
            m = Image.open(io.BytesIO(rest[head["image"]:head["image"] + head["mask"]])).convert("L")
            more = {"prompt": head.get("prompt"), "white": sum(m.histogram()[128:]) / (m.width * m.height),
                    "from": Image.open(io.BytesIO(rest[:head["image"]])).convert("RGB").getpixel((3, 3))}
        self.calls.append((kind, dict(params, **more)))
        if kind == "fill" and self.hold_at is not None:
            self.hold_at -= 1
            if self.hold_at <= 0:
                self.hold_at = None
                self.gate.clear()
        on_start()
        if kind in self.broken:
            raise st.Failed("it fell over")
        if kind == "outline":
            size = Image.open(io.BytesIO(rest[:head["image"]])).size
            names = [n for n in WHERE if self.finds is None or n in self.finds]
            pieces = [{"part": "cast", "size": list(size), "found": {}, "left_out": [],
                       "cast": [{"name": n, "kind": WHERE[n][0], "score": 0.99, "pixels": 1} for n in names]}]
            pieces += [{"part": "mask", "name": n, "png": mask(size, [WHERE[n][1]])} for n in names]
            pieces += [{"part": "mask", "name": "all", "png": mask(size, [WHERE[n][1] for n in names])},
                       {"part": "overlay", "jpeg": base64.b64encode(card.encoded(photo, "JPEG")).decode()}]
            return pieces, {"detail": {"outline_s": 9.5}}
        if kind == "fill":
            w, h = map(int, params["size"].split("x"))
            end = time.monotonic() + self.slow
            while time.monotonic() < end or not self.gate.is_set():
                if cancelled():
                    raise st.Cancelled()
                time.sleep(0.05)
            shade = 30 + params["seed"] % 100
            plate = Image.new("RGB", (w, h), (shade, 20, 60))
            return ([{"picture": base64.b64encode(card.encoded(plate, "JPEG", quality=95)).decode()}],
                    {"model": "flux1-fill-dev-Q8_0.gguf", "device": "cuda",
                     "detail": {"steps": 28, "guidance": 30.0, "load_s": 20.0, "infer_s": 60.0}})
        if kind == "count":
            names = [v["name"] for v in head["cast"].values()]
            extras = self.counts.pop(0) if self.counts else self.extras
            return [{"part": "count", "ok": not extras, "extras": list(extras), "noted": [],
                     "cast_found": {n: True for n in names}}], {}
        raise st.Failed("no such work")


tmp = tempfile.mkdtemp(dir="/tmp")
gpu = Card()
studio = st.Studio(os.path.join(tmp, "studio"), gpu, card)


def ask(role: str, op: str, **req):
    """As the door does it: a refusal is an answer, in words."""
    try:
        return {"ok": True, **getattr(studio, "op_" + op)(role, req)}
    except st.Problem as e:
        return {"ok": False, "text": str(e)}


def brief(title: str, **more) -> dict:
    return {"title": title, "scene": SCENE, "inscription": WORDS, "year": YEAR, **more}


def over(pid: str, rnd: str = "", role: str = "assistant") -> dict:
    end = time.time() + 90
    while True:
        got = ask(role, "wait", project=pid, round=rnd, timeout=30)
        if got.get("over") or time.time() > end:
            return {c["candidate"]: c for c in got.get("candidates") or []}


B64 = base64.b64encode(PHOTO).decode()

# ── a project begins with a photograph, and a cast somebody has agreed to ─
got = ask("assistant", "start", picture="not a picture")
check("what is not a photograph starts nothing", got["ok"], False)
got = ask("assistant", "start", picture=B64, title="The test card", line="chat", chat="c-1")
PID = got.get("project", "")
check("a photograph starts a project", bool(st.PROJECT_ID.fullmatch(PID)))
check("who is in it is found, and not yet agreed", (got["cast"]["state"], got["cast"]["found"]),
      ("found", {"person": 2, "dog": 1, "cat": 1}))
check("a picture of the outlines comes back for a person to look at", bool(got.get("overlay")))
check("the same photograph again is the same project", ask("assistant", "start", picture=B64)["project"], PID)
got = ask("assistant", "make", project=PID, brief=brief("Too soon"))
check("no card before the cast is agreed", (got["ok"], "outline" in got["text"]), (False, True))
check("and nothing was submitted", ask("assistant", "status", project=PID)["candidates"], [])
got = ask("assistant", "cast", project=PID, people=2, dogs=1, cats=1)
check("the cast is agreed, as counted by the person", (got["confirmed"], got["cast"]["state"]), (True, "confirmed"))

# ── what cannot be a card is refused, and is no candidate ─────────────────
check("a scene of two words is refused", ask("assistant", "make", project=PID, brief={"scene": "a room"})["ok"], False)
check("a card that is neither shape is refused",
      ask("assistant", "make", project=PID, brief=brief("x", orientation="round"))["ok"], False)
check("and neither became a candidate", ask("assistant", "status", project=PID)["candidates"], [])

# ── submitted is not made ─────────────────────────────────────────────────
gpu.gate.clear()                                  # the card holds the plate until told
a = ask("assistant", "make", project=PID, brief=brief("The Hearth"), round="r1")
check("a card asked for is submitted", (a["ok"], a["candidate"], a["state"]), (True, "A", "submitted"))
time.sleep(0.6)
now = ask("assistant", "status", project=PID, round="r1")
check("while it is painted it is submitted and nothing else",
      (now["candidates"][0]["state"], now["candidates"][0]["doing"], now["over"]), ("submitted", "painting", False))
check("there is no picture of a card that is not made", ask("assistant", "proof", project=PID, candidate="A")["ok"], False)
check("and no print file", ask("owner", "export", project=PID, candidate="A")["ok"], False)
check("nor can it be the final card", ask("assistant", "final", project=PID, candidate="A")["ok"], False)
gpu.gate.set()
cards = over(PID, "r1")
A = cards["A"]
check("then it is made", A["state"], "made")
check("and every check of the program's passed", A["checks"], {"lock": True, "count": True, "lettering": True,
                                                            "export": True})
check("with nothing to tell the person about it", A["notes"], [])

where = os.path.join(tmp, "studio", "p", PID, "c", "A")
prov = json.load(open(os.path.join(where, "provenance.json")))
check("the cast's own pixels came through unchanged", (prov["checks"]["lock"]["largest_difference"],
                                                        prov["checks"]["lock"]["locked_pixels"] > 50_000), (0, True))
trim = Image.open(os.path.join(where, "card-5x7.png"))
check("the card is 5 by 7 inches at 300 dots to the inch",
      (trim.size, tuple(round(float(v)) for v in trim.info["dpi"])), ((1500, 2100), (300, 300)))
check("with bleed for a print shop", Image.open(os.path.join(where, "card-bleed.png")).size, (1575, 2175))
check("and a PDF", open(os.path.join(where, "card-5x7.pdf"), "rb").read(5), b"%PDF-")
check("how it was made is written down: the recipe, the seed, the model, the photograph",
      (prov["recipe"], prov["plate"]["seed"] == prov["brief"]["seed"], prov["plate"]["model"],
       prov["plate"]["steps"], len(prov["reference_sha256"]), prov["attempts"][0]["plate_sha256"] == prov["plate"]["sha256"]),
      ("card.v1", True, "flux1-fill-dev-Q8_0.gguf", 28, 64, True))
if LETTERED:
    check("the inscription is set as it was typed, in printer's quotes",
          (prov["checks"]["lettering"]["set"]["inscription"], prov["checks"]["lettering"]["set"]["year"]),
          ("Season’s greetings from our pajamas, which have seen things.", "2026"))
fill = [c for c in gpu.calls if c[0] == "fill"]
check("the image model was asked once, at the size it paints at, with the seed",
      (len(fill), fill[0][1]["size"], fill[0][1]["seed"] == prov["brief"]["seed"]), (1, "1008x1392", True))
proof = ask("assistant", "proof", project=PID, candidate="A")
check("the proof is a picture, with the record the gallery keeps",
      (Image.open(io.BytesIO(base64.b64decode(proof["picture"]))).format, proof["record"]["origin"],
       proof["record"]["backend"], proof["record"]["seed"] == prov["brief"]["seed"], proof["record"]["size"]),
      ("JPEG", "edit", "card", True, "1500x2100"))

# ── a revision changes what was asked, and keeps the rest ─────────────────
b = ask("assistant", "revise", project=PID, candidate="A", brief={"snow": "heavy", "flare": "left"}, round="r2")
check("a change to the finish is a new candidate, from the old", (b["candidate"], b["state"]), ("B", "submitted"))
B = over(PID, "r2")["B"]
check("made on the plate that was already painted", (B["state"], B["parent"], len([c for c in gpu.calls if c[0] == "fill"])),
      ("made", "A", 1))
check("nothing changed is refused", ask("assistant", "revise", project=PID, candidate="A", brief={})["ok"], False)
c = ask("assistant", "revise", project=PID, candidate="A", round="r3",
        brief={"scene": "a moonlit castle courtyard under falling snow, torches along the walls"})
C = over(PID, "r3")["C"]
check("another scene is painted anew", (C["state"], len([x for x in gpu.calls if x[0] == "fill"])), ("made", 2))
check("and the first card is still what it was", ask("assistant", "status", project=PID)["candidates"][0]["state"], "made")
d = ask("assistant", "revise", project=PID, candidate="A", brief={"orientation": "landscape"}, round="r4")
D = over(PID, "r4")["D"]
check("a landscape card is 7 by 5", (D["state"], Image.open(os.path.join(tmp, "studio", "p", PID, "c", "D",
                                                                        "card-5x7.png")).size), ("made", (2100, 1500)))

# ── painted again, a bounded number of times ──────────────────────────────
seed = prov["brief"]["seed"]
ask("assistant", "note", project=PID, candidate="A", check="unasked_lettering", said="yes")
check("what somebody's eyes made of it is kept, as what they think",
      any("eyes think" in n for n in ask("assistant", "status", project=PID)["candidates"][0]["notes"]))
for n in (2, 3):
    got = ask("assistant", "redo", project=PID, candidate="A", why="unasked lettering")
    check(f"painted again, attempt {n}", (got["ok"], got["state"]), (True, "submitted"))
    over(PID)
again = json.load(open(os.path.join(where, "provenance.json")))
check("each from the next seed, every attempt written down",
      ([x["seed"] for x in again["attempts"]], again["attempts"][-1].get("redone_for")),
      ([seed, seed + 1, seed + 2], "unasked lettering"))
check("a new painting has not been looked at yet",
      "unasked_lettering" in ask("assistant", "status", project=PID)["candidates"][0]["checks"], False)
got = ask("assistant", "redo", project=PID, candidate="A")
check("and then no more", (got["ok"], "the most" in got["text"]), (False, True))

# ── the checks say what they found, and a card is made all the same ───────
gpu.extras = [{"kind": "person", "score": 0.93, "box": [10, 10, 80, 200]}]
painted = len([x for x in gpu.calls if x[0] == "fill"])
e = ask("assistant", "revise", project=PID, candidate="A", brief={"snow": "none"}, round="r5")
E_ = over(PID, "r5")[e["candidate"]]
check("someone the detector finds who is not in the cast is said",
      (E_["state"], E_["checks"]["count"], any("not in the cast" in n for n in E_["notes"])), ("made", False, True))
check("a plate the person has already seen is kept as it is: nothing is painted again",
      (len([x for x in gpu.calls if x[0] == "fill"]) - painted, E_.get("repainted")), (0, None))
gpu.extras = []
gpu.away.add("count")
f = ask("assistant", "revise", project=PID, candidate="A", brief={"flare": "none"}, round="r6")
F = over(PID, "r6")[f["candidate"]]
check("a count that could not be made is said, and is not called a pass",
      (F["state"], F["checks"]["count"], any("not counted" in n for n in F["notes"])), ("made", None, True))
gpu.away.clear()

# ── the card being away is a reason, in words, and never a picture ────────
gpu.away.add("fill")
g = ask("assistant", "revise", project=PID, candidate="A", new_look=True, round="r7")
G = over(PID, "r7")[g["candidate"]]
check("a card that was not to be had: failed, and why", (G["state"], "graphics card" in G.get("why", "")), ("failed", True))
check("and there is no picture of it", ask("assistant", "proof", project=PID, candidate=g["candidate"])["ok"], False)
gpu.away.clear()
gpu.broken.add("fill")
h = ask("assistant", "revise", project=PID, candidate="A", new_look=True, round="r8")
check("the image model failing is said as that", over(PID, "r8")[h["candidate"]]["state"], "failed")
gpu.broken.clear()

# ── taken back ────────────────────────────────────────────────────────────
gpu.gate.clear()
i = ask("assistant", "revise", project=PID, candidate="A", new_look=True, round="r9")
j = ask("assistant", "revise", project=PID, candidate="A", brief={"scene": SCENE + ", seen from above"}, round="r9")
time.sleep(0.5)
got = ask("assistant", "cancel", project=PID)
check("both are taken back, the one being painted and the one waiting",
      sorted(got["cancelled"]), sorted([i["candidate"], j["candidate"]]))
gpu.gate.set()
cards = over(PID, "r9")
check("and neither is made", {c["state"] for c in cards.values()}, {"cancelled"})

# ── nobody else on a card: asked for in the scene ─────────────────────────
AVENUE = ("A snow-dusted avenue at night, shop windows glittering and crowds bundled in scarves hurrying along "
          "the sidewalks. A streetcar glows in the distance.")
check("the part of a scene that names other people is taken out, and the rest is as written", card.place_only(AVENUE),
      ("A snow-dusted avenue at night, shop windows glittering. A streetcar glows in the distance.",
       ["crowds bundled in scarves hurrying along the sidewalks"]))
check("a sentence that begins with them goes whole",
      card.place_only("The avenue glows. Shoppers hurry by, bundled in scarves. Snow falls.")[0],
      "The avenue glows. Snow falls.")
check("and so does what is said of them straight after",
      card.place_only("Wooden stalls piled with ornaments, shoppers drifting between them, their breath steaming, "
                      "and a great tree at the far end.")[0],
      "Wooden stalls piled with ornaments, a great tree at the far end.")
check("a place called full of them keeps the place",
      card.place_only("a bustling Christmas market under strings of lights")[0],
      "a Christmas market under strings of lights")
check("a scene with nobody in it is not touched", card.place_only(SCENE), (SCENE, []))
check("a snowman is not somebody else",
      card.place_only("a hearth hung with stockings, a snowman outside the window")[1], [])
got = ask("assistant", "make", project=PID, brief=brief("x", scene="Crowds of people everywhere."))
check("a scene that is only other people is refused, and why", (got["ok"], "only who is in the photograph" in got["text"]),
      (False, True))


def fills() -> list:
    return [x[1] for x in gpu.calls if x[0] == "fill"]


m = ask("assistant", "make", project=PID, round="r11",
        brief=brief("The Hall", scene=SCENE + ", and a crowd of onlookers in winter coats"))
check("what was left out of a scene is said when the card is submitted",
      m.get("left_out"), ["a crowd of onlookers in winter coats"])
M = over(PID, "r11")[m["candidate"]]
check("the image model is never asked for them, and the card says what was left out",
      (M["state"], fills()[-1]["prompt"], M.get("left_out"), M["attempts"]),
      ("made", SCENE, ["a crowd of onlookers in winter coats"], 1))
prov = json.load(open(os.path.join(tmp, "studio", "p", PID, "c", m["candidate"], "provenance.json")))
check("what was asked is kept beside what was painted",
      ("onlookers" in prov["brief"]["scene_asked"], prov["brief"]["scene"], prov["brief"]["left_out"]),
      (True, SCENE, ["a crowd of onlookers in winter coats"]))

# ── nobody else on a card: painted in unasked, and painted again ──────────
WHO = {"kind": "person", "score": 0.93, "box": [10, 10, 80, 200]}
gpu.counts, n0 = [[WHO, WHO], []], len(fills())
r = ask("assistant", "revise", project=PID, candidate="A", new_look=True, round="r12")
R = over(PID, "r12")[r["candidate"]]
two = fills()[n0:]
check("a painting the count finds somebody else in is painted again by itself, from the next seed",
      (R["state"], len(two), two[-1]["seed"] - two[0]["seed"]), ("made", 2, 1))
check("the second time the scene says that nobody else is there",
      [x["prompt"] for x in two], [SCENE, SCENE + " " + card.NOBODY_ELSE])
check("and only where they were found is painted over, on the painting there was",
      (two[0]["white"] > 0.5, 0 < two[1]["white"] < card.OVER_MOST, two[0]["from"] == card.GREY,
       two[1]["from"] == card.GREY), (True, True, True, False))
check("the card is made of the painting with nobody else in it, and passes",
      (R["checks"]["count"], R["notes"], R["attempts"]), (True, [], 2))
check("that it was painted twice is told, as a fact and not as a fault of the card",
      ("painted 2 times" in R.get("repainted", ""), "has none" in R.get("repainted", "")), (True, True))
prov = json.load(open(os.path.join(tmp, "studio", "p", PID, "c", r["candidate"], "provenance.json")))
check("each painting is written down: its seed, who was found in it, why, and which the card is made of",
      [(a["seed"] - two[0]["seed"], a.get("others"), a.get("kept", False), a.get("redone_for")) for a in prov["attempts"]],
      [(0, 2, False, None), (1, 0, True, "others in the painting")])
check("and what a painting was painted over",
      (prov["attempts"][1]["over"]["plate_sha256"] == prov["attempts"][0]["plate_sha256"],
       0 < prov["attempts"][1]["over"]["share"] < card.OVER_MOST, "over" in prov["attempts"][0]), (True, True, False))
check("with the words and the seed it was painted from",
      (prov["plate"]["prompt"], prov["plate"]["seed"] == prov["brief"]["seed"] == two[1]["seed"],
       prov["plate"]["sha256"] == prov["attempts"][1]["plate_sha256"],
       ask("assistant", "proof", project=PID, candidate=r["candidate"])["record"]["prompt_effective"]),
      (SCENE + " " + card.NOBODY_ELSE, True, True, SCENE + " " + card.NOBODY_ELSE))

gpu.counts, n0 = [[WHO] * 3, [WHO], [WHO] * 2], len(fills())
r = ask("assistant", "revise", project=PID, candidate="A", new_look=True, round="r13")
R = over(PID, "r13")[r["candidate"]]
prov = json.load(open(os.path.join(tmp, "studio", "p", PID, "c", r["candidate"], "provenance.json")))
check("never more than three paintings of a card, and it is made of the one with the fewest in it",
      (R["state"], len(fills()) - n0, [a.get("others") for a in prov["attempts"]],
       [a.get("kept", False) for a in prov["attempts"]], len(prov["checks"]["count"]["extras"])),
      ("made", 3, [3, 1, 2], [False, True, False], 1))
check("who is still in it is said, and that this is the best of three",
      (R["checks"]["count"], any("not in the cast" in n for n in R["notes"]), "the fewest" in R.get("repainted", "")),
      (False, True, True))
got = ask("assistant", "redo", project=PID, candidate=r["candidate"])
check("and nobody's asking gets it a fourth", (got["ok"], "the most" in got["text"]), (False, True))

BIG = {"kind": "person", "score": 0.97, "box": [40, 300, 640, 1300]}
gpu.counts, n0 = [[BIG], [BIG], []], len(fills())
r = ask("assistant", "revise", project=PID, candidate="A", new_look=True, round="r13b")
R = over(PID, "r13b")[r["candidate"]]
three = fills()[n0:]
check("somebody who takes up much of the painting has all of it painted again",
      (R["state"], R["checks"]["count"], [x["white"] > 0.5 for x in three], [x["from"] == card.GREY for x in three]),
      ("made", True, [True] * 3, [True] * 3))
mask_, share_ = card.spots([[10, 10, 80, 200], "x", [5, 5, 4, 4], None], (1014, 1400), Image.new("L", (1008, 1392), 255))
check("the places painted over are the boxes found, a little larger, and nothing else; what is no box is left out",
      (0.015 < share_ < 0.03, mask_.getpixel((40, 100)), mask_.getpixel((500, 700))), (True, 255, 0))
check("and never any of the cast's own",
      card.spots([[10, 10, 80, 200]], (1014, 1400), Image.new("L", (1008, 1392), 0))[1], 0.0)

gpu.counts, gpu.fills_left, n0 = [[WHO]], 1, len(fills())
r = ask("assistant", "revise", project=PID, candidate="A", new_look=True, round="r14")
R = over(PID, "r14")[r["candidate"]]
gpu.fills_left = None
check("when the card is not to be had a second time the first painting stands, and that is said",
      (R["state"], R["attempts"], len(fills()) - n0, any("could not be painted again" in n for n in R["notes"])),
      ("made", 1, 1, True))

gpu.counts, gpu.hold_at = [[WHO]], 2
r = ask("assistant", "revise", project=PID, candidate="A", new_look=True, round="r15")
end = time.time() + 60
while time.time() < end:
    now = ask("assistant", "status", project=PID, round="r15")["candidates"][0]
    if now.get("doing") == "painting again":
        break
    time.sleep(0.2)
check("while it is painted again it says so, and is not made",
      (now["state"], now.get("doing")), ("submitted", "painting again"))
check("and there is still no picture of it", ask("assistant", "proof", project=PID, candidate=r["candidate"])["ok"], False)
ask("assistant", "cancel", project=PID, candidate=r["candidate"])
gpu.gate.set()
check("taken back while it is painted again: there is no card",
      (over(PID, "r15")[r["candidate"]]["state"],
       ask("assistant", "proof", project=PID, candidate=r["candidate"])["ok"]), ("cancelled", False))
gpu.counts = []

# ── one sheet for a round, the final card set apart ───────────────────────
sheet = ask("assistant", "sheet", project=PID, candidates=["A", "B", "C"])
check("three made cards side by side are one picture",
      (sheet["candidates"], Image.open(io.BytesIO(base64.b64decode(sheet["picture"]))).format), (["A", "B", "C"], "JPEG"))
check("a note of the id a card was shown under",
      ask("assistant", "note", project=PID, candidate="A", shown_as="p-0123456789ab")["ok"], True)
check("is where a revision of it says it came from",
      ask("assistant", "proof", project=PID, candidate="B")["record"].get("parent"), "p-0123456789ab")
check("an id that is not one is not kept",
      (ask("assistant", "note", project=PID, candidate="C", shown_as="../../etc")["ok"],
       ask("assistant", "status", project=PID)["candidates"][2]["shown_as"]), (True, None))
fin = ask("assistant", "final", project=PID, candidate="B")
names = sorted(x["name"] for x in fin["files"])
check("the person's choice is set apart, under names that say what it is",
      (fin["inches"], fin["dpi"], names), ([5.0, 7.0], 300, ["the-test-card-B-5x7.pdf", "the-test-card-B-5x7.png",
                                                              "the-test-card-B-bleed.png"]))
check("and is the project's final card", ask("assistant", "status", project=PID)["final"], "B")
check("the print file is the owner's to take", ask("owner", "export", project=PID, file="card-5x7.pdf")["bytes"] > 10_000)

# ── the doors ─────────────────────────────────────────────────────────────
mine = ask("owner", "start", picture=base64.b64encode(card.encoded(photo.rotate(180), "PNG")).decode(), title="Owner's")
OID = mine["project"]
check("the owner's project is not the house's", OID != PID)
check("the house's door does not find it", ask("assistant", "status", project=OID)["ok"], False)
check("nor list it", [p["id"] for p in ask("owner", "projects")["projects"]] == [OID, PID]
      and ask("assistant", "status")["project"] == PID)
check("the owner's door finds the house's", ask("owner", "status", project=PID)["ok"], True)


def at_door(role: str, req: dict) -> dict:
    path = os.path.join(tmp, role + ".sock")
    if not os.path.exists(path):
        srv = st.Server(path, st.Door)
        srv.role, srv.studio = role, studio
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    s = socket.socket(socket.AF_UNIX)
    s.connect(path)
    s.sendall(json.dumps(req).encode() + b"\n")
    with s.makefile("rb") as f:
        return json.loads(f.readline())


check("the house's door has no print files, no deleting, no outlines by hand",
      [at_door("assistant", {"op": op, "project": PID})["ok"] for op in ("export", "forget", "adopt", "projects")],
      [False] * 4)
check("and answers what it does have", at_door("assistant", {"op": "status", "project": PID})["final"], "B")
check("a question that is not one is answered, not died of", at_door("owner", {"op": "nonsense"})["ok"], False)

# ── outlines by hand, for a photograph the outliner gets wrong ────────────
hand = {n: {"kind": k, "png": mask((W, H), [box])} for n, (k, box) in WHERE.items()}
got = ask("owner", "adopt", project=OID, masks=hand, all=mask((W, H), [b for _k, b in WHERE.values()]))
check("the owner may hand in outlines of their own", (got["ok"], got["cast"]["by"], got["confirmed"]), (True, "hand", True))
check("the house may not", at_door("assistant", {"op": "adopt", "project": PID, "masks": hand})["ok"], False)

# ── stopped and started again ─────────────────────────────────────────────
gpu.gate.clear()
k = ask("owner", "make", project=OID, brief=brief("After the restart"), round="r10")
time.sleep(0.4)
studio2 = st.Studio(os.path.join(tmp, "studio"), gpu, card)      # as after a restart: the same folder
gpu.gate.set()
end = time.time() + 60
while time.time() < end and studio2.store.projects[OID]["candidates"][k["candidate"]]["state"] == "submitted":
    time.sleep(0.3)
check("a card that was under way when it stopped is gone on with",
      studio2.store.projects[OID]["candidates"][k["candidate"]]["state"], "made")
check("and what was made before is still there", studio2.store.projects[PID]["final"], "B")

# ── deleting, and what the journal holds ──────────────────────────────────
check("deleting wants a yes", ask("owner", "forget", project=OID)["ok"], False)
check("then the project is gone, photograph and all",
      (ask("owner", "forget", project=OID, confirm=True).get("deleted"), os.path.exists(os.path.join(tmp, "studio", "p", OID))),
      (OID, False))
journal = "\n".join(map(str, LOGGED))
check("the journal says something", "made in" in journal and "submitted" in journal)
check("and nothing that was asked for: no scene, no title, no inscription",
      [w for w in ("fireplace", "tinsel", "courtyard", "Hearth", "pajamas", "test card", "Owner's", "onlookers",
                   "crowd") if w in journal], [])
check("that a card was painted again is in it, by its numbers",
      ("to be painted again where they are (" in journal, "to be painted again whole (painting 2 of 3 at most)" in journal,
       "of painting 2 of 3" in journal), (True, True, True))

print()
print("FAILED" if FAILS else "all passed", f"({FAILS} failed)" if FAILS else "")
sys.exit(1 if FAILS else 0)
