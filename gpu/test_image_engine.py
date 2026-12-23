#!/usr/bin/env python3
"""The image engine (engines/image.py) with no card and no model.

Three ways. The engine alone with its stand-in backend: what it takes, what
it refuses, what it says (filling too: a picture, its mask and a seed). The engine with the real backend against a
stand-in for stable-diffusion.cpp's sd-server (a small program that answers
the same three requests and writes down what it was asked): that the image
server is started at the first job and not before, is told which model, is
asked the way Douglas's own pipeline asks, and is gone when the engine is,
however the engine ends. And the worker with the engine in it: a picture
through the one door, and a card that is the owner's refusing it.

Standard library only, like the engine itself."""
import base64
import importlib.util
import json
import os
import pathlib
import signal
import socket
import stat
import struct
import sys
import tempfile
import threading
import time
import zlib
from http.server import ThreadingHTTPServer

here = pathlib.Path(__file__).resolve().parent
scratch = tempfile.mkdtemp()
sys.path.insert(0, str(here))
import douglas_engine                              # noqa: E402
from douglas_engine import Engine, EngineDied      # noqa: E402

fails = []
WORDS = ("heron", "estuary", "greenhouse", "tangerine")     # words of prompts: never to be in a journal


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f" want {want!r}"))
    if not ok:
        fails.append(label)


def until(fn, secs=8.0):
    end = time.time() + secs
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.02)
    return False


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    try:                                           # a zombie is gone, as far as the card is concerned
        with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return True


def asking(prompt, picture=b""):
    return json.dumps({"prompt": prompt, "image": len(picture)}).encode() + b"\n" + picture


def png_size(data: bytes):
    return struct.unpack(">II", data[16:24]) if data.startswith(b"\x89PNG\r\n\x1a\n") else None


def pixel(data: bytes) -> bytes:
    """The colour of a flat PNG as the stand-in makes them."""
    at = data.index(b"IDAT") + 4
    n = struct.unpack(">I", data[at - 8:at - 4])[0]
    return zlib.decompress(data[at:at + n])[1:4]


def png(w: int, h: int, rgb: bytes = b"\x10\x20\x30") -> bytes:
    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\x00" + rgb * w) * h, 1)) + chunk(b"IEND", b""))


def jpeg_head(w: int, h: int) -> bytes:
    """The start of a JPEG, as far as its size: what the engine reads."""
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 17, 8, h, w, 3) + b"\x01\x22\x00\x02\x11\x01\x03\x11\x01"
    return b"\xff\xd8" + app0 + sof + b"\xff\xda" + b"\x00" * 64 + b"\xff\xd9"


def filling(prompt, picture, mask, extra=None):
    said = {"prompt": prompt, "image": len(picture), "mask": len(mask), **(extra or {})}
    return json.dumps(said).encode() + b"\n" + picture + mask


LOG = []                                           # what the holder of an engine logs
JOURNAL = os.path.join(scratch, "journal.txt")     # what the engines themselves say (their stderr)
PHOTO = b"\xff\xd8\xff\xe0" + b"a photograph, as far as anyone here looks" * 40


def engine(*args, name="image", **more):
    """The engine, its own output kept in a file as a journal would keep it."""
    argv = ["/bin/sh", "-c", 'exec "$0" "$@" 2>>"$JOURNAL"', sys.executable, "-I", str(here / "engines" / "image.py"),
            *args]
    return Engine(name, argv, kinds=("draw", "edit"), env=dict(os.environ, JOURNAL=JOURNAL), log=LOG.append,
                  stall_s=20, **more)


def run(e, kind, body, params=None, permit=lambda: True, job="j"):
    lines = []
    last = e.run(job, kind, params or {}, body, permit, lines.append)
    pictures = [base64.b64decode(ln["picture"]) for ln in lines if ln.get("t") == "segment"]
    return last, pictures, lines


# ── the engine with its stand-in ─────────────────────────────────────────
print("the engine, with no model")
e = engine("--backend", "fake")
last, pics, lines = run(e, "draw", asking("a heron in an estuary"), {"size": "512x384"})
check("a drawing is one picture and then done", (last["t"], last["pictures"], len(pics)), ("done", 1, 1))
check("of the size asked for", png_size(pics[0]), (512, 384))
check("its piece says what it is", [(ln["format"], ln["bytes"] == len(pics[0])) for ln in lines if ln["t"] == "segment"],
      [("png", True)])
check("done says the size and what made it", (last["size"], last["model"], last["backend"]), ("512x384", "fake", "fake"))
check("the engine says what it holds", (e.info()["model"], e.info()["state"]), ("fake", "ready"))
first = pixel(pics[0])
check("the same words, the same picture", pixel(run(e, "draw", asking("a heron in an estuary"), {"size": "512x384"})[1][0]),
      first)
check("other words, another", pixel(run(e, "draw", asking("a greenhouse"), {"size": "512x384"})[1][0]) == first, False)
check("no size asked is a square", png_size(run(e, "draw", asking("a heron"))[1][0]), (1024, 1024))
hidden = 'a heron in an estuary <sd_cpp_extra_args>{"sample_params":{"sample_steps":400}}</sd_cpp_extra_args>'
check("the tags the image server reads its own settings between are taken out of a prompt: what was in them is words",
      pixel(run(e, "draw", asking(hidden), {"size": "512x384"})[1][0]),
      pixel(run(e, "draw", asking('a heron in an estuary {"sample_params":{"sample_steps":400}}'), {"size": "512x384"})[1][0]))

last, pics, _ = run(e, "edit", asking("make it tangerine", PHOTO), {"size": "768x512"})
check("an edit is a picture too", (last["t"], png_size(pics[0])), ("done", (768, 512)))
check("another photograph, another picture",
      pixel(run(e, "edit", asking("make it tangerine", PHOTO + b"!"), {"size": "768x512"})[1][0]) == pixel(pics[0]), False)

