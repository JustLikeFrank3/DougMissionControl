#!/usr/bin/env python3
"""The outline engine (engines/outline.py) with no model.

The engine with its stand-in backend, as the worker holds it: what it takes,
what it refuses, the shape of every line it answers with, how it chooses a
cast from what the detector finds (second sightings, an animal taken for
another, too few, too many), that it stops at a boundary when told, and
that nothing of a picture reaches its journal. Then the worker, offering it.

If a Python with torch, torchvision and SAM 2 is named (OUTLINE_TEST_PYTHON,
with OUTLINE_TEST_SAM, OUTLINE_TEST_DETECTOR and OUTLINE_TEST_PICTURE), the
real backend is run once on that picture too: counts and shapes only.
Otherwise that part is skipped without a word.

Standard library only, like the stand-in."""
import base64
import importlib.util
import json
import os
import pathlib
import struct
import subprocess
import sys
import tempfile
import time
import zlib

here = pathlib.Path(__file__).resolve().parent
scratch = tempfile.mkdtemp()
sys.path.insert(0, str(here))
from douglas_engine import Engine                  # noqa: E402

fails = []
MOST_LINE = 2_250_000
SECRET = b"a-word-only-inside-the-picture"


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f" want {want!r}"))
    if not ok:
        fails.append(label)


def chunk(tag: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)


def png(w: int, h: int, colour: int = 2, fill: bytes = b"\x50\x60\x70", text: bytes = b"") -> bytes:
    """A flat PNG: colour type 2 (RGB) or 0 (grey, with fill one byte)."""
    row = b"\x00" + fill * w
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, colour, 0, 0, 0))
            + (chunk(b"tEXt", b"Comment\x00" + text) if text else b"")
            + chunk(b"IDAT", zlib.compress(row * h, 1)) + chunk(b"IEND", b""))


def png_size(data: bytes):
    return struct.unpack(">II", data[16:24]) if data.startswith(b"\x89PNG\r\n\x1a\n") else None


def png_kind(data: bytes):
    """(bit depth, colour type)."""
    return (data[24], data[25]) if data.startswith(b"\x89PNG\r\n\x1a\n") else None


def jpeg_head(w: int, h: int) -> bytes:
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 17, 8, h, w, 3) + b"\x01\x22\x00\x02\x11\x01\x03\x11\x01"
    return b"\xff\xd8" + app0 + sof + b"\xff\xda" + b"\x00" * 64 + b"\xff\xd9"


def outlining(picture: bytes, **more) -> bytes:
    return json.dumps({"image": len(picture), **more}).encode() + b"\n" + picture


def counting(picture: bytes, labels: bytes, cast: dict, **more) -> bytes:
    return json.dumps({"image": len(picture), "labels": len(labels), "cast": cast, **more}).encode() + b"\n" \
        + picture + labels


LOG = []
JOURNAL = os.path.join(scratch, "journal.txt")


def engine(*args, python=sys.executable):
    argv = ["/bin/sh", "-c", 'exec "$0" "$@" 2>>"$JOURNAL"', python, "-I", str(here / "engines" / "outline.py"), *args]
    return Engine("outline", argv, kinds=("outline", "count"), env=dict(os.environ, JOURNAL=JOURNAL), log=LOG.append,
                  stall_s=600, load_s=900)


def run(e, kind, body, permit=lambda: True):
    lines = []
    last = e.run("j", kind, {}, body, permit, lines.append)
    return last, lines


def parts(lines):
    return [(ln.get("part"), ln.get("name")) for ln in lines if ln.get("t") == "segment"]


