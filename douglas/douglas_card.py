#!/usr/bin/env python3
"""douglas_card - the card recipe: who is in the photograph is kept, the world is painted.

Loaded from beside douglas-studio.py. Pillow and numpy, and nothing that
talks to anything: every function here is handed pictures and hands
pictures back, so the same brief and the same seed give the same card.

A card is made of a photograph and a brief:

    the cast      the people and animals in the photograph, each with an
                  outline (made elsewhere, by a segmenter, and confirmed by a
                  person). They are never drawn. Their own pixels go on the
                  card: the lock
    the plate     the world around them, painted by an image model inside a
                  mask that leaves them out. Whatever the model made of the
                  cast's edges is covered again by the lock
    the effects   snow, a lens flare, bloom, a grade, a vignette and grain:
                  layers made here from a seed, not by the image model
    the lettering strings, set in a font by rule. What is printed is what
                  was typed: an image model is never asked to write
    the export    5 x 7 in at 300 dots to the inch, with and without an
                  eighth of an inch of bleed, as PNG and PDF, and a small
                  proof for a screen

What the recipe cannot do, by construction: change what the cast are doing
or wearing. Every card has the photograph's pose.
"""
import io
import math
import os
import re

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

RECIPE = "card.v1"

# 5 x 7 in at 300 DPI with an eighth of an inch of bleed all round, and the
# size the image model works at: the same shape exactly (21:29), in sixteens.
PRINT = {"portrait": (1575, 2175), "landscape": (2175, 1575)}
RENDER = {"portrait": (1008, 1392), "landscape": (1392, 1008)}
TRIM = {"portrait": (1500, 2100), "landscape": (2100, 1500)}
BLEED, SAFE = 37, 112              # px at print size: the bleed, and bleed plus a quarter inch
DPI = 300
ERODE_R = 3                        # px at render size the model may repaint inside the outline
LOCK_IN, LOCK_SOFT = 3, 1.3        # px at print size: how far inside the outline the lock begins, and its edge
GREY = (127, 127, 127)

LSQ, RSQ, LDQ, RDQ, EN, EM, DOTS = (chr(n) for n in (0x2018, 0x2019, 0x201C, 0x201D, 0x2013, 0x2014, 0x2026))
MOST_SCENE = 1500
MOST_INSCRIPTION = 140
MOST_YEAR = 12
MOST_TITLE = 60
SNOW = {"none": 0.0, "light": 0.8, "heavy": 1.5}
FLARE = ("none", "left", "right")
LAYOUTS = ("year_bottom", "year_top")
# Words that ask an image model for writing. It writes badly and unasked as
# it is; a scene that names these gets lettering painted into the plate.
WRITING = re.compile(r"\b(?:(?:a|an|the)\s+)?(?:movie |film )?(?:posters?|captions?|sub-?titles?|title cards?|titles?|lettering|"
                     r"typography|logos?|watermarks?|signage|inscriptions?|greeting cards?|"
                     r"(?:film|movie) stills?)\b(?:\s+(?:of|for|from)\b)?", re.I)
# Words that ask it for somebody else. The cast is already there, cut from
# the photograph; anybody the scene names is painted in beside them, and the
# card then shows people who are not in it. Plain nouns for people only: a
# character the scene is about (a snowman, Father Christmas) is not here, and
# is the count's to find.
OTHERS = re.compile(
    r"\b(?:crowds?|throngs?|onlookers?|bystanders?|paparazz[io]|photographers?|reporters?|pedestrians?|"
    r"passers?[- ]?by|shoppers?|spectators?|audiences?|revell?ers?|caroll?ers?|people|persons?|strangers?|"
    r"tourists?|commuters?|party-?goers?|guests?|skaters?|skiers?|dancers?|musicians?|choirs?|children|kids|"
    r"couples?|men|women|man|woman|boys?|girls?|figures?)\b", re.I)
# A place called full of them: the word goes, the place stays.
FULL_OF = re.compile(r"\b(?:crowded|bustling|busy|packed|teeming|thronged)\s+(?=\w)", re.I)
# Where one part of a sentence ends and the next begins.
PARTS = re.compile(r"(\s*[.!?]\s+|\s*[,;:]\s+(?:and\s+|while\s+|but\s+)?|\s+(?:and|while|where|with|as)\s+)", re.I)
BACK = re.compile(r"(?:their|they|them|who|whose|each|all|some|many|most)\b", re.I)
# What a scene found with others in it is painted with the second time.
NOBODY_ELSE = "Nobody else is there: the place is empty and still."
# Others found in a painting are painted over where they are, if together
# those places are no more of the plate than this. More, and the painting
# is theirs rather than the place's: all of it is painted again.
OVER_MOST = 0.12
EXTRA_ARGS = re.compile(r"<\s*/?\s*sd_cpp_extra_args\b[^>]*>", re.I)
FONT_DIRS = ("/usr/share/fonts", "/usr/local/share/fonts")
FONT_FILES = {"display": ("Lato-BlackItalic.ttf", "Lato-HeavyItalic.ttf", "Lato-BoldItalic.ttf"),
              "serif": ("URWBookman-LightItalic.otf", "URWBookman-LightItalic.t1", "P052-Italic.otf")}