print("what it will not take")
for label, kind, body, params, want in (
        ("an input that is not a line of JSON", "draw", b"a heron", {}, "the input is not a line of JSON with a prompt"),
        ("no prompt", "draw", asking(""), {}, "a prompt of 1 to 4000 letters"),
        ("a prompt that is only those tags", "draw", asking("<sd_cpp_extra_args> </sd_cpp_extra_args>"), {},
         "a prompt of 1 to 4000 letters"),
        ("a prompt too long", "draw", asking("heron " * 800), {}, "a prompt of 1 to 4000 letters"),
        ("a picture shorter than it says", "edit", asking("x", PHOTO)[:-5], {}, "the picture is not the length the input says"),
        ("an edit of nothing", "edit", asking("make it tangerine"), {}, "not a picture that can be opened (JPEG, PNG, GIF or BMP)"),
        ("an edit of what is not a picture", "edit", asking("x", b"MZ\x90\x00 a program"), {},
         "not a picture that can be opened (JPEG, PNG, GIF or BMP)"),
        ("a drawing given a picture", "draw", asking("x", PHOTO), {}, "a drawing is made from words alone"),
        ("a kind it does not do", "upscale", asking("x"), {}, "this engine does not upscale")):
    last, pics, _ = run(e, kind, body, params)
    check(label, (last["t"], last.get("why"), bool(last.get("retry")), pics), ("failed", want, False, []))
for size in ("1024", "1000x1000", "128x1024", "4096x4096", "2048x1024", "0x0", "1024x1024; rm"):
    last, pics, _ = run(e, "draw", asking("a heron"), {"size": size})
    check(f"a size of {size}", (last["t"], last.get("why", "")[:22], pics), ("failed", "a size like 1024x1024:", []))
check("and after all that it still draws", run(e, "draw", asking("a heron"), {"size": "256x256"})[0]["t"], "done")

print("filling, with no model")
FILL = ("--fill", "flux1-fill diffusion_models/flux1-fill-dev-Q8_0.gguf")
PIC, MASK = png(512, 384, b"\x50\x60\x70"), png(512, 384, b"\xff\xff\xff")
last, _, _ = run(e, "fill", filling("a heron", PIC, MASK), {"size": "512x384"})
check("an engine not told of a model to fill with does not fill", (last["t"], last["why"]),
      ("failed", "this engine does not fill"))
fe = engine("--backend", "fake", *FILL)
last, pics, lines = run(fe, "fill", filling("a heron in an estuary", PIC, MASK), {"size": "512x384", "seed": 7})
check("told of one, it fills: one picture and then done", (last["t"], len(pics), png_size(pics[0])), ("done", 1, (512, 384)))
check("done says the seed and the guidance", (last["seed"], last["guidance"], last["steps"], last["size"]),
      (7, 30.0, 0, "512x384"))
first = pixel(pics[0])
check("the same picture, mask, words and seed: the same picture",
      pixel(run(fe, "fill", filling("a heron in an estuary", PIC, MASK), {"size": "512x384", "seed": 7})[1][0]), first)
for label, body, params in (
        ("another seed", filling("a heron in an estuary", PIC, MASK), {"size": "512x384", "seed": 8}),
        ("another mask", filling("a heron in an estuary", PIC, png(512, 384, b"\x00\x00\x00")), {"size": "512x384", "seed": 7}),
        ("another picture", filling("a heron in an estuary", png(512, 384), MASK), {"size": "512x384", "seed": 7}),
        ("other words", filling("a greenhouse", PIC, MASK), {"size": "512x384", "seed": 7})):
    check(f"{label}, another picture", pixel(run(fe, "fill", body, params)[1][0]) == first, False)
last, _, _ = run(fe, "fill", filling("a heron", PIC, MASK), {"size": "512x384"})
check("no seed asked: one is picked, and said", (last["t"], isinstance(last["seed"], int) and 0 <= last["seed"] < 2 ** 31),
      ("done", True))
last, pics, _ = run(fe, "fill", filling("a heron", jpeg_head(512, 384), jpeg_head(512, 384)), {"size": "512x384", "seed": 0})
check("a JPEG picture and mask are taken, and a seed of 0", (last["t"], last["seed"]), ("done", 0))
check("the engine still draws and edits", (run(fe, "draw", asking("a heron"), {"size": "256x256"})[0]["t"],
                                            run(fe, "edit", asking("make it tangerine", PHOTO))[0]["t"]), ("done", "done"))
GIF = b"GIF89a" + struct.pack("<HH", 512, 384) + b"\x00" * 40
for label, body, params, want in (
        ("no mask", asking("a heron", PIC), {"size": "512x384"},
         "a fill needs a mask: white where it is to be painted, black where it is kept"),
        ("a mask of nothing", filling("a heron", PIC, b""), {"size": "512x384"},
         "a fill needs a mask: white where it is to be painted, black where it is kept"),
        ("a mask that is not a number", filling("a heron", PIC, MASK, {"mask": "lots"}), {"size": "512x384"},
         "a fill needs a mask: white where it is to be painted, black where it is kept"),
        ("lengths that do not add up", filling("a heron", PIC, MASK)[:-3], {"size": "512x384"},
         "the picture and the mask are not the lengths the input says"),
        ("a picture longer than it says", filling("a heron", PIC, MASK, {"image": len(PIC) + 4}), {"size": "512x384"},
         "the picture and the mask are not the lengths the input says"),
        ("a picture that is a GIF", filling("a heron", GIF, MASK), {"size": "512x384"},
         "a fill takes a picture and a mask, each a PNG or a JPEG"),
        ("a mask that is not a picture", filling("a heron", PIC, b"MZ\x90\x00 a program"), {"size": "512x384"},
         "a fill takes a picture and a mask, each a PNG or a JPEG"),
        ("a picture of another size", filling("a heron", png(512, 400), MASK), {"size": "512x384"},
         "the picture is not 512x384, the size asked for"),
        ("a mask of another size", filling("a heron", PIC, png(384, 512)), {"size": "512x384"},
         "the mask is not 512x384, the size asked for"),
        ("a JPEG of another size", filling("a heron", PIC, jpeg_head(512, 368)), {"size": "512x384"},
         "the mask is not 512x384, the size asked for"),
        ("a JPEG with no size in it", filling("a heron", PIC, b"\xff\xd8\xff\xda" + b"\x00" * 40), {"size": "512x384"},
         "the mask is not 512x384, the size asked for"),
        ("no size asked: the square, which this is not", filling("a heron", PIC, MASK), {},
         "the picture is not 1024x1024, the size asked for"),
        ("a size that is no size", filling("a heron", PIC, MASK), {"size": "500x384"}, None)):
    last, pics, _ = run(fe, "fill", body, params)
    check(label, (last["t"], last.get("why") if want else last.get("why", "")[:22], bool(last.get("retry")), pics),
          ("failed", want or "a size like 1024x1024:", False, []))