# ── what it says it is ───────────────────────────────────────────────────
print("the engine, with no model")
p = subprocess.Popen([sys.executable, "-I", str(here / "engines" / "outline.py"), "--backend", "fake"],
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
hello = json.loads(p.stdout.readline())
p.stdin.close()
p.wait(timeout=10)
check("it says hello: what it is and what it does", hello,
      {"t": "hello", "engine": "outline", "kinds": ["outline", "count"], "backend": "fake"})

e = engine("--backend", "fake")
PIC = png(640, 480, text=SECRET)
last, lines = run(e, "outline", outlining(PIC))
check("an outline is done", last["t"], "done")
check("its lines: the cast, a mask each, all of them, the picture to look at", parts(lines),
      [("cast", None), ("mask", "person-1"), ("mask", "dog-1"), ("mask", "person-2"), ("mask", "dog-2"),
       ("mask", "person-3"), ("mask", "all"), ("overlay", None)])
head = lines[0]
check("with no cast: everyone found, a second sighting of one person taken out",
      (head["size"], head["found"], [c["name"] for c in head["cast"]], head["left_out"], "short" in head),
      ([640, 480], {"person": 3, "dog": 2, "cat": 0}, ["person-1", "dog-1", "person-2", "dog-2", "person-3"], [], False))
check("each of the cast says who, what, how sure, where, how much",
      sorted(head["cast"][0]), ["box", "kind", "name", "pixels", "sam_score", "score"])
masks = {ln["name"]: base64.b64decode(ln["png"]) for ln in lines if ln.get("part") == "mask"}
check("each mask is a grey PNG the picture's own size",
      {n: (png_size(m), png_kind(m)) for n, m in masks.items()},
      {n: ((640, 480), (8, 0)) for n in masks})
over = base64.b64decode(next(ln for ln in lines if ln.get("part") == "overlay")["jpeg"])
check("the picture to look at is a JPEG", over[:3], b"\xff\xd8\xff")
check("done says how long each part took, and how many", (sorted(k for k in last if k.endswith("_s")), last["subjects"],
                                                            last["size"], last["backend"]),
      (["detect_s", "load_s", "outline_s", "took_s", "work_s"], 5, "640x480", "fake"))
check("every line is short enough for the reader", all(len(json.dumps(ln)) + 1 < MOST_LINE for ln in lines + [last]), True)

print("a cast")
last, lines = run(e, "outline", outlining(PIC, cast={"person": 2, "dog": 1, "cat": 1}))
head = lines[0]
check("the surest of each, named by kind where there is one, people left to right",
      [(c["name"], c["kind"], c["score"]) for c in head["cast"]],
      [("person-1", "person", 0.99), ("cat", "cat", 0.62), ("person-2", "person", 0.97), ("dog", "dog", 0.95)])
check("an animal over the dogs wanted is the cat still wanted, and says what it was taken for",
      [c.get("taken_for") for c in head["cast"]], [None, "dog", None, None])
check("the rest are left out, and said", [(f["kind"], f["score"], len(f["box"])) for f in head["left_out"]],
      [("person", 0.55, 4)])
check("found is what was found, not what was wanted", head["found"], {"person": 3, "dog": 2, "cat": 0})
check("a mask by each name, and all", [n for _, n in parts(lines)[1:-1]], ["person-1", "cat", "person-2", "dog", "all"])
check("what it was less sure of is not among them while nobody is short, nor among the left out",
      [c for c in head["cast"] + head["left_out"] if c["score"] < 0.5], [])
last, lines = run(e, "outline", outlining(PIC))
check("nor when nobody has said who is there", [c["score"] for c in lines[0]["cast"] if c["score"] < 0.5], [])
last, lines = run(e, "outline", outlining(PIC, cast={"person": 2, "dog": 1, "cat": 2}))
check("one more said to be there than it was sure of: looked for again, and the one it was less sure of taken",
      (last["t"], lines[0].get("short"), [(c["name"], c["score"], c.get("less_sure")) for c in lines[0]["cast"]]),
      ("done", None, [("person-1", 0.99, None), ("cat-1", 0.62, None), ("person-2", 0.97, None),
                      ("dog", 0.95, None), ("cat-2", 0.3, True)]))
last, lines = run(e, "outline", outlining(PIC, cast={"person": 2, "dog": 1, "cat": 3}))
check("fewer found than wanted, even so, is said, not failed", (last["t"], lines[0].get("short"),
                                                                [c["name"] for c in lines[0]["cast"]]),
      ("done", {"cat": 1}, ["person-1", "cat-1", "person-2", "dog", "cat-2"]))
last, lines = run(e, "outline", outlining(PIC, cast={"person": 4, "dog": 2, "cat": 0}))
check("a person short brings in no animal it was unsure of", (lines[0].get("short"),
                                                              [c["score"] for c in lines[0]["cast"] if c["score"] < 0.5]),
      ({"person": 1}, []))
last, lines = run(e, "outline", outlining(PIC, cast={"person": 1}))
check("a cast of one person", ([c["name"] for c in lines[0]["cast"]], [f["kind"] for f in lines[0]["left_out"]]),
      (["person"], ["person", "dog", "dog", "person"]))
last, lines = run(e, "outline", outlining(PIC, cast={"person": 4, "dog": 0, "cat": 0}))
check("more people wanted than there are", (lines[0].get("short"), len(lines[0]["cast"])), ({"person": 1}, 3))
last, lines = run(e, "outline", outlining(PIC, cast={"person": 2, "dog": 1, "cat": 1}, points={"cat": [[300, 200], [310.5, 400]]}))
check("a person's own points are taken", (last["t"], len(lines[0]["cast"])), ("done", 4))
last, lines = run(e, "outline", outlining(jpeg_head(1024, 768)))
check("a JPEG is taken", (last["t"], lines[0]["size"], png_size(base64.b64decode(lines[1]["png"]))),
      ("done", [1024, 768], (1024, 768)))
last, lines = run(e, "outline", outlining(png(4096, 300)))
check("a picture as long as may be", (last["t"], lines[0]["size"]), ("done", [4096, 300]))

print("what it will not take")
for label, kind, body, want in (
        ("an input that is not a line of JSON", "outline", b"a picture\n" + PIC,
         "the input is not a line of JSON and then a picture"),
        ("a line of JSON that is a list", "outline", b"[1]\n" + PIC, "the input is not a line of JSON and then a picture"),
        ("no picture", "outline", outlining(b""), "the picture is not the length the input says"),
        ("a picture shorter than it says", "outline", outlining(PIC)[:-4], "the picture is not the length the input says"),
        ("a picture longer than it says", "outline", outlining(PIC) + b"more", "the picture is not the length the input says"),
        ("a length that is not a number", "outline", b'{"image": "lots"}\n' + PIC, "the picture is not the length the input says"),
        ("not a picture", "outline", outlining(b"MZ\x90\x00 a program"), "the picture is not a PNG or a JPEG that can be opened"),
        ("a GIF", "outline", outlining(b"GIF89a" + b"\x00" * 40), "the picture is not a PNG or a JPEG that can be opened"),
        ("a JPEG with no size in it", "outline", outlining(b"\xff\xd8\xff\xda" + b"\x00" * 40),
         "the picture is not a PNG or a JPEG that can be opened"),
        ("a picture too large", "outline", outlining(png(4097, 16)), "the picture is larger than 4096 dots on its long side"),
        ("a JPEG too large", "outline", outlining(jpeg_head(300, 5000)), "the picture is larger than 4096 dots on its long side"),
        ("a kind it does not do", "upscale", outlining(PIC), "this engine does not upscale")):
    last, lines = run(e, kind, body)
    check(label, (last["t"], last.get("why"), bool(last.get("retry")), lines), ("failed", want, False, []))
CAST_WHY = "a cast is how many of person, dog and cat: 0 to 20 each, and someone"
for cast in ({"person": -1}, {"person": True}, {"person": "2"}, {"horse": 1}, {}, {"person": 0}, {"person": 21}, [2, 1],
             "everyone"):
    last, _ = run(e, "outline", outlining(PIC, cast=cast))
    check(f"a cast of {cast!r}", (last["t"], last.get("why")), ("failed", CAST_WHY))
POINTS_WHY = "points are by name, 1 to 20 of them, each [x, y] inside the picture"
for points in ({"cat": [[700, 10]]}, {"cat": [[-1, 10]]}, {"cat": []}, {"cat": [[1, 2, 3]]}, {"cat": [["1", 2]]},
               {"cat": [[True, 2]]}, {"Cat!": [[1, 2]]}, {"cat": [[1, 1]] * 21}, {"cat": "here"}):
    last, _ = run(e, "outline", outlining(PIC, points=points))
    check(f"points of {json.dumps(points)[:40]}", (last["t"], last.get("why")), ("failed", POINTS_WHY))
last, _ = run(e, "outline", outlining(PIC, points=[[1, 2]]))
check("points not by name", (last["t"], last.get("why")), ("failed", 'points are by name: {"cat": [[x, y], ..]}'))

print("counting")
LABELS = png(640, 480, colour=0, fill=b"\x00")
CAST = {"1": {"name": "person-1", "kind": "person"}, "2": {"name": "cat", "kind": "cat"}}
last, lines = run(e, "count", counting(PIC, LABELS, CAST))
check("a count is one line and then done", (last["t"], parts(lines)), ("done", [("count", None)]))
got = lines[0]
check("it says who was found, what else, what was noted, whether it is right, and what was seen",
      sorted(k for k in got if k != "t"), ["cast_found", "detections", "extras", "noted", "ok", "part"])
check("by the cast's own names", (got["cast_found"], got["ok"], got["extras"], got["noted"]),
      ({"person-1": True, "cat": True}, True, [], []))
check("each detection says what, how sure, whose place, how far inside",
      [sorted(d) for d in got["detections"]], [["inside_cast", "is", "kind", "score"]] * 2)
check("done says how long", (sorted(k for k in last if k.endswith("_s")), last["size"]),
      (["detect_s", "load_s", "took_s", "work_s"], "640x480"))
last, lines = run(e, "count", counting(PIC, png(320, 240, colour=0, fill=b"\x00"), CAST))
check("labels of another size are taken (and stretched to the picture)", last["t"], "done")
LABEL_WHY = "the labels are an 8-bit grey PNG: each dot the number of who stands there"
COUNT_CAST_WHY = 'a cast is who each number in the labels is: {"1": {"name": .., "kind": ..}}'
for label, body, want in (
        ("lengths that do not add up", counting(PIC, LABELS, CAST)[:-3], "the picture and the labels are not the lengths the input says"),
        ("no labels", counting(PIC, b"", CAST), "the picture and the labels are not the lengths the input says"),
        ("labels that are a colour picture", counting(PIC, png(640, 480), CAST), LABEL_WHY),
        ("labels that are a JPEG", counting(PIC, jpeg_head(640, 480), CAST), LABEL_WHY),
        ("labels too large", counting(PIC, png(5000, 2, colour=0, fill=b"\x00"), CAST),
         "the labels is larger than 4096 dots on its long side"),
        ("a picture that is not one", counting(b"not a picture", LABELS, CAST), "the picture is not a PNG or a JPEG that can be opened"),
        ("no cast", counting(PIC, LABELS, {}), COUNT_CAST_WHY),
        ("a cast numbered 0", counting(PIC, LABELS, {"0": {"name": "cat", "kind": "cat"}}), COUNT_CAST_WHY),
        ("a cast numbered past 255", counting(PIC, LABELS, {"256": {"name": "cat", "kind": "cat"}}), COUNT_CAST_WHY),
        ("a cast numbered by a word", counting(PIC, LABELS, {"one": {"name": "cat", "kind": "cat"}}), COUNT_CAST_WHY),
        ("a horse", counting(PIC, LABELS, {"1": {"name": "horse", "kind": "horse"}}), COUNT_CAST_WHY),
        ("a name that is not a name", counting(PIC, LABELS, {"1": {"name": "Cat Stevens", "kind": "cat"}}), COUNT_CAST_WHY),
        ("two of one name", counting(PIC, LABELS, {"1": {"name": "cat", "kind": "cat"}, "2": {"name": "cat", "kind": "dog"}}),
         "each of the cast has a name of their own")):
    last, lines = run(e, "count", body)
    check(label, (last["t"], last.get("why"), lines), ("failed", want, []))

print("stopping")
asked_leave = []


def leave(after):
    """A permit that says yes `after` times and then no."""
    def permit():
        asked_leave.append(time.time())
        return len(asked_leave) <= after
    return permit


last, lines = run(e, "outline", outlining(PIC), permit=lambda: False)
check("told no at the first boundary, it does nothing at all", (last["t"], lines), ("stopped", []))
for n, where in ((1, "after loading"), (2, "after finding"), (3, "never: it finishes")):
    del asked_leave[:]
    last, lines = run(e, "outline", outlining(PIC), permit=leave(n))
    check(f"told yes {n} times and then no: stopped {where}",
          (last["t"], len(asked_leave), [ln["t"] for ln in lines if ln["t"] == "segment"] != []),
          ("done", 3, True) if n == 3 else ("stopped", n + 1, False))
del asked_leave[:]
last, lines = run(e, "count", counting(PIC, LABELS, CAST), permit=leave(1))
check("a count told no before it looks", (last["t"], lines), ("stopped", []))
check("and the engine goes on: the next is done", run(e, "outline", outlining(PIC))[0]["t"], "done")
e.stop()

# ── the worker, offering it ──────────────────────────────────────────────
print("the worker, with outlines")
os.environ.update(GPU_TOKEN="WORK-TOKEN", GPU_MACHINE="test", GPU_CARD="", GPU_STATE=os.path.join(scratch, "state.json"),
                  GPU_ENGINES="outline", GPU_OUTLINE_BACKEND="fake", GPU_OUTLINE_PYTHON=sys.executable,
                  GPU_OUTLINE_THREADS="2")
for k in ("GPU_OUTLINE_SAM", "GPU_OUTLINE_SAM_CONFIG", "GPU_OUTLINE_DETECTOR", "GPU_ENGINE_OUTLINE_IDLE_S",
          "GPU_ENGINE_OUTLINE_KINDS", "GPU_ENGINE_OUTLINE_CMD", "GPU_FACE_URL"):
    os.environ.pop(k, None)
spec = importlib.util.spec_from_file_location("douglas_gpu", here / "douglas-gpu.py")
gpu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gpu)
gpu.log = LOG.append
gpu.Card.read = lambda self: {"present": False}
w = gpu.Worker()
o = w.engines["outline"]
check("the worker offers outlining and counting, by the one engine", {k: v.name for k, v in w.kinds.items()},
      {"outline": "outline", "count": "outline"})
