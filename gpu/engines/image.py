#!/usr/bin/env python3
"""image - pictures from words, and pictures changed, as an engine (see douglas_engine.py).

Two kinds of work, on the workstation's card for the GPU worker:

    draw    a picture of what the words say
    edit    a picture it is given, changed as the words say

    --backend sd-server   the real one: stable-diffusion.cpp's sd-server, a
                          process of this engine's own, on a loopback port
                          nobody else is told. It is started at the first job
                          and ends when this engine ends, however that
                          happens, so the card's memory comes back
    --backend fake        no model: a flat picture whose colour is a checksum
                          of what was asked. For the tests

The input is one line of JSON, {"prompt": .., "image": N}, then N bytes: the
picture to change, or none. The words are in the input and never in the
parameters, because the input is what nobody keeps. The parameters say the
size ("size": "1024x1024") and nothing else: which model draws, in how many
steps, is this machine's to say (--draw, --edit), not the caller's.

The answer is one piece, {"t": "segment", "picture": base64, "format": ..},
then done.

A picture cannot be put down and picked up again. So while one is being
made this engine asks every few seconds (--ask-s) whether it may go on, and
at a no (a game has begun, or whoever asked no longer wants it) drops the
picture and ends the image server with it: the card has its memory back
within seconds, not when the picture would have been finished.

Nothing asked for is logged, here or by the image server (its output goes
nowhere unless --server-log names a file, which is for finding a fault and
does have the words in it). What goes to the journal is sizes and timings.
"""
import argparse
import base64
import json
import os
import re
import signal
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zlib

KINDS = ("draw", "edit")
SIZE = re.compile(r"^(\d{3,4})x(\d{3,4})$")
MOST_PIXELS = 1280 * 1280                  # what the card makes in a reasonable time
MOST_PROMPT = 4000
MOST_OUT = 2_250_000                       # bytes of picture: its line has to fit the reader's (4 MB)
# The image server reads its own settings out of a prompt between these
# tags. What is drawn, and at what cost, is not the caller's to say.
EXTRA_ARGS = re.compile(r"<\s*/?\s*sd_cpp_extra_args\b[^>]*>", re.I)
PICTURES = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"),
            (b"GIF8", "image/gif"), (b"BM", "image/bmp"))


class Stop(Exception):
    """Told to stop at a boundary."""


class Refused(Exception):
    """The work itself cannot be done: asking again changes nothing."""


class Failed(Exception):
    """It went wrong this time. The words are this file's own, never the
    caller's or the image server's, so they can be said and logged."""


def log(msg: str) -> None:
    print(f"image: {msg}", file=sys.stderr, flush=True)


# ── the pipe ─────────────────────────────────────────────────────────────

class Pipe:
    """The line to whoever holds this engine (as in transcribe.py), with a
    lock: a second thread asks, while a picture is made, whether to go on."""

    def __init__(self):
        self.out = os.fdopen(os.dup(1), "wb", buffering=0)
        os.dup2(2, 1)
        sys.stdout = sys.stderr
        self.inp = sys.stdin.buffer
        self._lock = threading.Lock()

    def say(self, msg: dict) -> None:
        data = json.dumps(msg).encode() + b"\n"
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