for seed in (-1, 2 ** 31, True, "5", 1.5, [1]):
    last, pics, _ = run(fe, "fill", filling("a heron", PIC, MASK), {"size": "512x384", "seed": seed})
    check(f"a seed of {seed!r}", (last["t"], last.get("why"), pics),
          ("failed", "a seed is a whole number from 0 to 2147483647", []))
check("the biggest seed there is", run(fe, "fill", filling("a heron", PIC, MASK), {"size": "512x384", "seed": 2 ** 31 - 1})[0]
      ["seed"], 2 ** 31 - 1)
fe.stop()

print("stopping, failing, dying")
last, pics, _ = run(e, "draw", asking("a heron"), permit=lambda: False)
check("told no before it begins, it makes nothing", (last["t"], pics), ("stopped", []))
last, pics, _ = run(e, "draw", asking("a heron"), {"fake_fail": True})
check("a failure of the moment is said, and may be tried again", (last["t"], last["retry"], pics), ("failed", True, []))
t0 = time.time()
last, _, lines = run(Engine("image", e.argv + ["--fake-delay", "0.0"], kinds=("draw",), env=e.env, log=LOG.append),
                     "draw", asking("a heron"), {"fake_delay": 0.3})
check("a picture that takes a while still comes", (last["t"], time.time() - t0 >= 0.3), ("done", True))
asked_leave = []


def leave(after):
    """A permit that says yes `after` times and then no."""
    def permit():
        asked_leave.append(time.time())
        return len(asked_leave) <= after
    return permit


quick = engine("--backend", "fake", "--ask-s", "0.1")
del asked_leave[:]
last, pics, _ = run(quick, "draw", asking("a heron"), {"fake_delay": 0.6}, permit=leave(99))
check("while a picture is made it asks, again and again, whether to go on",
      (last["t"], len(pics), len(asked_leave) >= 4), ("done", 1, True))
del asked_leave[:]
t0 = time.time()
last, pics, _ = run(quick, "draw", asking("a heron"), {"fake_delay": 30}, permit=leave(2))
check("told no with a picture half made, it drops it there and then",
      (last["t"], pics, time.time() - t0 < 3), ("stopped", [], True))
check("and is still an engine: the next picture is made", run(quick, "draw", asking("a heron"), {"size": "256x256"})[0]["t"],
      "done")
quick.stop()
try:
    run(e, "draw", asking("a heron"), {"fake_die": True})
    died = False
except EngineDied:
    died = True
check("its process ending is the holder's to know", (died, e.state), (True, "failed"))
e.stop()
only = engine("--backend", "fake", "--edit", "")
last, _, _ = run(only, "edit", asking("make it tangerine", PHOTO))
check("an engine with no editing model does not edit", (last["t"], last["why"]), ("failed", "this engine does not edit"))
check("and still draws", run(only, "draw", asking("a heron"), {"size": "256x256"})[0]["t"], "done")
only.stop()

