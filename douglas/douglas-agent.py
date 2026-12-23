#!/usr/bin/env python3
"""douglas-agent — Douglas's one window for the Flight Deck panel.

Runs ON DOUGLAS (the GEEKOM A9 Mega inference box), installed by
douglas/setup.sh as the douglas-agent systemd unit. Stdlib only.

    GET  /status?token=<t>   one JSON: host, GPU and model-server metrics,
                             disks, services, model files, what is installed,
                             voice-pipeline state, the recent transcript
    POST /ptt?token=<t>      {"action":"start|stop|cancel","via":"deck"}
                             relayed to the voice pipeline's own PTT endpoint
    POST /say?token=<t>      {"text":"...","via":"deck|phone","speak":false,
                              "image":"<base64>"}  (the picture is optional)
                             a typed turn, relayed to the pipeline's /say
    POST /hear?token=<t>     {"audio":"<base64 16-bit mono PCM>","rate":16000,
                              "via":"phone","id":"..."}
                             a turn recorded on a phone's own microphone,
                             relayed to the pipeline's /hear
    POST /mute?token=<t>     {"on":true|false}  the house's microphone muted,
                             or not: the owner's switch, relayed to the
                             pipeline, which keeps it across a restart
    POST /approval?token=<t> {"id":"<number>","yes":true|false,"via":"deck|phone"}
                             the owner's answer, on one of their screens, to
                             the change that is waiting; relayed to the
                             pipeline's /approve
    POST /page?token=<t>     {"id":"<number>","do":"ack","via":"deck|phone"}
                             the owner saying they have seen a page about it,
                             or {"id":..,"do":"sent","to":1,"of":2}, Mission
                             Control saying how many phones it reached. Never
                             an answer: a body with a yes in it is refused
    GET  /voice?token=<t>    the conversation in a few words, read from one
                             file: his state, whether a change is waiting
                             (its number and its times, never what it is),
                             and whether a page about it is still to go out
    GET  /picture?token=<t>&id=<id>
                             a picture Douglas drew, by the id its transcript
                             line carries ("image"); relayed from the pipeline
    GET  /speech?token=<t>&id=<id>
                             the reply to that turn as a WAV, for the phone
                             to play; JSON saying where it stands until then
    GET  /transcript?token=<t>&before=<ts>&limit=<n>
                             older lines of the conversation, for a screen
                             scrolled up past what /status carries
    GET  /memory?token=<t>&op=list|get|events|stats[&kind=&status=&q=&limit=&offset=&id=]
                             what Douglas remembers and the record of what
                             he did, for the owner to read
    POST /memory?token=<t>   {"op":"correct|add|delete|restore|purge", ...}
                             the owner puts a memory right or takes it away
    GET  /retro?token=<t>&op=capabilities|storage|devices|images|jobs|...
                             Retro Lab, for the owner to read: the archive,
                             the drives that are connected, the jobs
    POST /retro?token=<t>    {"op":"acquire|import|cancel|retry|keep|remove|...", ...}
                             the owner has a drive imaged, an image brought
                             in or uploaded in pieces, a job stopped, a
                             master removed
    GET  /retro/file?token=<t>&what=file|pdf|preview|media|master|bundle|save&id=<n>
    GET  /retro/screen?token=<t>&id=<machine>[&one=1]
        The screen of a running machine, live: one picture after another
        (multipart/x-mixed-replace), for as long as it runs and is watched.
        With one=1, its newest picture and no more: for a screen that asks
        again and again instead.
    GET  /retro/sound?token=<t>&id=<machine>[&wav=1]
        What it plays, live: plain samples, 16 bits, one channel.
                             one recovered file, its PDF, an image or a zip
                             of several, as it is, for the owner to keep
    GET  /compute?token=<t>&op=overview|jobs[&state=&limit=]
                             the workstation's card and the work sent to it,
                             as douglas-compute keeps it: which system the
                             workstation is in, whether its card is to be
                             had and why not, what is under way and where,
                             what waits, what was done on Douglas instead.
                             Numbers and reasons, never what was said.
                             /status carries the short of it.
    POST /compute?token=<t>  {"op":"card","on":false} the card not used at
                             all, whichever system the workstation is in;
                             {"op":"lane","batch":"shut"} the worker's own
                             switch, kept there for the system it is in
                             now; and {"op":"cancel|forget|look", ...}
    GET  /secretary?token=<t>&op=overview|session|transcript|summary[&id=]
                             meetings recorded and written down by
                             douglas-secretary: which are kept, what was
                             said in one and when, its summary and what is
                             proposed from it. /status carries the short of
                             it: whether one is being recorded and for how
                             long, with no title and nothing that was said.
                             op=export&id=[&what=all|notes|transcript] is
                             one of them as a PDF, in base64, with a name
                             for the file: made when asked for, kept nowhere.
    POST /secretary?token=<t>  {"op":"start","id":"...","consent":true} a
                             recording begun by the screen that holds the
                             microphone; {"op":"piece","n":0,"audio":"<base64>"}
                             its sound; pause, resume, bookmark, stop,
                             finish, cancel, delete, title, private, again,
                             summarize; and {"op":"approve|dismiss","n":0}.
                             A yes is the one way a word of a meeting
                             reaches his memory: written through the
                             memory's owner door, as the owner's own note.
    GET  /capabilities?token=<t>
                             what Douglas can do right now: the list his own
                             pipeline keeps and writes beside its state file
                             (see douglas_capabilities.py), whole, with what
                             changed in it lately. /status carries the short
                             of it: how many work, how many do not, and the
                             last few changes.
    GET  /health             200 "ok" — liveness, no token, no data

Everything it reports is read at request time from where it already lives:
/proc and /sys for the machine, llama.cpp's /health, /metrics, /props and
/v1/models for the model, and two files the voice pipeline owns for the
conversation. It invents nothing: a value it cannot read is null, never 0,
because "idle" and "unknown" are different facts on the panel.

The machine's part of that (everything but the conversation) is also given
to the programs on this machine that ask for it, at a socket of its own
(douglas-agent-vitals.socket): one reading for each connection and nothing
else. That is how Douglas can say how his own machine is doing without
holding this agent's token, which also opens his conversation and his
memory. Nothing can be asked for there and nothing changed: whatever is
sent to it is not read.

It also keeps watch. Every twenty seconds it holds what it has just read of
this machine, and what Mission Control on the Pi says of the others
(FLEET_URL, with the read token), against a handful of rules: a machine that
should answer and does not, one that is too hot, a service that should be
running and is not or keeps being started again, a disk nearly full, a task
left open for days. What a rule finds is a notice, kept by douglas-memory
(the owner's door): one for a thing for as long as it holds, raised only
once it has held for a while and cleared only once it has been gone for a
while, so that a reading that flickers raises nothing. No model is asked
anything, and nothing is acted on: a notice is a sentence on a screen.

What Douglas remembers is kept by douglas-memory, which has two doors: one
for Douglas, and one for the owner, which is the one this has the key to
(MEMORY_OWNER_SOCKET, a socket this unit's group may open). So the owner's
screen can read, correct and delete what he remembers, and he cannot.

The voice pipeline contract (whatever implements DougVoice's brain):
    VOICE_STATE_FILE   JSON {"state": "idle|listening|thinking|speaking",
                             "satellite": bool, "eyes": bool, "shot": <pixels>,
                             "ts": <epoch>, "last_turn": <epoch>}
                       rewritten on every change and at least every 10 s;
                       older than VOICE_STALE_S reads as no pipeline.
    TRANSCRIPT_FILE    JSONL, one {"ts", "who": "user|douglas", "text",
                       "via": "voice|chat|deck"} per turn, appended.
    VOICE_PTT_URL      accepts the same POST body as /ptt here.

Config comes from the environment (systemd EnvironmentFile=/etc/douglas/agent.env).
Same trust model as the workstation's boot agents: a shared token, fine on a
home LAN and a tailnet, not something to put on the internet.
"""

from __future__ import annotations

import base64
import glob
import hashlib
import hmac
import json
import math
import os
import re
import socket
import struct
import subprocess
import sys
import threading
import importlib.util
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

PORT = int(os.environ.get("DOUGLAS_AGENT_PORT", "9111"))
TOKEN = os.environ.get("DOUGLAS_AGENT_TOKEN", "")
LLM_URL = os.environ.get("LLM_URL", "http://127.0.0.1:8081").rstrip("/")
VOICE_STATE_FILE = os.environ.get("VOICE_STATE_FILE", "/run/douglas/voice.json")
SAY_BODY_MAX = 12 * 1024 * 1024          # a typed turn may carry a picture
SAY_MAX = 60000                          # characters of one typed turn: what the pipeline takes
# A line of the record as a screen is given it. It was cut at 2,000
# characters, which a long answer of his is well past. What /status carries
# of the record is also held to a size (STATUS_TEXT_MAX), because the deck
# reads no more than a quarter megabyte of it: the newest lines that fit,
# and the earlier ones are asked for as the screen scrolls up.
LINE_MAX = 20000
STATUS_TEXT_MAX = 120000                 # bytes, as it goes over the wire: a curly quote is six of them
HEAR_BODY_MAX = 6 * 1024 * 1024          # a recording from a phone, as base64
SPEECH_MAX = 8 * 1024 * 1024             # a reply's audio on its way back
PICTURE_MAX = 16 * 1024 * 1024           # a picture he drew, on its way to a screen
PICTURE_ID = re.compile(r"p-[0-9a-f]{12}")
VOICE_STALE_S = float(os.environ.get("VOICE_STALE_S", "30"))
# What he can do, as the pipeline writes it for the programs that only read.
CAPABILITIES_FILE = os.environ.get("CAPABILITIES_FILE") or os.path.join(
    os.path.dirname(VOICE_STATE_FILE) or ".", "capabilities.json")
TRANSCRIPT_FILE = os.environ.get("TRANSCRIPT_FILE", "/var/lib/douglas/transcript.jsonl")
TRANSCRIPT_TURNS = int(os.environ.get("TRANSCRIPT_TURNS", "40"))
VOICE_PTT_URL = os.environ.get("VOICE_PTT_URL", "")
MEMORY_OWNER_SOCKET = os.environ.get("MEMORY_OWNER_SOCKET", "")
# The door of douglas-switch: where the owner's screens switch his tools on and off.
SWITCH_SOCKET = os.environ.get("SWITCH_SOCKET", "")
MEMORY_BODY_MAX = 240 * 1024              # a correction is a sentence or two
# The owner's door of douglas-retro: Retro Lab, for Mission Control.
RETRO_OWNER_SOCKET = os.environ.get("RETRO_OWNER_SOCKET", "")
RETRO_BODY_MAX = 2 * 1024 * 1024         # a megabyte of an upload, as base64, and its envelope
RETRO_ANSWER_MAX = 8_000_000             # a picture of a running machine's screen comes this way
MEMORY_ANSWER_MAX = 240_000              # what the panel's relay will carry on
# The owner's door of douglas-compute: the workstation's card and the work
# sent to it, for Mission Control.
COMPUTE_OWNER_SOCKET = os.environ.get("COMPUTE_OWNER_SOCKET", "")
COMPUTE_ANSWER_MAX = 400_000             # two hundred jobs, in numbers
# The owner's door of douglas-secretary: meetings recorded, what was said in
# them and what was made of it, for the owner's own screens.
SECRETARY_OWNER_SOCKET = os.environ.get("SECRETARY_OWNER_SOCKET", "")
SECRETARY_ANSWER_MAX = 900_000           # a thousand lines of a transcript
SECRETARY_EXPORT_MAX = 4_500_000         # a whole meeting as a document, in base64
SECRETARY_BODY_MAX = 2 * 1024 * 1024     # forty seconds of sound, as base64, and its envelope
# What this machine is asked about itself, beyond the meters: the services
# worth knowing the health of, the file systems worth knowing the room on,
# where the model files are and where the programs are installed.
AGENT_UNITS = tuple((os.environ.get("AGENT_UNITS") or
                     "llama-server llama-eyes douglas-voice douglas-memory douglas-work douglas-job douglas-retro "
                     "douglas-compute douglas-secretary douglas-gallery douglas-studio douglas-tts douglas-draw douglas-agent douglas-chatgpt douglas-mcp open-webui "
                     "wyoming-whisper wyoming-piper").split())
AGENT_DISKS = tuple((os.environ.get("AGENT_DISKS") or "/ /srv/models").split())
MODELS_DIR = os.environ.get("MODELS_DIR", "/srv/models")
PROGRAMS_DIR = os.environ.get("PROGRAMS_DIR", "/opt/douglas")
SYSTEMCTL = os.environ.get("SYSTEMCTL", "/usr/bin/systemctl")
VITALS_SOCKET = os.environ.get("VITALS_SOCKET", "")     # run by hand: the socket is made here
# The watch (see the top of this file). On when there is somewhere to keep a
# notice, and not switched off.
WATCH = os.environ.get("WATCH", "1") != "0"
WATCH_EVERY_S = float(os.environ.get("WATCH_EVERY_S", "20"))
FLEET_URL = os.environ.get("FLEET_URL", "")              # Mission Control's view of the fleet, on the Pi
FLEET_TOKEN = os.environ.get("FLEET_TOKEN", "")          # the read token for it, which opens nothing else
# Machines that should always answer, besides the Pi itself. Not the
# workstation and not the laptops: those being off is an ordinary evening.
WATCH_ALWAYS_ON = tuple((os.environ.get("WATCH_ALWAYS_ON") or "dougvoice").split())
# Too hot, in degrees C: a warning past the first figure, critical past the second.
WATCH_HOT = {k: tuple(float(x) for x in v.split("/")) for k, _, v in (
    p.partition("=") for p in (os.environ.get("WATCH_HOT") or
                               "douglas=92/100 node1=75/82 workstation=85/92").split())}
# A disk nearly full, in per cent free: a warning under the first, critical under the second.
WATCH_DISK = tuple(float(x) for x in (os.environ.get("WATCH_DISK") or "10/5").split("/"))
# Services whose being down is critical; any other is a warning.
WATCH_CRITICAL = set((os.environ.get("WATCH_CRITICAL") or
                      "llama-server douglas-voice douglas-memory deck-api").split())
WATCH_TASK_DAYS = float(os.environ.get("WATCH_TASK_DAYS", "7"))   # a task left open this long is said so
# The workstation's card not answering for this long is said: changing from
# one system to the other takes a couple of minutes, and that is not news.
WATCH_CARD_AWAY_S = float(os.environ.get("WATCH_CARD_AWAY_S", "600"))
WATCH_QUEUE_S = float(os.environ.get("WATCH_QUEUE_S", "1800"))    # work that has waited this long is said so
SYS = os.environ.get("SYSFS_ROOT", "/sys")     # overridable for tests
PROC = os.environ.get("PROCFS_ROOT", "/proc")

PROM_LINE = re.compile(r'^([a-zA-Z_:][a-zA-Z0-9_:]*)(\{[^}]*\})?\s+(\S+)')


# ── machine ──────────────────────────────────────────────────────────────