class Refused(ValueError):
    """The brief cannot be made as asked. The words are for the person."""


# ── small things ─────────────────────────────────────────────────────────

def f32(image: Image.Image) -> np.ndarray:
    return np.asarray(image.convert("RGB"), dtype=np.float32) / 255.0


def u8(arr: np.ndarray) -> Image.Image:
    return Image.fromarray((np.clip(arr, 0, 1) * 255 + 0.5).astype(np.uint8))


def screen(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return 1.0 - (1.0 - a) * (1.0 - b)


def blur(arr: np.ndarray, radius: float) -> np.ndarray:
    if arr.ndim == 2:
        return np.asarray(Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8))
                          .filter(ImageFilter.GaussianBlur(radius)), dtype=np.float32) / 255.0
    return f32(u8(arr).filter(ImageFilter.GaussianBlur(radius)))


def hard(mask: Image.Image) -> Image.Image:
    return mask.convert("L").point(lambda v: 255 if v >= 128 else 0)


def encoded(image: Image.Image, fmt: str, **how) -> bytes:
    buf = io.BytesIO()
    image.save(buf, fmt, **how)
    return buf.getvalue()


def opened(data: bytes) -> Image.Image:
    """A picture as it should be looked at: upright, in RGB."""
    image = Image.open(io.BytesIO(data))
    image.load()
    return ImageOps.exif_transpose(image).convert("RGB")


def fonts(found: dict | None = None) -> dict:
    """Where the two faces the lettering is set in are: {"display", "serif"}.
    A missing one is missing from the answer."""
    out = {k: v for k, v in (found or {}).items() if v and os.path.isfile(v)}
    have = {}
    for base in FONT_DIRS:
        for where, _dirs, files in os.walk(base):
            for n in files:
                have.setdefault(n, os.path.join(where, n))
    for role, names in FONT_FILES.items():
        hit = next((n for n in names if n in have), None)        # the first named is the one meant
        if role not in out and hit:
            out[role] = have[hit]
    return out


# ── the brief ────────────────────────────────────────────────────────────

def typeset(text: str) -> str:
    """The words as a typesetter sets them: one space between words, and a
    typewriter's apostrophe or quotation marks as the printer's. Nothing is
    added and nothing is taken away."""
    text = " ".join(str(text or "").split())
    text = re.sub(r'"([^"]*)"', LDQ + r"\1" + RDQ, text)
    text = re.sub(r"(?<!\w)'([^']+)'(?!\w)", LSQ + r"\1" + RSQ, text)     # 'quoted'
    return text.replace("'", RSQ)                                       # pajama's, pajamas'


def scene_words(text: str) -> str:
    """The scene as the image model is given it: one line, the image
    server's own settings taken out, and no word that asks for writing.
    (Who else it names is place_only()'s.)"""
    text = " ".join(EXTRA_ARGS.sub(" ", str(text or "")).split())
    text = WRITING.sub(" ", text)
    text = re.sub(r"\s+([,.;:])", r"\1", " ".join(text.split()))
    return re.sub(r"([,;:])(?:\s*[,;:])+", r"\1", text)[:MOST_SCENE].strip(" ,;:")


