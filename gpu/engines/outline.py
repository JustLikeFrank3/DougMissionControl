#!/usr/bin/env python3
"""outline - who is in a picture, and where exactly, as an engine (see douglas_engine.py).

Two kinds of work, on the processor (the card is the image engine's):

    outline  the people, dogs and cats in a picture, each with an outline of
             their own (a mask, white where they are), all of them together,
             and the outlines drawn on the picture for a person to look at
    count    who a detector finds in a picture, held against where the cast
             is known to stand: everyone found where they should be, and
             nobody anywhere else

    --backend real   torchvision's Mask R-CNN finds and counts; SAM 2.1
                     outlines. Both from weight files on this machine
                     (--detector-weights, --sam-weights): nothing is
                     downloaded. They are loaded at the first job and kept
    --backend fake   no model: made-up subjects in fixed places, for the
                     tests, under a Python with nothing but its own library

An outline is one line of JSON, {"image": N, "cast": {"person": 2, "dog": 1,
"cat": 1}, "points": {"cat": [[x, y], ..]}}, then the N bytes of a PNG or a
JPEG. Without a cast it is everyone found; with one, the surest of each kind
and the rest left out. A dog and a cat are one family here: this detector
takes a fluffy cat for a dog as often as not, so an animal over the number
of its own kind fills a kind still wanting one, and says what it was taken
for. Points are a person's own "this is part of them" (a tail the outline
missed), and are taken as given.

The outline of an animal is made from a box grown past the detector's, most
of all downward (an animal held in arms hangs out of the bottom of the box
the detector gives it: hind legs, a tail), with points of its own from the
detector's rough mask and points of the other animals as "not this". A
person's is made from the detector's box alone. An animal is taken out of
the person holding it. Measured on a reference photograph against outlines
made by hand and checked by eye: all of them together 0.996 the same, and
0.35% of the true outline missed (the detector's box alone missed 4.3%).

A count is {"image": N, "labels": M, "cast": {"1": {"name": .., "kind":
..}, ..}}, then the picture and an 8-bit grey PNG the same shape, each pixel
the number of the cast member standing there and 0 for nobody.

Nothing about a picture is logged, here or by the libraries: what goes to
the journal is sizes and timings.
"""
import argparse
import base64
import io
import json
import os
import re
import signal
import struct
import sys
import threading
import time
import zlib

KINDS = ("outline", "count")
ANIMALS = ("dog", "cat")
SUBJECTS = ("person",) + ANIMALS
COCO = {1: "person", 17: "cat", 18: "dog"}
MOST_SIDE = 4096                           # the long side of a picture taken
MOST_LINE = 2_250_000                      # bytes in one line: the reader's line has to hold it
MOST_CAST = 20                             # of one kind
MOST_POINTS = 20                           # a person's points for one subject
FLOOR = 0.5                                # how sure the detector must be, to outline
COUNT_FLOOR = 0.6                          # and to count
# How sure it must be of somebody a person has said is there, when it was not
# sure enough by itself: a fluffy cat on a lap was "cat, 0.47" and "dog,
# 0.49" in a photograph where everyone else was 0.99 (2026-12-21). Used for
# nobody else: what is this unsure is never called somebody by itself.
LESS_SURE = 0.2
COUNT_SIDE = 1400                          # a picture is counted at this long side
OVERLAY_SIDE = 1280
NAME = re.compile(r"^[a-z][a-z0-9-]{0,39}$")
TINT = {"person": (255, 80, 80), "dog": (80, 200, 255), "cat": (120, 255, 120)}
# A flat grey square, made once with Pillow: the stand-in's picture to look at.
FAKE_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDABALDA4MChAODQ4SERATGCgaGBYWGDEjJR0oOjM9PDkzODdASFxOQERXRTc4UG1RV19iZ2hnPk1x"
    "eXBkeFxlZ2P/2wBDARESEhgVGC8aGi9jQjhCY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2NjY2P/wAAR"
    "CAAQABADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEG"
    "E1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWG"
    "h4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEB"
    "AQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYk"
    "NOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0"
    "tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDPooooA//Z")


class Stop(Exception):
    """Told to stop at a boundary."""


class Refused(Exception):
    """The work itself cannot be done: asking again changes nothing."""


class Failed(Exception):
    """It went wrong this time. The words are this file's own, never the
    caller's, so they can be said and logged."""


def log(msg: str) -> None:
    print(f"outline: {msg}", file=sys.stderr, flush=True)


# ── the pipe ─────────────────────────────────────────────────────────────