# ── the engine against a stand-in for the image server ───────────────────
STUB = os.path.join(scratch, "sd-server")
ASKED = os.path.join(scratch, "asked.jsonl")
PIDS = os.path.join(scratch, "pids")
with open(STUB, "w", encoding="utf-8") as f:
    f.write(f"#!{sys.executable}\n" + r'''
"""A stand-in for stable-diffusion.cpp's sd-server: the same three requests,
answered with a flat picture, and written down."""
import base64, json, os, struct, sys, zlib
from http.server import BaseHTTPRequestHandler, HTTPServer

if "--list-devices" in sys.argv:
    print("some library talking")
    print(os.environ.get("STUB_DEVICES", "CUDA0\tA Stand-in Card\nCPU\tA processor"))
    sys.exit(0)
a = dict(zip(sys.argv[1::2], sys.argv[2::2]))
with open(os.environ["STUB_PIDS"], "a") as f:
    f.write(f"{os.getpid()}\n")


def png(w, h):
    def chunk(t, b):
        return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\x00" + b"\x10\x20\x30" * w) * h, 1)) + chunk(b"IEND", b""))


JOBS = {}


def slow_s():
    try:
        return float(open(os.environ["STUB_SLOW"]).read() or 0)
    except (OSError, ValueError):
        return 0.0


class H(BaseHTTPRequestHandler):
    def log_message(self, *x):
        pass

    def answer(self, code, data):
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        """The native route's job, looked at: queued first, then (unless it
        is told to be slow) completed, or failed when told to fail."""
        ident = self.path.rsplit("/", 1)[-1]
        if not self.path.startswith("/sdcpp/v1/jobs/") or ident not in JOBS:
            return self.answer(404, b'{"error":"job not found"}')
        job = JOBS[ident]
        job["looks"] += 1
        mode = os.environ.get("STUB_MODE", "")
        if job["looks"] == 1:
            st = {"id": ident, "status": "queued"}
        elif slow_s() > 0:
            st = {"id": ident, "status": "generating"}
        elif mode == "jobfail":
            st = {"id": ident, "status": "failed", "error": {"message": "could not draw: " + job["prompt"]}}
        else:
            made = png(job["w"], job["h"])
            st = {"id": ident, "status": "completed", "started": 1000, "completed": 2500,
                  "result": {"output_format": "png", "images": [{"index": 0, "b64_json": base64.b64encode(made).decode()}]}}
        with open(os.environ["STUB_POLLS"], "a") as f:
            f.write(st["status"] + "\n")
        self.answer(200, json.dumps(st).encode())

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        kind = self.headers.get("Content-Type", "")
        note = {"path": self.path, "type": kind.split(";")[0], "argv": sys.argv[1:], "cwd_models": a.get("--model-dir")}
        size = "64x64"
        if kind.startswith("application/json"):
            note["json"] = json.loads(body)
            size = note["json"].get("size", size)
        else:
            mark = kind.split("boundary=")[1].encode()
            parts = {}
            for part in body.split(b"--" + mark)[1:-1]:
                head, _, value = part.partition(b"\r\n\r\n")
                name = head.split(b'name="')[1].split(b'"')[0].decode()
                parts[name] = value[:-2]
            note["fields"] = {k: v.decode() for k, v in parts.items() if k != "image[]"}
            note["image"] = len(parts.get("image[]", b""))
            note["image_type"] = [ln.split(b": ")[1].decode() for ln in body.split(b"\r\n") if ln.startswith(b"Content-Type")]
            size = note["fields"].get("size", size)
        with open(os.environ["STUB_ASKED"], "a") as f:
            f.write(json.dumps(note) + "\n")
        mode = os.environ.get("STUB_MODE", "")
        if self.path == "/sdcpp/v1/img_gen" and mode != "error":
            ident = f"job_{len(JOBS) + 1}"
            j = note["json"]
            JOBS[ident] = {"looks": 0, "w": j["width"], "h": j["height"], "prompt": j["prompt"]}
            return self.answer(202, json.dumps({"id": ident, "status": "queued", "poll_url": "/sdcpp/v1/jobs/" + ident}).encode())
        if self.path != "/sdcpp/v1/models/load":
            try:
                import time
                time.sleep(float(open(os.environ["STUB_SLOW"]).read() or 0))
            except (OSError, ValueError):
                pass
        if mode == "error" and self.path != "/sdcpp/v1/models/load":
            data = json.dumps({"error": "could not draw: " + json.dumps(note.get("json") or note.get("fields"))}).encode()
            self.send_response(500)
        elif self.path == "/sdcpp/v1/models/load":
            data = b"{}"
            self.send_response(200)
        else:
            w, h = (int(x) for x in size.split("x"))
            made = b"not a picture at all" if mode == "junk" else png(w, h)
            data = json.dumps({"data": [{"b64_json": base64.b64encode(made).decode()}]}).encode()
            self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


HTTPServer((a["--listen-ip"], int(a["--listen-port"])), H).serve_forever()
''')
os.chmod(STUB, os.stat(STUB).st_mode | stat.S_IXUSR)
MODELS = os.path.join(scratch, "models")
for sub, name in (("diffusion_models", "flux1-krea-dev-Q8_0.gguf"), ("diffusion_models", "flux1-kontext-dev-Q8_0.gguf"),
                  ("diffusion_models", "flux1-fill-dev-Q8_0.gguf"),
                  ("text_encoders", "clip_l.safetensors"), ("text_encoders", "t5xxl-Q8_0.gguf"), ("vae", "ae.safetensors")):
    os.makedirs(os.path.join(MODELS, sub), exist_ok=True)
    open(os.path.join(MODELS, sub, name), "wb").close()
SLOW = os.path.join(scratch, "slow")
POLLS = os.path.join(scratch, "polls")
os.environ.update(STUB_ASKED=ASKED, STUB_PIDS=PIDS, STUB_SLOW=SLOW, STUB_POLLS=POLLS)


def polls():
    try:
        with open(POLLS, encoding="utf-8") as f:
            return f.read().split()
    except OSError:
        return []


def slow(secs):
    with open(SLOW, "w", encoding="utf-8") as f:
        f.write(str(secs))


def asked_of_server():
    try:
        with open(ASKED, encoding="utf-8") as f:
            return [json.loads(ln) for ln in f]
    except OSError:
        return []


def server_pids():
    try:
        with open(PIDS, encoding="utf-8") as f:
            return [int(ln) for ln in f.read().split()]
    except OSError:
        return []


def settings(prompt: str) -> dict:
    return json.loads(prompt.split("<sd_cpp_extra_args>")[1].split("</sd_cpp_extra_args>")[0])


print("the engine, and an image server of its own")
real = engine("--server", STUB, "--model-dir", MODELS, "--draw-steps", "20", "--edit-steps", "8",
              "--server-args", "--offload-to-cpu on")
real.ensure()
check("starting the engine starts no image server", (server_pids(), asked_of_server()), ([], []))
last, pics, lines = run(real, "draw", asking("a heron in an estuary " + hidden.split(" ", 5)[5]), {"size": "1216x832"})
check("a drawing through the image server", (last["t"], png_size(pics[0]), last["steps"]), ("done", (1216, 832), 20))
check("done names the model and the card", (last["model"], last["device"], last["backend"]),
      ("flux1-krea-dev-Q8_0.gguf", "cuda", "sd-server"))
got = asked_of_server()
check("it was told which model first, and its parts", (got[0]["path"], got[0]["json"]), (
    "/sdcpp/v1/models/load", {"recipe": "flux1-dev", "models": {
        "diffusion_model": "diffusion_models/flux1-krea-dev-Q8_0.gguf", "clip_l": "text_encoders/clip_l.safetensors",
        "t5xxl": "text_encoders/t5xxl-Q8_0.gguf", "vae": "vae/ae.safetensors"}}))
