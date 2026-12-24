#!/usr/bin/env python3
"""douglas-gpu - the workstation's graphics card, behind one door.

Runs on the dual-boot workstation, under whichever system it is in: the
same file, the same door and the same answers under Windows and Linux. It
does one thing. It is asked for a piece of work (a few minutes of speech to
put into words, say), does it on the card, and hands back the result. It
keeps nothing: no queue, no file of what it was sent, no result once it has
been answered. The queue, the ledger and the retries are Douglas's
(douglas-compute); this machine is one that can be replaced.

It does no model work itself. Each kind of work is an engine, a process of
its own (douglas_engine.py), so that the card's memory comes back when an
engine ends and an engine that dies takes nothing with it.

    GET  /hello?nonce=..   no token: who this is, and proof that it holds the
                           token (an HMAC over the nonce), so that whoever is
                           looking for it need not show the token to find out
    GET  /health           which system, this start's id, the card, each
                           engine, the lane, the job in hand
    GET  /capabilities     the kinds of work it can do now
    POST /jobs             X-Job, X-Kind, X-Priority (interactive |
                           background), X-Params (JSON), X-Max-Hold (seconds);
                           the body is the input. 409 and the reason if it is
                           not taken. Otherwise a stream of JSON lines:
                           accepted, results as they are made, held while it
                           waits for the card, then done, failed, gave_up or
                           cancelled. The caller going away cancels it
    POST /jobs/cancel      X-Job
    POST /hold             {"ttl_s": 10, "why": "conversation"}: someone is
                           talking to Douglas. Background work stops at its
                           next boundary until the hold runs out
    POST /engines          the owner's switch: {"batch": "open" | "shut"},
                           {"engine": name, "on": true | false}
    GET  /metrics          the card, in the four names the panel already reads

Who has the card. His face (douglas-avatar, a program of its own, started
and stopped by the owner as before) comes first: this worker only watches
whether it is drawing, and stops for it. Then work someone is waiting for
(interactive), which is never made to wait: it is taken at once or refused,
and Douglas does it on his own CPU. Then background work, which stops at a
boundary for the face, for a conversation, and for the owner's own use of
the machine (the programs in GPU_YIELD_TO, and what the thresholds below
call somebody else's load). Nothing shares: a lower rank stops.

The thresholds are not set here. Until they have been measured on the card
(tools/gpu-bench.py) and written into gpu.env, the rules that need them are
off, and /health says so.

Nothing it is sent is written down, and the journal has kinds, sizes and
timings, never words. Engines are given a folder of their own for anything
temporary; it is emptied after every job, however the job ended.

Every request needs the token (Authorization: Bearer) and has to come from
this machine or the tailnet, except /hello, which needs only the second.

Environment (gpu.env beside this file, or the process's own):
  GPU_BIND, GPU_PORT           where to listen                 (127.0.0.1, 9113)
  GPU_TOKEN                    what a caller must present
  GPU_ALLOW                    more networks that may ask, as CIDRs
  GPU_MACHINE                  what this machine is called under both
                               systems; the card's own id if not set
  GPU_ENGINES                  the engines to offer            (transcribe)
  GPU_TRANSCRIBE_PYTHON, _BACKEND, _MODEL, _DEVICE, _COMPUTE, _THREADS,
  GPU_TRANSCRIBE_MODEL_DIR     the transcription engine
  GPU_IMAGE_SERVER, GPU_IMAGE_MODEL_DIR
                               the image engine (engines/image.py), offered
                               when GPU_ENGINES names `image`: where
                               stable-diffusion.cpp's sd-server is, and the
                               models. It draws and edits (kinds draw, edit)
  GPU_IMAGE_DRAW, _DRAW_STEPS, _DRAW_GUIDANCE, _EDIT, _EDIT_STEPS, _PARTS,
  GPU_IMAGE_DEVICE, _ARGS, _TIMEOUT_S, _ASK_S, _BACKEND
                               which model draws and which edits ("recipe
                               file"), in how many steps; an empty
                               GPU_IMAGE_EDIT is a card that only draws
  GPU_IMAGE_FILL, _FILL_STEPS, _FILL_GUIDANCE
                               the model that paints where a mask is white
                               and leaves the rest ("recipe file"; kind
                               fill): not offered unless it is named
  GPU_OUTLINE_PYTHON, _BACKEND, _SAM, _SAM_CONFIG, _DETECTOR, _THREADS
                               the outline engine (engines/outline.py),
                               offered when GPU_ENGINES names `outline`:
                               who is in a picture and their outlines, and
                               a count of who is in one (kinds outline,
                               count). On the processor, not the card: a
                               Python of its own with torch, torchvision
                               and SAM 2, and the two weight files
  GPU_ENGINE_<NAME>_CMD, _KINDS, _NEEDS_MIB, _IDLE_S   any engine
  GPU_ENGINE_<NAME>_NEEDS_RAM_MIB
                               the machine's own memory an engine takes when
                               it starts: with less than that to be had it
                               is refused (no room), not started. Unset: not
                               looked at
  GPU_ENGINE_<NAME>_APART      1: never in memory with another engine that
                               stands apart; the other, which has no job, is
                               ended first. The image and outline engines
                               stand apart unless this says 0
  GPU_FACE_URL, GPU_FACE_TOKEN douglas-avatar on this machine, to watch
  GPU_YIELD_TO                 programs the background lane gives way to
  GPU_RESERVE_MIB              card memory left free when an engine starts
  GPU_BUSY_UTIL_PCT, GPU_BUSY_FOR_S, GPU_QUIET_FOR_S, GPU_LISTEN_S,
  GPU_BASELINE_MIB, GPU_FACE_MIB, GPU_FOREIGN_MIB
                               somebody else's load: unset until measured
  GPU_MAX_HOLD_S               how long a background job waits, held  (120)
"""
import ctypes
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import douglas_engine                              # noqa: E402 - from beside this file
from douglas_engine import Engine, EngineDied, EngineDown   # noqa: E402