def _read(path: str) -> str | None:
    try:
        with open(path, encoding="ascii", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return None


def _int(path: str) -> int | None:
    v = _read(path)
    try:
        return int(v) if v is not None else None
    except ValueError:
        return None


class CpuMeter:
    """Busy % between two /proc/stat reads. The first call has no interval
    to measure and says so with None rather than a made-up 0."""

    def __init__(self) -> None:
        self._prev: tuple[int, int] | None = None
        self._lock = threading.Lock()

    def sample(self) -> float | None:
        line = (_read(f"{PROC}/stat") or "").splitlines()[:1]
        if not line or not line[0].startswith("cpu "):
            return None
        vals = [int(x) for x in line[0].split()[1:]]
        idle = vals[3] + (vals[4] if len(vals) > 4 else 0)   # idle + iowait
        total = sum(vals[:8])
        with self._lock:
            prev, self._prev = self._prev, (idle, total)
        if prev is None or total <= prev[1]:
            return None
        d_total, d_idle = total - prev[1], idle - prev[0]
        return round(100.0 * (d_total - d_idle) / d_total, 1)


CPU = CpuMeter()


class Kept:
    """A reading that costs something to take (a process started, a folder
    walked, files hashed), taken again only once it is that many seconds old.
    The panel asks every two seconds; the answer to "which model files are
    on the disk" does not change that often."""

    def __init__(self, take, seconds: float) -> None:
        self.take, self.seconds = take, seconds
        self.at, self.value = 0.0, None
        self.lock = threading.Lock()

    def __call__(self):
        with self.lock:
            if not self.at or time.monotonic() - self.at >= self.seconds:
                self.value, self.at = self.take(), time.monotonic()
            return self.value


def _cpu_name() -> str | None:
    for line in (_read(f"{PROC}/cpuinfo") or "").splitlines():
        if line.startswith("model name"):
            return " ".join(line.partition(":")[2].split()) or None
    return None


CPU_NAME = Kept(_cpu_name, 3600)


def host_metrics() -> dict:
    mem = {}
    for line in (_read(f"{PROC}/meminfo") or "").splitlines():
        k, _, rest = line.partition(":")
        try:
            mem[k] = int(rest.split()[0]) * 1024
        except (ValueError, IndexError):
            pass
    total, avail = mem.get("MemTotal"), mem.get("MemAvailable")
    up = (_read(f"{PROC}/uptime") or "").split()
    load = (_read(f"{PROC}/loadavg") or "").split()
    try:
        load1 = float(load[0]) if load else None
    except ValueError:
        load1 = None
    return {
        "cpu": CPU_NAME(),
        "cores": os.cpu_count(),
        "kernel": os.uname().release,
        "load": load1,
        "cpu_pct": CPU.sample(),
        "mem_total_bytes": total,
        "mem_used_bytes": total - avail if total and avail is not None else None,
        "uptime_s": float(up[0]) if up else None,
        "temp_c": apu_temp(),
        "power_w": gpu_power(),
    }


def _hwmons(name: str) -> list[str]:
    return [d for d in sorted(glob.glob(f"{SYS}/class/hwmon/hwmon*"))
            if _read(f"{d}/name") == name]


def apu_temp() -> float | None:
    """k10temp's Tctl is the package's own reading; amdgpu's edge sensor is
    the fallback on kernels that do not expose k10temp for this part."""
    for name in ("k10temp", "amdgpu"):
        for d in _hwmons(name):
            v = _int(f"{d}/temp1_input")
            if v is not None:
                return round(v / 1000, 1)
    return None


def gpu_power() -> float | None:
    """amdgpu's socket power — on an APU that is the whole package."""
    for d in _hwmons("amdgpu"):
        for f in ("power1_average", "power1_input"):
            v = _int(f"{d}/{f}")
            if v is not None:
                return round(v / 1_000_000, 1)
    return None


def gpu_metrics() -> dict:
    """The first AMD GPU's busy % and memory. On Strix Halo the model sits in
    GTT (shared system memory) as much as in the BIOS-carved VRAM, so both
    pools are reported and the panel adds them up."""
    for card in sorted(glob.glob(f"{SYS}/class/drm/card[0-9]*/device")):
        if _read(f"{card}/vendor") != "0x1002":
            continue
        return {
            "busy_pct": _int(f"{card}/gpu_busy_percent"),
            "vram_used_bytes": _int(f"{card}/mem_info_vram_used"),
            "vram_total_bytes": _int(f"{card}/mem_info_vram_total"),
            "gtt_used_bytes": _int(f"{card}/mem_info_gtt_used"),
            "gtt_total_bytes": _int(f"{card}/mem_info_gtt_total"),
        }
    return {}


def disks() -> list[dict]:
    """How full the file systems worth knowing about are: each once, however
    many of the paths asked about are on it."""
    out, seen = [], set()
    for path in AGENT_DISKS:
        try:
            st, dev = os.statvfs(path), os.stat(path).st_dev
        except OSError:
            continue
        if dev in seen:
            continue
        seen.add(dev)
        total = st.f_blocks * st.f_frsize
        out.append({"path": path, "total_bytes": total, "free_bytes": st.f_bavail * st.f_frsize,
                    "used_bytes": total - st.f_bfree * st.f_frsize})
    return out


def _units() -> list[dict] | None:
    """Douglas's services: which are up, since when, and how many times
    systemd has had to start each again. Asked of systemd with one fixed
    command: the unit names are this program's own list, never a caller's.
    None when systemd cannot be asked, which is not the same as none up."""
    try:
        ran = subprocess.run(
            [SYSTEMCTL, "show", *[u + ".service" for u in AGENT_UNITS], "-p",
             "Id,LoadState,ActiveState,SubState,NRestarts,ActiveEnterTimestampMonotonic,Result,UnitFileState"],
            capture_output=True, text=True, timeout=4, check=False)
        up = float((_read(f"{PROC}/uptime") or "0").split()[0])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None
    out = ran.stdout
    if ran.returncode and not out.strip():
        return None                               # systemd would not say: not known, which is not "none"
    units, now = [], time.time()
    for block in out.strip().split("\n\n"):
        p = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if not p.get("Id") or p.get("LoadState") != "loaded":
            continue                              # not installed on this machine
        try:
            since = now - (up - int(p.get("ActiveEnterTimestampMonotonic") or 0) / 1e6)
            restarts = int(p.get("NRestarts") or 0)
        except ValueError:
            since, restarts = None, None
        active = p.get("ActiveState") == "active"
        units.append({"unit": p["Id"].removesuffix(".service"), "state": p.get("ActiveState"),
                      "sub": p.get("SubState"), "restarts": restarts, "result": p.get("Result"),
                      # Whether it is meant to run at all: one that is switched
                      # off on purpose is not one that has gone down.
                      "enabled": p.get("UnitFileState") or None,
                      "since": round(since) if since and active else None})
    return units


def _models() -> list[dict]:
    """The model files on the disk, biggest first: what he could be run on,
    whether or not it is what he is running on now."""
    found = []
    base = MODELS_DIR.rstrip("/")
    for root, dirs, files in os.walk(base):
        if root[len(base):].count(os.sep) >= 3:
            dirs[:] = []
        for name in files:
            if not name.lower().endswith((".gguf", ".safetensors", ".onnx")):
                continue
            try:
                size = os.path.getsize(os.path.join(root, name))
            except OSError:
                continue
            if size >= 100 * 1024 * 1024:           # a model, not a config beside one
                found.append({"file": os.path.join(root, name)[len(base) + 1:], "bytes": size})
    return sorted(found, key=lambda m: -m["bytes"])[:40]


def _versions() -> list[dict]:
    """What is installed: each of Douglas's programs, when it was put there
    and the start of its checksum, which is what tells two versions apart."""
    out = []
    for path in sorted(glob.glob(f"{PROGRAMS_DIR}/*.py")):
        try:
            with open(path, "rb") as f:
                digest = hashlib.sha256(f.read(8_000_000)).hexdigest()[:12]
            out.append({"file": os.path.basename(path), "installed": round(os.path.getmtime(path)),
                        "sha": digest})
        except OSError:
            continue
    return out


UNITS, MODELS, VERSIONS = Kept(_units, 10), Kept(_models, 120), Kept(_versions, 120)


# ── model server ─────────────────────────────────────────────────────────

def _get(path: str, timeout: float = 2.0) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(f"{LLM_URL}{path}", timeout=timeout) as r:
            return r.status, r.read(512_000)
    except urllib.error.HTTPError as e:
        return e.code, b""
    except (urllib.error.URLError, OSError, ValueError):
        return 0, b""


def llm_metrics() -> dict:
    """llama.cpp, as it describes itself. Throughput needs the server started
    with --metrics; without it those fields are null, not zero."""
    code, _ = _get("/health")
    if code == 503:
        return {"state": "loading"}
    if code != 200:
        return {"state": "stopped"}
    out: dict = {"state": "running"}
    code, body = _get("/v1/models")
    if code == 200:
        try:
            data = json.loads(body).get("data") or []
            name = os.path.basename(str(data[0]["id"])) if data else None
            if name and name.lower().endswith(".gguf"):
                name = name[:-5]
            out["model"] = name
            meta = (data[0].get("meta") or {}) if data else {}
            if isinstance(meta, dict):              # how big a model it is, where the server says
                out["params"], out["size_bytes"] = meta.get("n_params"), meta.get("size")
        except (ValueError, KeyError, IndexError, AttributeError):
            pass
    code, body = _get("/props")
    if code == 200:
        try:
            props = json.loads(body)
            out["ctx"] = (props.get("default_generation_settings") or {}).get("n_ctx")
            out["slots"] = props.get("total_slots")       # conversations it can hold at once
            out["build"] = props.get("build_info")
            out["file"] = os.path.basename(str(props.get("model_path") or "")) or None
            seen = props.get("modalities")
            out["vision"] = bool(seen.get("vision")) if isinstance(seen, dict) else None
        except (ValueError, AttributeError):
            pass
    code, body = _get("/slots")
    if code == 200:
        try:                                        # how many are in use: never what is in them
            out["busy_slots"] = sum(1 for s in json.loads(body) if isinstance(s, dict) and s.get("is_processing"))
        except (ValueError, TypeError):
            pass
    code, body = _get("/metrics")
    if code == 200:
        prom = {}
        for line in body.decode("utf-8", "replace").splitlines():
            m = PROM_LINE.match(line.strip())
            if m and not line.startswith("#") and m.group(1) not in prom:
                try:
                    prom[m.group(1)] = float(m.group(3))
                except ValueError:
                    pass
        out["prompt_tps"] = prom.get("llamacpp:prompt_tokens_seconds")
        out["gen_tps"] = prom.get("llamacpp:predicted_tokens_seconds")
        rp = prom.get("llamacpp:requests_processing")
        rd = prom.get("llamacpp:requests_deferred")
        out["processing"] = int(rp) if rp is not None else None
        out["deferred"] = int(rd) if rd is not None else None
        for key, name in (("prompt_tokens", "llamacpp:prompt_tokens_total"),
                          ("predicted_tokens", "llamacpp:tokens_predicted_total")):
            out[key] = int(prom[name]) if name in prom else None     # since the server started
    return out


# ── conversation ─────────────────────────────────────────────────────────

def avatar_motion():
    """Tiny playback cue for the LCD. Both processes use this host's monotonic clock."""
    try:
        with open(VOICE_STATE_FILE + ".motion") as f:
            cue = json.loads(f.read(4096))
        age = int(1000*(time.monotonic()-cue["start"]))
        steps = cue["steps"]
        if 0 <= age < len(steps)*80 and re.fullmatch(r"[0-8]{1,3000}",steps):
            return {"turn":cue["turn"], "age_ms":age, "steps":steps}
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return {}


FACE_EXPRESSIONS = ("amused", "exasperated", "curious", "satisfied", "excited")


def job_word(job, now: float) -> str:
    """How his workshop job stands, in one word, for a face: "running";
    "done" or "failed" for a few seconds after it ends; else nothing. A job
    stopped, or finished with only part of what was asked, is nothing."""
    if not job:
        return ""
    if job.get("running"):
        return "running"
    ended = job.get("ended")
    report = job.get("report") or {}
    if not isinstance(ended, (int, float)) or not 0 <= now - ended < 4:
        return ""
    if report.get("state") == "done" and report.get("outcome") == "complete":
        return "done"
    if report.get("state") == "failed" or report.get("outcome") == "unmet":
        return "failed"
    return ""


def voice_brief() -> dict:
    """What the pipeline is doing in one word, and whether something of his
    is waiting for a yes. For a screen that only has to follow him (his
    face): /status gathers the whole machine, and this reads one file."""
    v = voice_state()
    # And, for Mission Control on the Pi, whether a page about it is still to
    # go out to the owner's phone ("due"), has gone ("sent") or was seen
    # ("acked"): one word, so that it can look often and cheaply. With it,
    # for the mark every screen shows while something waits: which change
    # (its number), since when and until when, and how the page stands.
    # Never what the change is, or why he rang.
    p = v.get("pending") or None
    # What his code editor has of his and has not come back with is told of
    # in the same few words, and marked as what it is ("what": "editor"): it
    # is not a change and "pending" is not true for it. A change that can be
    # answered comes first; the other is told of when that is settled.
    h = None if p else (v.get("handed") or None)
    w = p or h
    page = (w or {}).get("page") or {}
    # And, only while one is under way, that a meeting is being recorded:
    # for the mark every screen shows for as long as it goes on. How it
    # stands and for how long by the service's clock; no title, and nothing
    # of what is said in it.
    s = SECRETARY_SHORT()
    r = s.get("current") if isinstance(s, dict) and s.get("ok") else None
    # And, for a lamp that shows him at work: that a tool of his is in use,
    # here or in the pipeline, how many have been (for a reader that looks
    # twice a second and would miss a short one), and that a turn is being
    # answered in the owner's own conversation. That conversation is kept
    # out of "state" and "line" as before, so no face and no panel moves
    # for it. Never which tool, which line, or a word of what was asked.
    o = owner_at_work()
    uses = v.get("tool_uses", 0) + o["tool_uses"]
    return {"state": v["state"], "line": v.get("line") or "", "pending": bool(p),
            "page": "" if not page else "acked" if page.get("acked") else
                    "sent" if (page.get("sent") or {}).get("to") else "due",
            "waiting": dict({"id": w["id"], "asked": w["asked"], "until": w["until"],
                             "page": {k: page[k] for k in ("at", "sent", "acked", "acked_via")} if page else None},
                            **({"what": "editor"} if h else {}))
                       if w else None,
            **({"avatar_error": True} if v.get("avatar_error") else {}),
            **({"completed": True} if v.get("avatar_completed") else {}),
            **({"job": job_word(v.get("job"), time.time())} if job_word(v.get("job"), time.time()) else {}),
            **({"expression": v["expression"]} if v.get("expression") in FACE_EXPRESSIONS else {}),
            **({"muted": True} if (v.get("audio") or {}).get("muted") is True else {}),
            **({"tool": True} if v.get("tool") or o["tool"] else {}),
            **({"tool_uses": uses} if uses else {}),
            **({"owner_turn": True} if o["turn"] else {}),
            **({"meeting_working": True} if isinstance(s, dict) and s.get("working") else {}),
            **({"recording": {k: r.get(k) for k in ("state", "scope", "elapsed_s", "interrupted", "asked")}}
               if isinstance(r, dict) else {})}


def owner_at_work() -> dict:
    """Whether the owner's own conversation is answering a turn, whether a
    tool is in use in it, and how many have been. It lives in this program,
    so it is asked directly; asking never starts it, and one that cannot say
    counts as doing nothing."""
    conversation = _owner_conversation
    try:
        w = conversation.at_work() if conversation is not None else {}
    except Exception:           # noqa: BLE001 - /voice answers whatever became of that
        w = {}
    uses = w.get("tool_uses")
    return {"turn": w.get("turn") is True, "tool": w.get("tool") is True,
            "tool_uses": uses if type(uses) is int and 0 < uses <= 1_000_000_000 else 0}


def voice_state() -> dict:
    """The pipeline's own heartbeat file. Missing or stale means there is no
    pipeline to talk to, which the panel shows as an unusable button."""
    try:
        with open(VOICE_STATE_FILE, encoding="utf-8") as f:
            v = json.load(f)
        if not isinstance(v, dict):
            raise ValueError
    except (OSError, ValueError):
        return {"state": "absent", "satellite": False}
    if time.time() - float(v.get("ts") or 0) > VOICE_STALE_S:
        return {"state": "absent", "satellite": False}
    heard, shot, line = v.get("heard"), v.get("shot"), v.get("line")
    error_until = v.get("avatar_error_until")
    now = time.time()
    job = _job(v.get("job"))
    report = (job or {}).get("report") or {}
    ended = (job or {}).get("ended")
    completed = (job and not job["running"] and report.get("state") == "done"
                 and report.get("outcome") == "complete" and ended and 0 <= now - ended < 4)
    expression, until = v.get("expression"), v.get("expression_until")
    uses = v.get("tool_uses")
    return {"state": str(v.get("state") or "absent"),
            # That a tool of his is in use in the pipeline, and how many have
            # been since it started. Never which.
            **({"tool": True} if v.get("tool") is True else {}),
            **({"tool_uses": uses} if type(uses) is int and 0 < uses <= 1_000_000_000 else {}),
            **({"avatar_completed": True} if completed else {}),
            # How a face may be set for a moment: one known word, briefly.
            **({"expression": expression} if expression in FACE_EXPRESSIONS and isinstance(until, (int, float))
               and now < until <= now + 15 else {}),
            **({"avatar_error": True} if isinstance(error_until, (int, float)) and now < error_until <= now + 4 else {}),
            # Which line the turn in hand came in on, as a short word or
            # nothing: for a screen in the house to tell a turn it is part
            # of from one typed somewhere else.
            "line": line if isinstance(line, str) and re.fullmatch(r"[a-z]{1,16}", line) else "",
            "satellite": bool(v.get("satellite")),
            "eyes": bool(v.get("eyes")),          # he can be sent a picture
            # The long side of a photo he can make use of, where that is more
            # than a screen sends by itself: he looks closer by cutting a part
            # out of it. A number in a sane range, or nothing.
            "shot": shot if isinstance(shot, int) and 1280 < shot <= 4096 else 0,
            "last_turn": v.get("last_turn"),
            # The last time he listened: how long, how loud, how many words.
            # What lets a panel say "heard nothing" instead of saying nothing.
            "heard": heard if isinstance(heard, dict) else None,
            # A change that is waiting for the owner's yes, in the words that
            # were read back, and which of his tools are on, off or not set
            # up. Passed on only in the shape they are known to have.
            "pending": _pending(v.get("pending")),
            # Calls of his that his code editor has and has not come back
            # with: how many and since when, never which.
            "handed": _handed(v.get("handed")),
            # What became of the last few changes that waited (a number and
            # an outcome each, never their words), and how his doorbell
            # stands: whether he has it, its limits and its counts.
            "settled": _settled(v.get("settled")),
            "paging": _paging(v.get("paging")),
            "job": job,
            # The conversation in front of him and the ones that are kept,
            # where they are: a number, a name and when, for each.
            "chats": _chats(v.get("chats")),
            # Who has the house's microphone: a turn, a meeting, the wake
            # word or nobody, and whether it is muted.
            "audio": _audio(v.get("audio")),
            "tools": ({str(k)[:24]: s for k, s in list(v["tools"].items())[:40] if s in ("on", "off", "absent")}
                      if isinstance(v.get("tools"), dict) else None)}


AUDIO_MODES = ("muted", "standby", "listening", "thinking", "speaking", "recording", "recording_paused")
AUDIO_COUNTS = ("heard", "accepted", "off", "muted", "recording", "busy", "speaking", "cooldown", "outvoiced")


def _audio(a) -> dict | None:
    """Who has the house's microphone, as the pipeline says: passed on only
    in the shape it is known to have. A mode, who has it, whether it is
    muted, how the wake word stands and how often it was heard; of a meeting
    only that there is one. None from a pipeline that does not keep track."""
    if not isinstance(a, dict) or a.get("mode") not in AUDIO_MODES:
        return None
    out = {"mode": a["mode"], "mic": a["mic"] if a.get("mic") in ("turn", "session", "wake") else "",
           "muted": a.get("muted") is True, "wake": a.get("wake") is True,
           "word": a["word"] if a.get("word") in ("on", "away") else "off"}
    m = a.get("session")
    if isinstance(m, dict):
        out["session"] = {"scope": "house" if m.get("scope") == "house" else "phone",
                          "state": "paused" if m.get("state") == "paused" else "recording"}
        if isinstance(m.get("fed"), bool):
            out["session"]["fed"] = m["fed"]
    c = a.get("counts")
    if isinstance(c, dict):
        out["counts"] = {k: c[k] for k in AUDIO_COUNTS if isinstance(c.get(k), int) and not isinstance(c.get(k), bool)}
    return out


def _pending(p) -> dict | None:
    if not isinstance(p, dict) or not isinstance(p.get("id"), str) or not p["id"]:
        return None
    num = lambda x: x if isinstance(x, (int, float)) and not isinstance(x, bool) else None      # noqa: E731
    return {"id": p["id"][:32], "kind": str(p.get("kind") or "")[:24], "text": str(p.get("text") or "")[:8000],
            "via": str(p.get("via") or "")[:12], "asked": num(p.get("asked")), "until": num(p.get("until")),
            "page": _page(p.get("page"))}


def _page(g) -> dict | None:
    """The page about a change that is waiting, as the pipeline says there
    is one: passed on only in the shape it is known to have. When it was
    made, his reason, how many phones it reached, and whether the owner has
    said they saw it. Nothing in it is an answer to the change."""
    if not isinstance(g, dict):
        return None
    num = lambda x: x if isinstance(x, (int, float)) and not isinstance(x, bool) else None      # noqa: E731
    count = lambda x: x if isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 64 else 0   # noqa: E731
    sent = g.get("sent") if isinstance(g.get("sent"), dict) else None
    return {"at": num(g.get("at")), "why": str(g.get("why") or "")[:200],
            "sent": {"to": count(sent.get("to")), "of": count(sent.get("of")), "at": num(sent.get("at"))} if sent else None,
            "acked": num(g.get("acked")),
            "acked_via": g.get("acked_via") if g.get("acked_via") in ("deck", "phone") else ""}


def _handed(h) -> dict | None:
    """What his code editor has of his and has not come back with, as the
    pipeline says: a number, since when and until when it is said, how many
    calls, and the page about it. Passed on only in that shape. It is not a
    change and nothing answers it here."""
    if not isinstance(h, dict) or not isinstance(h.get("id"), str) or not h["id"]:
        return None
    num = lambda x: x if isinstance(x, (int, float)) and not isinstance(x, bool) else None      # noqa: E731
    calls = h.get("calls")
    return {"id": h["id"][:32], "asked": num(h.get("asked")), "until": num(h.get("until")),
            "calls": calls if isinstance(calls, int) and not isinstance(calls, bool) and 0 < calls <= 64 else 0,
            "page": _page(h.get("page"))}


def _settled(rows) -> list[dict]:
    """What became of the last few changes that waited, and of what his
    code editor had: passed on only in the shape it is known to have."""
    num = lambda x: x if isinstance(x, (int, float)) and not isinstance(x, bool) else None      # noqa: E731
    return [{"id": r["id"][:32], "kind": str(r.get("kind") or "")[:24],
             "how": r["how"], "at": num(r.get("at")), "via": str(r.get("via") or "")[:12],
             "asked": num(r.get("asked")), "paged": num(r.get("paged"))}
            for r in (rows if isinstance(rows, list) else [])[-8:]
            if isinstance(r, dict) and isinstance(r.get("id"), str) and r["id"]
            and r.get("how") in ("approved", "refused", "expired", "dropped", "returned", "left")]


def _paging(g) -> dict | None:
    """How his doorbell stands, as the pipeline says: numbers and a yes or
    no, and nothing else."""
    if not isinstance(g, dict):
        return None
    num = lambda x: x if isinstance(x, (int, float)) and not isinstance(x, bool) else None      # noqa: E731
    return {"on": g.get("on") is True,
            **{k: num(g.get(k)) for k in ("cooldown_s", "per_hour", "hour", "asked", "made", "refused", "sent",
                                          "unsent", "acked", "settled", "ack_s", "answer_s")}}


CHAT_ID = re.compile(r"[0-9a-f]{12}")


def _chats(c) -> dict | None:
    """Which conversation is in front of him, and the ones kept: passed on
    only in the shape they are known to have."""
    if not isinstance(c, dict) or not CHAT_ID.fullmatch(str(c.get("id") or "")):
        return None
    num = lambda x: x if isinstance(x, (int, float)) and not isinstance(x, bool) else None      # noqa: E731
    rows = [{"id": r["id"], "title": str(r.get("title") or "")[:80], "updated": num(r.get("updated")),
             "turns": r["turns"] if isinstance(r.get("turns"), int) and not isinstance(r["turns"], bool) else 0,
             "via": str(r.get("via") or "")[:12]}
            for r in (c.get("list") if isinstance(c.get("list"), list) else [])[:60]
            if isinstance(r, dict) and CHAT_ID.fullmatch(str(r.get("id") or ""))]
    return {"id": c["id"], "title": str(c.get("title") or "")[:80],
            "kept": c["kept"] if isinstance(c.get("kept"), int) and not isinstance(c["kept"], bool) else len(rows),
            "list": rows}


def relay_chat(body: dict) -> tuple[int, dict]:
    """What the owner's screens do with his conversations: a new one,
    another put in front of him, a name, one deleted. Passed to the pipeline
    in the one shape it has."""
    op, cid, title = body.get("op"), body.get("id") or "", body.get("title") or ""
    if op not in ("new", "switch", "rename", "delete") or not isinstance(cid, str) or not isinstance(title, str) \
            or (cid and not CHAT_ID.fullmatch(cid)) or (op == "switch" and not cid):
        return 400, {"ok": False, "message": "a conversation is asked for by op (new, switch, rename, delete) "
                                             "and its number"}
    url = VOICE_PTT_URL.replace("/ptt", "/chat", 1) if VOICE_PTT_URL else ""
    return _relay(url, {"op": op, "id": cid, "title": " ".join(title.split())[:80]}, op, timeout=5)


def relay_mute(body: dict) -> tuple[int, dict]:
    """The house's microphone muted, or not: the owner's switch, passed to
    the pipeline, which keeps it. True or false, and nothing that only
    looks like one."""
    if not isinstance(body.get("on"), bool):
        return 400, {"ok": False, "message": "on must be true or false"}
    url = VOICE_PTT_URL.replace("/ptt", "/mute", 1) if VOICE_PTT_URL else ""
    return _relay(url, {"on": body["on"]}, "muted" if body["on"] else "not muted", timeout=5)


def may_record(scope: object) -> str:
    """Why a recording may not begin this moment, or "". Somebody he is
    listening to is not cut off by one. And one that is to be made with the
    house's microphones is not begun where they could not hear it: the
    screens would say REC over a recording of nothing."""
    v = voice_state()
    if v.get("state") == "listening":
        return "Douglas is listening to someone: try again in a moment."
    if scope != "house":
        return ""
    a = v.get("audio")
    if v.get("state") == "absent" or not a:
        return ("The house's microphones cannot be recorded from: his voice pipeline is not running, or is not "
                "one that can.")
    if not v.get("satellite"):
        return "The house's microphones cannot be heard: DougVoice is not connected."
    if a.get("muted"):
        return "The house's microphone is muted. Un-mute it first."
    return ""


def _job(j) -> dict | None:
    """The job in his workshop, as the pipeline says there is one: passed on
    only in the shape it is known to have."""
    if not isinstance(j, dict) or not isinstance(j.get("running"), bool):
        return None
    num = lambda x: x if isinstance(x, (int, float)) and not isinstance(x, bool) else None      # noqa: E731
    return {"running": j["running"], "what": str(j.get("what") or "")[:300], "began": num(j.get("began")),
            "ended": num(j.get("ended")), "report": _job_report(j.get("report"))}


def _job_report(r) -> dict | None:
    """What a job was handed and what became of it, as the pipeline has it
    from the workshop: passed on only in the shape it is known to have, each
    piece cut to size. Requirements carry one of four states and no other."""
    if not isinstance(r, dict) or not isinstance(r.get("id"), str) or not r["id"]:
        return None
    text = lambda x, n: str(x or "")[:n]                                                        # noqa: E731
    rows = lambda key, n: [x for x in (r.get(key) if isinstance(r.get(key), list) else [])[:n]  # noqa: E731
                           if isinstance(x, dict)]
    states = ("done", "outstanding", "blocked", "pending")
    return {"id": r["id"][:8], "repo": text(r.get("repo"), 120), "branch": text(r.get("branch"), 80),
            "kind": text(r.get("kind"), 12), "state": text(r.get("state"), 12),
            "outcome": r.get("outcome") if r.get("outcome") in ("complete", "partial", "unmet") else "",
            "asked": text(r.get("asked"), 1200), "base": text(r.get("base"), 12),
            "base_branch": text(r.get("base_branch"), 80),
            "before": [text(b, 300) for b in (r.get("before") if isinstance(r.get("before"), list) else [])[:3]
                       if isinstance(b, str)],
            "context": [{"from": text(c.get("from"), 80), "text": text(c.get("text"), 1500)} for c in rows("context", 3)],
            "needs": [{"n": n["n"] if isinstance(n.get("n"), int) and not isinstance(n["n"], bool) else 0,
                       "text": text(n.get("text"), 400), "accept": text(n.get("accept"), 300),
                       "state": n.get("state") if n.get("state") in states else "outstanding",
                       "note": text(n.get("note"), 240)} for n in rows("needs", 12)],
            "stat": text(r.get("stat"), 80),
            "files": [text(f, 120) for f in (r.get("files") if isinstance(r.get("files"), list) else [])[:12]
                      if isinstance(f, str)],
            "checks": [{"what": text(c.get("what"), 120), "ok": c.get("ok") is True, "said": text(c.get("said"), 240)}
                       for c in rows("checks", 6)],
            "ran": [{"cmd": text(c.get("cmd"), 160),
                     "code": c["code"] if isinstance(c.get("code"), int) and not isinstance(c["code"], bool) else None}
                    for c in rows("ran", 8)],
            "looked": r.get("looked") if r.get("looked") in ("ok", "found", "none") else "",
            "summary": text(r.get("summary"), 1500), "error": text(r.get("error"), 300), "pr": text(r.get("pr"), 200)}


def relay_approval(body: dict) -> tuple[int, dict]:
    """The owner's answer, on one of their screens, to the change that is
    waiting: passed to the pipeline with the number of what it answers. A
    yes is a true and a no a false; anything else is not passed on."""
    pid, yes = body.get("id"), body.get("yes")
    if not isinstance(pid, str) or not pid or not isinstance(yes, bool):
        return 400, {"ok": False, "message": "an answer is the number of what is waiting, and yes: true or false"}
    url = VOICE_PTT_URL.replace("/ptt", "/approve", 1) if VOICE_PTT_URL else ""
    return _relay(url, {"id": pid[:32], "yes": yes, "via": "phone" if body.get("via") == "phone" else "deck"},
                  "approved" if yes else "refused", timeout=5)


def relay_page(body: dict) -> tuple[int, dict]:
    """What is said about a page, passed to the pipeline: the owner, on one
    of their screens, that they have seen it ("ack"), or Mission Control on
    the Pi, how many phones it reached ("sent"). It goes to a door of the
    pipeline's that answers no change, and nothing that looks like an answer
    to one is passed on: a body with a yes in it is refused here."""
    pid, do = body.get("id"), body.get("do")
    if not isinstance(pid, str) or not pid or do not in ("ack", "sent") or "yes" in body:
        return 400, {"ok": False, "message": "a page is acknowledged (ack) or reported (sent), by the number "
                                             "of what is waiting"}
    ask = {"id": pid[:32], "do": do}
    if do == "ack":
        ask["via"] = "phone" if body.get("via") == "phone" else "deck"
    else:
        to, of = body.get("to"), body.get("of")
        if not all(isinstance(n, int) and not isinstance(n, bool) and 0 <= n <= 64 for n in (to, of)) or to > of:
            return 400, {"ok": False, "message": "sent to how many phones, of how many"}
        ask.update(to=to, of=of)
    url = VOICE_PTT_URL.replace("/ptt", "/page", 1) if VOICE_PTT_URL else ""
    return _relay(url, ask, "acknowledged" if do == "ack" else "noted", timeout=5)


def relay_switch(body: dict) -> tuple[int, dict]:
    """The owner switching something of Douglas's on or off: passed to
    douglas-switch, the one program that writes that down. This one has the
    key to its door (a group of this unit's); the pipeline does not."""
    tool, on = body.get("tool"), body.get("on")
    if not isinstance(tool, str) or not re.fullmatch(r"[a-z_]{1,24}", tool) or not isinstance(on, bool):
        return 400, {"ok": False, "message": "a switch is a tool, and on: true or false"}
    out = switch_request({"op": "set", "tool": tool, "on": on})
    if "message" in out:
        return 200, out
    print(f"douglas-agent: {tool} switched {'on' if on else 'off'} from a screen"
          + ("" if out.get("ok") else ", refused"), flush=True)
    return 200, {"ok": bool(out.get("ok")), "message": str(out.get("text") or ("on" if on else "off"))[:200],
                 "off": [str(x)[:24] for x in out.get("off") or []][:40] if isinstance(out.get("off"), list) else None}


def switch_request(req: dict) -> dict:
    if not SWITCH_SOCKET:
        return {"ok": False, "message": "the switches are not installed on Douglas"}
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(5)
            s.connect(SWITCH_SOCKET)
            s.sendall(json.dumps(req).encode() + b"\n")
            with s.makefile("rb") as f:
                out = json.loads(f.readline(8192) or b"null")
        if not isinstance(out, dict):
            raise ValueError
    except (OSError, ValueError):
        return {"ok": False, "message": "the switches did not answer"}
    return out


def relay_voice_preset(body: dict) -> tuple[int, dict]:
    if body.get("op") == "show":
        return 200, switch_request({"op": "voice-show"})
    if (body.get("op") != "set" or body.get("voice") not in ("default", "douglas_v1")
            or type(body.get("daniel")) is not int or not 0 <= body["daniel"] <= 100):
        return 400, {"ok": False, "message": "invalid voice preset or blend"}
    return 200, switch_request({"op": "voice-set", "voice": body["voice"], "daniel": body["daniel"]})


def transcript(chat: str = "", *, external=False) -> list[dict]:
    """The last N turns. Reads only the file's tail, so a transcript that
    has grown for a year costs the same as one from this morning. With
    `chat`, the last N of that conversation: looked for further back, since
    other conversations' lines lie between."""
    span = 512 * 1024             # a line may be a long message, whole: more than the old 64 KB held
    try:
        with open(TRANSCRIPT_FILE, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - span))
            tail = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []
    if size > span:
        tail = tail[1:]          # the first line is probably cut mid-record
    turns = []
    # Parse the whole tail and keep the last N good turns: slicing lines
    # first would let one torn write cost the panel a real turn.
    for line in tail:
        turn = _turn(line)
        if turn is not None and (turn["via"] == "chatgpt") == external and (not chat or turn.get("chat") == chat):
            turns.append(turn)
    turns, size = turns[-TRANSCRIPT_TURNS:], 0
    for i in range(len(turns) - 1, -1, -1):
        size += len(json.dumps(turns[i]))
        if size > STATUS_TEXT_MAX:
            # Past what fits: the newest lines whole, and if the newest alone
            # is too much, that one cut. A status the deck cannot read whole
            # is a panel with no readings on it at all.
            if i < len(turns) - 1:
                return turns[i + 1:]
            last = dict(turns[i])
            while len(json.dumps(last)) > STATUS_TEXT_MAX and len(last["text"]) > 200:
                last["text"] = last["text"][:len(last["text"]) * 2 // 3]
            return [last]
    return turns


def _turn(line) -> dict | None:
    """One transcript line as a screen is given it, or None for a line that
    is not a turn (a torn write, a blank)."""
    try:
        t = json.loads(line)
    except ValueError:
        return None
    if not (isinstance(t, dict) and t.get("text")):
        return None
    turn = {"ts": t.get("ts"),
            "who": "user" if t.get("who") == "user" else "douglas",
            "text": str(t["text"])[:LINE_MAX],
            "via": str(t.get("via") or "voice")}
    if turn["via"]=="chatgpt" and t.get("phase") in ("failed","cancelled"):
        turn["phase"]=t["phase"]
    if PICTURE_ID.fullmatch(str(t.get("image") or "")):
        turn["image"] = t["image"]       # he drew one: GET /picture?id= has it
    if CHAT_ID.fullmatch(str(t.get("chat") or "")):
        turn["chat"] = t["chat"]         # which conversation the line is of
    return turn


TRANSCRIPT_PAGE = 30
TRANSCRIPT_PAGE_MAX = 100
TRANSCRIPT_CHUNK = 64 * 1024
TRANSCRIPT_READ_MAX = 4 * 1024 * 1024


def transcript_before(before: object, limit: object, chat: object = "") -> dict:
    """The newest `limit` turns older than `before`, oldest first, for a
    screen scrolled up past what /status carries. The file is read backwards
    from its end a chunk at a time, and never more than TRANSCRIPT_READ_MAX
    in one request, because the record grows for years."""
    try:
        before = float(before) if before not in (None, "") else float("inf")
    except (TypeError, ValueError):
        before = float("inf")
    if before != before:                   # NaN would match nothing, forever
        before = float("inf")
    try:
        limit = int(limit) if limit not in (None, "") else TRANSCRIPT_PAGE
    except (TypeError, ValueError):
        limit = TRANSCRIPT_PAGE
    limit = max(1, min(TRANSCRIPT_PAGE_MAX, limit))
    chat = chat if isinstance(chat, str) and CHAT_ID.fullmatch(chat) else ""     # one conversation's lines only
    found: list[dict] = []                 # newest first while reading
    try:
        with open(TRANSCRIPT_FILE, "rb") as f:
            f.seek(0, os.SEEK_END)
            pos = f.tell()
            rest = b""                     # the start of a line cut by a chunk
            read = 0
            # One more than asked for is what tells "more" from "that was all".
            while pos > 0 and len(found) <= limit and read < TRANSCRIPT_READ_MAX:
                step = min(TRANSCRIPT_CHUNK, pos, TRANSCRIPT_READ_MAX - read)
                pos -= step
                f.seek(pos)
                rest = f.read(step) + rest
                read += step
                lines = rest.split(b"\n")
                # Unless this is the start of the file, the first piece may be
                # the end of a line whose beginning is in the next chunk back.
                rest = lines.pop(0) if pos > 0 else b""
                for line in reversed(lines):
                    _older(line, before, found, chat)
                    if len(found) > limit:
                        break
    except OSError:
        return {"ok": True, "lines": [], "more": False}
    # Stopping short of the file's start, for either reason, leaves lines older
    # than these that a screen can still ask for.
    more = len(found) > limit or pos > 0
    return {"ok": True, "lines": list(reversed(found[:limit])), "more": more}


def _older(line: bytes, before: float, found: list, chat: str = "") -> None:
    turn = _turn(line.decode("utf-8", "replace")) if line.strip() else None
    ts = turn.get("ts") if turn else None
    if turn and (turn["via"] == "chatgpt" or (chat and turn.get("chat") != chat)):
        return
    if isinstance(ts, (int, float)) and not isinstance(ts, bool) and ts < before:
        found.append(turn)


def relay_ptt(body: dict) -> tuple[int, dict]:
    action = str(body.get("action") or "")
    if action not in ("start", "stop", "cancel"):
        return 400, {"ok": False, "message": "action must be start, stop or cancel"}
    return _relay(VOICE_PTT_URL, {"action": action,
                                  "via": str(body.get("via") or "deck")}, action)


def relay_say(body: dict) -> tuple[int, dict]:
    """A typed turn, with or without a picture, relayed to the pipeline's
    /say beside its /ptt (same token). The pipeline answers at once; the
    reply lands in the transcript."""
    text = str(body.get("text") or "").strip()
    image = body.get("image") if isinstance(body.get("image"), str) else ""
    if not text and not image:
        return 400, {"ok": False, "message": "nothing to say"}
    url = VOICE_PTT_URL.replace("/ptt", "/say", 1) if VOICE_PTT_URL else ""
    payload = {"text": text[:SAY_MAX], "via": str(body.get("via") or "deck"),
               "speak": bool(body.get("speak"))}
    if image:
        payload["image"] = image            # base64, passed on untouched
    return _relay(url, payload, "thinking", timeout=20 if image else 3)


def relay_hear(body: dict) -> tuple[int, dict]:
    """A turn recorded on a phone's own microphone, relayed whole to the
    pipeline's /hear. The pipeline answers at once; the reply lands in the
    transcript, and its audio waits there to be collected (speech())."""
    audio = body.get("audio") if isinstance(body.get("audio"), str) else ""
    if not audio:
        return 400, {"ok": False, "message": "nothing recorded"}
    try:
        rate = int(body.get("rate") or 16000)
    except (TypeError, ValueError):
        rate = 16000
    url = VOICE_PTT_URL.replace("/ptt", "/hear", 1) if VOICE_PTT_URL else ""
    return _relay(url, {"audio": audio, "rate": rate, "via": str(body.get("via") or "phone"),
                        "id": str(body.get("id") or "")[:64]}, "thinking", timeout=20)


def speech(ask_id: str) -> tuple[int, bytes | dict]:
    """The reply to a recorded turn as the pipeline kept it: a WAV once it
    is ready, and until then the pipeline's own word on where it stands."""
    if not VOICE_PTT_URL:
        return 200, {"ok": False, "state": "unknown"}
    url = VOICE_PTT_URL.replace("/ptt", "/speech", 1)
    url += ("&" if "?" in url else "?") + "id=" + quote(ask_id[:64])
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            body = r.read(SPEECH_MAX)
            if r.headers.get_content_type() == "audio/wav":
                return 200, body
            return r.status, json.loads(body)
    except urllib.error.HTTPError as e:     # it answered: an id it does not know
        try:
            return e.code, json.loads(e.read(4096))
        except (ValueError, OSError):
            return e.code, {"ok": False, "state": "unknown"}
    except (urllib.error.URLError, OSError, ValueError):
        return 502, {"ok": False, "state": "failed",
                     "message": "the voice pipeline did not answer"}


def _relay(url: str, payload: dict, done: str, timeout: float = 3) -> tuple[int, dict]:
    if not url:
        return 200, {"ok": False, "message": "no voice pipeline installed on Douglas yet"}
    req = urllib.request.Request(
        url, method="POST", data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            ok = 200 <= r.status < 300
    except urllib.error.HTTPError as e:     # it answered, and said no
        try:
            why = json.loads(e.read(4096)).get("message")
        except (ValueError, AttributeError, OSError):
            why = None
        return 200, {"ok": False, "message": str(why or "the voice pipeline refused")}
    except (urllib.error.URLError, OSError, ValueError):
        return 200, {"ok": False, "message": "the voice pipeline did not answer"}
    return 200, {"ok": ok, "message": done if ok else "the voice pipeline refused"}


def picture(pid: str) -> tuple[int, bytes | dict, str]:
    """A picture Douglas drew, from the pipeline that keeps it: the bytes
    and their type. The pictures are the pipeline's alone to read, so this
    asks it rather than the disk."""
    if not PICTURE_ID.fullmatch(pid or "") or not VOICE_PTT_URL:
        return 404, {"error": "no such picture"}, ""
    url = VOICE_PTT_URL.replace("/ptt", "/picture", 1)
    url += ("&" if "?" in url else "?") + "id=" + quote(pid)
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            kind, body = r.headers.get_content_type(), r.read(PICTURE_MAX)
    except urllib.error.HTTPError as e:
        return (404 if e.code == 404 else 502), {"error": "no such picture"}, ""
    except (urllib.error.URLError, OSError):
        return 502, {"error": "douglas-voice did not answer"}, ""
    if kind not in ("image/jpeg", "image/png"):
        return 502, {"error": "that is not a picture"}, ""
    return 200, body, kind


# ── what he remembers ────────────────────────────────────────────────────

# What the owner's screen may ask of the memory through here, and what each
# question may carry: one plain value per name. Reading is one list and
# changing another, so that a GET can never change anything. Nothing else
# the memory's door answers (the whole of it at once, say) is passed on.
MEMORY_LOOKS = {"list": ("kind", "status", "q", "limit", "offset", "entity"), "get": ("id",),
                "events": ("limit", "kind"), "stats": (), "notices": ("limit",)}
MEMORY_CHANGES = {"correct": ("id", "text", "subject", "kind", "confidence", "done"),
                  "add": ("kind", "subject", "text"),
                  "delete": ("id",), "restore": ("id",), "purge": ("id",),
                  # A notice the owner has seen, and where each severity is to go.
                  "notice_ack": ("id",),
                  "notice_prefs": ("severity", "tell", "aloud", "quiet_from", "quiet_to")}
# What the watch in this program asks of the same door. Not on either list
# above: nothing that comes in over the network can raise or clear a notice.
WATCH_ASKS = {"notice_raise": ("key", "rule", "subject", "severity", "text"), "notice_clear": ("key",),
              "notices": ("limit",), "list": ("kind", "status", "limit")}
MEMORY_CHANGES.update({"entities":(), "export_archive":(), "backup_memory":(), "delete_selected":("choices",), "pending_corrections":(),"resolve_correction":("id","approve","text"),"enroll_member":("subject_entity",),"revoke_member":("subject_entity",),
                       "owner_recall":("text",),"member_recall":("text","member_key"),"import_reviews":(),"import_dismiss":("session","key"),"import_preview":("document","save_review"),"import_page":("session","offset"),
                       "import_matches":("session","key","text","subject_entity"),
                       "import_commit":("session","choices"),"import_rollback":("batch",),
                       "review_attribution":("id","subject_entity","text","revision"),
                       "publish_memory":("id","audience","ordinary","revision")})
MEMORY_MOST = {"list": 50, "events": 200}        # rows at a time


def memory(op: object, fields: dict, allowed: dict) -> tuple[int, dict]:
    """One question to Douglas's memory through the owner's door, and its
    answer as the memory gave it. `allowed` is which questions this request
    may ask at all."""
    if not isinstance(op, str) or op not in allowed:
        return 400, {"ok": False, "text": "That is not something to ask of the memory this way."}
    if not MEMORY_OWNER_SOCKET:
        return 200, {"ok": False, "text": "Douglas has no memory installed."}
    ask: dict = {"op": op}
    for name in allowed[op]:
        v = fields.get(name)
        if name == "choices" and isinstance(v,list):
            ask[name] = v
        elif name == "document" and isinstance(v,str):
            ask[name] = v
        elif isinstance(v, bool) or isinstance(v, (int, float)):
            ask[name] = v
        elif isinstance(v, str):
            ask[name] = v[:4000]
    if op in MEMORY_MOST:
        try:
            ask["limit"] = min(max(1, int(ask.get("limit") or MEMORY_MOST[op])), MEMORY_MOST[op])
        except (TypeError, ValueError, OverflowError):
            ask["limit"] = MEMORY_MOST[op]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(110 if op == "import_commit" else 5)
            s.connect(MEMORY_OWNER_SOCKET)
            s.sendall(json.dumps(ask).encode() + b"\n")
            with s.makefile("rb") as f:
                line = f.readline(MEMORY_ANSWER_MAX + 1)
        if len(line) > MEMORY_ANSWER_MAX:
            return 200, {"ok": False, "text": "That is more than can be shown at once: ask for less."}
        out = json.loads(line)
        if not isinstance(out, dict):
            raise ValueError
    except (OSError, ValueError):
        return 200, {"ok": False, "text": "Douglas's memory did not answer."}
    return 200, out


# Retro Lab is kept by douglas-retro, which has two doors like the memory:
# this has the key to the owner's. Looking and changing are separate lists
# here too, so that a GET changes nothing. `watch` is on neither: it is what
# the watch in this program asks, and nothing that comes in over the network.
RETRO_LOOKS = {"capabilities": (), "storage": (), "devices": (), "device": ("name",), "machines": (),
               "images": ("kind", "machine", "q"), "image": ("id",), "incoming": (), "jobs": ("state",),
               "job": ("id",), "history": ("limit",), "upload_status": ("id",), "compatibility": (), "proof": (), "stations": (), "evaluation": (),
               "files": ("id", "q"), "file": ("id",),
               "search": ("q", "machine", "image", "kind", "before", "after", "order", "limit"),
               "games": ("platform", "q", "kind"), "game": ("id",), "saves": ("id",), "readers": (), "emulators": (),
               "emulator": ("id",), "screenshot": ("id",)}
RETRO_CHANGES = {"import": ("name", "kind", "label", "machine"), "acquire": ("name", "kind", "label", "machine"),
                 "inspect": ("id",), "cancel": ("id",), "verify": ("id",), "retry": ("id",), "keep": ("id",),
                 "remove": ("id", "sure"), "rename": ("id", "label", "machine", "note", "kind"),
                 "upload_begin": ("name", "size", "sha256"), "upload_piece": ("id", "offset", "data"),
                 "upload_end": ("id", "kind", "label", "machine"), "recover": ("id",), "backup": (), "check_backup": (),
                 "export": ("id",), "attest": ("what", "note"), "convert": ("id",),
                 "save": ("id", "name"), "favorite": ("id", "on"), "known": ("name",), "cartridge": ("name", "machine"),
                 "start": ("id", "kind", "fresh", "share"), "stop": ("id",), "keys": ("id", "text"),
                 "restart": ("id",), "snapshot": ("id", "name"), "revert": ("id", "name"),
                 "pointer": ("id", "x", "y", "click"), "play": ("id",), "press": ("id", "key", "down"),
                 "unlock": ("id", "password", "recovery"),
                 "station": ("name", "label", "state", "done", "total", "bad", "drives"), "evaluate": (),
                 "bundle": ("ids", "image", "q", "machine", "kind", "before", "after")}
RETRO_WATCH = {"watch": ()}
RETRO_FILE = {"piece": ("what", "id", "offset")}      # asked only by the route that hands a file over
RETRO_WHATS = ("file", "pdf", "preview", "media", "master", "bundle", "save")
RETRO_LIVE = {"frame": ("id", "after"), "sound": ("id", "offset")}   # asked only by the routes that show a machine live
RETRO_WATCHERS = threading.Semaphore(6)               # so many live pictures and sounds at once, and no more


def retro(op: object, fields: dict, allowed: dict) -> tuple[int, dict]:
    """One question to Retro Lab through the owner's door, and its answer as
    the service gave it. `allowed` is which questions this request may ask."""
    if not isinstance(op, str) or op not in allowed:
        return 400, {"ok": False, "text": "That is not something to ask of Retro Lab this way."}
    if not RETRO_OWNER_SOCKET:
        return 200, {"ok": False, "absent": True, "text": "Retro Lab is not installed on Douglas."}
    ask: dict = {"op": op}
    for name in allowed[op]:
        v = fields.get(name)
        if isinstance(v, (bool, int)):
            ask[name] = v
        elif isinstance(v, str):
            ask[name] = v if name == "data" else v[:500]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(20)
            s.connect(RETRO_OWNER_SOCKET)
            s.sendall(json.dumps(ask).encode() + b"\n")
            with s.makefile("rb") as f:
                line = f.readline(RETRO_ANSWER_MAX + 1)
        if len(line) > RETRO_ANSWER_MAX:
            return 200, {"ok": False, "text": "That is more than can be shown at once: ask for less."}
        out = json.loads(line)
        if not isinstance(out, dict):
            raise ValueError
    except (OSError, ValueError):
        return 200, {"ok": False, "text": "Retro Lab on Douglas did not answer."}
    return 200, out


def retro_findings(r: dict, find) -> None:
    """What Retro Lab says holds now, each as the notice it would be. One
    notice a thing, like the rest: a job by its id, an image by its number."""
    for i in r.get("unsound") or []:
        find(f"retro:unsound:{i.get('id')}", "retro", "Retro Lab", "critical",
             f"An image in Retro Lab's archive no longer matches its checksum: image {i.get('id')}, "
             f"{str(i.get('label'))[:120]}. The file has changed on the disk since it was archived.", 0, 0)
    for j in r.get("failed") or []:
        find(f"retro:failed:{j.get('id')}", "retro", "Retro Lab", "warning",
             f"A Retro Lab job failed ({j.get('kind')} of {str(j.get('what'))[:120]}): "
             f"{str(j.get('error'))[:200] or 'no reason was given'}", 0, 0)
    for j in r.get("partial") or []:
        find(f"retro:partial:{j.get('id')}", "retro", "Retro Lab", "warning",
             f"A drive could not be read whole ({str(j.get('what'))[:120]}): {_bytes(j.get('bad') or 0)} in "
             f"{j.get('areas') or 1} place{'' if (j.get('areas') or 1) == 1 else 's'} is missing. It waits for you "
             "in Mission Control: try again, or keep it as it is.", 0, 0)
    for j in r.get("finished") or []:
        find(f"retro:done:{j.get('id')}", "retro", "Retro Lab", "information",
             "Retro Lab has finished " + {"acquire": "imaging", "import": "bringing in", "backup": "backing up",
                                          "recover": "recovering the files of", "export": "exporting",
                                          "convert": "converting the documents of",
                                          "cartridge": "reading the cartridge in", "bundle": "putting together"}.get(
                 j.get("kind"), "with") + f" {str(j.get('what'))[:120]}"
             + (f": it is image {j['image']} in the archive." if j.get("image") and j.get("kind") in ("acquire", "import")
                else ": they can be searched now." if j.get("kind") == "recover" else "."),
             0, 0)
    room = r.get("storage") if isinstance(r.get("storage"), dict) else {}
    if room.get("low"):
        find("retro:room", "retro", "Retro Lab", "warning",
             f"Retro Lab's archive is nearly full: room for {_bytes(room.get('left') or 0)} more when this was "
             "raised.", 60, 600)


# ── the card ─────────────────────────────────────────────────────────────

# The workstation's card and the work sent to it are kept by douglas-compute,
# which has two doors as well: one for the programs that have work done, and
# the owner's, which is the one this has the key to. Nothing with words in
# it comes through that door: how much, where and why, never what was said.
# Looking and changing are separate lists here too, so that a GET changes
# nothing; `look` (go and see whether the workstation is there, now) is a
# change because it sends something out.
COMPUTE_LOOKS = {"overview": (), "jobs": ("state", "limit")}
COMPUTE_CHANGES = {"card": ("on",), "lane": ("batch",), "cancel": ("id", "group"),
                   "forget": ("id", "group", "finished"), "look": ()}


def compute(op: object, fields: dict, allowed: dict, wait: float = 20.0) -> tuple[int, dict]:
    """One question to douglas-compute through the owner's door, and its
    answer as the service gave it. `allowed` is which questions this request
    may ask."""
    if not isinstance(op, str) or op not in allowed:
        return 400, {"ok": False, "text": "That is not something to ask about the card this way."}
    if not COMPUTE_OWNER_SOCKET:
        return 200, {"ok": False, "absent": True, "text": "douglas-compute is not installed on Douglas."}
    ask: dict = {"op": op}
    for name in allowed[op]:
        v = fields.get(name)
        if isinstance(v, (bool, int)):
            ask[name] = v
        elif isinstance(v, str):
            ask[name] = v[:200]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(wait)
            s.connect(COMPUTE_OWNER_SOCKET)
            s.sendall(json.dumps(ask).encode() + b"\n")
            with s.makefile("rb") as f:
                line = f.readline(COMPUTE_ANSWER_MAX + 1)
        if len(line) > COMPUTE_ANSWER_MAX:
            return 200, {"ok": False, "text": "That is more than can be shown at once: ask for less."}
        out = json.loads(line)
        if not isinstance(out, dict):
            raise ValueError
    except (OSError, ValueError):
        return 200, {"ok": False, "text": "douglas-compute on Douglas did not answer."}
    return 200, out


def compute_short() -> dict | None:
    """The card and its work in short, for a status that is read every two
    seconds: which system the workstation is in, whether its card is to be
    had and why not, what is under way and where, what waits and what was
    done here instead. Passed on only in the shape it is known to have.
    None where douglas-compute is not installed; where it is and does not
    answer, that, which is a different thing to show."""
    if not COMPUTE_OWNER_SOCKET:
        return None
    got = compute("overview", {}, COMPUTE_LOOKS, wait=1.5)[1]
    if not got.get("ok"):
        return {"ok": False, "text": str(got.get("text") or "douglas-compute on Douglas did not answer.")[:200]}
    part = lambda k: got[k] if isinstance(got.get(k), dict) else None                      # noqa: E731
    rows = lambda k, n: [x for x in (got.get(k) or []) if isinstance(x, dict)][:n]        # noqa: E731
    return {"ok": True, "now": got.get("now"), "card_on": bool(got.get("card_on")),
            "worker": part("worker") or {"known": False, "present": False},
            "card": part("card"), "lane": part("lane"), "face": part("face"), "engines": part("engines"),
            "measured": got.get("thresholds_measured"), "worker_job": part("worker_job"),
            "here": part("here") or {}, "queue": part("queue") or {}, "active": rows("active", 6),
            "fallback": part("fallback") or {}, "day": part("day") or {}, "speed": part("speed") or {},
            "failed": len(rows("failed", 10)), "unproven": len(rows("unproven", 5)),
            "events": rows("events", 5), "text": str(got.get("text") or "")[:400]}


COMPUTE_SHORT = Kept(compute_short, 2)     # every screen asks every two seconds: one question between them


# ── the gallery: the pictures he made, kept ──────────────────────────────
#
# douglas-gallery keeps every picture Douglas makes, with the record of how
# it was made. This has the key to its owner's door, for Mission Control;
# the same door is where the owner's own conversation hands its pictures in.
# What may be asked is this list and nothing else, and each question takes
# only the fields named for it: handing a picture in is not on it.
GALLERY_SOCKET = os.environ.get("GALLERY_SOCKET", "")
GALLERY_ANSWER_MAX = 20_000_000          # one picture, in base64
GALLERY_OPS = {"list": ("q", "sort", "collection", "favorites", "deleted", "limit", "offset"),
               "get": ("id",), "image": ("id", "size"), "stats": (),
               "update": ("id", "title", "caption", "favorite", "featured"),
               "collect": ("id", "collection", "on"), "collection_new": ("name",),
               "collection_rename": ("collection", "name"), "collection_delete": ("collection",),
               "delete": ("id",), "restore": ("id",), "purge": ("id", "confirm")}


def gallery(op: object, fields: dict, wait: float = 20.0) -> tuple[int, dict]:
    """One question to douglas-gallery through the owner's door, and its
    answer as the service gave it."""
    if not isinstance(op, str) or op not in GALLERY_OPS:
        return 400, {"ok": False, "text": "That is not something to ask the gallery this way."}
    if not GALLERY_SOCKET:
        return 200, {"ok": False, "absent": True, "text": "The gallery (douglas-gallery) is not installed on Douglas."}
    ask: dict = {"op": op}
    for name in GALLERY_OPS[op]:
        v = fields.get(name)
        if isinstance(v, (bool, int)):
            ask[name] = v
        elif isinstance(v, str):
            ask[name] = v[:600]
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(wait)
            s.connect(GALLERY_SOCKET)
            s.sendall(json.dumps(ask).encode() + b"\n")
            with s.makefile("rb") as f:
                line = f.readline(GALLERY_ANSWER_MAX + 1)
        if len(line) > GALLERY_ANSWER_MAX:
            return 200, {"ok": False, "text": "That is more than can be shown at once: ask for less."}
        out = json.loads(line)
        if not isinstance(out, dict):
            raise ValueError
    except (OSError, ValueError):
        return 200, {"ok": False, "text": "The gallery on Douglas did not answer."}
    return 200, out


def gallery_waiting() -> int:
    """How many of the owner's conversation's pictures the gallery has not
    taken yet: they wait beside the pictures, and go in with the next."""
    try:
        return sum(1 for n in os.listdir(os.path.join(
            os.environ.get("PICTURES_DIR", ""), ".gallery-pending")) if n.endswith(".json"))
    except OSError:
        return 0


def gallery_short() -> dict | None:
    """PhotoLab in short, for the status every screen reads: how many
    pictures are kept, how many were made today and on which engine, how
    long each engine takes, and whether anything is wrong. Numbers only.
    None where there is no gallery; where there is one and it does not
    answer, that."""
    if not GALLERY_SOCKET:
        return None
    got = gallery("stats", {}, wait=1.5)[1]
    if not got.get("ok"):
        return {"ok": False, "pending": gallery_waiting(),
                "text": str(got.get("text") or "The gallery on Douglas did not answer.")[:200]}
    s = got.get("stats") if isinstance(got.get("stats"), dict) else {}
    h = got.get("health") if isinstance(got.get("health"), dict) else {}
    b = h.get("backup") if isinstance(h.get("backup"), dict) else {}
    num = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) else None     # noqa: E731
    return {"ok": True, **{k: num(s.get(k)) for k in ("count", "favorites", "deleted", "bytes", "newest", "made_24h",
                                                      "card", "local", "unrecorded", "card_s", "local_s")},
            "pending": gallery_waiting(), "version": num(h.get("version")), "thumbnails": bool(h.get("thumbnails")),
            "backup": {"configured": bool(b.get("configured")), "last": num(b.get("last")),
                       "why": str(b.get("why") or "")[:120]}}


GALLERY_SHORT = Kept(gallery_short, 10)


def gallery_findings(g: dict, find) -> None:
    """What is wrong with the gallery, each as the notice it would be. A
    picture is still drawn and shown with the gallery away: what is at
    stake is that it is not being kept for good."""
    if not g.get("ok"):
        find("gallery:away", "gallery", "the PhotoLab gallery", "warning",
             "The PhotoLab gallery is not answering: pictures Douglas makes are shown, and wait to be kept.", 120, 60)
        return
    if g.get("pending"):
        find("gallery:waiting", "gallery", "the PhotoLab gallery", "warning",
             "Pictures Douglas made are waiting to be handed to the gallery.", 900, 60)
    b = g.get("backup") or {}
    if b.get("configured") and b.get("why"):
        find("gallery:backup", "gallery", "the PhotoLab gallery", "warning",
             "The gallery's backup to the archive did not run. The pictures themselves are kept on Douglas.", 0, 3600)


def compute_findings(c: dict, find) -> None:
    """What douglas-compute says holds now, each as the notice it would be.
    Work being done on Douglas because somebody is playing a game on the
    workstation is not one: that is the card doing what it was told, and
    the panel shows it. These are the things that are not meant to happen."""
    w = c.get("worker") if isinstance(c.get("worker"), dict) else {}
    if c.get("card_on") and w.get("known") and not w.get("present"):
        find("compute:away", "compute", "the workstation's card", "warning",
             "The workstation's card is not answering Douglas, and has not for longer than changing from one "
             "system to the other takes. What would be done on it is done on Douglas instead, more slowly.",
             WATCH_CARD_AWAY_S, 60)
    if c.get("unproven"):
        find("compute:unproven", "compute", "the workstation's card", "warning",
             "A machine answers where the card's worker would and cannot show that it holds a token Douglas has "
             f"({', '.join(str(u.get('host'))[:60] for u in c['unproven'] if isinstance(u, dict))}): nothing is "
             "sent to it. If it is the workstation under its other system, that system's token is missing "
             "from COMPUTE_GPU_TOKEN on Douglas.", 120, 300)
    for name, e in sorted((c.get("engines") if isinstance(c.get("engines"), dict) else {}).items()):
        if isinstance(e, dict) and e.get("state") == "failed":
            find(f"compute:engine:card:{name}", "compute", "the workstation's card", "warning",
                 f"The {name} engine on the workstation's card does not start"
                 + (f" under {str(w.get('os')).capitalize()}" if w.get("os") else "")
                 + f": {str(e.get('why') or 'no reason was given')[:200]}. That work is done on Douglas instead.",
                 120, 300)
    here = (c.get("here") or {}).get("engine") if isinstance(c.get("here"), dict) else None
    if isinstance(here, dict) and here.get("state") == "failed":
        find("compute:engine:here", "compute", "douglas-compute", "warning",
             "The engine that does the card's work on Douglas, when the card is not to be had, does not start: "
             f"{str(here.get('why') or 'no reason was given')[:200]}.", 120, 300)
    for j in c.get("failed") or []:
        if isinstance(j, dict):
            find(f"compute:failed:{j.get('id')}", "compute", "douglas-compute", "warning",
                 f"Work sent to the card failed and was given up on ({j.get('kind')}, job {str(j.get('id'))[:80]}): "
                 f"{str(j.get('why') or 'no reason was given')[:200]}", 0, 0)
    q = c.get("queue") if isinstance(c.get("queue"), dict) else {}
    # A long queue that is being worked through is not this: this is work
    # that waits while nothing at all is under way, on the card or here.
    if q.get("queued") and not q.get("running") and (q.get("oldest_s") or 0) >= WATCH_QUEUE_S:
        why = ", ".join(str(x)[:80] for x in q.get("waiting") or [])
        find("compute:waiting", "compute", "douglas-compute", "warning",
             "Work for the card has been waiting for a long time and is being done nowhere"
             + (f": {why}." if why else "."), 0, 120)


# ── meetings ─────────────────────────────────────────────────────────────
#
# douglas-secretary records a meeting, has it written down and summarized,
# and keeps all of it where the pipeline cannot open it. This has the key
# to its owner's door, for the owner's screens and for nothing else: no
# tool of Douglas's comes through here. Looks and changes are separate
# lists, so that a GET changes nothing. `written` is on neither: it is
# what this program says once an approved thing is in his memory.
SECRETARY_LOOKS = {"overview": (), "session": ("id",), "transcript": ("id", "from", "limit", "words"),
                   "summary": ("id",), "export": ("id", "what")}
SECRETARY_CHANGES = {"start": ("id", "scope", "consent", "by", "title", "private"),
                     "piece": ("id", "n", "t0", "last"), "pause": ("id", "at"), "resume": ("id", "at"),
                     "bookmark": ("id", "at", "note"), "stop": ("id", "pieces"), "finish": ("id",),
                     "cancel": ("id",), "delete": ("id",), "title": ("id", "title"), "private": ("id", "on"),
                     "again": ("id",), "summarize": ("id",), "approve": ("id", "n", "text"),
                     "dismiss": ("id", "n")}
SECRETARY_OWN = {"written": ("id", "n")}


def secretary(op: object, fields: dict, allowed: dict, sound: bytes = b"", wait: float = 20.0,
              most: int = SECRETARY_ANSWER_MAX) -> tuple[int, dict]:
    """One question to douglas-secretary through the owner's door, and its
    answer as the service gave it. A piece of sound goes after its line."""
    if not isinstance(op, str) or op not in allowed:
        return 400, {"ok": False, "text": "That is not something to ask about a meeting this way."}
    if not SECRETARY_OWNER_SOCKET:
        return 200, {"ok": False, "absent": True, "text": "douglas-secretary is not installed on Douglas."}
    ask: dict = {"op": op}
    for name in allowed[op]:
        v = fields.get(name)
        if isinstance(v, (bool, int)) or (isinstance(v, float) and math.isfinite(v)):
            ask[name] = v
        elif isinstance(v, str):
            ask[name] = v[:300]
    if sound:
        ask["bytes"] = len(sound)
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(wait)
            s.connect(SECRETARY_OWNER_SOCKET)
            s.sendall(json.dumps(ask).encode() + b"\n" + sound)
            with s.makefile("rb") as f:
                line = f.readline(most + 1)
        if len(line) > most:
            return 200, {"ok": False, "text": "That is more than can be shown at once: ask for less."}
        out = json.loads(line)
        if not isinstance(out, dict):
            raise ValueError
    except (OSError, ValueError):
        return 200, {"ok": False, "text": "douglas-secretary on Douglas did not answer."}
    return 200, out


def secretary_change(body: dict) -> tuple[int, dict]:
    """Something the owner's screen has done about a meeting. Two things
    are more than passing it on. A piece of sound comes as base64 and goes
    on as what it is. And a yes to something proposed for his memory is
    written there, through the memory's owner door, as the owner's own
    note, and only then called written: nothing else ever puts a word of a
    meeting in his memory."""
    op = body.get("op")
    if op == "piece":
        try:
            sound = base64.b64decode(str(body.get("audio") or ""), validate=True)
        except ValueError:
            return 200, {"ok": False, "why": "audio", "text": "A piece's sound comes as base64."}
        return secretary("piece", body, SECRETARY_CHANGES, sound)
    if op == "start":
        no = may_record(body.get("scope"))
        if no:
            return 200, {"ok": False, "why": "voice", "text": no}
    code, out = secretary(op, body, SECRETARY_CHANGES)
    w = out.get("write") if op == "approve" and out.get("ok") else None
    if not isinstance(w, dict):
        return code, out
    text = (str(w.get("text") or "").rstrip(". ") + "." + (f" By {w['due']}." if w.get("due") else "")
            + f" (From {w.get('from') or 'a meeting'}.)")
    kept = memory("add", {"kind": "task" if w.get("kind") == "reminder" else "fact", "subject": "", "text": text},
                  MEMORY_CHANGES)[1]
    if not kept.get("ok") or kept.get("what") == "refused":
        why = str(kept.get("text") or "") if not kept.get("ok") else "a firmer memory of his says otherwise"
        return 200, {"ok": False, "why": "memory", "candidate": out.get("candidate"),
                     "text": "Approved, but it is not in his memory: " + (why or "the memory did not take it")[:300]}
    secretary("written", {"id": body.get("id"), "n": body.get("n")}, SECRETARY_OWN)
    return 200, {"ok": True, "candidate": dict(out.get("candidate") or {}, written=True),
                 "memory": {"id": kept.get("id"), "what": kept.get("what")}}


def secretary_short() -> dict | None:
    """Whether a meeting is being recorded and for how long, and how many
    are kept, being written down or waiting for a yes: for a status read
    every two seconds, and for the mark every screen shows while a
    recording is under way. No title and nothing that was said. None where
    douglas-secretary is not installed."""
    if not SECRETARY_OWNER_SOCKET:
        return None
    got = secretary("overview", {}, SECRETARY_LOOKS, wait=1.5)[1]
    if not got.get("ok"):
        return {"ok": False, "text": str(got.get("text") or "douglas-secretary on Douglas did not answer.")[:200]}
    cur = got.get("current") if isinstance(got.get("current"), dict) else None
    disk = got.get("disk") if isinstance(got.get("disk"), dict) else {}
    return {"ok": True, "now": got.get("now"),
            "current": {k: cur.get(k) for k in ("id", "scope", "state", "started", "elapsed_s", "recorded_s",
                                                "pieces", "interrupted", "asked", "private")} if cur else None,
            "kept": got.get("kept"), "working": len(got.get("working") or []), "waiting": got.get("waiting"),
            "disk": {k: disk.get(k) for k in ("used", "quota", "full")}, "house": bool(got.get("house")),
            "model": bool(got.get("model")), "text": str(got.get("text") or "")[:300]}


SECRETARY_SHORT = Kept(secretary_short, 2)


def secretary_findings(c: dict, find, now: float) -> None:
    """What douglas-secretary says holds now, each as the notice it would
    be. Never a title or a word that was said: a meeting is named by its day."""
    cur = c.get("current") if isinstance(c.get("current"), dict) else None
    lim = c.get("limits") if isinstance(c.get("limits"), dict) else {}
    if cur and cur.get("interrupted"):
        find("secretary:interrupted", "secretary", "the recording", "warning",
             "A meeting is being recorded and no sound has reached Douglas for some time: the device that is "
             "recording has lost its link, or has stopped. What it kept is sent when it can be. The recording "
             "can be finished with what is here, or thrown away, from Mission Control.", 0, 60)
    if cur and cur.get("asked"):
        most = lim.get("most_s") or 0
        find("secretary:long", "secretary", "the recording", "warning",
             f"A recording has been under way for {(cur.get('elapsed_s') or 0) / 3600:.1f} hours. Is it still "
             "wanted?" + (f" It stops by itself at {most / 3600:g}." if most else ""), 0, 0)
    if (c.get("disk") or {}).get("full"):
        find("secretary:full", "secretary", "douglas-secretary", "warning",
             "The room set aside for recordings is nearly used up. A recording under way stops being kept "
             "when it is full: delete sessions that are no longer wanted.", 0, 300)
    for s in c.get("sessions") or []:
        if not isinstance(s, dict):
            continue
        when = day(s.get("started"))
        if s.get("stage") == "failed":
            find(f"secretary:failed:{s.get('id')}", "secretary", "douglas-secretary", "warning",
                 f"None of the meeting recorded on {when} could be written down. Its sound is still kept, "
                 "and it can be tried again from Mission Control.", 0, 0)
        elif s.get("stage") == "ready" and (s.get("waiting") or now - (s.get("transcribed") or 0) < 3600):
            n = s.get("waiting") or 0
            find(f"secretary:ready:{s.get('id')}", "secretary", "a meeting", "information",
                 f"The meeting recorded on {when} has been written down"
                 + (" and summarized." if s.get("summary") == "done" else ".")
                 + (f" {n} thing{'' if n == 1 else 's'} proposed for his memory wait{'s' if n == 1 else ''} "
                    "for your yes or no." if n else ""), 0, 0)


# ── the watch ────────────────────────────────────────────────────────────

def _bytes(b) -> str:
    for unit, size in (("TB", 1 << 40), ("GB", 1 << 30), ("MB", 1 << 20)):
        if b >= size:
            return f"{b / size:.0f} {unit}" if b / size >= 100 else f"{b / size:.1f} {unit}"
    return f"{b / 1024:.0f} KB"


def day(when) -> str:
    """A day, the way it is said: 15 November."""
    try:
        return time.strftime("%-d %B", time.localtime(float(when)))
    except (TypeError, ValueError, OverflowError, OSError):
        return "a day not known"


def findings(v: dict | None, fleet: dict | None, tasks: list, now: float, memo: dict) -> list[dict]:
    """What holds right now that a rule is about, each as the notice it would
    be: its key (one notice for a thing), who it is about, how bad, the
    sentence, how long it has to hold before it is raised and how long it
    has to be gone before it is cleared. A notice stays as it was written
    for as long as it is open, so its sentence says what stays true that
    long, and a number in it is said to be from when it was raised. From
    readings only: `v` is this
    machine's vitals, `fleet` what the Pi says of the rest (None when the Pi
    did not answer), `tasks` the open tasks in his memory. `memo` is the
    little that has to be carried from one look to the next."""
    out: list[dict] = []

    def find(key, rule, subject, severity, text, after, hold) -> None:
        out.append({"key": key, "rule": rule, "subject": subject, "severity": severity, "text": text,
                    "after": after, "hold": hold})

    seen = []                             # (id, name, degrees or None, disks, services or None)
    if v:
        seen.append(("douglas", "DOUGLAS", (v.get("host") or {}).get("temp_c"), v.get("disks") or [],
                     v.get("units")))
    if FLEET_URL and fleet is None:
        # The Pi itself. Nothing is said of the machines it speaks for: with
        # it gone they are not known to be down, only not known.
        find("gone:node1", "gone", "DOUG PRIME", "critical",
             "Mission Control's Pi (DOUG PRIME) is not answering Douglas.", 90, 60)
    for m in (fleet or {}).get("machines") or []:
        if not isinstance(m, dict):
            continue
        mid, name, r = str(m.get("id") or ""), str(m.get("name") or m.get("id") or "a machine"), m.get("reports")
        r = r if isinstance(r, dict) else {}
        if mid in WATCH_ALWAYS_ON and not m.get("up"):
            find(f"gone:{mid}", "gone", name, "warning", f"{name} is not answering.", 90, 60)
        if mid == "node1":
            seen.append((mid, name, r.get("temp_c"), [r["disk"]] if isinstance(r.get("disk"), dict) else [],
                         m.get("services") if "services" in m else []))
        elif mid == "workstation" and m.get("up"):
            seen.append((mid, name, r.get("gpu_temp_c"), [], []))

    # The workstation's card as its own worker reads it, under either system:
    # used where the Pi gave no reading of it.
    c = memo.get("compute") if isinstance(memo.get("compute"), dict) else None
    card = c.get("card") if c and isinstance(c.get("card"), dict) else {}
    if isinstance(card.get("temp_c"), (int, float)) and not any(
            s[0] == "workstation" and isinstance(s[2], (int, float)) for s in seen):
        name = next((s[1] for s in seen if s[0] == "workstation"), "DOUG DUALBOOT")
        seen = [s for s in seen if s[0] != "workstation"] + [("workstation", name, card["temp_c"], [], [])]

    # What was installed lately: a service that is down just after its
    # program changed is a deployment that did not take.
    for x in (v or {}).get("versions") or []:
        f, sha = str(x.get("file") or ""), x.get("sha")
        if f and memo["sha"].get(f) not in (None, sha):
            memo["changed"][f.removesuffix(".py")] = now
        if f:
            memo["sha"][f] = sha

    for mid, name, degrees, disks, services in seen:
        warm, hot = WATCH_HOT.get(mid, (None, None))
        if isinstance(degrees, (int, float)) and warm is not None and degrees > warm:
            find(f"hot:{mid}", "hot", name, "critical" if degrees > hot else "warning",
                 f"{name} is running hot: {degrees:.0f} degrees C when this was raised, over its line of "
                 f"{hot if degrees > hot else warm:.0f}.", 120, 300)
        for d in disks:
            total, free = d.get("total_bytes"), d.get("free_bytes")
            if not total or free is None:
                continue
            left = 100.0 * free / total
            if left < WATCH_DISK[0]:
                find(f"disk:{mid}:{d.get('path')}", "disk", f"the disk {d.get('path')} on {name}",
                     "critical" if left < WATCH_DISK[1] else "warning",
                     f"The disk {d.get('path')} on {name} is nearly full: {_bytes(free)} left "
                     f"({100 - left:.0f}% full) when this was raised.", 60, 600)
        for u in services or []:
            unit, state = str(u.get("unit") or ""), u.get("state")
            if not unit:
                continue
            grave = "critical" if unit in WATCH_CRITICAL else "warning"
            off = state == "inactive" and u.get("enabled") in ("disabled", "masked")
            if state != "active" and not off:
                fresh = mid == "douglas" and now - memo["changed"].get(unit, 0) < 900
                find(f"unit:{mid}:{unit}", "unit", f"{unit} on {name}", "critical" if fresh else grave,
                     f"{unit} on {name} is not running "
                     f"({SUB_SAID.get(u.get('sub'), u.get('sub')) or state or 'unknown'})"
                     + (", and its program was changed a few minutes ago: the change did not take" if fresh else "")
                     + ".", 30, 300)
            # Started again and again: up when looked at, and not well.
            n = u.get("restarts")
            if isinstance(n, int):
                was = memo["restarts"].setdefault(f"{mid}:{unit}", [])
                was.append((now, n))
                while was and now - was[0][0] > 600:
                    was.pop(0)
                if n - was[0][1] >= 3:
                    find(f"restarts:{mid}:{unit}", "unit", f"{unit} on {name}", grave,
                         f"{unit} on {name} keeps being started again: {n - was[0][1]} times in ten minutes "
                         "when this was raised.", 0, 600)

    if isinstance(memo.get("retro"), dict):
        retro_findings(memo["retro"], find)
    if c:
        compute_findings(c, find)
    if isinstance(memo.get("secretary"), dict):
        secretary_findings(memo["secretary"], find, now)
    if isinstance(memo.get("gallery"), dict):
        gallery_findings(memo["gallery"], find)

    for t in tasks:
        if not isinstance(t, dict) or t.get("done") or t.get("kind") != "task":
            continue
        due, made = t.get("due"), t.get("created") or now
        if due and due <= now:
            find(f"task:{t.get('id')}", "task", "a task", "information",
                 f"A task was due on {day(due)}: {str(t.get('text'))[:200]}", 0, 0)
        elif not due and now - made >= WATCH_TASK_DAYS * 86400:
            find(f"task:{t.get('id')}", "task", "a task", "information",
                 f"A task has been open since {day(made)}: {str(t.get('text'))[:200]}", 0, 0)
    return out


RANK = {"information": 0, "warning": 1, "critical": 2}
# systemd's word for how a service is not running, as a person would say it.
SUB_SAID = {"dead": "stopped", "exited": "ended", "auto-restart": "being started again", "start-pre": "starting",
            "start": "starting", "start-post": "starting", "stop": "stopping", "stop-sigterm": "stopping",
            "stop-sigkill": "stopping", "stop-post": "stopping", "final-sigterm": "stopping"}


class Watch:
    """Which findings have become notices. A finding is raised once it has
    held without a break for as long as its rule asks, and cleared once it
    has been gone without a break for as long as its rule asks. So one that
    flickers below that never becomes a notice, and one that flickers while
    a notice is open leaves it open: one notice for a thing, not one a look."""

    def __init__(self) -> None:
        self.known: dict[str, dict] = {}

    def adopt(self, key: str, severity: str) -> None:
        """A notice that was open when this program started: watched from
        here on, so that it is cleared if what it says holds no longer."""
        self.known[key] = {"bad": None, "ok": None, "open": True, "severity": severity, "hold": 300}

    def unraised(self, key: str) -> None:
        """The notice could not be kept (the memory did not answer): it is
        raised at the next look, not after holding all over again."""
        if key in self.known:
            self.known[key]["open"] = False

    def uncleared(self, key: str) -> None:
        """The notice could not be cleared: it is still open, and is cleared
        at the next look that finds it still gone."""
        self.known[key] = {"bad": None, "ok": 0.0, "open": True, "severity": "warning", "hold": 0}

    def see(self, found: list[dict], now: float) -> tuple[list[dict], list[str]]:
        """Take a look's findings: the notices to raise (or to make worse)
        and the keys of those to clear."""
        raise_, clear, here = [], [], {f["key"]: f for f in found}
        for key, f in here.items():
            k = self.known.setdefault(key, {"bad": None, "ok": None, "open": False, "severity": "", "hold": 0})
            k["bad"], k["ok"], k["hold"] = k["bad"] if k["bad"] is not None else now, None, f["hold"]
            if not k["open"] and now - k["bad"] >= f["after"]:
                k.update(open=True, severity=f["severity"])
                raise_.append(f)
            elif k["open"] and RANK.get(f["severity"], 0) > RANK.get(k["severity"], 0):
                k["severity"] = f["severity"]
                raise_.append(f)
        for key in [k for k in self.known if k not in here]:
            k = self.known[key]
            k["bad"], k["ok"] = None, k["ok"] if k["ok"] is not None else now
            if not k["open"]:
                del self.known[key]               # it never became a notice
            elif now - k["ok"] >= k["hold"]:
                clear.append(key)
                del self.known[key]
        return raise_, clear


def fleet_seen() -> dict | None:
    """Mission Control's view of the fleet, or None when the Pi does not
    answer. The token goes in the address, which is written down nowhere."""
    try:
        with urllib.request.urlopen(FLEET_URL + ("&" if "?" in FLEET_URL else "?") + "token="
                                    + quote(FLEET_TOKEN), timeout=6) as r:
            got = json.loads(r.read(600_000))
        return got if isinstance(got, dict) and isinstance(got.get("machines"), list) else None
    except (urllib.error.URLError, OSError, ValueError):
        return None


def look(watch: Watch, memo: dict, now: float | None = None) -> tuple[int, int]:
    """One look: read, hold against the rules, raise and clear. How many of
    each. What is raised is kept by the memory service; if that does not
    answer, the notice is tried again at the next look."""
    now = time.time() if now is None else now
    if now - memo["tasks"][0] > 600:              # his open tasks: asked for every ten minutes, not every look
        got = memory("list", {"kind": "task", "status": "active", "limit": 50}, WATCH_ASKS)[1]
        memo["tasks"] = (now, got.get("memories") or [] if got.get("ok") else memo["tasks"][1])
    if RETRO_OWNER_SOCKET:                        # what Retro Lab would have the owner told; none when it is away
        got = retro("watch", {}, RETRO_WATCH)[1]
        memo["retro"] = got if got.get("ok") else None
    if COMPUTE_OWNER_SOCKET:                      # the card and its work; none when douglas-compute is away
        got = compute("overview", {}, COMPUTE_LOOKS, wait=5)[1]
        memo["compute"] = got if got.get("ok") else None
    if SECRETARY_OWNER_SOCKET:                    # meetings; none when douglas-secretary is away
        got = secretary("overview", {}, SECRETARY_LOOKS, wait=5)[1]
        memo["secretary"] = got if got.get("ok") else None
    if GALLERY_SOCKET:                            # the pictures he made: here it is being away that is told
        memo["gallery"] = gallery_short()
    found = findings(vitals(), fleet_seen() if FLEET_URL else None, memo["tasks"][1], now, memo)
    to_raise, to_clear = watch.see(found, now)
    raised = cleared = 0
    for f in to_raise:
        got = memory("notice_raise", f, WATCH_ASKS)[1]
        if got.get("ok"):
            raised += 1
            # The key, never the sentence: a task's words are not for the journal.
            print(f"douglas-agent: notice {got.get('what')}: {f['key']} ({f['severity']})", flush=True)
        else:
            watch.unraised(f["key"])
    for key in to_clear:
        if memory("notice_clear", {"key": key}, WATCH_ASKS)[1].get("ok"):
            cleared += 1
            print(f"douglas-agent: notice over: {key}", flush=True)
        else:
            watch.uncleared(key)
    return raised, cleared


def watch_forever() -> None:
    watch, memo = Watch(), {"restarts": {}, "sha": {}, "changed": {}, "tasks": (0.0, [])}
    for n in (memory("notices", {"limit": 200}, WATCH_ASKS)[1].get("open") or []):
        watch.adopt(str(n.get("key")), str(n.get("severity")))
    while True:
        try:
            look(watch, memo)
        except Exception as e:                    # noqa: BLE001 - the watch outlives a bad reading
            print(f"douglas-agent: the watch tripped: {type(e).__name__}", flush=True)
        time.sleep(WATCH_EVERY_S)


def vitals() -> dict:
    """This machine and what runs on it, as read just now. No conversation
    in it: this is what the vitals socket gives to whoever asks."""
    return {"ts": time.time(), "host": host_metrics(), "gpu": gpu_metrics(), "llm": llm_metrics(),
            "disks": disks(), "units": UNITS(), "models": MODELS(), "versions": VERSIONS()}


def capabilities() -> dict | None:
    """What he can do, as his pipeline last wrote it down: read as it is, and
    passed on only in the shape it is known to have. None when there is no
    such file, which is a pipeline from before there was a list, or none."""
    try:
        with open(CAPABILITIES_FILE, encoding="utf-8") as f:
            got = json.loads(f.read(4_000_000))
    except (OSError, ValueError):
        return None
    snap = got.get("snapshot") if isinstance(got, dict) else None
    if not isinstance(snap, dict) or not isinstance(snap.get("capabilities"), list):
        return None
    return {"snapshot": snap, "changes": [c for c in got.get("changes") or [] if isinstance(c, dict)][-60:],
            "summary": str(got.get("summary") or "")[:8000]}


def capabilities_short() -> dict | None:
    """The short of it, for a status that is read every two seconds: how many
    there are and how each stands, in numbers, and the last few changes."""
    got = capabilities()
    if got is None:
        return None
    snap, counts = got["snapshot"], {"working": 0, "not_available": 0, "not_set_up": 0, "not_built": 0, "unknown": 0}
    for e in snap["capabilities"]:
        s = e.get("status") if isinstance(e, dict) and isinstance(e.get("status"), dict) else {}
        key = ("not_built" if s.get("implemented") == "planned" else "not_set_up" if s.get("deployed") == "no" else
               "unknown" if e.get("stale") or s.get("available") not in ("yes", "degraded", "no") else
               "working" if s.get("available") in ("yes", "degraded") else "not_available")
        counts[key] += 1
    num = lambda x: x if isinstance(x, (int, float)) and not isinstance(x, bool) else None      # noqa: E731
    return {"rev": num(snap.get("rev")), "ts": num(snap.get("ts")), "since": num(snap.get("since")),
            "problem": str(snap.get("problem") or "")[:200], "counts": counts,
            "changed": [{"ts": num(c.get("ts")), "kind": str(c.get("kind") or "")[:16], "text": str(c.get("text") or "")[:300]}
                        for c in got["changes"][-5:]]}


def status() -> dict:
    voice = voice_state()
    # Where conversations are kept, the lines of the one in front of him.
    return dict(vitals(), voice=voice, transcript=transcript((voice.get("chats") or {}).get("id") or ""),
                capabilities=capabilities_short(), compute=COMPUTE_SHORT(), secretary=SECRETARY_SHORT(),
                photolab=GALLERY_SHORT())


def vitals_socket() -> socket.socket | None:
    """The socket the machine's vitals are given out at: the one systemd made
    and handed over (douglas-agent-vitals.socket), or, run by hand, one made
    here at VITALS_SOCKET."""
    names = (os.environ.get("LISTEN_FDNAMES") or "").split(":")
    if os.environ.get("LISTEN_PID") == str(os.getpid()) and "vitals" in names:
        return socket.socket(fileno=3 + names.index("vitals"))
    if not VITALS_SOCKET:
        return None
    try:
        os.unlink(VITALS_SOCKET)
    except OSError:
        pass
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.bind(VITALS_SOCKET)
    os.chmod(VITALS_SOCKET, 0o666)
    s.listen(16)
    return s


def serve_vitals(sock: socket.socket) -> None:
    """One reading for each connection, then it is closed. Nothing is read
    from the caller: there is nothing here to ask for, and nothing to change."""
    def give(conn: socket.socket) -> None:
        try:
            conn.settimeout(5)
            conn.sendall(json.dumps(vitals()).encode() + b"\n")
        except (OSError, ValueError):
            pass
        finally:
            conn.close()

    while True:
        try:
            conn, _ = sock.accept()
        except OSError:
            time.sleep(0.5)
            continue
        threading.Thread(target=give, args=(conn,), daemon=True).start()


# ── http ─────────────────────────────────────────────────────────────────

_career_chat = None
_career_init = threading.Lock()


def private_jobcontext(body):
    global _career_chat
    try:
        shared = get_owner_conversation()
        with _career_init:
            if _career_chat is None:
                path = os.path.join(os.path.dirname(__file__), "douglas_private_chat.py")
                spec = importlib.util.spec_from_file_location("douglas_private_chat", path)
                private = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(private)
                _career_chat = private.PrivateChat(shared=shared)
        return 200, _career_chat.call(body)
    except Exception:
        return 503, {"ok": False, "text": "Private jobContext did not answer. Check the record before retrying a change."}


_owner_conversation = None


def latest_room_question():
    # This is a household utterance already available to this device. Only an
    # authenticated recipient may take it into an owner conversation.
    if VOICE_PTT_URL:
        try:
            with urllib.request.urlopen(VOICE_PTT_URL.replace("/ptt","/room-question",1),timeout=1) as response:
                private = json.loads(response.read(20000)).get("room")
                if private:
                    return private
        except (OSError,ValueError):
            pass
    now = time.time()
    for row in reversed(transcript()):
        if row.get("who") != "user" or row.get("via") != "voice":
            continue
        ts = row.get("ts")
        if not isinstance(ts, (int,float)) or not 0 <= now-ts < 300:
            return None
        text = str(row.get("text") or "")[:2000]
        if text:
            key = hashlib.sha256(json.dumps([ts,text]).encode()).hexdigest()[:24]
            return {"id":key, "text":text}
    return None


def get_owner_conversation():
    global _owner_conversation
    with _career_init:
        if _owner_conversation is None:
            path = os.path.join(os.path.dirname(__file__), "douglas_private_chat.py")
            spec = importlib.util.spec_from_file_location("owner_runtime",path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            directory = os.environ.get("DOUGLAS_OWNER_CHAT_DIR")
            _owner_conversation = module.OwnerConversation(directory=directory,keep_history=bool(directory))
        return _owner_conversation


def speak_at_panel(text):
    """Have the voice pipeline say an owner answer aloud. Only the words of
    the answer go, and nothing of them is logged."""
    try:
        url = VOICE_PTT_URL.replace("/ptt","/panel-speak",1)
        req = urllib.request.Request(url,data=json.dumps({"text":text}).encode(),
                                     headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(req,timeout=120) as response:
            said = json.loads(response.read(4096)).get("ok")
        if not said and text:
            print("an owner answer was not said aloud: the room was busy", file=sys.stderr, flush=True)
    except (OSError, ValueError) as error:
        print("an owner answer was not said aloud: " + type(error).__name__, file=sys.stderr, flush=True)


def owner_conversation(body):
    try:
        conversation = get_owner_conversation()
        if body.get("op") == "knowledge_rpc":
            request=body.get("request")
            return (200,{"reply":conversation.mcp(request)}) if isinstance(request,dict) else (400,{"ok":False})
        if body.get("op") in ("papers_journal", "papers_journal_delete", "papers_export",
                              "papers_conversations", "papers_conversation"):
            # His journal about ChatGPT (the Douglas Papers), kept by the voice
            # pipeline's user: read or taken back, on the owner's word alone.
            jid = body.get("id")
            if body["op"] == "papers_journal_delete" and not (isinstance(jid,str) and re.fullmatch(r"[A-Za-z0-9_-]{6,64}",jid)):
                return 400, {"ok":False,"text":"Which entry?"}
            if body["op"] == "papers_conversation" and not (isinstance(jid,str) and re.fullmatch(r"[A-Za-z0-9_-]{4,64}",jid)):
                return 400, {"ok":False,"text":"Which conversation?"}
            ask = ({"action":"delete","id":jid} if body["op"] == "papers_journal_delete" else
                   {"action":"export"} if body["op"] == "papers_export" else
                   {"action":"conversations"} if body["op"] == "papers_conversations" else
                   {"action":"conversation","id":jid} if body["op"] == "papers_conversation" else {"action":"list"})
            req = urllib.request.Request(VOICE_PTT_URL.replace("/ptt","/papers-journal",1),data=json.dumps(ask).encode(),
                                         headers={"Content-Type":"application/json"})
            with urllib.request.urlopen(req,timeout=30) as response:
                return 200, json.loads(response.read(9_000_000))
        if body.get("op") == "panel_capture":
            ticket, action = body.get("ticket"), body.get("action")
            if not isinstance(ticket,str) or not re.fullmatch(r"[0-9a-f]{32}",ticket) or action not in ("start","stop","cancel"):
                return 400, {"ok":False,"text":"Invalid panel capture."}
            url = VOICE_PTT_URL.replace("/ptt","/panel-capture",1)
            req = urllib.request.Request(url,data=json.dumps({"action":action,"ticket":ticket}).encode(),
                                         headers={"Content-Type":"application/json"})
            with urllib.request.urlopen(req,timeout=50) as response:
                captured = json.loads(response.read(32768))
            if not captured.get("ok") or action != "stop":
                return 200, captured
            body = {"op":"turn","via":"deck","text":captured["text"],"room_source":True,"request_id":"press-"+ticket}
        room = latest_room_question() if body.get("op") in ("history","room_turn") else None
        if body.get("op") == "room_turn":
            if not room or room["id"] != body.get("room_id"):
                return 409, {"ok":False,"text":"That room question expired or changed."}
            body = {"op":"turn", "text":room["text"], "room_source":True, "via":body.get("via"),
                    "thread":body.get("thread"), "request_id":"room-"+room["id"]}
        if room and room.get("private_delivery") and body.get("op")=="history":
            conversation.deliver_room_memory(room)
        result = conversation.call(body)
        if str(body.get("request_id","")).startswith("press-"):
            # Asked aloud at the panel: the answer is said aloud there too, by
            # the voice pipeline, which has the house's speaker and his face.
            # No answer is sent too: it ends the thinking the press began.
            said = result.get("text") if result.get("ok") and isinstance(result.get("text"),str) else ""
            threading.Thread(target=speak_at_panel, args=(said,), daemon=True).start()
        if room and body.get("op") == "history" and room["id"] != conversation.delivered:
            result = dict(result,room=room)
        return 200, result
    except Exception as error:
        print("owner conversation failed: " + type(error).__name__, file=sys.stderr, flush=True)
        if str(body.get("request_id","")).startswith("press-"):
            threading.Thread(target=speak_at_panel, args=("",), daemon=True).start()
        return 503, {"ok":False, "text":"Douglas could not finish this turn. Check before retrying a change."}


class Handler(BaseHTTPRequestHandler):
    server_version = "douglas-agent/1"

    def log_message(self, fmt, *args):     # journald gets errors, not polls
        pass

    def _send(self, code: int, obj, kind: str = "text/plain") -> None:
        body = (obj if isinstance(obj, bytes) else json.dumps(obj).encode())
        self.send_response(code)
        self.send_header("Content-Type", "application/json" if not isinstance(obj, bytes)
                         else kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _authorised(self) -> bool:
        q = parse_qs(urlparse(self.path).query)
        return bool(TOKEN) and (q.get("token") or [""])[0] == TOKEN

    def _memory_owner(self):
        secret = os.environ.get("DOUGLAS_OWNER_MEMORY_RELAY","")
        return bool(secret) and hmac.compare_digest(secret.encode(), (self.headers.get("X-Memory-Owner") or "").encode())

    def do_GET(self):  # noqa: N802
        path = urlparse(self.path).path
        if path == "/health":
            return self._send(200, b"ok")
        if path == "/status":
            if not self._authorised():
                return self._send(403, {"error": "forbidden"})
            return self._send(200, status())
        if path == "/avatar/motion":
            if not self._authorised():
                return self._send(403, {"error": "forbidden"})
            return self._send(200, avatar_motion())
        if path == "/voice":
            if not self._authorised():
                return self._send(403, {"error": "forbidden"})
            return self._send(200, voice_brief())
        if path == "/capabilities":
            if not self._authorised():
                return self._send(403, {"error": "forbidden"})
            got = capabilities()
            return self._send(200, dict(got, ok=True) if got is not None else
                              {"ok": False, "message": "Douglas's pipeline has written no list of what he can do"})
        if path == "/speech":
            if not self._authorised():
                return self._send(403, {"error": "forbidden"})
            ask_id = (parse_qs(urlparse(self.path).query).get("id") or [""])[0]
            code, out = speech(ask_id)
            return self._send(code, out, "audio/wav")
        if path == "/picture":
            if not self._authorised():
                return self._send(403, {"error": "forbidden"})
            code, out, kind = picture((parse_qs(urlparse(self.path).query).get("id") or [""])[0])
            return self._send(code, out, kind)
        if path == "/external-events":
            if not self._authorised() or not self._memory_owner():
                return self._send(403, {"error":"Owner credential required."})
            # Observation is a projection of the existing record. Never accept a caller's speaker label.
            events = [{"at":r["ts"],"speaker":"ChatGPT" if r["who"]=="user" else "Douglas",
                       "phase":"received" if r["who"]=="user" else r.get("phase","completed"),"text":r["text"]}
                      for r in transcript(external=True) if isinstance(r["ts"],(float,int))]
            return self._send(200, {"ok":True,"events":events})
        if path == "/transcript":
            if not self._authorised():
                return self._send(403, {"error": "forbidden"})
            q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            return self._send(200, transcript_before(q.get("before"), q.get("limit"), q.get("chat") or ""))
        if path == "/memory":
            if not self._authorised():
                return self._send(403, {"error": "forbidden"})
            q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            if q.get("op") not in ("notices","stats") and not self._memory_owner():
                return self._send(403, {"error":"Owner credential required."})
            if q.get("op") == "notices" and not self._memory_owner():
                code, out = memory("operational_notices", q, {"operational_notices": ("limit",)})
            else:
                code, out = memory(q.get("op"), q, MEMORY_LOOKS)
            return self._send(code, out)
        if path == "/retro":
            if not self._authorised():
                return self._send(403, {"error": "forbidden"})
            q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            code, out = retro(q.get("op"), q, RETRO_LOOKS)
            return self._send(code, out)
        if path == "/compute":
            if not self._authorised():
                return self._send(403, {"error": "forbidden"})
            q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            code, out = compute(q.get("op"), q, COMPUTE_LOOKS)
            return self._send(code, out)
        if path == "/secretary":
            if not self._authorised():
                return self._send(403, {"error": "forbidden"})
            q: dict = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            for k in ("from", "limit"):               # numbers, where numbers are meant
                if str(q.get(k) or "").isdigit():
                    q[k] = int(q[k])
            q["words"] = q.get("words") in ("1", "true")
            if q.get("op") == "export":               # a meeting as a document: longer to make, and longer
                code, out = secretary("export", q, SECRETARY_LOOKS, wait=60.0, most=SECRETARY_EXPORT_MAX)
            else:
                code, out = secretary(q.get("op"), q, SECRETARY_LOOKS)
            return self._send(code, out)
        if path == "/retro/file":
            if not self._authorised():
                return self._send(403, {"error": "forbidden"})
            q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            return self._retro_file(q.get("what"), q.get("id"))
        if path in ("/retro/screen", "/retro/sound"):
            if not self._authorised():
                return self._send(403, {"error": "forbidden"})
            q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            return self._retro_live(path == "/retro/sound", q.get("id"), q.get("wav") == "1", q.get("one") == "1")
        return self._send(404, {"error": "not found"})

    def _retro_live(self, sound: bool, ident, wav: bool, one: bool = False) -> None:
        """A running machine's screen, or what it plays, for as long as it
        runs and somebody is there to take it. Each picture is asked for at
        the owner's door once there is a newer one than the last; nothing
        is kept here."""
        if not re.fullmatch(r"[0-9a-f]{1,12}", str(ident or "")):
            return self._send(400, {"ok": False, "text": "That is not a machine."})
        if not RETRO_WATCHERS.acquire(blocking=False):
            return self._send(429, {"ok": False, "text": "Too many screens are watching machines at once."})
        import base64
        try:
            self.connection.settimeout(20)                # a screen that has stopped taking it does not keep its place for ever
            mark = "offset" if sound else "after"
            code, got = retro("sound" if sound else "frame", {"id": ident, mark: 0}, RETRO_LIVE)
            if code != 200 or not got.get("ok"):
                return self._send(404 if code == 200 else code, got)
            if one and not sound:
                block = base64.b64decode(got.get("data") or "")
                if not block:
                    return self._send(503, {"ok": False, "text": "The machine's screen has shown nothing yet."})
                self.send_response(200)
                self.send_header("Content-Type", str(got.get("mime") or "image/jpeg"))
                self.send_header("Content-Length", str(len(block)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(block)
                return None
            self.send_response(200)
            self.send_header("Content-Type", ("audio/wav" if wav else "application/octet-stream") if sound
                             else "multipart/x-mixed-replace; boundary=retroframe")
            if sound:
                self.send_header("X-Sound-Rate", str(int(got.get("rate") or 22050)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            if sound and wav:                                # a WAV with no end: for a player that wants a file
                rate = int(got.get("rate") or 22050)
                self.wfile.write(b"RIFF" + b"\xff\xff\xff\xff" + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
                                 + b"data" + b"\xff\xff\xff\xff")
            while True:
                block = base64.b64decode(got.get("data") or "")
                if sound:
                    at = int(got.get("offset") or 0)
                    if block:
                        self.wfile.write(block)
                    else:
                        time.sleep(0.02)
                else:
                    at = int(got.get("n") or 0)
                    if block:
                        self.wfile.write(b"--retroframe\r\nContent-Type: " + str(got.get("mime") or "image/jpeg").encode()
                                         + b"\r\nContent-Length: " + str(len(block)).encode() + b"\r\n\r\n" + block + b"\r\n")
                self.wfile.flush()
                code, got = retro("sound" if sound else "frame", {"id": ident, mark: at}, RETRO_LIVE)
                if code != 200 or not got.get("ok"):         # the machine was stopped: so is this
                    return None
        except OSError:
            return None                                       # nobody is watching any more
        finally:
            RETRO_WATCHERS.release()

    def _retro_file(self, what, ident) -> None:
        """One file from Retro Lab, sent as it is read: a piece at a time
        from the owner's door, so that a disk image of some gigabytes is
        never held here whole."""
        if what not in RETRO_WHATS or not re.fullmatch(r"[0-9a-f]{1,12}", str(ident or "")):
            return self._send(400, {"ok": False, "text": "That is not something Retro Lab hands over."})
        import base64
        code, first = retro("piece", {"what": what, "id": ident, "offset": 0}, RETRO_FILE)
        if code != 200 or not first.get("ok"):
            return self._send(404 if code == 200 else code, first)
        name = re.sub(r'[^A-Za-z0-9._ ()-]', "_", str(first.get("name") or "file"))[:120] or "file"
        size = int(first.get("size") or 0)
        self.send_response(200)
        self.send_header("Content-Type", str(first.get("mime") or "application/octet-stream"))
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        piece, sent = first, 0
        try:
            while True:
                block = base64.b64decode(piece.get("data") or "")
                self.wfile.write(block)
                sent += len(block)
                if piece.get("eof") or not block or sent >= size:
                    return
                code, piece = retro("piece", {"what": what, "id": ident, "offset": sent}, RETRO_FILE)
                if code != 200 or not piece.get("ok"):
                    self.close_connection = True         # cut short: the length that was promised says so
                    return
        except OSError:
            self.close_connection = True

    def do_POST(self):  # noqa: N802
        path = urlparse(self.path).path
        if path not in ("/ptt", "/say", "/hear", "/conversation", "/jobcontext", "/memory", "/approval", "/page", "/switch", "/chat", "/retro",
                        "/compute", "/secretary", "/mute", "/voice-preset", "/gallery"):
            return self._send(404, {"error": "not found"})
        if not self._authorised():
            return self._send(403, {"error": "forbidden"})
        try:
            n = min(int(self.headers.get("Content-Length") or 0),
                    {"/say": SAY_BODY_MAX, "/hear": HEAR_BODY_MAX, "/conversation": SAY_BODY_MAX,
                     "/memory": MEMORY_BODY_MAX, "/retro": RETRO_BODY_MAX,
                     "/secretary": SECRETARY_BODY_MAX}.get(path, 16384))
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            body = {}
        if path == "/conversation":
            if not self._memory_owner():
                return self._send(403, {"ok": False, "text": "Owner credential required."})
            return self._send(*owner_conversation(body if isinstance(body, dict) else {}))
        if path == "/jobcontext":
            if not self._memory_owner():
                return self._send(403, {"ok": False, "text": "Owner credential required."})
            return self._send(*private_jobcontext(body if isinstance(body, dict) else {}))
        if path == "/memory":
            body = body if isinstance(body, dict) else {}
            if not self._memory_owner():
                return self._send(403, {"error":"Owner credential required."})
            code, out = memory(body.get("op"), body, MEMORY_CHANGES)
            return self._send(code, out)
        if path == "/retro":
            body = body if isinstance(body, dict) else {}
            code, out = retro(body.get("op"), body, RETRO_CHANGES)
            return self._send(code, out)
        if path == "/gallery":
            # The owner's and nobody else's: what he asked for in his own
            # conversation is in it.
            if not self._memory_owner():
                return self._send(403, {"ok": False, "text": "Owner credential required."})
            body = body if isinstance(body, dict) else {}
            code, out = gallery(body.get("op"), body)
            if body.get("op") not in ("list", "get", "image", "stats"):
                GALLERY_SHORT.at = 0.0
            return self._send(code, out)
        if path == "/compute":
            body = body if isinstance(body, dict) else {}
            code, out = compute(body.get("op"), body, COMPUTE_CHANGES)
            COMPUTE_SHORT.at = 0.0                    # the next status says what it is now, not what it was
            return self._send(code, out)
        if path == "/secretary":
            code, out = secretary_change(body if isinstance(body, dict) else {})
            if not isinstance(body, dict) or body.get("op") != "piece":
                SECRETARY_SHORT.at = 0.0
            return self._send(code, out)
        relay = {"/say": relay_say, "/hear": relay_hear, "/approval": relay_approval, "/page": relay_page,
                 "/switch": relay_switch, "/chat": relay_chat, "/mute": relay_mute,
                 "/voice-preset": relay_voice_preset}.get(path, relay_ptt)
        code, out = relay(body if isinstance(body, dict) else {})
        return self._send(code, out)


def jobs_handed_over() -> bool:
    """Whether a research job handed to the worker is still out, by the owner conversation's own
    file. Such a job is to be asked after again, and its end told, without waiting for the owner
    to say something first: that is done by the owner's runtime, which is otherwise loaded at the
    first request for it."""
    try:
        with open(os.path.join(os.environ.get("DOUGLAS_OWNER_CHAT_DIR") or "/nonexistent", "delegations.json"),
                  encoding="utf-8") as f:
            rows = json.load(f)
        return any(isinstance(row, dict) and not row.get("told") for row in rows)
    except (OSError, ValueError, TypeError):
        return False


def resume_handed_over() -> None:
    try:
        if jobs_handed_over():
            get_owner_conversation()
    except Exception as error:      # noqa: BLE001 - the owner's next message loads it as before
        print("jobs handed over are not watched yet: " + type(error).__name__, file=sys.stderr, flush=True)


def main() -> None:
    if not TOKEN:
        print("douglas-agent: DOUGLAS_AGENT_TOKEN is empty - every request "
              "but /health will be refused", flush=True)
    CPU.sample()                          # prime, so the first poll has an interval
    door = vitals_socket()
    if door is not None:
        threading.Thread(target=serve_vitals, args=(door,), daemon=True).start()
    watching = WATCH and bool(MEMORY_OWNER_SOCKET)
    if watching:
        threading.Thread(target=watch_forever, daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"douglas-agent: listening on :{PORT}, model at {LLM_URL}, vitals socket "
          f"{'on' if door is not None else 'off'}, watch {'on' if watching else 'off'}"
          + (", with the fleet" if watching and FLEET_URL else ""), flush=True)
    threading.Thread(target=resume_handed_over, daemon=True, name="handed-over").start()
    srv.serve_forever()


if __name__ == "__main__":
    main()