check("then asked as Douglas's pipeline asks", (got[1]["path"], {k: v for k, v in got[1]["json"].items() if k != "prompt"}),
      ("/v1/images/generations", {"n": 1, "size": "1216x832", "output_format": "jpeg", "output_compression": 90}))
check("the steps are this machine's, whatever the prompt said",
      (settings(got[1]["json"]["prompt"]), got[1]["json"]["prompt"].count("sd_cpp_extra_args")),
      ({"sample_params": {"sample_steps": 20}}, 2))
check("it listens on this machine only, where it is told the models are, with what was added",
      (got[1]["argv"][0:2], got[1]["argv"][4:6], got[1]["argv"][6:]),
      (["--listen-ip", "127.0.0.1"], ["--model-dir", MODELS], ["--offload-to-cpu", "on"]))
run(real, "draw", asking("a greenhouse"), {"size": "512x512"})
check("the same model again is not loaded again", [g["path"] for g in asked_of_server()].count("/sdcpp/v1/models/load"), 1)

last, pics, _ = run(real, "edit", asking("make it tangerine", PHOTO), {"size": "1024x704"})
got = asked_of_server()
check("an edit through the image server", (last["t"], png_size(pics[0]), last["steps"], last["model"]),
      ("done", (1024, 704), 8, "flux1-kontext-dev-Q8_0.gguf"))
check("the editing model is named before it", (got[-2]["path"], got[-2]["json"]["recipe"],
                                                got[-2]["json"]["models"]["diffusion_model"]),
      ("/sdcpp/v1/models/load", "flux1-kontext", "diffusion_models/flux1-kontext-dev-Q8_0.gguf"))
check("and the photograph goes whole, as what it is", (got[-1]["path"], got[-1]["image"], got[-1]["image_type"],
                                                        got[-1]["fields"]["size"], got[-1]["fields"]["n"]),
      ("/v1/images/edits", len(PHOTO), ["image/jpeg"], "1024x704", "1"))
check("its steps too", settings(got[-1]["fields"]["prompt"]), {"sample_params": {"sample_steps": 8}})
check("one image server did all of it", len(server_pids()), 1)
pid = server_pids()[0]
check("which the engine says it holds", real.info().get("model"), "flux1-kontext-dev-Q8_0.gguf")
real.stop("the test says so")
check("ending the engine ends the image server", until(lambda: not alive(pid)), True)

print("an engine that is killed")
real = engine("--server", STUB, "--model-dir", MODELS)
run(real, "draw", asking("a heron"), {"size": "256x256"})
pid = server_pids()[-1]
check("an image server is up", alive(pid), True)
os.kill(real._proc.pid, signal.SIGKILL)
check("the image server does not outlive it" + ("" if sys.platform == "linux" else " (Linux only)"),
      until(lambda: not alive(pid)) if sys.platform == "linux" else True, True)
real.stop()

print("a picture half made when the card is wanted back")
real = engine("--server", STUB, "--model-dir", MODELS, "--ask-s", "0.1")
run(real, "draw", asking("a heron"), {"size": "256x256"})
pid = server_pids()[-1]
slow(30)
del asked_leave[:]
t0 = time.time()
last, pics, _ = run(real, "draw", asking("a heron in an estuary"), {"size": "256x256"}, permit=leave(3))
check("it is dropped, not finished", (last["t"], pics, time.time() - t0 < 4), ("stopped", [], True))
check("and the image server ended with it: the card has its memory back", until(lambda: not alive(pid), 3), True)
slow(0)
last, pics, _ = run(real, "draw", asking("a greenhouse"), {"size": "256x256"})
check("the next picture has an image server of its own, and its model named to it again",
      (last["t"], len(pics), server_pids()[-1] != pid, asked_of_server()[-2]["path"]),
      ("done", 1, True, "/sdcpp/v1/models/load"))
real.stop()

print("a card that is not there, and an image server that fails")
os.environ["STUB_DEVICES"] = "CPU\tA processor"
real = engine("--server", STUB, "--model-dir", MODELS)
before = len(server_pids())
last, pics, _ = run(real, "draw", asking("a heron"))
check("no card: said, not drawn on the processor, and not to be tried again",
      (last["t"], last["why"], bool(last.get("retry")), len(server_pids()) - before),
      ("failed", "the image server finds no cuda card here", False, 0))
real.stop()
del os.environ["STUB_DEVICES"]
for label, args, want in (
        ("no image server installed", ("--server", os.path.join(scratch, "nothing"), "--model-dir", MODELS),
         "the image server is not installed here"),
        ("no models", ("--server", STUB, "--model-dir", os.path.join(scratch, "nowhere")),
         "the model to draw with is not here"),
        ("a model that is named and not there", ("--server", STUB, "--model-dir", MODELS, "--draw", "flux1-dev x/y.gguf"),
         "the model to draw with is not here")):
    real = engine(*args)
    last, _, _ = run(real, "draw", asking("a heron"))
    check(label, (last["t"], last["why"], bool(last.get("retry"))), ("failed", want, False))
    real.stop()
os.environ["STUB_MODE"] = "error"
real = engine("--server", STUB, "--model-dir", MODELS)
last, pics, _ = run(real, "draw", asking("a heron in an estuary"))
check("an image server that says no: the number, and none of its words",
      (last["t"], last["why"], last["retry"], pics), ("failed", "the image server answered 500", True, []))
real.stop()
os.environ["STUB_MODE"] = "junk"
real = engine("--server", STUB, "--model-dir", MODELS)
last, pics, _ = run(real, "draw", asking("a heron in an estuary"))
check("what is not a picture is not passed on", (last["t"], last["why"], pics), ("failed", "what came back is not a picture", []))
real.stop()
del os.environ["STUB_MODE"]