V = 1                                  # the contract: /hello, /health, /capabilities, the job stream
NAME = "douglas-gpu"
MAX_BODY = 12_000_000                  # bytes: five minutes of 16 kHz speech; what the face allows a WAV
OS_NAME = {"win32": "windows", "linux": "linux", "darwin": "macos"}.get(sys.platform, sys.platform)
PRIORITIES = ("interactive", "background")
# Why the lane is shut, or a job not taken. The words are part of the contract.
WHYS = ("shut", "yield", "foreign", "face", "hold", "listening", "busy", "no engine", "no room",
        "too large", "engine")
# The reasons that last: a job held for one of these is given back at once
# and not kept waiting.
LASTING = ("shut", "yield", "foreign")
# The simulator and the game the greeting starts on this machine. To be
# confirmed against `tasklist` there; a name that matches nothing costs nothing.
YIELD_TO = "FlightSimulator2024.exe FlightSimulator.exe starwarssquadrons.exe"


def load_env() -> None:
    """gpu.env beside this file: KEY=value lines. The process's own win."""
    path = os.path.join(HERE, "gpu.env")
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


load_env()
E = os.environ.get


def number(key: str):
    """A setting that is a number, or None where nobody has set it."""
    try:
        return float(E(key, ""))
    except ValueError:
        return None


BIND, PORT = E("GPU_BIND", "127.0.0.1"), int(E("GPU_PORT", "9113"))
TOKEN = E("GPU_TOKEN", "")
MAX_HOLD_S = float(E("GPU_MAX_HOLD_S", "120"))
CANCEL_GRACE_S = float(E("GPU_CANCEL_GRACE_S", "10"))
BOOT = secrets.token_hex(6)            # this start of the worker; a new one after any restart
STARTED = time.time()
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Tailscale's addresses, and this machine.
NETS = [ipaddress.ip_network(n) for n in ("127.0.0.0/8", "::1/128", "100.64.0.0/10", "fd7a:115c:a1e0::/48")]
for _n in E("GPU_ALLOW", "").replace(",", " ").split():
    try:
        NETS.append(ipaddress.ip_network(_n, strict=False))
    except ValueError:
        pass


def log(msg: str) -> None:
    print(f"{NAME}: {msg}", file=sys.stderr, flush=True)


def may_ask(addr: str) -> bool:
    """Is this address this machine or the tailnet (or a network let in by hand)?"""
    try:
        ip = ipaddress.ip_address(addr.split("%")[0])
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return any(ip.version == n.version and ip in n for n in NETS)


def proof(token: str, nonce: str, machine: str, os_name: str, boot: str) -> str:
    """What /hello answers a nonce with. Only something that holds the token
    can make it, and it says nothing about the token."""
    msg = f"{NAME}|{V}|{nonce}|{machine}|{os_name}|{boot}".encode()
    return hmac.new(token.encode(), msg, hashlib.sha256).hexdigest()


# ── the card ─────────────────────────────────────────────────────────────

CARD_QUERY = "uuid,name,driver_version,memory.total,memory.used,memory.free,utilization.gpu,temperature.gpu"


def parse_card(text: str) -> dict:
    """One line of nvidia-smi's CSV for the query above. The first card
    only: this desk has one. A field the card will not report is None."""
    line = next((ln for ln in text.splitlines() if ln.strip()), "")
    f = [x.strip() for x in line.split(",")]
    if len(f) < 8:
        return {"present": False, "why": "nvidia-smi answered in a shape that was not expected"}

    def num(i):
        try:
            return float(f[i])
        except ValueError:
            return None
    return {"present": True, "uuid": f[0], "name": f[1], "driver": f[2], "mem_total_mib": num(3),
            "mem_used_mib": num(4), "mem_free_mib": num(5), "util_pct": num(6), "temp_c": num(7)}


class Card:
    """The card's readings, sampled on a thread: nvidia-smi takes up to a
    third of a second, and /health must never be the slow thing."""

    def __init__(self):
        self.cmd = E("GPU_CARD_CMD", "")           # something that answers as nvidia-smi does: the tests
        self.none = E("GPU_CARD", "") == "none"
        self.every = float(E("GPU_CARD_EVERY_S", "2"))
        self._got = {"present": False, "why": "not read yet"}
        self.heard = []                            # called with each reading

    def read(self) -> dict:
        if self.none:
            return {"present": False, "why": "no card here (GPU_CARD=none)"}
        argv = (shlex.split(self.cmd, posix=os.name != "nt") if self.cmd else
                ["nvidia-smi", f"--query-gpu={CARD_QUERY}", "--format=csv,noheader,nounits"])
        try:
            out = subprocess.run(argv, capture_output=True, text=True, timeout=4, creationflags=NO_WINDOW)
        except FileNotFoundError:
            return {"present": False, "why": "nvidia-smi is not installed"}
        except (OSError, subprocess.TimeoutExpired) as e:
            return {"present": False, "why": f"nvidia-smi: {type(e).__name__}"}
        if out.returncode != 0:
            return {"present": False, "why": f"nvidia-smi exited {out.returncode}"}
        got = parse_card(out.stdout)
        got["at"] = time.time()
        return got

    def sample(self) -> dict:
        self._got = got = self.read()
        for fn in self.heard:
            fn(got)
        return got

    def now(self) -> dict:
        return self._got

    def start(self) -> None:
        def loop():
            while True:
                time.sleep(self.every)
                try:
                    self.sample()
                except Exception as e:             # noqa: BLE001 - the reading is lost, not the thread
                    self._got = {"present": False, "why": type(e).__name__}
        threading.Thread(target=loop, daemon=True).start()