class Pipe:
    """The line to whoever holds this engine (as in image.py). Whatever a
    library prints goes to the journal, not into the line."""

    def __init__(self):
        self.out = os.fdopen(os.dup(1), "wb", buffering=0)
        os.dup2(2, 1)
        sys.stdout = sys.stderr
        self.inp = sys.stdin.buffer
        self._lock = threading.Lock()

    def say(self, msg: dict) -> None:
        data = json.dumps(msg).encode() + b"\n"
        if len(data) > MOST_LINE:
            raise Failed("an answer is too large to send back")
        with self._lock:
            self.out.write(data)

    def hear(self):
        line = self.inp.readline()
        if not line:
            return None
        try:
            msg = json.loads(line)
        except ValueError:
            return {}
        return msg if isinstance(msg, dict) else {}

    def take(self, n: int) -> bytes:
        got = bytearray()
        while len(got) < n:
            part = self.inp.read(n - len(got))
            if not part:
                raise EOFError("the input stopped short")
            got += part
        return bytes(got)

    def boundary(self, at: float = 0.0) -> None:
        """May I go on? Waits for the answer."""
        self.say({"t": "boundary", "at": round(at, 2)})
        msg = self.hear()
        if msg is None or msg.get("op") != "go":
            raise Stop()


# ── what was asked ───────────────────────────────────────────────────────