print("filling, through the image server's own job route")
real = engine("--server", STUB, "--model-dir", MODELS, *FILL, "--ask-s", "0.1")
FPIC, FMASK = png(640, 448, b"\x50\x60\x70"), png(640, 448, b"\xff\xff\xff")
last, pics, lines = run(real, "fill", filling("a heron in an estuary", FPIC, FMASK), {"size": "640x448", "seed": 20261225})
check("a fill through the image server", (last["t"], len(pics), png_size(pics[0])), ("done", 1, (640, 448)))
check("done says what made it, from which seed, in how many steps, how guided",
      (last["model"], last["seed"], last["steps"], last["guidance"], last["backend"]),
      ("flux1-fill-dev-Q8_0.gguf", 20261225, 28, 30.0, "sd-server"))
got = asked_of_server()
check("the filling model is named to it first, with the parts", (got[-2]["path"], got[-2]["json"]), (
    "/sdcpp/v1/models/load", {"recipe": "flux1-fill", "models": {
        "diffusion_model": "diffusion_models/flux1-fill-dev-Q8_0.gguf", "clip_l": "text_encoders/clip_l.safetensors",
        "t5xxl": "text_encoders/t5xxl-Q8_0.gguf", "vae": "vae/ae.safetensors"}}))
fj = got[-1]["json"]
check("then asked on the native route, as the bench asked, for a JPEG",
      (got[-1]["path"], {k: v for k, v in fj.items() if k not in ("init_image", "mask_image", "prompt")}),
      ("/sdcpp/v1/img_gen", {"width": 640, "height": 448, "seed": 20261225, "batch_count": 1,
                             "sample_params": {"sample_steps": 28, "guidance": {"distilled_guidance": 30.0}},
                             "vae_tiling_params": {"enabled": False}, "embed_image_metadata": False,
                             "output_format": "jpeg", "output_compression": 95, "strength": 1.0}))
check("the words as they were, with no settings hidden in them", fj["prompt"], "a heron in an estuary")
check("the picture and the mask arrived whole", (base64.b64decode(fj["init_image"]) == FPIC,
                                                 base64.b64decode(fj["mask_image"]) == FMASK), (True, True))
check("and it was looked at until it was done", (polls()[0], polls()[-1]), ("queued", "completed"))
run(real, "fill", filling("a greenhouse", FPIC, FMASK), {"size": "640x448"})
check("the filling model is not loaded twice", [g["path"] for g in asked_of_server()].count("/sdcpp/v1/models/load"), len(
    [g for g in got if g["path"] == "/sdcpp/v1/models/load"]))
check("a seed picked by the engine is a seed", isinstance(asked_of_server()[-1]["json"]["seed"], int), True)
check("drawing after filling names the drawing model again",
      (run(real, "draw", asking("a heron"), {"size": "256x256"})[0]["t"], asked_of_server()[-2]["path"],
       asked_of_server()[-2]["json"]["recipe"]), ("done", "/sdcpp/v1/models/load", "flux1-dev"))
pid = server_pids()[-1]
slow(30)
del asked_leave[:]
t0 = time.time()
last, pics, _ = run(real, "fill", filling("a heron in an estuary", FPIC, FMASK), {"size": "640x448"}, permit=leave(3))
check("a fill told no half way is dropped", (last["t"], pics, time.time() - t0 < 4), ("stopped", [], True))
check("and the image server ended with it", until(lambda: not alive(pid), 3), True)
slow(0)
check("the next fill has an image server of its own",
      (run(real, "fill", filling("a heron", FPIC, FMASK), {"size": "640x448"})[0]["t"], server_pids()[-1] != pid),
      ("done", True))
real.stop()
os.environ["STUB_MODE"] = "jobfail"
real = engine("--server", STUB, "--model-dir", MODELS, *FILL)
last, pics, _ = run(real, "fill", filling("a heron in an estuary", FPIC, FMASK), {"size": "640x448"})
check("a fill the image server fails: the status, and none of its words",
      (last["t"], last["why"], last["retry"], pics), ("failed", "the image server's job ended failed", True, []))
real.stop()
os.environ["STUB_MODE"] = "error"
real = engine("--server", STUB, "--model-dir", MODELS, *FILL)
last, pics, _ = run(real, "fill", filling("a heron in an estuary", FPIC, FMASK), {"size": "640x448"})
check("a fill the image server will not take: the number", (last["t"], last["why"], pics),
      ("failed", "the image server answered 500", []))
real.stop()
del os.environ["STUB_MODE"]
real = engine("--server", STUB, "--model-dir", MODELS, "--fill", "flux1-fill diffusion_models/nothing.gguf")
last, _, _ = run(real, "fill", filling("a heron", FPIC, FMASK), {"size": "640x448"})
check("a filling model that is named and not there", (last["t"], last["why"], bool(last.get("retry"))),
      ("failed", "the model to fill with is not here", False))
real.stop()

# ── the worker with the engine in it ─────────────────────────────────────
print("the worker, with pictures")
os.environ.update(
    GPU_TOKEN="WORK-TOKEN", GPU_MACHINE="", GPU_CARD="", GPU_STATE=os.path.join(scratch, "state.json"),
    GPU_ENGINES="transcribe image", GPU_TRANSCRIBE_BACKEND="fake", GPU_TRANSCRIBE_DEVICE="cpu",
    GPU_IMAGE_SERVER=STUB, GPU_IMAGE_MODEL_DIR=MODELS, GPU_IMAGE_DRAW_STEPS="12", GPU_IMAGE_ASK_S="0.1",
    GPU_APPS_EVERY_S="0.05", GPU_CARD_EVERY_S="0.05", GPU_TEND_EVERY_S="0.1", GPU_YIELD_TO="FlightSimulator2024.exe",
    GPU_ENGINE_IMAGE_NEEDS_MIB="12000")