class Asking:
    """While a picture is being made: the question, every few seconds,
    whether the work may go on, which is also the word that this engine has
    not hung. At a no the backend is told to drop what it is doing, and
    leaving the block says Stop whatever the work itself came to."""

    def __init__(self, pipe: Pipe, backend, every: float = 3.0):
        self.pipe, self.backend, self.every = pipe, backend, max(0.05, every)
        self._over = threading.Event()
        self._thread = None
        self.stopped = False

    def __enter__(self):
        def loop():
            while not self._over.wait(self.every):
                try:
                    self.pipe.boundary()
                except Stop:
                    self.stopped = True
                    self.backend.abort()
                    return
        self._thread = threading.Thread(target=loop, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._over.set()
        self._thread.join()                        # an answer being waited for is waited for: one line, one speaker
        if self.stopped:
            self.backend.close()
            raise Stop() from None
        return False


# ── what was asked ───────────────────────────────────────────────────────

def picture_type(data: bytes) -> str:
    return next((kind for magic, kind in PICTURES if data.startswith(magic)), "")


def asked(kind: str, params: dict, data: bytes) -> tuple:
    """(prompt, picture, width, height) of a job, or Refused saying what is
    wrong with it."""
    head, _, rest = data.partition(b"\n")
    try:
        said = json.loads(head)
    except ValueError:
        said = None
    if not isinstance(said, dict) or not isinstance(said.get("prompt"), str):
        raise Refused("the input is not a line of JSON with a prompt")
    prompt = " ".join(EXTRA_ARGS.sub(" ", said["prompt"]).split())
    if not prompt or len(prompt) > MOST_PROMPT:
        raise Refused(f"a prompt of 1 to {MOST_PROMPT} letters")
    n = said.get("image", 0)
    if not isinstance(n, int) or n != len(rest):
        raise Refused("the picture is not the length the input says")
    if kind == "edit" and not picture_type(rest):
        raise Refused("not a picture that can be opened (JPEG, PNG, GIF or BMP)")
    if kind == "draw" and rest:
        raise Refused("a drawing is made from words alone")
    m = SIZE.match(str(params.get("size") or "1024x1024"))
    w, h = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    if not m or w % 16 or h % 16 or min(w, h) < 256 or w * h > MOST_PIXELS:
        raise Refused("a size like 1024x1024: each side a multiple of 16, 256 or more, "
                      f"and no more than {MOST_PIXELS} dots in all")
    return prompt, rest, w, h


def spec(text: str) -> tuple:
    """'recipe file' as (recipe, file); ("", "") for nothing."""
    parts = text.split()
    return (parts[0], parts[1]) if len(parts) == 2 else ("", "")


# ── the stand-in ─────────────────────────────────────────────────────────

def flat_png(w: int, h: int, rgb: bytes) -> bytes:
    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)
    row = b"\x00" + rgb * w
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(row * h, 1)) + chunk(b"IEND", b""))


class Fake:
    """No model. The same words (and the same picture) give the same
    colour, and different ones another, which is what a test can check."""
    name = "fake"

    def __init__(self, a):
        self.delay = a.fake_delay
        self.loaded = {"model": "fake", "device": "cpu", "backend": "fake"}
        self.dropped = threading.Event()

    def ready(self, kind: str) -> None:
        self.dropped.clear()

    def load(self, kind: str) -> None:
        pass

    def make(self, kind: str, prompt: str, picture: bytes, w: int, h: int, params: dict) -> tuple:
        if params.get("fake_die"):
            os._exit(3)                            # the process gone, with a job in hand
        if params.get("fake_fail"):
            raise Failed("the stand-in was told to fail here")
        self.dropped.wait(float(params.get("fake_delay", self.delay)))
        crc = zlib.crc32(kind.encode() + b"\0" + prompt.encode() + b"\0" + picture) & 0xFFFFFF
        return flat_png(w, h, crc.to_bytes(3, "big")), 0

    def abort(self) -> None:
        self.dropped.set()

    def close(self) -> None:
        pass


# ── the real one ─────────────────────────────────────────────────────────

try:                                               # made here, not in the child: nothing is imported after a fork
    import ctypes
    LIBC = ctypes.CDLL(None, use_errno=True) if sys.platform == "linux" else None
except (ImportError, OSError):
    LIBC = None


def dies_with_us() -> None:
    """In the child, before it becomes the image server: when this engine's
    process ends, however it ends, the kernel ends that one too. Linux;
    elsewhere close() is what ends it."""
    if LIBC is not None:
        LIBC.prctl(1, signal.SIGKILL)              # PR_SET_PDEATHSIG