def place_only(text: str) -> tuple:
    """A scene with the parts that name other people taken out: (the
    words, what was left out). A sentence that begins with them goes whole;
    otherwise the part that names them goes, and any part straight after it
    that speaks of them (their, who, each). Nothing is put in their place."""
    text = FULL_OF.sub("", " ".join(str(text or "").split()))
    bits = PARTS.split(text)                       # part, joint, part, joint, ... part
    parts, joints = bits[0::2], bits[1::2]
    ends = [bool(re.match(r"\s*[.!?]", j)) for j in joints]      # this joint closes a sentence
    gone, n = set(), 0
    while n < len(parts):
        if not OTHERS.search(parts[n]):
            n += 1
            continue
        first = n == 0 or ends[n - 1]
        gone.add(n)
        m = n + 1
        while m < len(parts) and not ends[m - 1] and (first or BACK.match(parts[m]) or OTHERS.search(parts[m])):
            gone.add(m)
            m += 1
        n = m
    if not gone:
        return text, []
    out, left, run = "", [], []
    for n, part in enumerate(parts):
        if n in gone:
            run.append(part + (joints[n] if n + 1 in gone and n < len(joints) else ""))
            if n + 1 not in gone:
                left.append("".join(run).strip(" ,;:.")[:200])
                run = []
            continue
        if out and n:
            # The joint that led here, unless what came before it was taken
            # out and it closed nothing: then the sentence's own end, if the
            # words before stopped short of one.
            before = joints[n - 1]
            if n - 1 in gone:
                k = n - 1
                while k in gone:
                    k -= 1
                closed = any(ends[j] for j in range(max(k, 0), n))
                before = ". " if closed else (joints[k] if k >= 0 else "")
            out += before
        out += part
    out = re.sub(r"\s+([,.;:])", r"\1", " ".join(out.split())).strip(" ,;:")
    # A sentence that now begins where it did not is given its capital.
    out = re.sub(r"([.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), out)
    if 0 in gone and text[:1].isupper():
        out = out[:1].upper() + out[1:]
    return out, [x for x in left if x]


def seed_of(*parts) -> int:
    """A seed from what a candidate is: the same project, title and scene
    give the same one, so a card can be made again without anyone having
    to remember a number."""
    import hashlib
    h = hashlib.sha256("\x00".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(h[:4], "big") & 0x7FFFFFFF


def brief_from(asked: dict, before: dict | None = None) -> dict:
    """A brief, whole and checked, from what was asked for; what is not
    said is taken from `before` (a revision) or from the recipe's own
    defaults. Refused, with words for the person, if it cannot be a card."""
    b = dict(before or {})
    a = {k: v for k, v in (asked or {}).items() if v is not None and v != ""}
    for k in ("title", "scene", "inscription", "year", "orientation", "snow", "flare", "layout"):
        if k in a and not isinstance(a[k], str):
            raise Refused(f"{k} is said in words.")
    title = " ".join(str(a.get("title", b.get("title", ""))).split())[:MOST_TITLE]
    orientation = str(a.get("orientation", b.get("orientation", "portrait"))).strip().lower()
    if orientation in ("tall", "vertical", "upright"):
        orientation = "portrait"
    if orientation in ("wide", "horizontal"):
        orientation = "landscape"
    if orientation not in PRINT:
        raise Refused("A card is portrait or landscape.")
    asked_scene = " ".join(str(a.get("scene", b.get("scene_asked", ""))).split())[:MOST_SCENE]
    scene, left_out = place_only(scene_words(asked_scene))
    if len(scene) < 12:
        raise Refused("The scene needs describing: the place, what is in it, and the light."
                      + (" What was given is about other people, and a card shows only who is in the photograph."
                         if left_out else ""))
    inscription = " ".join(str(a.get("inscription", b.get("inscription_asked", ""))).split())
    year = " ".join(str(a.get("year", b.get("year", ""))).split())
    if len(inscription) > MOST_INSCRIPTION:
        raise Refused(f"The inscription is {len(inscription)} letters, and a card holds {MOST_INSCRIPTION}.")
    if len(year) > MOST_YEAR:
        raise Refused(f"The year (or the few big letters in its place) is {MOST_YEAR} at most.")
    for name, text in (("inscription", inscription), ("year", year)):
        odd = sorted({ch for ch in typeset(text) if not (ch.isprintable() and (ord(ch) < 0x250 or ch in
                                                                           LSQ + RSQ + LDQ + RDQ + EN + EM + DOTS))})
        if odd:
            raise Refused(f"The {name} has letters the card's fonts do not have: {' '.join(odd)[:40]}")
    snow = str(a.get("snow", b.get("snow", "light"))).strip().lower()
    flare = str(a.get("flare", b.get("flare", "right"))).strip().lower()
    layout = str(a.get("layout", b.get("layout", "year_bottom"))).strip().lower()
    if snow not in SNOW:
        raise Refused("Snow is none, light or heavy.")
    if flare not in FLARE:
        raise Refused("The lens flare is none, left or right.")
    if layout not in LAYOUTS:
        raise Refused("The year goes at the bottom (year_bottom) or at the top (year_top).")
    seed = a.get("seed", b.get("seed"))
    if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2 ** 31):
        raise Refused("A seed is a whole number.")
    return {"recipe": RECIPE, "title": title, "orientation": orientation, "scene_asked": asked_scene,
            "scene": scene, "left_out": left_out, "inscription_asked": inscription,
            "inscription": typeset(inscription),
            "year": typeset(year), "snow": snow, "flare": flare, "layout": layout, "seed": seed}


def geometry(brief: dict) -> dict:
    """Where the cast stands and where the lettering goes, for a brief's
    shape and layout: numbers, as fractions of the card."""
    tall, top = brief["orientation"] == "portrait", brief["layout"] == "year_top"
    if tall and not top:
        subject = {"height": 0.56, "center_x": 0.5, "feet": 0.835}
        letters = {"inscription_at": "top", "year_at": "bottom"}
    elif tall:
        subject = {"height": 0.58, "center_x": 0.5, "feet": 0.915}
        letters = {"inscription_at": "top", "year_at": "top", "year_size": 260, "year_width": 0.55,
                   "inscription_size": 76, "top_shade": 0.70, "bottom_shade": 0.35}
    elif not top:
        subject = {"height": 0.66, "center_x": 0.56, "feet": 0.905}
        letters = {"inscription_at": "top", "year_at": "bottom", "year_x": 0.865, "year_size": 230,
                   "year_width": 0.22, "bottom_shade": 0.45}
    else:
        subject = {"height": 0.62, "center_x": 0.5, "feet": 0.93}
        letters = {"inscription_at": "top", "year_at": "top", "year_size": 190, "year_width": 0.30,
                   "inscription_size": 64, "top_shade": 0.70, "bottom_shade": 0.35}
    side = {"left": 0.16, "right": 0.84}.get(brief["flare"])
    effects = {"snow": SNOW[brief["snow"]], "wind_deg": 18 if tall else 6, "bloom": 0.22, "wrap": 0.40,
               "vignette": 0.30, "grain": 0.018,
               "flare": {"x": side, "y": 0.40 if top else 0.20, "strength": 0.75} if side else None}
    return {"subject": subject, "lettering": letters, "effects": effects}


# ── where the cast stands ────────────────────────────────────────────────

def placed(reference: Image.Image, outline: Image.Image, brief: dict):
    """The cast at print size, where the brief puts them: (picture, outline,
    where). Both are the print canvas; the outline is white where a subject
    is. `outline` is everyone's together, the size of the photograph."""
    W, H = PRINT[brief["orientation"]]
    s = geometry(brief)["subject"]
    outline = hard(outline)
    if outline.size != reference.size:
        outline = hard(outline.resize(reference.size, Image.BILINEAR))
    box = outline.getbbox()
    if not box:
        raise Refused("Nobody is outlined in the photograph, so there is no one to put on a card.")
    x0, y0, x1, y1 = box
    k = s["height"] * H / (y1 - y0)
    # Never wider than the card allows: a wide group is made smaller, not cut off.
    k = min(k, 0.94 * W / (x1 - x0))
    size = (round(reference.width * k), round(reference.height * k))
    at = (round(s["center_x"] * W - k * (x0 + x1) / 2), round(s["feet"] * H - k * y1))
    picture, canvas = Image.new("RGB", (W, H), GREY), Image.new("L", (W, H), 0)
    picture.paste(reference.resize(size, Image.LANCZOS), at)
    canvas.paste(outline.resize(size, Image.BILINEAR), at)
    return picture, hard(canvas), {"scale": round(k, 4), "at": list(at)}


def placed_cast(masks: dict, where: dict, orientation: str, reference_size: tuple) -> dict:
    """Each subject's own outline at print size, by name."""
    W, H = PRINT[orientation]
    k, at = where["scale"], tuple(where["at"])
    size = (round(reference_size[0] * k), round(reference_size[1] * k))
    out = {}
    for name, mask in masks.items():
        canvas = Image.new("L", (W, H), 0)
        canvas.paste(mask.convert("L").resize(size, Image.BILINEAR), at)
        out[name] = hard(canvas)
    return out


def label_map(cast: dict, order: list, most: int = 1400) -> Image.Image:
    """One picture saying who stands where: each pixel the number (from 1,
    in `order`) of the subject there, 0 for nobody. For the count."""
    first = next(iter(cast.values()))
    w, h = first.size
    k = min(1.0, most / max(w, h))
    size = (max(1, round(w * k)), max(1, round(h * k)))
    out = np.zeros((size[1], size[0]), np.uint8)
    for n, name in enumerate(order, 1):
        out[np.asarray(cast[name].resize(size, Image.NEAREST)) >= 128] = n
    return Image.fromarray(out)


# ── the plate ────────────────────────────────────────────────────────────

def plate_inputs(picture: Image.Image, outline: Image.Image, orientation: str):
    """What the image model is handed: the cast on grey at the size it
    works at, and the mask of what is its to paint (white). It may repaint
    a little way inside the outline, so it never sees the old room's fringe."""
    rw, rh = RENDER[orientation]
    small = picture.resize((rw, rh), Image.LANCZOS)
    keep = hard(outline.resize((rw, rh), Image.BILINEAR)).filter(ImageFilter.MinFilter(2 * ERODE_R + 1))
    init = Image.composite(small, Image.new("RGB", (rw, rh), GREY), keep)
    return init, ImageChops.invert(keep)


def spots(boxes, counted, paint: Image.Image) -> tuple:
    """Where others were found in a painting, as what the image model is to
    paint over: (a mask the size of `paint`, white there; the share of the
    plate it covers). `boxes` are the detector's, measured in a picture of
    size `counted`; each is taken a little larger, for the edge of a coat
    and a shadow, and nothing of the cast's own (black in `paint`) is ever
    in it. A box that is not one is left out; (mask, 0.0) if none is."""
    w, h = paint.size
    mask = Image.new("L", (w, h), 0)
    try:
        kx, ky = w / float(counted[0]), h / float(counted[1])
    except (TypeError, ValueError, IndexError, ZeroDivisionError):
        return mask, 0.0
    draw = ImageDraw.Draw(mask)
    for box in boxes or []:
        try:
            x0, y0, x1, y1 = (float(v) for v in box)
        except (TypeError, ValueError):
            continue
        if not (0 <= x0 < x1 <= counted[0] + 1 and 0 <= y0 < y1 <= counted[1] + 1):
            continue
        gx, gy = 0.25 * (x1 - x0) + 8, 0.15 * (y1 - y0) + 8
        draw.rectangle(((x0 - gx) * kx, (y0 - gy) * ky, (x1 + gx) * kx, (y1 + gy) * ky), fill=255)
    mask = ImageChops.multiply(mask, hard(paint))
    return mask, float(np.count_nonzero(np.asarray(mask))) / (w * h)


# ── effects, each from a seed ────────────────────────────────────────────

def flare(W: int, H: int, fx: float, fy: float, strength: float) -> np.ndarray:
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    cx, cy = fx * W, fy * H
    dx, dy = xx - cx, yy - cy
    r2 = dx * dx + dy * dy
    out = np.zeros((H, W, 3), np.float32)

    def add(v, colour):
        out[...] += v[..., None] * np.array(colour, np.float32)

    add(np.exp(-r2 / (2 * (0.016 * W) ** 2)), (1.0, 1.0, 1.0))
    add(np.exp(-r2 / (2 * (0.075 * W) ** 2)) * 0.42, (1.0, 0.86, 0.62))
    add(np.exp(-r2 / (2 * (0.26 * W) ** 2)) * 0.07, (1.0, 0.62, 0.36))
    # The anamorphic streak: long, thin, blue, straight across the frame.
    add(np.exp(-dy * dy / (2 * (0.0035 * H) ** 2)) * np.exp(-dx * dx / (2 * (0.62 * W) ** 2)), (0.35, 0.62, 1.0))
    add(np.exp(-dy * dy / (2 * (0.012 * H) ** 2)) * np.exp(-dx * dx / (2 * (0.34 * W) ** 2)) * 0.35, (0.35, 0.6, 1.0))
    for deg in (38, 98, 152):
        a = np.deg2rad(deg)
        across, along = dx * np.sin(a) - dy * np.cos(a), dx * np.cos(a) + dy * np.sin(a)
        add(np.exp(-across ** 2 / (2 * (0.0022 * W) ** 2)) * np.exp(-along ** 2 / (2 * (0.15 * W) ** 2)) * 0.5,
            (1.0, 0.92, 0.78))
    ax, ay = W / 2 - cx, H / 2 - cy                   # ghosts, strung through the middle of the frame
    for t, rad, colour, amt in ((0.45, 0.028, (0.4, 1.0, 0.6), 0.16), (0.85, 0.05, (1.0, 0.5, 0.9), 0.10),
                                (1.35, 0.018, (0.5, 0.7, 1.0), 0.22), (1.75, 0.075, (1.0, 0.8, 0.4), 0.08),
                                (2.15, 0.035, (0.6, 1.0, 1.0), 0.12)):
        d = np.sqrt((xx - (cx + ax * t)) ** 2 + (yy - (cy + ay * t)) ** 2)
        add(1.0 / (1.0 + np.exp(np.clip((d - rad * W) / (0.004 * W), -60, 60))) * amt, colour)
    return np.clip(out * strength, 0, 1)


def snow(W: int, H: int, rng, count: int, radius, soft: float, wind_deg: float, streak: int) -> np.ndarray:
    """One depth of snowfall, blown: a layer of brightness, 0 to 1."""
    layer = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(layer)
    for _ in range(count):
        x, y, r = rng.uniform(0, W), rng.uniform(0, H), rng.uniform(*radius)
        d.ellipse([x - r, y - r, x + r, y + r], fill=int(rng.uniform(150, 255)))
    arr = np.asarray(layer.filter(ImageFilter.GaussianBlur(soft)), dtype=np.float32) / 255.0
    if streak > 1:
        a, acc = np.deg2rad(wind_deg), np.zeros_like(arr)
        for i in range(streak):
            t = i - streak / 2
            acc += np.roll(arr, (round(t * np.sin(a)), round(t * np.cos(a))), (0, 1))
        arr = np.clip(acc / streak * 2.2, 0, 1)
    return arr


def bloom(img: np.ndarray, amount: float) -> np.ndarray:
    hot = np.clip((img.max(axis=2, keepdims=True) - 0.70) / 0.30, 0, 1) * img
    return screen(img, blur(hot, 26) * amount)


def grade(img: np.ndarray) -> np.ndarray:
    """Print-stock contrast, a little more colour, cool shadows and warm lights."""
    lum = img.mean(axis=2, keepdims=True)
    img = lum + (img - lum) * 1.16
    img = img + (0.5 - np.abs(img - 0.5)) * (img - 0.5) * 0.50
    img = img + (1 - lum) ** 3 * np.array((-0.010, 0.0, 0.020), np.float32)
    img = img + lum ** 3 * np.array((0.010, 0.004, -0.008), np.float32)
    return np.clip(img, 0, 1)


def vignette(img: np.ndarray, amount: float) -> np.ndarray:
    H, W = img.shape[:2]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / np.sqrt(2)
    return img * (1 - amount * r ** 2.2)[..., None]


# ── lettering: strings, set by rule ──────────────────────────────────────

def ramp(height: int, stops) -> np.ndarray:
    """A column of colour, top to bottom, through the stops (at, (r, g, b))."""
    ys = np.linspace(0, 1, max(2, height), dtype=np.float32)
    at = np.array([s[0] for s in stops], np.float32)
    return np.stack([np.interp(ys, at, [s[1][c] / 255.0 for s in stops]) for c in range(3)], axis=1)


CHROME = ((0.0, (18, 30, 110)), (0.30, (70, 150, 245)), (0.46, (235, 250, 255)), (0.50, (255, 255, 255)),
          (0.52, (58, 26, 20)), (0.60, (190, 80, 20)), (0.82, (255, 185, 60)), (1.0, (255, 246, 205)))
GOLD = ((0.0, (255, 244, 196)), (0.45, (250, 206, 96)), (0.55, (214, 150, 40)), (1.0, (255, 226, 140)))


def line_width(text: str, font, tracking: float = 0.0) -> float:
    return sum(font.getlength(ch) for ch in text) + tracking * max(0, len(text) - 1)


def set_line(W: int, H: int, text: str, font, centre_x: float, top: float, tracking: float = 0.0):
    """One line as a mask the size of the card, and the box it fills."""
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    x = centre_x - line_width(text, font, tracking) / 2
    for ch in text:
        d.text((x, top), ch, font=font, fill=255)
        x += font.getlength(ch) + tracking
    return mask, mask.getbbox()


def fit(path: str, text: str, width: float, most: int, tracking_em: float = 0.0):
    """The largest size, up to `most`, at which the line fits the width."""
    size = most
    while size > 12:
        font = ImageFont.truetype(path, size)
        if line_width(text, font, tracking_em * size) <= width:
            return font
        size -= 2
    return ImageFont.truetype(path, 12)


def broken(text: str, path: str, width: float, most: int, least: int) -> list:
    """The inscription as lines: one if it fits at a size worth reading,
    otherwise two of about the same length, broken after a comma or a full
    stop where there is one near the middle."""
    if not text:
        return []
    words = text.split()
    if len(words) < 2 or fit(path, text, width, most).size >= least:
        return [text]
    best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        cost = abs(len(a) - len(b)) - (len(text) * 0.25 if a[-1] in ",.;:!?" + EM else 0)
        if best is None or cost < best[0]:
            best = (cost, [a, b])
    return best[1]


def ink(img: np.ndarray, mask: Image.Image, stops, outline_px: int, outline_rgb, glow_rgb=None,
        glow_px: int = 0, glow_amt: float = 0.0, shadow: int = 0) -> np.ndarray:
    """Lay one piece of lettering on the card: glow, shadow, outline, then
    the letters themselves, filled with a ramp of colour."""
    box = mask.getbbox()
    if not box:
        return img
    H, W = img.shape[:2]
    m = np.asarray(mask, dtype=np.float32) / 255.0
    fat = mask.filter(ImageFilter.MaxFilter(2 * outline_px + 1)) if outline_px else mask
    if glow_rgb is not None and glow_px:
        g = np.asarray(fat.filter(ImageFilter.GaussianBlur(glow_px)), dtype=np.float32) / 255.0
        img = screen(img, np.clip(g * glow_amt, 0, 1)[..., None] * (np.array(glow_rgb, np.float32) / 255.0))
    if shadow:
        sh = np.asarray(ImageChops.offset(fat, shadow, shadow).filter(ImageFilter.GaussianBlur(shadow * 0.8)),
                        dtype=np.float32) / 255.0
        img = img * (1 - 0.75 * sh[..., None])
    if outline_px:
        o = np.asarray(fat.filter(ImageFilter.GaussianBlur(0.8)), dtype=np.float32)[..., None] / 255.0
        img = img * (1 - o) + (np.array(outline_rgb, np.float32) / 255.0) * o
    fill = np.zeros((H, W, 3), np.float32)
    fill[box[1]:box[3], :, :] = ramp(box[3] - box[1], stops)[:, None, :]
    return img * (1 - m[..., None]) + fill * m[..., None]


def lettering(img: np.ndarray, brief: dict, faces: dict) -> tuple:
    """The inscription and the year. What is set is returned as strings, so
    that what was printed can be held against what was asked."""
    H, W = img.shape[:2]
    L = geometry(brief)["lettering"]
    text, year = brief["inscription"], brief["year"]
    width = W - 2 * SAFE
    set_as = {"inscription": "", "year": "", "lines": [], "fonts": {}, "sizes": {}}
    if not text and not year:
        return img, set_as
    if "display" not in faces or "serif" not in faces:
        raise Refused("The fonts the lettering is set in are not installed on this machine.")
    yy = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
    # A poster's dark top and bottom, so the letters have something to stand on.
    img = img * (1 - L.get("top_shade", 0.55) * np.clip(1 - yy / 0.20, 0, 1) ** 1.5)
    img = img * (1 - L.get("bottom_shade", 0.70) * np.clip((yy - 0.80) / 0.20, 0, 1) ** 1.3)

    year_at, year_h, ymask = L.get("year_at", "bottom"), 0, None
    if year:
        tracking = L.get("year_tracking", 0.02)
        chrome = fit(faces["display"], year, width * L.get("year_width", 0.70), L.get("year_size", 330), tracking)
        ymask, box = set_line(W, H, year, chrome, W * L.get("year_x", 0.5), H // 2, tracking * chrome.size)
        if box:
            year_h = box[3] - box[1]
            target = (H - SAFE - L.get("year_inset", 10) - year_h) if year_at == "bottom" \
                else (SAFE + L.get("year_inset", 10))
            ymask = ImageChops.offset(ymask, 0, target - box[1])
            set_as["year"] = year
            set_as["fonts"]["year"] = os.path.basename(faces["display"])
            set_as["sizes"]["year"] = chrome.size
    if text:
        most = L.get("inscription_size", 84)
        lines = broken(text, faces["serif"], width * L.get("inscription_width", 0.92), most, round(most * 0.72))
        serif = fit(faces["serif"], max(lines, key=len), width * L.get("inscription_width", 0.92), most)
        gap = round(serif.size * 1.28)
        block = gap * (len(lines) - 1) + serif.size
        room = year_h + 40 if year_h else 0
        if L.get("inscription_at", "top") == "top":
            top = SAFE + L.get("inscription_inset", 18) + (room if year_at == "top" else 0)
        else:
            top = H - SAFE - L.get("inscription_inset", 18) - block - (room if year_at == "bottom" else 0)
        for i, line in enumerate(lines):
            mask, _ = set_line(W, H, line, serif, W / 2, top + i * gap)
            img = ink(img, mask, GOLD, 2, (40, 18, 8), glow_rgb=(255, 150, 40), glow_px=14, glow_amt=0.45, shadow=5)
        set_as.update(inscription=" ".join(lines), lines=lines)
        set_as["fonts"]["inscription"] = os.path.basename(faces["serif"])
        set_as["sizes"]["inscription"] = serif.size
    if ymask is not None and ymask.getbbox():
        img = ink(img, ymask, CHROME, 7, (10, 8, 40), glow_rgb=(255, 40, 170), glow_px=30, glow_amt=0.9, shadow=9)
        # The glint every chrome title had: a small star on the last numeral.
        box = ymask.getbbox()
        img = screen(img, flare(W, H, (box[2] - 0.06 * (box[2] - box[0])) / W,
                                (box[1] + 0.20 * (box[3] - box[1])) / H, L.get("glint", 0.26)))
    return img, set_as


# ── the lock, and the finish ─────────────────────────────────────────────

def lock(plate: Image.Image, picture: Image.Image, outline: Image.Image, brief: dict) -> dict:
    """The cast put back over what the model painted. Inside the outline,
    a little way in, every pixel is the photograph's own; the edge band is
    left to what the model made. Returns what the finish goes on from, and
    how well the lock held (the largest difference, which is 0 or a fault)."""
    W, H = PRINT[brief["orientation"]]
    fx = geometry(brief)["effects"]
    rng = np.random.default_rng(brief["seed"])
    world = f32(plate.convert("RGB").resize((W, H), Image.LANCZOS))
    if fx["snow"]:
        # Snow in the distance falls behind the cast.
        far = snow(W, H, rng, int(650 * fx["snow"]), (0.8, 2.0), 0.8, fx["wind_deg"], 5)
        world = screen(world, (far * 0.45)[..., None] * np.ones(3, np.float32))
    inner = outline.filter(ImageFilter.MinFilter(2 * LOCK_IN + 1))
    alpha = np.asarray(inner.filter(ImageFilter.GaussianBlur(LOCK_SOFT)), dtype=np.float32)[..., None] / 255.0
    cast = f32(picture)
    img = world * (1 - alpha) + cast * alpha
    locked = alpha[..., 0] >= 0.999
    # Held against the photograph as it will be printed: eight bits a colour.
    drift = (int(np.abs(np.asarray(u8(img), np.int16)[locked] - np.asarray(picture, np.int16)[locked]).max())
             if locked.any() else 255)
    return {"img": img, "world": world, "alpha": alpha[..., 0], "rng": rng,
            "check": {"locked_pixels": int(locked.sum()), "of_outline": int((np.asarray(outline) > 0).sum()),
                      "largest_difference": drift, "ok": bool(locked.any()) and drift == 0}}


def finish(state: dict, brief: dict, faces: dict) -> tuple:
    """Everything after the lock: the room's light on their edges, bloom,
    the flare, the nearer snow, the grade, the grain and the lettering.
    (the card with its bleed, what was set)."""
    fx = geometry(brief)["effects"]
    img, world, a2, rng = state["img"], state["world"], state["alpha"], state["rng"]
    H, W = img.shape[:2]
    # The room's light, wrapped a little way round their edges.
    edge = a2 * (1 - blur(a2, 5))
    img = screen(img, blur(world, 30) * (edge * fx["wrap"])[..., None])
    # Bloom is the room's: over the cast it is held back, so a white shirt
    # does not fog the face above it.
    bloomed = bloom(img, fx["bloom"])
    hold = (0.75 * blur(a2, 4))[..., None]
    img = bloomed * (1 - hold) + img * hold
    f = fx["flare"]
    if f:
        img = screen(img, flare(W, H, f["x"], f["y"], f["strength"]) * (1 - 0.6 * blur(a2, 8))[..., None])
    if fx["snow"]:
        mid = snow(W, H, rng, int(150 * fx["snow"]), (1.8, 4.0), 1.5, fx["wind_deg"], 13)
        near = snow(W, H, rng, int(16 * fx["snow"]), (7.0, 14.0), 6.0, fx["wind_deg"], 30)
        # Faces are left clear: the nearest flakes thin out over the cast.
        img = screen(img, (mid * 0.55 * (1 - 0.80 * blur(a2, 6)))[..., None] * np.ones(3, np.float32))
        img = screen(img, (near * 0.32 * (1 - 0.85 * blur(a2, 10)))[..., None] * np.ones(3, np.float32))
    img = vignette(grade(img), fx["vignette"])
    if fx["grain"]:
        img = img + rng.normal(0, fx["grain"], img.shape[:2]).astype(np.float32)[..., None]
    img, set_as = lettering(np.clip(img, 0, 1), brief, faces)
    return u8(img), set_as


def exports(final: Image.Image, orientation: str) -> dict:
    """The card as files: {name: bytes}, and the trimmed card itself."""
    tw, th = TRIM[orientation]
    trim = final.crop((BLEED, BLEED, BLEED + tw, BLEED + th))
    proof = trim.copy()
    proof.thumbnail((1400, 1400), Image.LANCZOS)
    return {"card-bleed.png": encoded(final, "PNG", dpi=(DPI, DPI)),
            "card-5x7.png": encoded(trim, "PNG", dpi=(DPI, DPI)),
            "card-5x7.pdf": encoded(trim, "PDF", resolution=float(DPI)),
            "proof.jpg": encoded(proof, "JPEG", quality=90)}


def export_check(files: dict, orientation: str) -> dict:
    trim = Image.open(io.BytesIO(files["card-5x7.png"]))
    full = Image.open(io.BytesIO(files["card-bleed.png"]))
    return {"trim_px": list(trim.size), "bleed_px": list(full.size), "dpi": DPI,
            "inches": [round(trim.width / DPI, 2), round(trim.height / DPI, 2)],
            "ok": trim.size == TRIM[orientation] and full.size == PRINT[orientation]}


# ── for a screen ─────────────────────────────────────────────────────────

def sheet(items: list, faces: dict | None = None, height: int = 900) -> bytes:
    """Proofs side by side, each with its letter and title under it: what a
    round of candidates is shown as. items: [(letter, title, proof bytes)]."""
    faces = faces or {}
    path = faces.get("display") or faces.get("serif")
    font = ImageFont.truetype(path, 34) if path else ImageFont.load_default()
    small = ImageFont.truetype(faces.get("serif") or path, 26) if path else font
    tiles = []
    for letter, title, data in items:
        p = Image.open(io.BytesIO(data)).convert("RGB")
        k = height / p.height
        tiles.append((letter, title, p.resize((max(1, round(p.width * k)), height), Image.LANCZOS)))
    gap, foot = 22, 78
    out = Image.new("RGB", (sum(t[2].width for t in tiles) + gap * (len(tiles) + 1), height + gap + foot), (20, 20, 22))
    d, x = ImageDraw.Draw(out), gap
    for letter, title, p in tiles:
        out.paste(p, (x, gap))
        d.text((x + 4, gap + height + 10), letter, font=font, fill=(255, 214, 120))
        if title:
            d.text((x + 4 + font.getlength(letter + " "), gap + height + 16), title[:40], font=small,
                   fill=(225, 225, 225))
        x += p.width + gap
    return encoded(out, "JPEG", quality=88)


def reduced(image: Image.Image, most: int, quality: int = 92) -> tuple:
    """The picture no bigger than `most` on its long side, as a JPEG, and
    how much smaller it was made (1.0: not at all)."""
    k = min(1.0, most / max(image.size))
    if k < 1.0:
        image = image.resize((max(1, round(image.width * k)), max(1, round(image.height * k))), Image.LANCZOS)
    return encoded(image.convert("RGB"), "JPEG", quality=quality), k


def how_long(seconds: float) -> str:
    seconds = max(0, math.ceil(seconds / 30.0) * 30)
    if seconds < 90:
        return "about a minute"
    return f"about {math.ceil(seconds / 60)} minutes"