for k in ("GPU_FACE_URL", "GPU_RESERVE_MIB", "GPU_LISTEN_S", "GPU_BUSY_UTIL_PCT", "GPU_BASELINE_MIB", "GPU_FOREIGN_MIB",
          "GPU_IMAGE_EDIT", "GPU_IMAGE_BACKEND", "GPU_ENGINE_IMAGE_IDLE_S", "GPU_IMAGE_FILL", "GPU_IMAGE_FILL_STEPS",
          "GPU_IMAGE_FILL_GUIDANCE"):
    os.environ.pop(k, None)
spec = importlib.util.spec_from_file_location("douglas_gpu", here / "douglas-gpu.py")
gpu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gpu)
WLOG = []
gpu.log = WLOG.append
CARD = {"free": 14800}
APPS = {"running": set()}


def card_read():
    got = gpu.parse_card(f"GPU-abc123, NVIDIA GeForce RTX 5060 Ti, 621.40, 16311, {16311 - CARD['free']}, "
                         f"{CARD['free']}, 3, 47")
    got["at"] = time.time()
    return got


gpu.running_programs = lambda: set(APPS["running"])
gpu.Card.read = lambda self: card_read()
w = gpu.WORKER = gpu.Worker()
w.start()
srv = ThreadingHTTPServer(("127.0.0.1", 0), gpu.Handler)
srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]