class SdServer:
    name = "sd-server"

    def __init__(self, a):
        self.a = a
        self.proc = None
        self.url = ""
        self.holds = ""                            # the model the server has now
        self.loaded = {}
        self.parts = dict(x.split("=", 1) for x in a.parts.split() if "=" in x)
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    # -- its life -----------------------------------------------------------

    def devices(self) -> list:
        out = subprocess.run([self.a.server, "--list-devices"], capture_output=True, text=True, timeout=60)
        return [ln.split("\t")[0].strip().lower() for ln in out.stdout.splitlines() if "\t" in ln]

    def start(self) -> None:
        a = self.a
        if not os.path.isfile(a.server):
            raise Refused("the image server is not installed here")
        if not os.path.isdir(a.model_dir):
            raise Refused("the image models are not here")
        if a.device != "any":
            try:
                found = self.devices()
            except (OSError, subprocess.SubprocessError) as e:
                raise Failed(f"the image server does not start ({type(e).__name__})") from None
            if not any(d.startswith(a.device) for d in found):
                # Without this it would draw on the processor, for minutes,
                # and Douglas would be kept waiting for a card that is not there.
                raise Refused(f"the image server finds no {a.device} card here")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        out = open(a.server_log, "ab") if a.server_log else subprocess.DEVNULL
        try:
            self.proc = subprocess.Popen(
                [a.server, "--listen-ip", "127.0.0.1", "--listen-port", str(port), "--model-dir", a.model_dir]
                + a.server_args.split(), stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                preexec_fn=dies_with_us if os.name == "posix" else None)
        finally:
            if out is not subprocess.DEVNULL:
                out.close()
        self.url, self.holds = f"http://127.0.0.1:{port}", ""
        end = time.monotonic() + a.start_s
        while time.monotonic() < end:
            if self.proc.poll() is not None:
                self.close()
                raise Failed("the image server ended as it started")
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                return
            except OSError:
                time.sleep(0.2)
        self.close()
        raise Failed("the image server did not listen")

    def close(self) -> None:
        proc, self.proc, self.holds = self.proc, None, ""
        if proc is None or proc.poll() is not None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)

    def abort(self) -> None:
        """From another thread, with a picture half made: the image server
        ended at once. Whatever is waiting on it stops waiting, and the card
        has its memory back."""
        proc = self.proc
        if proc is not None and proc.poll() is None:
            proc.kill()

    def post(self, path: str, data: bytes, kind: str, timeout: float) -> bytes:
        req = urllib.request.Request(self.url + path, data=data, headers={"Content-Type": kind})
        try:
            with self.opener.open(req, timeout=timeout) as r:
                return r.read(64_000_000)
        except urllib.error.HTTPError as e:
            # Its answer may have the words in it: the number is enough.
            raise Failed(f"the image server answered {e.code}") from None
        except (urllib.error.URLError, OSError) as e:
            self.close()                           # hung or gone: the next job has a new one
            raise Failed(f"the image server did not answer ({type(e).__name__})") from None

    # -- the work -----------------------------------------------------------

    def ready(self, kind: str) -> None:
        """The image server running, and the model for this kind on disk.
        Called with no other thread of this engine about: it forks."""
        model = spec(self.a.edit if kind == "edit" else self.a.draw)[1]
        if not model:
            raise Refused(f"no model is named here to {kind} with")
        if not os.path.isfile(os.path.join(self.a.model_dir, model)):
            raise Refused(f"the model to {kind} with is not here")
        if self.proc is None or self.proc.poll() is not None:
            self.start()

    def load(self, kind: str) -> None:
        recipe, model = spec(self.a.edit if kind == "edit" else self.a.draw)
        if self.holds != model:
            t0 = time.time()
            self.post("/sdcpp/v1/models/load", json.dumps(
                {"recipe": recipe, "models": {"diffusion_model": model, **self.parts}}).encode(),
                "application/json", self.a.load_s)
            self.holds = model
            self.loaded = {"model": os.path.basename(model), "device": self.a.device, "backend": self.name,
                           "load_s": round(time.time() - t0, 1)}

    def make(self, kind: str, prompt: str, picture: bytes, w: int, h: int, params: dict) -> tuple:
        a = self.a
        steps = a.edit_steps if kind == "edit" else a.draw_steps
        guidance = a.edit_guidance if kind == "edit" else a.draw_guidance
        extra = {}
        if steps > 0:
            extra.setdefault("sample_params", {})["sample_steps"] = steps
        if guidance > 0:
            extra.setdefault("sample_params", {})["guidance"] = {"distilled_guidance": guidance}
        text = prompt + (" <sd_cpp_extra_args>" + json.dumps(extra) + "</sd_cpp_extra_args>" if extra else "")
        fields = {"prompt": text, "n": 1, "size": f"{w}x{h}", "output_format": "jpeg", "output_compression": 90}
        if kind == "draw":
            reply = self.post("/v1/images/generations", json.dumps(fields).encode(), "application/json", a.timeout)
        else:
            mark = "douglas" + os.urandom(12).hex()
            body = b"".join(f'--{mark}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
                            for k, v in fields.items())
            body += (f'--{mark}\r\nContent-Disposition: form-data; name="image[]"; filename="picture"\r\n'
                     f"Content-Type: {picture_type(picture)}\r\n\r\n").encode() + picture + f"\r\n--{mark}--\r\n".encode()
            reply = self.post("/v1/images/edits", body, f"multipart/form-data; boundary={mark}", a.timeout)
        try:
            return base64.b64decode(json.loads(reply)["data"][0]["b64_json"]), steps
        except (ValueError, KeyError, IndexError, TypeError):
            raise Failed("the image server did not send back a picture") from None