# ── the owner's own use of the machine ───────────────────────────────────

def running_programs() -> set:
    """The names of what is running here, in lower case."""
    cmd = E("GPU_APPS_CMD", "")
    try:
        if cmd:
            out = subprocess.run(shlex.split(cmd, posix=os.name != "nt"), capture_output=True, text=True,
                                 timeout=5, creationflags=NO_WINDOW).stdout
            return {ln.strip().lower() for ln in out.splitlines() if ln.strip()}
        if os.name == "nt":
            out = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                                 timeout=8, creationflags=NO_WINDOW).stdout
            return {ln.split('","')[0].strip('"').lower() for ln in out.splitlines() if ln.startswith('"')}
        names = set()
        for pid in os.listdir("/proc"):
            if pid.isdigit():
                try:
                    with open(f"/proc/{pid}/comm", encoding="utf-8", errors="replace") as f:
                        names.add(f.read().strip().lower())
                except OSError:
                    pass
        return names
    except (OSError, subprocess.SubprocessError):
        return set()


def yielding_to(wanted: list, running: set) -> list:
    """Which of the programs the lane gives way to are running. A name is
    met with or without .exe, and by its first 15 letters, which is all
    Linux keeps of one."""
    hit = []
    for name in wanted:
        n = name.lower()
        bare = n[:-4] if n.endswith(".exe") else n
        if n in running or bare in running or bare + ".exe" in running or bare[:15] in running:
            hit.append(name)
    return hit


class Apps:
    def __init__(self):
        self.wanted = E("GPU_YIELD_TO", YIELD_TO).split()
        self.every = float(E("GPU_APPS_EVERY_S", "5"))
        self.hit: list = []

    def sample(self) -> list:
        self.hit = yielding_to(self.wanted, running_programs()) if self.wanted else []
        return self.hit

    def start(self) -> None:
        def loop():
            while True:
                try:
                    self.sample()
                except Exception:                  # noqa: BLE001
                    pass
                time.sleep(self.every)
        threading.Thread(target=loop, daemon=True).start()


class Foreign:
    """Somebody else's load on the card, told from the card's own readings.

    By load: while nothing of ours is at work, a card that is busy for long
    enough is somebody else's, and stays so until it has been quiet for
    long enough. (While a job of ours runs the load says nothing, which is
    what the pause after each background job is for: GPU_LISTEN_S.)

    By memory: what the card has in use, less what it has with nothing
    running (the desktop), less what our own engines and the face are known
    to hold. More than a set amount left over is somebody else's.

    Every number here is a setting with no value until it has been measured
    on the card. Unset, the rule it belongs to is off."""

    def __init__(self, busy_util=None, busy_for=None, quiet_for=None, baseline_mib=None, foreign_mib=None):
        self.busy_util, self.busy_for = busy_util, busy_for
        self.quiet_for = quiet_for if quiet_for is not None else busy_for
        self.baseline_mib, self.foreign_mib = baseline_mib, foreign_mib
        self.by_load = self.by_memory = False
        self.unaccounted_mib = None
        self._busy = self._quiet = None

    @property
    def measured(self) -> bool:
        return (self.busy_util is not None and self.busy_for is not None) or (
            self.baseline_mib is not None and self.foreign_mib is not None)

    @property
    def foreign(self) -> bool:
        return self.by_load or self.by_memory

    def feed(self, now: float, util, idle: bool, mem_used=None, ours_mib: float = 0.0) -> bool:
        if self.baseline_mib is not None and mem_used is not None:
            self.unaccounted_mib = round(mem_used - self.baseline_mib - ours_mib)
            self.by_memory = self.foreign_mib is not None and self.unaccounted_mib > self.foreign_mib
        if self.busy_util is None or self.busy_for is None or util is None:
            self.by_load = False
        elif not idle:
            self._busy = self._quiet = None        # the load is ours, or the face's: it says nothing
        elif util >= self.busy_util:
            self._quiet = None
            self._busy = now if self._busy is None else self._busy
            if now - self._busy >= self.busy_for:
                self.by_load = True
        else:
            self._busy = None
            self._quiet = now if self._quiet is None else self._quiet
            if self.by_load and now - self._quiet >= (self.quiet_for or 0):
                self.by_load = False
        return self.foreign


def lane_state(*, switch: str, yielding: list, foreign: bool, face_busy: bool, hold_left: float,
               listening: bool = False) -> tuple:
    """Is the background lane open, and if not, why. The reasons that last
    are named first: they are what a screen should show."""
    if switch == "shut":
        return False, "shut"
    if yielding:
        return False, "yield"
    if foreign:
        return False, "foreign"
    if face_busy:
        return False, "face"
    if hold_left > 0:
        return False, "hold"
    if listening:
        return False, "listening"
    return True, ""


# ── his face: watched, not owned ─────────────────────────────────────────