def job(ident, kind, body, params=None, priority="interactive"):
    """One asking of /jobs: (status, what it said if refused, the lines)."""
    h = {"Host": "worker", "Authorization": "Bearer WORK-TOKEN", "X-Job": ident, "X-Kind": kind,
         "X-Priority": priority, "X-Params": json.dumps(params or {}), "Content-Length": str(len(body))}
    s = socket.create_connection(("127.0.0.1", PORT), timeout=30)
    s.sendall(("POST /jobs HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in h.items()) + "\r\n").encode() + body)
    f = s.makefile("rb")
    status = int(f.readline().split()[1])
    head = {}
    while True:
        line = f.readline().strip()
        if not line:
            break
        k, _, v = line.decode().partition(":")
        head[k.lower()] = v.strip()
    if status != 200:
        said = json.loads(f.read(int(head.get("content-length", "0"))))
        s.close()
        return status, said, []
    lines = [json.loads(ln) for ln in f]
    s.close()
    return status, None, lines


def caps():
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    c.request("GET", "/capabilities", headers={"Authorization": "Bearer WORK-TOKEN"})
    out = json.loads(c.getresponse().read())
    c.close()
    return out


def idle():
    return until(lambda: w.current is None)


image = w.engines["image"]
check("the worker offers drawing and editing, by the one engine",
      {k: (v["engine"], v["available"]) for k, v in caps()["kinds"].items()},
      {"transcribe": ("transcribe", True), "draw": ("image", True), "edit": ("image", True)})
check("it is run with nothing of the worker's token", "GPU_TOKEN" in image.env, False)
check("a picture model is not held for long once nobody asks", (image.idle_s, w.engines["transcribe"].idle_s),
      (300.0, 600.0))
status, said, lines = job("pic-1", "draw", asking("a heron in an estuary"), {"size": "832x1216"})
kinds = [ln["t"] for ln in lines]
check("a drawing through the door", (status, kinds[0], kinds[-1], kinds.count("segment")), (200, "accepted", "done", 1))
pic = base64.b64decode(next(ln for ln in lines if ln["t"] == "segment")["picture"])
check("is the picture", png_size(pic), (832, 1216))
check("in this machine's steps", (lines[-1]["steps"], lines[-1]["model"]), (12, "flux1-krea-dev-Q8_0.gguf"))
check("the door says which engine took it", lines[0]["engine"], "image")
idle()
status, said, lines = job("pic-2", "edit", asking("make it tangerine", PHOTO), {"size": "1024x704"})
check("an edit through the door", (status, lines[-1]["t"], lines[-1]["model"]), (200, "done", "flux1-kontext-dev-Q8_0.gguf"))
idle()
check("health names what the engine holds", w.health()["engines"]["image"].get("model"), "flux1-kontext-dev-Q8_0.gguf")
pid = server_pids()[-1]

APPS["running"] = {"flightsimulator2024.exe"}
until(lambda: w.lane()[1] == "yield")
status, said, lines = job("pic-3", "draw", asking("a heron"))
check("while a game runs, a picture is refused at once", (status, said["why"], lines), (409, "yield", []))
check("and the engine gives the card back", (until(lambda: not image.running), until(lambda: not alive(pid))), (True, True))
check("capabilities say so", {k: (v["available"], v["why"]) for k, v in caps()["kinds"].items() if k != "transcribe"},
      {"draw": (False, "yield"), "edit": (False, "yield")})
APPS["running"] = set()
until(lambda: w.lane()[0])
CARD["free"] = 9000
until(lambda: w.card.now().get("mem_free_mib") == 9000)
status, said, lines = job("pic-4", "draw", asking("a heron"))
check("a card with too little left for the model refuses it", (status, said["why"]), (409, "no room"))
CARD["free"] = 14800
until(lambda: w.card.now().get("mem_free_mib") == 14800)
status, said, lines = job("pic-5", "draw", asking("a greenhouse"), {"size": "256x256"})
check("and with room again, it draws", (status, lines[-1]["t"]), (200, "done"))
idle()
# A game begins with a picture half made: the picture is given up, and the
# card given back, there and then; not when the picture would have been done.
slow(30)
got = {}
t = threading.Thread(target=lambda: got.update(zip(("status", "said", "lines"), job("pic-game", "draw", asking("a heron")))))
t.start()
until(lambda: w.current is not None and image.loaded)
pid = server_pids()[-1]
time.sleep(0.3)
t0 = time.time()
APPS["running"] = {"flightsimulator2024.exe"}
t.join(timeout=10)
check("a game begun mid-picture: the picture is handed back at once, for Douglas to draw himself",
      (got.get("status"), got["lines"][-1]["t"], got["lines"][-1].get("why"), time.time() - t0 < 4,
       [ln for ln in got["lines"] if ln["t"] == "segment"]), (200, "gave_up", "yield", True, []))
check("and the card's memory with it", until(lambda: not alive(pid), 3), True)
check("the engine itself is not counted as having failed", (image.failed, image.deaths, w.counts["gave_up"]), (0, 0, 1))
APPS["running"] = set()
slow(0)
until(lambda: w.lane()[0])
idle()
status, said, lines = job("pic-after", "draw", asking("a greenhouse"), {"size": "256x256"})
check("after the game, pictures again", (status, lines[-1]["t"]), (200, "done"))
idle()
status, said, lines = job("pic-6", "draw", b"not what it takes")
check("what the engine will not take is failed, not lost", (status, lines[-1]["t"], lines[-1]["why"]),
      (200, "failed", "the input is not a line of JSON with a prompt"))
idle()
w.close()
check("the image server is ended with the worker", until(lambda: not any(alive(p) for p in server_pids())), True)

os.environ["GPU_IMAGE_EDIT"] = ""
w2 = gpu.Worker()
check("a card told it has no editing model offers drawing only", sorted(w2.kinds), ["draw", "transcribe"])
w2.close()
os.environ.pop("GPU_IMAGE_EDIT")
os.environ.update(GPU_IMAGE_FILL="flux1-fill diffusion_models/flux1-fill-dev-Q8_0.gguf", GPU_IMAGE_FILL_STEPS="24")
w3 = gpu.Worker()
argv = w3.engines["image"].argv
check("a card told of a filling model fills as well", sorted(w3.kinds), ["draw", "edit", "fill", "transcribe"])
check("and the engine is told which, in how many steps", (argv[argv.index("--fill") + 1], argv[argv.index("--fill-steps") + 1],
                                                          "--fill-guidance" in argv),
      ("flux1-fill diffusion_models/flux1-fill-dev-Q8_0.gguf", "24", False))
w3.close()
os.environ["GPU_IMAGE_FILL"] = ""
w4 = gpu.Worker()
check("an empty GPU_IMAGE_FILL is no filling", (sorted(w4.kinds), "--fill" in w4.engines["image"].argv),
      (["draw", "edit", "transcribe"], False))
w4.close()
for k in ("GPU_IMAGE_FILL", "GPU_IMAGE_FILL_STEPS"):
    os.environ.pop(k)

print("at the end")
with open(JOURNAL, encoding="utf-8") as f:
    journal = f.read()
check("the engines said something of each job", journal.count("image: draw:") > 5, True)
check("no word of any prompt is in a journal, the engine's or its holder's",
      [wd for wd in WORDS if wd in journal or any(wd in ln for ln in LOG + WLOG)], [])
check("nor in what a failed image server was quoted as saying", "could not draw" in journal, False)

# -- Windows: the image server tied to its engine --------------------------
#
# The worker ends an engine there by ending its process, with no word first.
# The job is what ends the image server with it. Windows itself is not here:
# what is checked is what kernel32 is asked for, and in what order.

print("-- Windows: the image server is in a job that ends with the engine --")
spec_ = importlib.util.spec_from_file_location("image_engine", here / "engines" / "image.py")
image_engine = importlib.util.module_from_spec(spec_)
spec_.loader.exec_module(image_engine)


class Kernel:
    """What stands in for kernel32."""

    def __init__(self, job=77, set_ok=1, assign_ok=1):
        self.calls, self.job, self.set_ok, self.assign_ok = [], job, set_ok, assign_ok

    def CreateJobObjectW(self, attrs, name):
        self.calls.append(("create", attrs, name))
        return self.job

    def SetInformationJobObject(self, job, what, info, size):
        self.calls.append(("set", job, what, bytes(info), size))
        return self.set_ok

    def AssignProcessToJobObject(self, job, handle):
        self.calls.append(("assign", job, handle))
        return self.assign_ok


class Proc:
    _handle = 1234


limits = image_engine.Tie.limits()
check("the limits are the size 64-bit Windows expects, with only the flag that ends the job's processes when it is closed",
      (len(limits), struct.unpack_from("<I", limits, 16)[0], limits[:16] + limits[20:] == bytes(140)), (144, 0x2000, True))
k = Kernel()
tie = image_engine.Tie(kernel=k)
check("the image server is put in a job made for it", tie.hold(Proc()), True)
check("the job is made, told to end what is in it when it is closed, and then given the process",
      [c[0] for c in k.calls], ["create", "set", "assign"])
check("told so in the extended limits, whole", k.calls[1][1:], (77, 9, limits, 144))
check("and it is the image server's own process that goes in", k.calls[2], ("assign", 77, 1234))
tie.hold(Proc())
check("a second image server goes in the same job: one is made, once", [c[0] for c in k.calls].count("create"), 1)
check("no job to be had: said, and nothing more is asked", (image_engine.Tie(kernel=Kernel(job=0)).hold(Proc())), False)
k = Kernel(set_ok=0)
check("a job that cannot be told to end its processes is not used",
      (image_engine.Tie(kernel=k).hold(Proc()), [c[0] for c in k.calls]), (False, ["create", "set"]))
check("a process that will not go in: said", image_engine.Tie(kernel=Kernel(assign_ok=0)).hold(Proc()), False)
check("where there is no such thing (here), nothing is tied and nothing breaks", image_engine.Tie().hold(Proc()), False)

print()
if fails:
    print(f"{len(fails)} FAILED: " + "; ".join(fails))
    sys.exit(1)
print("all passed")