# ── the loop ─────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--backend", choices=("sd-server", "fake"), default="sd-server")
    ap.add_argument("--server", default="sd-server", help="stable-diffusion.cpp's sd-server")
    ap.add_argument("--model-dir", default="", help="where diffusion_models/, text_encoders/ and vae/ are")
    ap.add_argument("--draw", default="flux1-dev diffusion_models/flux1-krea-dev-Q8_0.gguf",
                    help="'recipe file': the model that draws")
    ap.add_argument("--draw-steps", type=int, default=20, help="0 for the recipe's own")
    ap.add_argument("--draw-guidance", type=float, default=0.0, help="0 for the recipe's own")
    ap.add_argument("--edit", default="flux1-kontext diffusion_models/flux1-kontext-dev-Q8_0.gguf",
                    help="'recipe file': the model that changes a picture; empty for none")
    ap.add_argument("--edit-steps", type=int, default=8)
    ap.add_argument("--edit-guidance", type=float, default=0.0)
    ap.add_argument("--parts", default="clip_l=text_encoders/clip_l.safetensors "
                                       "t5xxl=text_encoders/t5xxl-Q8_0.gguf vae=vae/ae.safetensors",
                    help="the files every model here shares, as slot=file")
    ap.add_argument("--device", default="cuda", help="the card the image server must find (a prefix of its "
                                                     "name in --list-devices), or any")
    ap.add_argument("--server-args", default="", help="more for sd-server's command line")
    ap.add_argument("--server-log", default="", help="a file for the image server's own output: it has the words")
    ap.add_argument("--start-s", type=float, default=60.0)
    ap.add_argument("--load-s", type=float, default=300.0)
    ap.add_argument("--timeout", type=float, default=300.0, help="the longest one picture may take")
    ap.add_argument("--ask-s", type=float, default=3.0, help="how often, mid-picture, it asks whether to go on")
    ap.add_argument("--fake-delay", type=float, default=0.0)
    a = ap.parse_args()

    pipe = Pipe()
    backend = Fake(a) if a.backend == "fake" else SdServer(a)
    kinds = [k for k in KINDS if k == "draw" or spec(a.edit)[1]]

    def over(*_):
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, over)
    try:
        pipe.say({"t": "hello", "engine": "image", "kinds": kinds, "backend": backend.name})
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
            params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
            t0, begun = time.time(), False
            try:
                if kind not in kinds:
                    raise Refused(f"this engine does not {kind or 'do that'}")
                prompt, picture, w, h = asked(kind, params, data)
                pipe.boundary()
                pipe.say({"t": "loading"})
                backend.ready(kind)
                begun = True
                with Asking(pipe, backend, a.ask_s):
                    t1 = time.time()
                    backend.load(kind)
                    t2 = time.time()
                    pipe.say({"t": "loaded", **backend.loaded})
                    made, steps = backend.make(kind, prompt, picture, w, h, params)
                    t3 = time.time()
                form = picture_type(made)
                if form not in ("image/jpeg", "image/png"):
                    raise Failed("what came back is not a picture")
                if len(made) > MOST_OUT:
                    raise Refused("the picture made is too large to send back")
                pipe.say({"t": "segment", "picture": base64.b64encode(made).decode(), "format": form[6:],
                          "bytes": len(made)})
                took = time.time() - t0
                # How long the model took to come (next to nothing when it was
                # held already) and how long the picture took, apart: numbers, for
                # whoever keeps a record of how a picture was made.
                pipe.say({"t": "done", "pictures": 1, "took_s": round(took, 2), "size": f"{w}x{h}", "steps": steps,
                          "load_s": round(t2 - t1, 2), "infer_s": round(t3 - t2, 2),
                          **{k: backend.loaded[k] for k in ("model", "device", "backend") if k in backend.loaded}})
                log(f"{kind}: {w}x{h}, {steps or 'its own'} steps, {len(made)} bytes in {took:.1f} s")
            except Stop:
                try:
                    pipe.say({"t": "stopped"})
                except OSError:                    # nobody is holding the other end any more
                    return
                log(f"{kind}: " + (f"dropped after {time.time() - t0:.1f} s, and the card given back" if begun
                                   else "stopped before it began"))
            except Refused as e:
                pipe.say({"t": "failed", "why": str(e)[:200]})
                log(f"{kind}: not done ({e})")
            except Failed as e:
                pipe.say({"t": "failed", "why": str(e)[:200], "retry": True})
                log(f"{kind}: failed ({e})")
            except Exception as e:                 # noqa: BLE001 - said, and the next job is still taken
                # Only what kind of error: its own words may have the caller's in them.
                pipe.say({"t": "failed", "why": type(e).__name__, "retry": True})
                log(f"{kind}: failed ({type(e).__name__})")
            finally:
                del data
    finally:
        backend.close()


if __name__ == "__main__":
    main()