class Face:
    """douglas-avatar on this machine, if it is running. It is the owner's
    to start and stop, as it was; all that is wanted of it here is whether
    it is drawing, so that everything else stops while it is."""

    def __init__(self):
        self.url, self.token = E("GPU_FACE_URL", "").rstrip("/"), E("GPU_FACE_TOKEN", "")
        self.every = float(E("GPU_FACE_EVERY_S", "0.25"))
        self._got = {"present": False}
        self._at = 0.0

    def read(self) -> dict:
        req = urllib.request.Request(self.url + "/health")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=1.5) as r:
                h = json.loads(r.read(20000))
        except (urllib.error.URLError, OSError, ValueError):
            return {"present": False}
        return {"present": True, "ok": bool(h.get("ok")), "busy": bool(h.get("busy")),
                "renderer": str(h.get("renderer", ""))[:40], "backend": str(h.get("backend", ""))[:40]}

    def sample(self) -> dict:
        self._got, self._at = self.read(), time.monotonic()
        return self._got

    def now(self) -> dict:
        return self._got

    @property
    def uses_card(self) -> bool:
        """Only the explicitly CPU-only robot is exempt from the GPU lease."""
        return bool(self._got.get("present")) and not (
            self._got.get("renderer") == "robot" and self._got.get("backend") == "cpu")

    @property
    def busy(self) -> bool:
        """GPU drawing, by a reading no older than two seconds."""
        return self.uses_card and bool(self._got.get("busy")) and time.monotonic() - self._at < 2.0

    def start(self) -> None:
        if not self.url:
            return

        def loop():
            while True:
                got = self.sample()
                time.sleep(self.every if got.get("present") else max(self.every, 2.0))
        threading.Thread(target=loop, daemon=True).start()


# ── engines ──────────────────────────────────────────────────────────────

def engines_from_env(tmp: str) -> dict:
    env = dict(os.environ, TMPDIR=tmp, TEMP=tmp, TMP=tmp)
    env.pop("GPU_TOKEN", None)                     # an engine has no use for it
    env.pop("GPU_FACE_TOKEN", None)
    out = {}
    for name in E("GPU_ENGINES", "transcribe").split():
        key = name.upper().replace("-", "_")
        cmd = E(f"GPU_ENGINE_{key}_CMD", "")
        kinds, idle_s = (name,), 600.0
        if cmd:
            argv = [sys.executable if a == "{python}" else a for a in shlex.split(cmd, posix=os.name != "nt")]
        elif name == "transcribe":
            argv = [E("GPU_TRANSCRIBE_PYTHON", sys.executable), os.path.join(HERE, "engines", "transcribe.py"),
                    "--backend", E("GPU_TRANSCRIBE_BACKEND", "faster-whisper"),
                    "--model", E("GPU_TRANSCRIBE_MODEL", "large-v3-turbo"),
                    "--device", E("GPU_TRANSCRIBE_DEVICE", "cuda")]
            for flag, k in (("--compute-type", "GPU_TRANSCRIBE_COMPUTE"), ("--threads", "GPU_TRANSCRIBE_THREADS"),
                            ("--model-dir", "GPU_TRANSCRIBE_MODEL_DIR")):
                if E(k):
                    argv += [flag, E(k)]
        elif name == "image":
            # Pictures: an image server of the engine's own, started at the
            # first job. A picture model fills the card, so it is not held
            # for long once nobody is asking (IDLE, below).
            argv = [sys.executable, "-I", os.path.join(HERE, "engines", "image.py"),
                    "--backend", E("GPU_IMAGE_BACKEND", "sd-server"),
                    "--server", E("GPU_IMAGE_SERVER", os.path.join(
                        HERE, "bin", "sd-server.exe" if os.name == "nt" else "sd-server")),
                    "--model-dir", E("GPU_IMAGE_MODEL_DIR", os.path.join(HERE, "models", "draw"))]
            for flag, k in (("--draw", "GPU_IMAGE_DRAW"), ("--draw-steps", "GPU_IMAGE_DRAW_STEPS"),
                            ("--draw-guidance", "GPU_IMAGE_DRAW_GUIDANCE"), ("--edit-steps", "GPU_IMAGE_EDIT_STEPS"),
                            ("--parts", "GPU_IMAGE_PARTS"), ("--device", "GPU_IMAGE_DEVICE"),
                            ("--server-args", "GPU_IMAGE_ARGS"), ("--timeout", "GPU_IMAGE_TIMEOUT_S"),
                            ("--ask-s", "GPU_IMAGE_ASK_S")):
                if E(k):
                    argv += [flag, E(k)]
            if E("GPU_IMAGE_EDIT") is not None:    # set and empty: a card that only draws
                argv += ["--edit", E("GPU_IMAGE_EDIT")]
            kinds, idle_s = ("draw",) if E("GPU_IMAGE_EDIT") == "" else ("draw", "edit"), 300.0
            if E("GPU_IMAGE_FILL"):                # filling only where a model for it is named
                argv += ["--fill", E("GPU_IMAGE_FILL")]
                for flag, k in (("--fill-steps", "GPU_IMAGE_FILL_STEPS"), ("--fill-guidance", "GPU_IMAGE_FILL_GUIDANCE")):
                    if E(k):
                        argv += [flag, E(k)]
                kinds += ("fill",)
        elif name == "outline":
            # Who is in a picture, outlined; and a count of who is in one.
            # On the processor: the card is the image engine's. Not held
            # for long once nobody asks: its models are some gigabytes.
            argv = [E("GPU_OUTLINE_PYTHON", sys.executable), "-I", os.path.join(HERE, "engines", "outline.py"),
                    "--backend", E("GPU_OUTLINE_BACKEND", "real")]
            for flag, k in (("--sam-weights", "GPU_OUTLINE_SAM"), ("--sam-config", "GPU_OUTLINE_SAM_CONFIG"),
                            ("--detector-weights", "GPU_OUTLINE_DETECTOR"), ("--threads", "GPU_OUTLINE_THREADS")):
                if E(k):
                    argv += [flag, E(k)]
            kinds, idle_s = ("outline", "count"), 180.0
        else:
            log(f"engine {name}: no GPU_ENGINE_{key}_CMD, so it is not offered")
            continue
        idle = number(f"GPU_ENGINE_{key}_IDLE_S")
        out[name] = Engine(name, argv, kinds=(E(f"GPU_ENGINE_{key}_KINDS", "") or " ".join(kinds)).split(),
                           needs_mib=number(f"GPU_ENGINE_{key}_NEEDS_MIB"),
                           idle_s=idle_s if idle is None else idle, env=env, log=log,
                           stall_s=float(E("GPU_ENGINE_STALL_S", "180")))
        # The machine's own memory, beside the card's. The image server
        # holds some 13 GB of it while a model is on the card, and the
        # outliner's models 2 GB more: on 2026-12-21, with both loaded on a
        # 30 GB workstation that had a desktop open, it ran out. So those
        # two are never loaded together, and neither is started where there
        # is not the memory for it.
        out[name].needs_ram_mib = number(f"GPU_ENGINE_{key}_NEEDS_RAM_MIB")
        out[name].apart = (E(f"GPU_ENGINE_{key}_APART") or ("1" if name in ("image", "outline") else "0")) == "1"
    return out