check("not held long once nobody asks", o.idle_s, 180.0)
check("run by the Python named for it, isolated, with what was set and nothing else",
      (o.argv[0], o.argv[1], pathlib.Path(o.argv[2]).name, o.argv[3:]),
      (sys.executable, "-I", "outline.py", ["--backend", "fake", "--threads", "2"]))
os.environ.update(GPU_OUTLINE_SAM="/models/outline/sam.pt", GPU_OUTLINE_DETECTOR="/models/outline/det.pth",
                  GPU_OUTLINE_SAM_CONFIG="configs/sam2.1/sam2.1_hiera_b+.yaml")
w2 = gpu.Worker()
check("told where the weights are", w2.engines["outline"].argv[5:],
      ["--sam-weights", "/models/outline/sam.pt", "--sam-config", "configs/sam2.1/sam2.1_hiera_b+.yaml",
       "--detector-weights", "/models/outline/det.pth", "--threads", "2"])
w2.close()
last, lines = run(o, "outline", outlining(PIC, cast={"person": 2, "dog": 1, "cat": 1}))
check("and the engine the worker holds outlines", (last["t"], len(parts(lines))), ("done", 7))
w.close()

# ── the real one, where there is one ─────────────────────────────────────
PY = os.environ.get("OUTLINE_TEST_PYTHON", "")
REAL = [os.environ.get(k, "") for k in ("OUTLINE_TEST_SAM", "OUTLINE_TEST_DETECTOR", "OUTLINE_TEST_PICTURE")]
if PY and os.path.isfile(PY) and all(REAL) and all(os.path.isfile(x) for x in REAL):
    print("the real one")
    with open(REAL[2], "rb") as f:
        picture = f.read()
    size = list(png_size(picture) or [])
    real = engine("--backend", "real", "--sam-weights", REAL[0], "--detector-weights", REAL[1], python=PY)
    last, lines = run(real, "outline", outlining(picture))
    names = [n for _, n in parts(lines)[1:-1]]
    check("an outline, by the real models", (last["t"], last["backend"], last["subjects"] >= 1), ("done", "real", True))
    check("a mask for each it found, and all", (len(names), names[-1]), (last["subjects"] + 1, "all"))
    if size:
        check("each the picture's own size", {png_size(base64.b64decode(ln["png"])) for ln in lines
                                              if ln.get("part") == "mask"}, {tuple(size)})
    check("every line short enough", all(len(json.dumps(ln)) + 1 < MOST_LINE for ln in lines), True)
    if size:
        found = lines[0]["found"]
        last, lines = run(real, "count", counting(picture, png(size[0], size[1], colour=0, fill=b"\x00"),
                                                  {"1": {"name": "nobody", "kind": "person"}}))
        check("a count with nobody's place marked: whoever is found is an extra",
              (last["t"], lines[0]["cast_found"], lines[0]["ok"], len(lines[0]["extras"]) >= 1), ("done", {"nobody": False},
                                                                                                   False, True))
        check("the count sees people where the outline did", any(x["kind"] == "person" for x in lines[0]["extras"]),
              found["person"] > 0)
    real.stop()

print("at the end")
with open(JOURNAL, encoding="utf-8", errors="replace") as f:
    journal = f.read()
check("the engine said something of each job", journal.count("outline: outline:") >= 10, True)
check("nothing of a picture is in its journal or its holder's",
      [x for x in (SECRET.decode(), base64.b64encode(PIC[40:80]).decode()[:20], "\x89PNG")
       if x in journal or any(x in ln for ln in LOG)], [])
check("and the journal is the engine's own lines", [ln for ln in journal.splitlines() if ln and not ln.startswith("outline: ")]
      if not PY else [], [])

print()
if fails:
    print(f"{len(fails)} FAILED: " + "; ".join(fails))
    sys.exit(1)
print("all passed")