def dimensions(data: bytes):
    """(width, height) a PNG or a JPEG says it is, from its header; None if
    it is neither or says nothing readable. Read before anything opens it,
    so that a picture too large is refused before it is unpacked."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        if len(data) >= 24 and data[12:16] == b"IHDR":
            return struct.unpack(">II", data[16:24])
        return None
    if not data.startswith(b"\xff\xd8"):
        return None
    at = 2
    while at + 4 <= len(data):
        if data[at] != 0xFF:
            return None
        marker = data[at + 1]
        if marker == 0xFF:
            at += 1
            continue
        if marker in (0x01, 0xD8) or 0xD0 <= marker <= 0xD7:
            at += 2
            continue
        if marker in (0xD9, 0xDA):
            return None
        length = struct.unpack(">H", data[at + 2:at + 4])[0]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            if at + 9 > len(data) or length < 7:
                return None
            h, w = struct.unpack(">HH", data[at + 5:at + 9])
            return w, h
        if length < 2:
            return None
        at += 2 + length
    return None


def grey_png(data: bytes) -> bool:
    """An 8-bit grey PNG (Pillow's mode L), by its header."""
    return data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 26 and data[12:16] == b"IHDR" \
        and data[24] == 8 and data[25] == 0


def count_of(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def picture_size(data: bytes, what: str = "the picture") -> tuple:
    size = dimensions(data)
    if not size or min(size) < 1:
        raise Refused(f"{what} is not a PNG or a JPEG that can be opened")
    if max(size) > MOST_SIDE:
        raise Refused(f"{what} is larger than {MOST_SIDE} dots on its long side")
    return size


def head_of(data: bytes) -> tuple:
    head, _, rest = data.partition(b"\n")
    try:
        said = json.loads(head)
    except ValueError:
        said = None
    if not isinstance(said, dict):
        raise Refused("the input is not a line of JSON and then a picture")
    return said, rest


def asked_outline(data: bytes) -> dict:
    """What an outline job asked for, or Refused saying what is wrong."""
    said, rest = head_of(data)
    n = said.get("image")
    if not count_of(n) or n <= 0 or n != len(rest):
        raise Refused("the picture is not the length the input says")
    w, h = picture_size(rest)
    cast = said.get("cast")
    if cast is not None:
        if (not isinstance(cast, dict) or not cast or any(k not in SUBJECTS for k in cast)
                or any(not count_of(v) or not 0 <= v <= MOST_CAST for v in cast.values()) or not sum(cast.values())):
            raise Refused(f"a cast is how many of person, dog and cat: 0 to {MOST_CAST} each, and someone")
        cast = {k: int(cast.get(k, 0)) for k in SUBJECTS}
    points = said.get("points") or {}
    if not isinstance(points, dict):
        raise Refused("points are by name: {\"cat\": [[x, y], ..]}")
    for name, pts in points.items():
        if (not NAME.match(str(name)) or not isinstance(pts, list) or not 0 < len(pts) <= MOST_POINTS
                or any(not isinstance(p, list) or len(p) != 2
                       or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in p)
                       or not (0 <= p[0] < w and 0 <= p[1] < h) for p in pts)):
            raise Refused(f"points are by name, 1 to {MOST_POINTS} of them, each [x, y] inside the picture")
    return {"picture": rest, "size": (w, h), "cast": cast,
            "points": {str(k): [[float(x), float(y)] for x, y in v] for k, v in points.items()}}


def asked_count(data: bytes) -> dict:
    said, rest = head_of(data)
    n, m = said.get("image"), said.get("labels")
    if not count_of(n) or not count_of(m) or n <= 0 or m <= 0 or n + m != len(rest):
        raise Refused("the picture and the labels are not the lengths the input says")
    picture, labels = rest[:n], rest[n:]
    size = picture_size(picture)
    if not grey_png(labels):
        raise Refused("the labels are an 8-bit grey PNG: each dot the number of who stands there")
    picture_size(labels, "the labels")
    cast = said.get("cast")
    if not isinstance(cast, dict) or not 0 < len(cast) <= 50:
        raise Refused("a cast is who each number in the labels is: {\"1\": {\"name\": .., \"kind\": ..}}")
    members = {}
    for k, v in cast.items():
        if (not re.match(r"^[0-9]{1,3}$", str(k)) or not 1 <= int(k) <= 255 or not isinstance(v, dict)
                or not NAME.match(str(v.get("name", ""))) or v.get("kind") not in SUBJECTS):
            raise Refused("a cast is who each number in the labels is: {\"1\": {\"name\": .., \"kind\": ..}}")
        members[int(k)] = {"name": v["name"], "kind": v["kind"]}
    if len({c["name"] for c in members.values()}) != len(members):
        raise Refused("each of the cast has a name of their own")
    return {"picture": picture, "labels": labels, "size": size, "cast": members}


# ── who is who ───────────────────────────────────────────────────────────

def family(kind: str) -> str:
    return "person" if kind == "person" else "animal"


def choose(found: list, cast, inside) -> dict:
    """The detector's finds as a cast. found: {kind, score, box, ..} each;
    inside(a, b): how much of the smaller of the two lies in the other, 0
    to 1. Second sightings of one subject are taken out first (the same
    family, the smaller more than half inside the other: the surer is
    kept). Shared by both backends."""
    kept = []
    for f in sorted(found, key=lambda f: -f["score"]):
        if any(family(g["kind"]) == family(f["kind"]) and inside(f, g) > 0.5 for g in kept):
            continue
        kept.append(f)
    seen = {k: sum(1 for f in kept if f["kind"] == k) for k in SUBJECTS}
    chosen, short = [], {}
    if cast is None:
        chosen = [dict(f, slot=f["kind"]) for f in kept]
        left = []
        wanted = seen
    else:
        wanted = cast
        free = list(kept)                          # surest first
        for kind in SUBJECTS:
            mine = [f for f in free if f["kind"] == kind][:cast[kind]]
            chosen += [dict(f, slot=kind) for f in mine]
            free = [f for f in free if not any(f is g for g in mine)]
        # An animal over the number of its own kind fills a kind still
        # wanting one: the detector's dog may be the cast's cat.
        for kind in ANIMALS:
            while sum(1 for c in chosen if c["slot"] == kind) < cast[kind]:
                spare = next((f for f in free if family(f["kind"]) == "animal"), None)
                if spare is None:
                    break
                chosen.append(dict(spare, slot=kind))
                free = [f for f in free if f is not spare]
        for kind in SUBJECTS:
            n = sum(1 for c in chosen if c["slot"] == kind)
            if n < cast[kind]:
                short[kind] = cast[kind] - n
        left = free
    chosen.sort(key=lambda c: c["box"][0])         # left to right
    number = {}
    for c in chosen:
        number[c["slot"]] = number.get(c["slot"], 0) + 1
        c["name"] = c["slot"] if wanted[c["slot"]] == 1 else f"{c['slot']}-{number[c['slot']]}"
    return {"seen": seen, "cast": chosen, "left_out": left, "short": short}


def cast_of(found: list, cast, inside) -> dict:
    """choose(), from what the detector is sure of. Where a person has said
    who is there and one of them is not among those, once more with what it
    was less sure of, of that family only (a person short brings in no
    animal). Who was taken in that way is marked less_sure; what else it
    was unsure of is not reported as left out. Shared by both backends."""
    sure = [f for f in found if f["score"] >= FLOOR]
    picked = choose(sure, cast, inside)
    if cast is not None and picked["short"]:
        wanted = {family(k) for k in picked["short"]}
        more = [f for f in found if f["score"] < FLOOR and family(f["kind"]) in wanted]
        if more:
            picked = choose(sure + more, cast, inside)
            picked["left_out"] = [f for f in picked["left_out"] if f["score"] >= FLOOR]
            for c in picked["cast"]:
                if c["score"] < FLOOR:
                    c["less_sure"] = True
    return picked


def held_against(kept: list, cast: dict) -> dict:
    """The count's verdict (as the bench's card.py has it), from detections
    already marked with whose place they stand in ("is", "" for nobody's)."""
    found, noted = {}, []
    for c in cast.values():
        seen = [k for k in kept if k["is"] == c["name"]]
        found[c["name"]] = bool(seen)
        if seen and seen[0]["kind"] != c["kind"]:
            noted.append(f"{c['name']} was taken for a {seen[0]['kind']}")
    extras = [k for k in kept if not k["is"]]
    return {"cast_found": found, "extras": [{k: x[k] for k in ("kind", "score", "box")} for x in extras],
            "noted": noted, "ok": all(found.values()) and not extras,
            "detections": [{k: x[k] for k in ("kind", "score", "is", "inside_cast")} for x in kept]}


# ── the stand-in ─────────────────────────────────────────────────────────

def png_grey(w: int, h: int, boxes: list) -> bytes:
    """An 8-bit grey PNG, black, white inside each box."""
    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)
    rows = bytearray()
    for y in range(h):
        row = bytearray(w)
        for x0, y0, x1, y1 in boxes:
            if y0 <= y < y1:
                row[x0:x1] = b"\xff" * (x1 - x0)
        rows += b"\x00" + row
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b""))