class MemoryStatus(ctypes.Structure):
    """What Windows' GlobalMemoryStatusEx fills in (MEMORYSTATUSEX)."""
    _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                ("total_phys", ctypes.c_uint64), ("avail_phys", ctypes.c_uint64),
                ("total_page", ctypes.c_uint64), ("avail_page", ctypes.c_uint64),
                ("total_virtual", ctypes.c_uint64), ("avail_virtual", ctypes.c_uint64),
                ("avail_extended", ctypes.c_uint64)]


def ram_available_mib():
    """The machine's own memory that a new program could have, in MiB, as
    the system reckons it; None where that cannot be read."""
    if os.name == "nt":
        try:
            m = MemoryStatus()
            m.length = ctypes.sizeof(m)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return int(m.avail_phys) // (1024 * 1024)
        except (OSError, AttributeError, ValueError):
            pass
        return None
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


# ── the worker ───────────────────────────────────────────────────────────

class Worker:
    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix="douglas-gpu-")
        self.card, self.face, self.apps = Card(), Face(), Apps()
        self.engines = engines_from_env(self.tmp)
        self.kinds = {k: e for e in self.engines.values() for k in e.kinds}
        self.reserve_mib = number("GPU_RESERVE_MIB")
        self.listen_s = number("GPU_LISTEN_S")
        self.foreign = Foreign(number("GPU_BUSY_UTIL_PCT"), number("GPU_BUSY_FOR_S"), number("GPU_QUIET_FOR_S"),
                               number("GPU_BASELINE_MIB"), number("GPU_FOREIGN_MIB"))
        self.face_mib = number("GPU_FACE_MIB")
        self.state_path = E("GPU_STATE", os.path.join(HERE, "gpu.state.json"))
        self.switch = self._kept().get("batch", "open")
        self.lock = threading.Lock()
        self.current = None                        # the job in hand
        self.hold_until, self.hold_why = 0.0, ""
        self.listen_until = 0.0
        self.counts = {"jobs": 0, "done": 0, "failed": 0, "cancelled": 0, "gave_up": 0, "held_s": 0.0,
                       "refused": {}}
        first = self.card.sample()
        self.machine = E("GPU_MACHINE", "") or (first.get("uuid") if first.get("present") else "") or (
            "host-" + hashlib.sha256(socket.gethostname().lower().encode()).hexdigest()[:12])
        self.card.heard.append(self._heard)

    # -- what the owner set, kept across a restart --------------------------

    def _kept(self) -> dict:
        try:
            with open(self.state_path, encoding="utf-8") as f:
                got = json.load(f)
            return got if isinstance(got, dict) else {}
        except (OSError, ValueError):
            return {}

    def _keep(self) -> None:
        try:
            tmp = self.state_path + ".part"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"batch": self.switch}, f)
            os.replace(tmp, self.state_path)
        except OSError as e:
            log(f"the switch was not kept ({type(e).__name__}); it holds until the next start")

    # -- the lane -----------------------------------------------------------

    def _heard(self, card: dict) -> None:
        idle = self.current is None and not self.face.busy
        ours = sum(e.needs_mib or 0 for e in self.engines.values() if e.loaded)
        if self.face.uses_card:
            ours += self.face_mib or 0
        self.foreign.feed(time.monotonic(), card.get("util_pct"), idle, card.get("mem_used_mib"), ours)

    def lane(self) -> tuple:
        now = time.monotonic()
        return lane_state(switch=self.switch, yielding=self.apps.hit, foreign=self.foreign.foreign,
                          face_busy=self.face.busy, hold_left=self.hold_until - now,
                          listening=now < self.listen_until)

    def hold(self, ttl: float, why: str) -> float:
        ttl = max(1.0, min(120.0, ttl))
        self.hold_until, self.hold_why = time.monotonic() + ttl, why[:40]
        return ttl

    def set_switch(self, batch: str) -> None:
        self.switch = batch
        self._keep()
        log(f"the background lane was {'shut' if batch == 'shut' else 'opened'} by the owner")

    # -- taking a job -------------------------------------------------------

    def refuse(self, why: str) -> None:
        self.counts["refused"][why] = self.counts["refused"].get(why, 0) + 1

    ram = staticmethod(ram_available_mib)

    def admit(self, job: str, kind: str, priority: str):
        """A place for this job, or None and why not. Nothing waits here but
        a job that is being put aside for this one: whether to wait for the
        card is Douglas's to decide."""
        engine = self.kinds.get(kind)
        if engine is None:
            return None, "no engine"
        if engine.down():
            return None, "engine"
        with self.lock:
            cur = self.current
            if cur is not None:
                if cur["job"] == job:
                    cur["cancel"] = cur["cancel"] or "replaced"    # asked for again: the old asking is over
                elif priority == "interactive" and cur["priority"] == "background":
                    cur["cancel"] = cur["cancel"] or "preempted"
                else:
                    return None, "busy"
        end = time.monotonic() + 3.0
        while self.current is not None and time.monotonic() < end:
            time.sleep(0.02)
        with self.lock:
            if self.current is not None:
                return None, "busy"
            ok, why = self.lane()
            if not ok and not (why == "listening" and priority == "interactive"):
                return None, why
            card = self.card.now()
            if (not engine.loaded and engine.needs_mib is not None and card.get("present")
                    and card.get("mem_free_mib") is not None
                    and card["mem_free_mib"] < engine.needs_mib + (self.reserve_mib or 0)):
                return None, "no room"
            if getattr(engine, "apart", False):
                # One job at a time, so the others have none: ended now,
                # and started again when next asked.
                for other in self.engines.values():
                    if other is not engine and getattr(other, "apart", False) and other.running:
                        other.stop("room made for " + engine.name)
            needs_ram = getattr(engine, "needs_ram_mib", None)
            if needs_ram is not None and not engine.running:
                have = self.ram()
                if have is not None and have < needs_ram:
                    return None, "no room"
            slot = {"job": job, "kind": kind, "priority": priority, "since": time.time(), "cancel": "",
                    "held": "", "done_s": 0.0, "engine": engine}
            self.current = slot
            self.counts["jobs"] += 1
            return slot, ""

    def run(self, slot: dict, params: dict, body: bytes, max_hold: float, emit) -> None:
        """The job, to its end. emit(msg) writes a line to the caller and
        says False once the caller has gone."""
        engine, t0 = slot["engine"], time.monotonic()
        said = {"at": 0.0, "gone": 0.0}

        def tell(msg: dict) -> None:
            said["at"] = time.monotonic()
            if not emit(msg) and not slot["cancel"]:
                slot["cancel"], said["gone"] = "gone", time.monotonic()

        def permit() -> bool:
            began = None
            while True:
                if slot["cancel"]:
                    return False
                ok, why = self.lane()
                if ok or why == "listening":       # listening keeps new work out, not this
                    if began is not None:
                        self.counts["held_s"] = round(self.counts["held_s"] + time.monotonic() - began, 1)
                    slot["held"] = ""
                    return True
                first, began = began is None, (time.monotonic() if began is None else began)
                slot["held"] = why
                if why in LASTING or time.monotonic() - began >= max_hold:
                    slot["cancel"] = "gave_up:" + why
                    return False
                if first or time.monotonic() - said["at"] > 2.0:
                    tell({"t": "held", "why": why})    # said at once, then now and again
                time.sleep(0.05)

        def on_line(msg: dict) -> None:
            if msg.get("t") == "segment" and isinstance(msg.get("end"), (int, float)):
                slot["done_s"] = msg["end"]
            tell(msg)

        def tick() -> None:
            if time.monotonic() - said["at"] > 5.0:
                tell({"t": "working"})
            if slot["cancel"]:
                slot.setdefault("cancel_at", time.monotonic())
                if time.monotonic() - slot["cancel_at"] > CANCEL_GRACE_S:
                    engine.kill("told to stop and did not", fault=False)

        try:
            try:
                last = engine.run(slot["job"], slot["kind"], params, body, permit, on_line, tick)
            except EngineDown as e:
                last = {"t": "failed", "why": f"engine: {e}", "retry": True}
            except EngineDied as e:
                last = ({"t": "stopped"} if slot["cancel"] else
                        {"t": "failed", "why": f"engine: {e}", "retry": True})
            took = time.monotonic() - t0
            if last.get("t") == "stopped":
                why = slot["cancel"]
                if why.startswith("gave_up:") or why == "preempted":
                    last = {"t": "gave_up", "why": why.partition(":")[2] or why}
                    self.counts["gave_up"] += 1
                else:
                    last = {"t": "cancelled", "why": why or "stopped"}
                    self.counts["cancelled"] += 1
            elif last.get("t") == "done":
                self.counts["done"] += 1
                work = float(last.get("work_s") or took)
                if last.get("audio_s") and work > 0:
                    last["speed"] = round(float(last["audio_s"]) / work, 2)    # times real time, at work
            else:
                self.counts["failed"] += 1
            last["took_s"] = round(took, 2)
            emit(last)
            log(f"{slot['kind']} {slot['priority']}: {len(body)} bytes, {last['t']}"
                + (f" ({last.get('why')})" if last.get("why") else "") + f" in {took:.1f} s")
        finally:
            self.sweep()
            if slot["priority"] == "background" and self.listen_s:
                self.listen_until = time.monotonic() + self.listen_s
            with self.lock:
                if self.current is slot:
                    self.current = None

    def cancel(self, job: str) -> bool:
        with self.lock:
            cur = self.current
            if cur is not None and cur["job"] == job:
                cur["cancel"] = cur["cancel"] or "cancelled"
                return True
        return False

    # -- housekeeping -------------------------------------------------------

    def sweep(self) -> None:
        """Nothing temporary outlives the job it was for."""
        try:
            for name in os.listdir(self.tmp):
                path = os.path.join(self.tmp, name)
                if os.path.isdir(path) and not os.path.islink(path):
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    try:
                        os.remove(path)
                    except OSError:
                        pass
        except OSError:
            pass

    def tend(self) -> None:
        """Idle engines end; and while the card is the owner's, an engine
        that is not at work gives its memory back at once."""
        ok, why = self.lane()
        for e in self.engines.values():
            if not ok and why in LASTING and e.running and e.state == "ready" and self.current is None:
                e.stop(f"the lane is shut ({why})")
            else:
                e.reap()

    def start(self) -> None:
        self.card.start()
        self.face.start()
        self.apps.start()

        def loop():
            while True:
                time.sleep(float(E("GPU_TEND_EVERY_S", "5")))
                try:
                    self.tend()
                except Exception as e:             # noqa: BLE001
                    log(f"tending failed: {type(e).__name__}")
        threading.Thread(target=loop, daemon=True).start()

    def close(self) -> None:
        for e in self.engines.values():
            e.stop("the worker is stopping")
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- what it says of itself ---------------------------------------------

    def ident(self) -> dict:
        return {"v": V, "worker": NAME, "machine": self.machine, "name": socket.gethostname(),
                "os": OS_NAME, "boot": BOOT}

    def health(self) -> dict:
        ok, why = self.lane()
        cur = self.current
        card = dict(self.card.now())
        card.pop("uuid", None)                     # the machine's id says it once
        out = self.ident()
        out.update({
            "started": round(STARTED, 1), "now": round(time.time(), 1), "card": card,
            "engines": {n: e.info() for n, e in self.engines.items()},
            "face": dict(self.face.now(), busy=self.face.busy, watched=bool(self.face.url)),
            "lane": {"open": ok, "why": why, "switch": self.switch,
                     "hold_s": round(max(0.0, self.hold_until - time.monotonic()), 1),
                     "yielding_to": list(self.apps.hit), "foreign": self.foreign.foreign,
                     "foreign_by": [w for w, on in (("load", self.foreign.by_load),
                                                    ("memory", self.foreign.by_memory)) if on],
                     "unaccounted_mib": self.foreign.unaccounted_mib},
            "job": None if cur is None else {
                "id": cur["job"], "kind": cur["kind"], "priority": cur["priority"],
                "since": round(cur["since"], 1), "held": cur["held"], "done_s": cur["done_s"]},
            "thresholds": {"reserve_mib": self.reserve_mib, "busy_util_pct": self.foreign.busy_util,
                           "busy_for_s": self.foreign.busy_for, "quiet_for_s": self.foreign.quiet_for,
                           "baseline_mib": self.foreign.baseline_mib, "foreign_mib": self.foreign.foreign_mib,
                           "face_mib": self.face_mib, "listen_s": self.listen_s,
                           "measured": self.foreign.measured},
            "counts": dict(self.counts, refused=dict(self.counts["refused"])),
        })
        return out

    def capabilities(self) -> dict:
        ok, why = self.lane()
        out = self.ident()
        kinds = {}
        for kind, e in self.kinds.items():
            info, down = e.info(), e.down()
            there = not down                       # one that failed is offered again once it has been left alone
            kinds[kind] = {"engine": e.name, "available": there and ok,
                           "why": "" if there and ok else (why if there else (
                               "switched off" if info["off"] else "engine")),
                           "state": info["state"], "needs_mib": e.needs_mib, "max_bytes": MAX_BODY,
                           **{k: info[k] for k in ("model", "device", "compute", "backend", "speed") if k in info}}
        out["kinds"] = kinds
        return out

    def metrics(self) -> str:
        c = self.card.now()
        if not c.get("present"):
            return f"# no GPU reading: {c.get('why', 'unknown')}\n"
        lines = []
        for name, help_, v in (
                ("gpu_temperature_celsius", "GPU core temperature.", c.get("temp_c")),
                ("gpu_utilization_percent", "GPU busy percentage.", c.get("util_pct")),
                ("gpu_memory_used_bytes", "VRAM in use.", None if c.get("mem_used_mib") is None
                 else c["mem_used_mib"] * 1048576),
                ("gpu_memory_total_bytes", "VRAM fitted.", None if c.get("mem_total_mib") is None
                 else c["mem_total_mib"] * 1048576)):
            if v is not None:
                lines += [f"# HELP {name} {help_}", f"# TYPE {name} gauge", f"{name} {v:.3f}".rstrip("0").rstrip(".")]
        return "\n".join(lines) + "\n"


