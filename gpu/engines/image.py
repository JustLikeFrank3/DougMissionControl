#!/usr/bin/env python3
"""image - pictures from words, and pictures changed, as an engine (see douglas_engine.py).

Three kinds of work, on the workstation's card for the GPU worker:

    draw    a picture of what the words say
    edit    a picture it is given, changed as the words say
    fill    a picture it is given, painted as the words say where its mask
            is white and left as it was where the mask is black (offered
            only when --fill names a model)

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
steps, is this machine's to say (--draw, --edit, --fill), not the caller's.

A fill is {"prompt": .., "image": N, "mask": M}, then the N bytes of the
picture and the M bytes of its mask, each a PNG or a JPEG of exactly the
size asked for. Its parameters may also say the seed ("seed": 20261225), so
that the same picture can be made again; without one the engine picks one,
and says which in done.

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

KINDS = ("draw", "edit", "fill")
SIZE = re.compile(r"^(\d{3,4})x(\d{3,4})$")
MOST_PIXELS = 1280 * 1280                  # what the card makes in a reasonable time
MOST_PROMPT = 4000
MOST_OUT = 2_250_000                       # bytes of picture: its line has to fit the reader's (4 MB)
# The image server reads its own settings out of a prompt between these
# tags. What is drawn, and at what cost, is not the caller's to say.
EXTRA_ARGS = re.compile(r"<\s*/?\s*sd_cpp_extra_args\b[^>]*>", re.I)
PICTURES = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"),
            (b"GIF8", "image/gif"), (b"BM", "image/bmp"))
MOST_SEED = 2 ** 31                        # a seed is 0 up to this, not including it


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


def dimensions(data: bytes):
    """(width, height) a PNG or a JPEG says it is, read from its header
    (PNG's IHDR, JPEG's start of frame); None if it says nothing readable."""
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
        if marker == 0xFF:                         # padding before a marker
            at += 1
            continue
        if marker in (0x01, 0xD8) or 0xD0 <= marker <= 0xD7:
            at += 2                                # a marker with no length
            continue
        if marker in (0xD9, 0xDA):                 # the end, or the picture itself, before a frame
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


def asked(kind: str, params: dict, data: bytes) -> tuple:
    """(prompt, picture, mask, width, height) of a job, or Refused saying
    what is wrong with it. The mask is nothing but for a fill."""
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
    n, mask = said.get("image", 0), b""
    if kind == "fill":
        m = said.get("mask", 0)
        if not isinstance(m, int) or isinstance(m, bool) or m <= 0:
            raise Refused("a fill needs a mask: white where it is to be painted, black where it is kept")
        if not isinstance(n, int) or isinstance(n, bool) or n < 0 or n + m != len(rest):
            raise Refused("the picture and the mask are not the lengths the input says")
        rest, mask = rest[:n], rest[n:]
        if picture_type(rest) not in ("image/png", "image/jpeg") or picture_type(mask) not in ("image/png", "image/jpeg"):
            raise Refused("a fill takes a picture and a mask, each a PNG or a JPEG")
    elif not isinstance(n, int) or n != len(rest):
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
    if kind == "fill":
        if dimensions(rest) != (w, h):
            raise Refused(f"the picture is not {w}x{h}, the size asked for")
        if dimensions(mask) != (w, h):
            raise Refused(f"the mask is not {w}x{h}, the size asked for")
    return prompt, rest, mask, w, h


def seed_of(params: dict) -> int:
    """The seed asked for, or one picked here; Refused if what was asked is
    not a whole number from 0 to 2**31 - 1."""
    seed = params.get("seed")
    if seed is None:
        return int.from_bytes(os.urandom(4), "big") % MOST_SEED
    if not isinstance(seed, int) or isinstance(seed, bool) or not 0 <= seed < MOST_SEED:
        raise Refused(f"a seed is a whole number from 0 to {MOST_SEED - 1}")
    return seed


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
    """No model. The same words (and the same picture, mask and seed) give
    the same colour, and different ones another, which is what a test can
    check."""
    name = "fake"

    def __init__(self, a):
        self.delay = a.fake_delay
        self.loaded = {"model": "fake", "device": "cpu", "backend": "fake"}
        self.dropped = threading.Event()

    def ready(self, kind: str) -> None:
        self.dropped.clear()

    def load(self, kind: str) -> None:
        pass

    def make(self, kind: str, prompt: str, picture: bytes, w: int, h: int, params: dict,
             mask: bytes = b"", seed: int = 0) -> tuple:
        if params.get("fake_die"):
            os._exit(3)                            # the process gone, with a job in hand
        if params.get("fake_fail"):
            raise Failed("the stand-in was told to fail here")
        self.dropped.wait(float(params.get("fake_delay", self.delay)))
        said = kind.encode() + b"\0" + prompt.encode() + b"\0" + picture
        if kind == "fill":
            said += b"\0" + mask + b"\0" + str(seed).encode()
        crc = zlib.crc32(said) & 0xFFFFFF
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
    ctypes, LIBC = None, None


def dies_with_us() -> None:
    """In the child, before it becomes the image server: when this engine's
    process ends, however it ends, the kernel ends that one too. Linux;
    under Windows it is tied() that does it."""
    if LIBC is not None:
        LIBC.prctl(1, signal.SIGKILL)              # PR_SET_PDEATHSIG


class Tie:
    """Windows: a job that ends whatever is in it when this engine's process
    ends, however it ends. The worker ends an engine there by ending its
    process at once, with no word first, and an image server left behind
    would go on holding the card. The job is held by this process alone,
    so the system closes it, and ends the image server, when we are gone.

    `kernel` is kernel32, or what stands in for it in a test."""

    KILL_ON_JOB_CLOSE = 0x2000                     # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    EXTENDED_LIMITS = 9                            # JobObjectExtendedLimitInformation

    def __init__(self, kernel=None):
        self.k, self.job = kernel, None
        if kernel is None and os.name == "nt" and ctypes is not None:
            from ctypes import wintypes
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.CreateJobObjectW.restype = wintypes.HANDLE
            k.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
            k.SetInformationJobObject.restype = wintypes.BOOL
            k.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
            k.AssignProcessToJobObject.restype = wintypes.BOOL
            k.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
            self.k = k

    @staticmethod
    def limits() -> bytes:
        """JOBOBJECT_EXTENDED_LIMIT_INFORMATION for a 64-bit Windows, with
        the one flag set: 144 bytes, the flag in the third field."""
        import struct
        basic = struct.pack("<qqI4xQQI4xQII", 0, 0, Tie.KILL_ON_JOB_CLOSE, 0, 0, 0, 0, 0, 0)
        return basic + bytes(48) + bytes(32)       # then the I/O counters, and four sizes

    def hold(self, proc) -> bool:
        """Put this process in the job. False where there is no such thing
        (not Windows) or it could not be done: close() still ends it then."""
        if self.k is None:
            return False
        try:
            if self.job is None:
                job = self.k.CreateJobObjectW(None, None)
                if not job:
                    return False
                info = self.limits()
                if not self.k.SetInformationJobObject(job, self.EXTENDED_LIMITS, info, len(info)):
                    return False
                self.job = job
            return bool(self.k.AssignProcessToJobObject(self.job, int(proc._handle)))
        except (OSError, AttributeError, ValueError, TypeError):
            return False


NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)    # Windows: no console of its own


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
        self.tie = Tie()
        self.tied = None                           # under Windows: whether the image server is in our job

    # -- its life -----------------------------------------------------------

    def devices(self) -> list:
        out = subprocess.run([self.a.server, "--list-devices"], capture_output=True, text=True, timeout=60,
                             stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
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
                preexec_fn=dies_with_us if os.name == "posix" else None, creationflags=NO_WINDOW)
        finally:
            if out is not subprocess.DEVNULL:
                out.close()
        if os.name == "nt":
            self.tied = self.tie.hold(self.proc)
            if not self.tied:
                log("the image server could not be tied to this engine: it is ended when the engine is asked to end")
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

    def post(self, path: str, data, kind: str, timeout: float) -> bytes:
        """POST, or GET when there is no data."""
        req = urllib.request.Request(self.url + path, data=data, headers={"Content-Type": kind} if kind else {})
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

    def model(self, kind: str) -> tuple:
        return spec({"draw": self.a.draw, "edit": self.a.edit, "fill": self.a.fill}.get(kind, ""))

    def ready(self, kind: str) -> None:
        """The image server running, and the model for this kind on disk.
        Called with no other thread of this engine about: it forks."""
        model = self.model(kind)[1]
        if not model:
            raise Refused(f"no model is named here to {kind} with")
        if not os.path.isfile(os.path.join(self.a.model_dir, model)):
            raise Refused(f"the model to {kind} with is not here")
        if self.proc is None or self.proc.poll() is not None:
            self.start()

    def load(self, kind: str) -> None:
        recipe, model = self.model(kind)
        if self.holds != model:
            t0 = time.time()
            self.post("/sdcpp/v1/models/load", json.dumps(
                {"recipe": recipe, "models": {"diffusion_model": model, **self.parts}}).encode(),
                "application/json", self.a.load_s)
            self.holds = model
            self.loaded = {"model": os.path.basename(model), "device": self.a.device, "backend": self.name,
                           "load_s": round(time.time() - t0, 1)}

    def make(self, kind: str, prompt: str, picture: bytes, w: int, h: int, params: dict,
             mask: bytes = b"", seed: int = 0) -> tuple:
        a = self.a
        if kind == "fill":
            return self.fill(prompt, picture, mask, w, h, seed), a.fill_steps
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

    def fill(self, prompt: str, picture: bytes, mask: bytes, w: int, h: int, seed: int) -> bytes:
        """FLUX.1 Fill, through the image server's own job route: the only
        one that takes a mask and a seed. The job is asked for, then looked
        at once a second until it is over. A picture dropped mid-way ends
        the server (abort), and the next look finds nobody there."""
        a = self.a
        sample = {}
        if a.fill_steps > 0:
            sample["sample_steps"] = a.fill_steps
        if a.fill_guidance > 0:
            sample["guidance"] = {"distilled_guidance": a.fill_guidance}
        body = {"prompt": prompt, "width": w, "height": h, "seed": seed, "batch_count": 1,
                "sample_params": sample, "vae_tiling_params": {"enabled": False}, "embed_image_metadata": False,
                "output_format": "jpeg", "output_compression": 95,
                "init_image": base64.b64encode(picture).decode(), "mask_image": base64.b64encode(mask).decode(),
                "strength": 1.0}
        reply = self.post("/sdcpp/v1/img_gen", json.dumps(body).encode(), "application/json", 120)
        del body
        try:
            ident = str(json.loads(reply)["id"])
        except (ValueError, KeyError, TypeError):
            raise Failed("the image server did not take the job") from None
        if not re.match(r"^[A-Za-z0-9_\-]{1,100}$", ident):
            raise Failed("the image server named the job strangely")
        end = time.monotonic() + a.timeout
        while True:
            time.sleep(1.0)
            reply = self.post(f"/sdcpp/v1/jobs/{ident}", None, "", 30)
            try:
                st = json.loads(reply)
                status = str(st["status"])
            except (ValueError, KeyError, TypeError):
                raise Failed("the image server's answer about the job was not one") from None
            if status == "completed":
                try:
                    return base64.b64decode(st["result"]["images"][0]["b64_json"])
                except (ValueError, KeyError, IndexError, TypeError):
                    raise Failed("the image server did not send back a picture") from None
            if status in ("failed", "cancelled"):
                # Its error may have the words in it: the status is enough.
                raise Failed(f"the image server's job ended {status}")
            if time.monotonic() > end:
                self.close()                       # its card back now; the next job has a new one
                raise Failed("the image server did not finish in time")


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
    ap.add_argument("--fill", default="", help="'recipe file': the model that paints where a mask says; "
                                               "empty (the default) for none")
    ap.add_argument("--fill-steps", type=int, default=28)
    ap.add_argument("--fill-guidance", type=float, default=30.0)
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
    models = {"draw": a.draw, "edit": a.edit, "fill": a.fill}
    kinds = [k for k in KINDS if k == "draw" or spec(models[k])[1]]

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
                prompt, picture, mask, w, h = asked(kind, params, data)
                seed = seed_of(params) if kind == "fill" else 0
                pipe.boundary()
                pipe.say({"t": "loading"})
                backend.ready(kind)
                begun = True
                with Asking(pipe, backend, a.ask_s):
                    t1 = time.time()
                    backend.load(kind)
                    t2 = time.time()
                    pipe.say({"t": "loaded", **backend.loaded})
                    made, steps = backend.make(kind, prompt, picture, w, h, params, mask, seed)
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
                          **{k: backend.loaded[k] for k in ("model", "device", "backend") if k in backend.loaded},
                          **({"seed": seed, "guidance": a.fill_guidance} if kind == "fill" else {})})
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