def box_inside(a: dict, b: dict) -> float:
    (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = a["box"], b["box"]
    meet = max(0, min(ax1, bx1) - max(ax0, bx0)) * max(0, min(ay1, by1) - max(ay0, by0))
    smaller = min((ax1 - ax0) * (ay1 - ay0), (bx1 - bx0) * (by1 - by0))
    return meet / smaller if smaller > 0 else 0.0


class Fake:
    """No model. Whatever the picture, the same made-up finds, placed by
    its size: two people, a third seen twice over one of them, a dog, a
    cat the detector calls a dog, and a small person at the edge (a
    figurine, say). Enough for the choosing to be tested."""
    name = "fake"

    def __init__(self, a):
        self.delay = a.fake_delay
        self.loaded = {"model": "fake", "device": "cpu", "backend": "fake"}

    def load(self) -> None:
        pass

    def finds(self, w: int, h: int) -> list:
        def box(x0, y0, x1, y1):
            return [int(x0 * w), int(y0 * h), max(int(x0 * w) + 1, int(x1 * w)), max(int(y0 * h) + 1, int(y1 * h))]
        return [{"kind": "person", "score": 0.99, "box": box(0.10, 0.15, 0.45, 0.98)},
                {"kind": "person", "score": 0.97, "box": box(0.50, 0.12, 0.85, 0.98)},
                {"kind": "person", "score": 0.71, "box": box(0.20, 0.16, 0.40, 0.60)},
                {"kind": "dog", "score": 0.95, "box": box(0.55, 0.30, 0.75, 0.55)},
                {"kind": "dog", "score": 0.62, "box": box(0.22, 0.30, 0.35, 0.55)},
                {"kind": "person", "score": 0.55, "box": box(0.90, 0.70, 0.97, 0.90)},
                {"kind": "cat", "score": 0.30, "box": box(0.78, 0.60, 0.88, 0.75)}]   # one it is less sure of

    def outline(self, job: dict, boundary) -> dict:
        w, h = job["size"]
        boundary()
        t0 = time.time()
        time.sleep(self.delay)
        picked = cast_of(self.finds(w, h), job["cast"], box_inside)
        t1 = time.time()
        boundary()
        for c in picked["cast"]:
            c["mask"] = png_grey(w, h, [c["box"]])
            c["sam_score"], c["pixels"] = 0.9, (c["box"][2] - c["box"][0]) * (c["box"][3] - c["box"][1])
        return dict(picked, all=png_grey(w, h, [c["box"] for c in picked["cast"]]), overlay=FAKE_JPEG,
                    detect_s=t1 - t0, outline_s=time.time() - t1)

    def count(self, job: dict, boundary) -> dict:
        boundary()
        kept = [{"kind": c["kind"], "score": 0.9, "box": [0, 0, 1, 1], "is": c["name"], "inside_cast": 1.0}
                for _, c in sorted(job["cast"].items())]
        return dict(held_against(kept, job["cast"]), detect_s=0.0)


# ── the real one ─────────────────────────────────────────────────────────

class Real:
    """Mask R-CNN (torchvision, COCO) and SAM 2.1, on the processor, kept
    loaded between jobs. Imported here and not at the top: the stand-in
    runs where none of it is installed."""
    name = "real"

    def __init__(self, a):
        self.a = a
        self.detector = self.sam = None
        self.loaded = {}

    def load(self) -> None:
        if self.detector is not None:
            return
        a = self.a
        for path in (a.sam_weights, a.detector_weights):
            if not path or not os.path.isfile(path):
                raise Refused("the outline models are not here")
        t0 = time.time()
        try:
            import torch
            import torchvision                     # noqa: F401
            import sam2                            # noqa: F401
        except ImportError:
            raise Refused("this Python has no torch, torchvision or SAM 2") from None
        torch.set_num_threads(max(1, a.threads))
        if not hasattr(torch.jit, "script"):
            # SAM 2 compiles its resize-and-normalise with TorchScript, which
            # this PyTorch no longer has. Uncompiled, it is the same two steps.
            torch.jit.script = lambda module, *x, **k: module
        from torchvision.models.detection import maskrcnn_resnet50_fpn_v2
        from sam2.build_sam import build_sam2
        from sam2.sam2_image_predictor import SAM2ImagePredictor
        # No weights by name: those would be fetched from the internet into a
        # cache. The file on this machine, and nothing else.
        detector = maskrcnn_resnet50_fpn_v2(weights=None, weights_backbone=None, box_score_thresh=FLOOR)
        detector.load_state_dict(torch.load(a.detector_weights, map_location="cpu", weights_only=True))
        self.detector = detector.eval()
        self.sam = SAM2ImagePredictor(build_sam2(a.sam_config, os.path.abspath(a.sam_weights), device="cpu"))
        self.loaded = {"model": "maskrcnn_resnet50_fpn_v2+" + os.path.basename(a.sam_weights), "device": "cpu",
                       "backend": "real", "load_s": round(time.time() - t0, 1)}

    @staticmethod
    def open(data: bytes):
        from PIL import Image
        try:
            image = Image.open(io.BytesIO(data))
            image.load()
        except Exception:                          # noqa: BLE001 - its words would be about the picture
            raise Refused("the picture is not a PNG or a JPEG that can be opened") from None
        return image

    def detect(self, image, floor: float) -> list:
        import torch
        from torchvision.transforms.functional import to_tensor
        heads = self.detector.roi_heads            # built to leave out what is under FLOOR
        was = heads.score_thresh
        heads.score_thresh = min(was, floor)
        try:
            with torch.inference_mode():
                got = self.detector([to_tensor(image)])[0]
        finally:
            heads.score_thresh = was
        found = []
        for box, label, score, mask in zip(got["boxes"], got["labels"], got["scores"], got["masks"]):
            kind = COCO.get(int(label))
            if kind and float(score) >= floor:
                found.append({"kind": kind, "score": round(float(score), 3),
                              "box": [round(float(v), 1) for v in box], "coarse": (mask[0] > 0.5).numpy()})
        return found

    # -- outline ------------------------------------------------------------

    @staticmethod
    def spread(mask, n: int, erode: int = 5) -> list:
        """n points well inside a mask and far from each other: the first
        nearest its middle, each next the farthest from those before."""
        import numpy as np
        from PIL import Image, ImageFilter
        inner = mask
        if erode:
            inner = np.asarray(Image.fromarray(mask.astype(np.uint8) * 255).filter(
                ImageFilter.MinFilter(2 * erode + 1))) > 0
            if inner.sum() < n:
                inner = mask
        ys, xs = np.nonzero(inner)
        if not len(xs):
            return []
        pts = np.stack([xs, ys], 1).astype(np.float32)
        if len(pts) > 200_000:                      # the same spread from fewer: it is only five points
            pts = pts[:: len(pts) // 200_000 + 1]
        pick = [int(np.argmin(((pts - pts.mean(0)) ** 2).sum(1)))]
        far = ((pts - pts[pick[0]]) ** 2).sum(1)
        for _ in range(n - 1):
            i = int(np.argmax(far))
            pick.append(i)
            far = np.minimum(far, ((pts - pts[i]) ** 2).sum(1))
        return pts[pick].tolist()

    def predict(self, box, pos=(), neg=(), multi=False):
        import numpy as np
        import torch
        kw = {"box": np.array(box, np.float32)}
        if pos or neg:
            kw["point_coords"] = np.array(list(pos) + list(neg), np.float32)
            kw["point_labels"] = np.array([1] * len(pos) + [0] * len(neg), np.int32)
        with torch.inference_mode():
            masks, scores, _ = self.sam.predict(multimask_output=multi, **kw)
        i = int(np.argmax(scores))
        return masks[i].astype(bool), float(scores[i])

    def outline_one(self, c: dict, animals: list, w: int, h: int, points: list) -> None:
        """SAM 2.1's outline of one subject, put on it as mask and sam_score."""
        box = list(c["box"])
        if points:
            # A person's own points: the box grows to hold them, and each is a
            # "this too", with the middle of the detector's box (as the bench had it).
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            grown = [max(0.0, min(box[0], min(xs) - 12)), max(0.0, min(box[1], min(ys) - 12)),
                     min(w - 1.0, max(box[2], max(xs) + 12)), min(h - 1.0, max(box[3], max(ys) + 12))]
            middle = [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]
            c["mask"], c["sam_score"] = self.predict(grown, points + [middle])
            return
        if c["kind"] == "person":
            c["mask"], c["sam_score"] = self.predict(box)
            return
        # An animal: the box grown, most of all downward; its own points from
        # the detector's rough mask, and the other animals' as "not this".
        x0, y0, x1, y1 = box
        bw, bh = x1 - x0, y1 - y0
        grown = [max(0.0, x0 - 0.25 * bw), max(0.0, y0 - 0.10 * bh), min(w - 1.0, x1 + 0.25 * bw),
                 min(h - 1.0, y1 + 0.60 * bh)]
        neg = []
        for g in animals:
            if g is not c:
                neg += self.spread(g["coarse"] & ~c["coarse"], 3, erode=8)
        mask, score = self.predict(grown, self.spread(c["coarse"], 5), neg, multi=True)
        rough = max(1, int(c["coarse"].sum()))
        # What the grown box gives is checked against the detector's own
        # rough mask: about its size and holding most of it, or the
        # detector's box alone is taken after all.
        if not (0.6 * rough <= int(mask.sum()) <= 2.2 * rough and int((mask & c["coarse"]).sum()) >= 0.8 * rough):
            mask, score = self.predict(box)
        c["mask"], c["sam_score"] = mask, score

    def outline(self, job: dict, boundary) -> dict:
        import numpy as np
        from PIL import Image, ImageFilter
        image = self.open(job["picture"]).convert("RGB")
        w, h = image.size
        boundary()
        t0 = time.time()
        found = self.detect(image, LESS_SURE if job["cast"] else FLOOR)

        def inside(a, b):
            small, big = (a["coarse"], b["coarse"]) if a["coarse"].sum() <= b["coarse"].sum() else (b["coarse"], a["coarse"])
            return float((small & big).sum()) / max(1, int(small.sum()))
        picked = cast_of(found, job["cast"], inside)
        t1 = time.time()
        boundary()
        import torch
        with torch.inference_mode():
            self.sam.set_image(np.array(image))
        animals = [c for c in picked["cast"] if c["slot"] in ANIMALS]
        for c in picked["cast"]:
            self.outline_one(c, animals, w, h, job["points"].get(c["name"], []))
        self.sam.reset_predictor()
        # Each pixel is one subject's: an animal is taken out of the person
        # holding it, so the two can be checked and kept apart.
        for c in picked["cast"]:
            if c["slot"] == "person":
                for g in animals:
                    c["mask"] &= ~g["mask"]
        everyone = np.zeros((h, w), bool)
        for c in picked["cast"]:
            everyone |= c["mask"]
            c["pixels"] = int(c["mask"].sum())
        # Closed: a gap a few dots wide between two who touch belongs to them,
        # not to the scene. Real gaps (between legs, between two people) are wider.
        whole = Image.fromarray(everyone.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(11)).filter(
            ImageFilter.MinFilter(11))
        overlay = self.overlay(image, picked["cast"])
        for c in picked["cast"]:
            c["mask"] = self.png(Image.fromarray(c["mask"]))
            c.pop("coarse", None)
        for f in picked["left_out"]:
            f.pop("coarse", None)
        return dict(picked, all=self.png(whole.convert("1")), overlay=overlay, detect_s=t1 - t0,
                    outline_s=time.time() - t1)

    @staticmethod
    def png(image) -> bytes:
        buf = io.BytesIO()
        image.save(buf, "PNG", optimize=True)
        return buf.getvalue()

    @staticmethod
    def overlay(image, cast: list) -> bytes:
        """The outlines tinted on the picture, each with its name, for a person."""
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont
        k = min(1.0, OVERLAY_SIDE / max(image.size))
        size = (max(1, round(image.width * k)), max(1, round(image.height * k)))
        over = image.resize(size, Image.LANCZOS).convert("RGBA")
        for c in cast:
            m = Image.fromarray(c["mask"].astype(np.uint8) * 110).resize(size, Image.NEAREST)
            tint = Image.new("RGBA", size, TINT[c["slot"]] + (0,))
            tint.putalpha(m)
            over = Image.alpha_composite(over, tint)
        d = ImageDraw.Draw(over)
        try:
            font = ImageFont.load_default(size=max(12, round(max(size) / 50)))
        except TypeError:
            font = ImageFont.load_default()
        for c in cast:
            ys, xs = np.nonzero(c["mask"])
            x, y = ((xs.min(), ys.min()) if len(xs) else (c["box"][0], c["box"][1]))
            d.text((x * k + 6, y * k + 6), c["name"], fill=(255, 255, 255, 255), font=font, stroke_width=2,
                   stroke_fill=(0, 0, 0, 255))
        rgb = over.convert("RGB")
        for quality in (85, 70, 50):
            buf = io.BytesIO()
            rgb.save(buf, "JPEG", quality=quality)
            if len(buf.getvalue()) * 4 // 3 < MOST_LINE - 1000:
                break
        return buf.getvalue()

    # -- count --------------------------------------------------------------

    def count(self, job: dict, boundary) -> dict:
        """card.py's count(): each of the cast found where they stand (a
        person as a person, an animal as an animal, which animal only
        noted), and nobody found anywhere else."""
        import numpy as np
        from PIL import Image
        image = self.open(job["picture"]).convert("RGB")
        labels = self.open(job["labels"])
        if labels.mode != "L":
            raise Refused("the labels are an 8-bit grey PNG: each dot the number of who stands there")
        if labels.size != image.size:
            labels = labels.resize(image.size, Image.NEAREST)
        small = image.copy()
        small.thumbnail((COUNT_SIDE, COUNT_SIDE), Image.LANCZOS)
        numbers = np.asarray(labels.resize(small.size, Image.NEAREST))
        where = {c["name"]: numbers == n for n, c in job["cast"].items()}
        union = numbers > 0
        union &= np.isin(numbers, list(job["cast"]))
        boundary()
        t0 = time.time()
        # The cast stand where the photograph's own dots were put back, so
        # one of them it is less sure of is still one of them. Anybody else
        # has to be as sure a find as ever before the card is called wrong.
        found = self.detect(small, LESS_SURE)
        kept = []
        for f in found:                            # surest first, as the detector gives them
            m = f.pop("coarse")
            area = max(1, int(m.sum()))
            fam = family(f["kind"])
            if any(k["family"] == fam and (m & k["mask"]).sum() / area > 0.5 for k in kept):
                continue                           # the same subject, seen twice
            inside = float((m & union).sum()) / area
            if f["score"] < COUNT_FLOOR and inside < 0.5:
                continue                           # too unsure to be called somebody who should not be there
            who = ""
            if inside >= 0.5:
                mine = [c["name"] for c in job["cast"].values() if family(c["kind"]) == fam]
                who = max(mine, key=lambda n: int((m & where[n]).sum())) if mine else ""
            kept.append({"kind": f["kind"], "family": fam, "score": f["score"], "mask": m, "is": who,
                         "inside_cast": round(inside, 2), "box": [round(v) for v in f["box"]]})
        return dict(held_against(kept, job["cast"]), detect_s=time.time() - t0)


# ── the loop ─────────────────────────────────────────────────────────────

def answer_outline(pipe: Pipe, got: dict, size: tuple) -> None:
    entries = []
    for c in got["cast"]:
        e = {"name": c["name"], "kind": c["slot"], "score": c["score"], "sam_score": round(float(c["sam_score"]), 3),
             "box": c["box"], "pixels": c["pixels"]}
        if c["kind"] != c["slot"]:
            e["taken_for"] = c["kind"]
        if c.get("less_sure"):
            e["less_sure"] = True
        entries.append(e)
    head = {"t": "segment", "part": "cast", "size": list(size), "found": got["seen"], "cast": entries,
            "left_out": [{k: f[k] for k in ("kind", "score", "box")} for f in got["left_out"]]}
    if got["short"]:
        head["short"] = got["short"]
    pipe.say(head)
    for c in got["cast"]:
        pipe.say({"t": "segment", "part": "mask", "name": c["name"], "png": base64.b64encode(c["mask"]).decode()})
    pipe.say({"t": "segment", "part": "mask", "name": "all", "png": base64.b64encode(got["all"]).decode()})
    pipe.say({"t": "segment", "part": "overlay", "jpeg": base64.b64encode(got["overlay"]).decode()})


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--backend", choices=("real", "fake"), default="real")
    ap.add_argument("--sam-weights", default="", help="SAM 2.1's checkpoint (sam2.1_hiera_large.pt)")
    ap.add_argument("--sam-config", default="configs/sam2.1/sam2.1_hiera_l.yaml", help="its configuration, by "
                                                                                      "the name SAM 2 knows it by")
    ap.add_argument("--detector-weights", default="", help="Mask R-CNN's weights (maskrcnn_resnet50_fpn_v2_coco-*.pth)")
    ap.add_argument("--threads", type=int, default=4, help="the processor's threads it may use")
    ap.add_argument("--fake-delay", type=float, default=0.0)
    a = ap.parse_args()

    pipe = Pipe()
    backend = Fake(a) if a.backend == "fake" else Real(a)

    def over(*_):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, over)
    try:
        serve(pipe, backend)
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_DFL)   # ended: a late one ends it the plain way