WORKER = None                                      # made in main(), or by a test


# ── http ─────────────────────────────────────────────────────────────────

JOB_ID = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
NONCE = re.compile(r"^[A-Za-z0-9]{8,128}$")


class Handler(BaseHTTPRequestHandler):
    server_version = NAME
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):                     # what matters is logged where it happens
        pass

    def _from_ok(self) -> bool:
        return may_ask(self.client_address[0])

    def _ok(self) -> bool:
        if not self._from_ok():
            return False
        if not TOKEN:
            return self.client_address[0] in ("127.0.0.1", "::1")
        scheme, _, value = (self.headers.get("Authorization") or "").partition(" ")
        return scheme.lower() == "bearer" and hmac.compare_digest(value.strip().encode(), TOKEN.encode())

    def _json(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _body(self, most: int):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > most:
            self.close_connection = True
            return None
        raw = self.rfile.read(n) if n else b""
        return raw if len(raw) == n else None

    def _asked(self) -> dict:
        raw = self._body(4096)
        try:
            got = json.loads(raw or b"{}")
        except ValueError:
            return {}
        return got if isinstance(got, dict) else {}

    def do_GET(self):                              # noqa: N802
        url = urlparse(self.path)
        if url.path == "/hello":
            if not self._from_ok():
                return self._json(403, {"error": "forbidden"})
            nonce = (parse_qs(url.query).get("nonce") or [""])[0]
            out = WORKER.ident()
            if TOKEN and NONCE.match(nonce):
                out["proof"] = proof(TOKEN, nonce, out["machine"], out["os"], out["boot"])
            return self._json(200, out)
        if not self._ok():
            return self._json(403, {"error": "forbidden"})
        if url.path == "/health":
            return self._json(200, WORKER.health())
        if url.path == "/capabilities":
            return self._json(200, WORKER.capabilities())
        if url.path == "/metrics":
            data = WORKER.metrics().encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return None
        return self._json(404, {"error": "not found"})

    def do_POST(self):                             # noqa: N802
        url = urlparse(self.path)
        if not self._ok():
            self.close_connection = True
            return self._json(403, {"error": "forbidden"})
        if url.path == "/jobs":
            return self._job()
        if url.path == "/jobs/cancel":
            self._body(0)
            return self._json(200, {"ok": True, "cancelled": WORKER.cancel(self.headers.get("X-Job") or "")})
        if url.path == "/hold":
            a = self._asked()
            try:
                ttl = float(a.get("ttl_s", 10))
            except (TypeError, ValueError):
                ttl = 10.0
            return self._json(200, {"ok": True, "ttl_s": WORKER.hold(ttl, str(a.get("why", "")))})
        if url.path == "/engines":
            a = self._asked()
            if a.get("batch") in ("open", "shut"):
                WORKER.set_switch(a["batch"])
            e = WORKER.engines.get(str(a.get("engine", "")))
            if e is not None and isinstance(a.get("on"), bool):
                e.switch(a["on"])
            elif "engine" in a and e is None:
                return self._json(404, {"ok": False, "why": "no engine"})
            h = WORKER.health()
            return self._json(200, {"ok": True, "lane": h["lane"], "engines": h["engines"]})
        self.close_connection = True
        return self._json(404, {"error": "not found"})

    def _job(self) -> None:
        self.close_connection = True               # one job, one connection
        job, kind = self.headers.get("X-Job") or "", self.headers.get("X-Kind") or ""
        priority = self.headers.get("X-Priority") or "background"
        try:
            params = json.loads(self.headers.get("X-Params") or "{}")
            max_hold = float(self.headers.get("X-Max-Hold") or MAX_HOLD_S)
        except ValueError:
            params, max_hold = None, 0.0
        if not JOB_ID.match(job) or priority not in PRIORITIES or not isinstance(params, dict):
            return self._json(400, {"ok": False, "why": "bad request"})
        body = self._body(MAX_BODY)
        if body is None:
            WORKER.refuse("too large")
            return self._json(413, {"ok": False, "why": "too large", "max_bytes": MAX_BODY})
        if priority == "interactive":
            max_hold = 0.0                         # someone is waiting: it does not wait here
        slot, why = WORKER.admit(job, kind, priority)
        if slot is None:
            WORKER.refuse(why)
            return self._json(409, {"ok": False, "why": why,
                                    "retry_after": round(max(1.0, WORKER.hold_until - time.monotonic()), 1)})
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.connection.settimeout(20)

        def emit(msg: dict) -> bool:
            try:
                self.wfile.write(json.dumps(msg).encode() + b"\n")
                self.wfile.flush()
                return True
            except OSError:
                return False

        emit(dict(WORKER.ident(), t="accepted", job=job, engine=slot["engine"].name))
        WORKER.run(slot, params, body, max_hold, emit)


def main() -> None:
    global WORKER
    if "--check" in sys.argv:                      # what it would say of the card and its engines, and out
        w = Worker()
        print(json.dumps({"ident": w.ident(), "card": w.card.now(),
                          "engines": {n: {"argv": e.argv, "kinds": e.kinds} for n, e in w.engines.items()},
                          "yield_to": w.apps.wanted, "running_now": w.apps.sample()}, indent=2))
        w.close()
        return
    if BIND not in ("127.0.0.1", "::1", "localhost") and not TOKEN:
        sys.exit(f"{NAME}: GPU_TOKEN is needed to listen anywhere but loopback")
    WORKER = Worker()
    WORKER.start()
    srv = ThreadingHTTPServer((BIND, PORT), Handler)
    srv.daemon_threads = True

    def stop(*_):                                  # systemd's stop, or the task being ended
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    log(f"listening on {BIND}:{PORT} as {WORKER.machine} ({OS_NAME}), engines: {', '.join(WORKER.engines) or 'none'}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        WORKER.close()


if __name__ == "__main__":
    main()