def serve(pipe: Pipe, backend) -> None:
    pipe.say({"t": "hello", "engine": "outline", "kinds": list(KINDS), "backend": backend.name})
    while True:
        msg = pipe.hear()
        if msg is None or msg.get("op") == "quit":
            return
        if msg.get("op") != "job":
            continue
        try:
            data = pipe.take(int(msg.get("bytes") or 0))
        except (EOFError, ValueError):
            return
        kind = str(msg.get("kind") or "")
        t0, begun = time.time(), False
        try:
            if kind not in KINDS:
                raise Refused(f"this engine does not {kind or 'do that'}")
            job = asked_outline(data) if kind == "outline" else asked_count(data)
            pipe.boundary()
            pipe.say({"t": "loading"})
            begun = True
            t1 = time.time()
            backend.load()
            pipe.say({"t": "loaded", **backend.loaded})
            load_s = time.time() - t1
            if kind == "outline":
                got = backend.outline(job, pipe.boundary)
                answer_outline(pipe, got, job["size"])
                pipe.say({"t": "done", "took_s": round(time.time() - t0, 2), "load_s": round(load_s, 2),
                          "detect_s": round(got["detect_s"], 2), "outline_s": round(got["outline_s"], 2),
                          "subjects": len(got["cast"]), "size": "%dx%d" % job["size"],
                          **{k: backend.loaded[k] for k in ("model", "device", "backend") if k in backend.loaded}})
                log(f"outline: {job['size'][0]}x{job['size'][1]}, detect {got['detect_s']:.1f} s, "
                    f"outline {got['outline_s']:.1f} s, in {time.time() - t0:.1f} s")
            else:
                got = backend.count(job, pipe.boundary)
                pipe.say({"t": "segment", "part": "count",
                          **{k: got[k] for k in ("cast_found", "extras", "noted", "ok", "detections")}})
                pipe.say({"t": "done", "took_s": round(time.time() - t0, 2), "load_s": round(load_s, 2),
                          "detect_s": round(got["detect_s"], 2), "size": "%dx%d" % job["size"],
                          **{k: backend.loaded[k] for k in ("model", "device", "backend") if k in backend.loaded}})
                log(f"count: {job['size'][0]}x{job['size'][1]}, detect {got['detect_s']:.1f} s, "
                    f"in {time.time() - t0:.1f} s")
        except Stop:
            try:
                pipe.say({"t": "stopped"})
            except OSError:
                return
            log(f"{kind}: " + (f"stopped after {time.time() - t0:.1f} s" if begun else "stopped before it began"))
        except Refused as e:
            pipe.say({"t": "failed", "why": str(e)[:200]})
            log(f"{kind}: not done ({e})")
        except Failed as e:
            pipe.say({"t": "failed", "why": str(e)[:200], "retry": True})
            log(f"{kind}: failed ({e})")
        except MemoryError:
            pipe.say({"t": "failed", "why": "MemoryError", "retry": True})
            log(f"{kind}: failed (MemoryError)")
        except Exception as e:                     # noqa: BLE001 - said, and the next job is still taken
            # Only what kind of error: its own words may be about the picture.
            pipe.say({"t": "failed", "why": type(e).__name__, "retry": True})
            log(f"{kind}: failed ({type(e).__name__})")
        finally:
            data = job = got = None                # noqa: F841 - nothing of a picture kept past its job


if __name__ == "__main__":
    main()
