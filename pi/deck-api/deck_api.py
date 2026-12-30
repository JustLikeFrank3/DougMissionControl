#!/usr/bin/env python3
"""deck-api — one entry point for every Flight Deck boot trigger.

Runs ON THE PI, installed to /opt/flightdeck by pi/setup-deck.sh and served
by the deck-api systemd unit. It is a *wrapper*: it never reimplements the
boot logic, it shells out to the same /usr/local/bin/flightsim-boot.sh that
fauxmo has always called, and it learns what that script is doing by
following its journald output. flightsim-boot.sh is unmodified.

    GET  /api/state              current state as JSON
    GET  /api/fleet              the machines, what each is for, whether it
                                 answers and what it reports: a reading, for
                                 something that may look and not touch. Opens
                                 to DECK_READ_TOKEN as well, which opens
                                 nothing else.
    GET  /api/events             the same, streamed (SSE) on every change
    GET  /api/panel              whether the page on this Pi's own panel is
                                 up: how many event streams are held from
                                 this machine itself. The kiosk's watchdog
                                 asks.
    POST /api/boot               {"target":"windows|linux","intent":"..."}
    POST /api/launch             target already up — fire greeting + profile
    POST /api/abort              kill an in-flight run
    POST /api/hook/greeting      Windows reports the greeting spoke (phase 6/7)
    GET  /api/douglas            Douglas's metrics, voice state and transcript
    POST /api/douglas/ptt        {"action":"start|stop|cancel"} push-to-talk
    POST /api/douglas/say        {"text":"...","via":"deck|phone"} typed turn;
                                 "image":"<base64>" adds a picture to look at
    POST /api/douglas/hear       {"audio":"<base64 16-bit mono PCM>","rate":16000}
                                 a turn recorded on the phone's own microphone
    GET  /api/douglas/picture    ?id=<a transcript line's "image">: a picture he drew
    GET  /api/douglas/speech     ?id=<the turn's id>: his reply as a WAV, for
                                 the phone to play
    POST /api/douglas/approval   {"id":"<what is waiting>","yes":true|false} the
                                 owner's answer to a change of his; or
                                 {"id":"...","ack":true}: a page about it was
                                 seen, which is not an answer
    GET  /api/avatar             whether Douglas's face can be drawn, and by what
    GET  /api/avatar/state       what Douglas is doing, in one word, for a face to follow
    GET  /api/avatar/portrait    the still portrait (JPEG)
    GET  /api/avatar/loop        ?state=idle|listening|thinking: him not speaking (MP4)
    GET  /api/avatar/house       speech being played in the house, as silent frames
    POST /api/avatar/render      {"audio":"<base64 WAV>","turn":"..."}: his face
                                 saying it, frame after frame as it is drawn
    POST /api/avatar/cancel      {"turn":"..."}: stop drawing that turn
    GET  /api/douglas/transcript ?before=<ts>&limit=<n>: older lines of his
                                 conversation, for a screen scrolled up
    GET  /api/douglas/memory     ?op=list|get|events|stats: what he remembers,
                                 and the record of what he did
    POST /api/douglas/memory     {"op":"correct|add|delete|restore|purge", ...}
    GET  /api/douglas/retro      ?op=capabilities|storage|devices|images|jobs|...:
                                 Retro Lab on Douglas, for the owner to read
    POST /api/douglas/retro      {"op":"acquire|import|cancel|retry|keep|remove|upload_piece|...", ...}
                                 the owner has a drive imaged, an image brought in
                                 or uploaded in pieces, a job stopped, a master removed
    GET  /api/douglas/retro/screen ?id=<machine>   its screen, live, picture after picture
    GET  /api/douglas/retro/sound  ?id=<machine>   what it plays, live, as plain samples
    GET  /api/douglas/retro/file ?what=file|pdf|preview|media|master|bundle|save&id=<n>:
                                 a recovered file, its PDF, an image or a zip of
                                 several, for the owner to keep
    GET  /api/douglas/compute    ?op=overview|jobs: the workstation's card and the
                                 work sent to it, as douglas-compute keeps it. Where
                                 it stands is in /api/douglas already ("compute")
    POST /api/douglas/compute    {"op":"card","on":false} the card not used at all,
                                 {"op":"lane","batch":"shut|open"} the worker's own
                                 switch, for the system the workstation is in now,
                                 {"op":"cancel|forget|look"}
    GET  /api/usage              how much of the Claude and ChatGPT plans is used
                                 and when each comes back: every provider's newest
                                 true reading, taken on the workstation under Linux
                                 and kept here, with the reason when none is newer
    GET  /api/douglas/secretary  ?op=overview|session|transcript|summary: meetings
                                 recorded and written down by douglas-secretary.
                                 Whether one is being recorded now is in
                                 /api/douglas already ("secretary")
    GET  /api/douglas/secretary/pdf ?id=<meeting>[&what=all|notes|transcript]: one
                                 of them as a PDF, to save: its summary and notes,
                                 the places marked and what was said
    POST /api/douglas/secretary  {"op":"start","id":"...","consent":true} a recording
                                 begun, {"op":"piece","n":0,"audio":"<base64>"} its
                                 sound, {"op":"pause|resume|bookmark|stop|finish|cancel|
                                 delete|title|private|again|summarize"}, and
                                 {"op":"approve|dismiss","n":0} the owner's yes or no
                                 to something proposed for Douglas's memory
    POST /api/douglas/chat       {"op":"new|switch|rename|delete","id":"...","title":"..."}:
                                 his conversations, where they are kept
    POST /api/douglas/mute       {"on":true|false}: the house's microphone muted,
                                 or not. While it is, no press and no wake word
                                 is heard; it is kept on Douglas across a restart
                                 the owner puts a memory right or takes it away
    GET  /api/cameras            DougRing: switches, cameras, health, journal (owner)
    POST /api/cameras            {"op":"switch|enable|disable|name|forget|refresh", ...}
    POST /api/cameras/image      {"camera":"<id or name>"}: a picture, now (owner)
    GET  /api/beacon             DougBeacon, the lamp: what it shows and why, whether
                                 it answers, brightness, quiet hours, the map (owner)
    POST /api/beacon             {"op":"override|release|test|settings", ...}: set by
                                 hand for a time, back to following Douglas, a test,
                                 the owner's settings; dougbeacon checks each
    GET  /api/eyes/cameras       Douglas's switched-on cameras (DECK_CAMERA_TOKEN)
    POST /api/eyes/image         {"camera":"<id or name>"}: a picture for him to
                                 look at (DECK_CAMERA_TOKEN); X-Observation says
                                 which camera, when, and how old
    GET  /api/walle              WALL-E, the robot vacuum: the owner's reading
                                 ({"installed": false} when he is not on node1)
    GET  /api/walle/journal      what was asked of him and what he did (owner)
    POST /api/walle/switch|clean|pause|dock|yes|no   the owner's requests; deck-api
                                 adds which screen they came from
    POST /api/walle/mcp          Douglas's five WALL-E tools, MCP over JSON-RPC
                                 (DECK_WALLE_TOKEN, which opens nothing else)
    GET  /api/push              whether notices can be pushed to a phone, and to
                                 how many; and how Douglas's pages have gone
    POST /api/push/register      {"token":"<Apple's device token>","env":"development|production"}
    POST /api/push/forget        {"token":"..."}
    POST /api/push/test          one notification to every registered phone
    GET  /                       the deck UI (the 2560x720 panel)
    GET  /m                      the same deck for a phone, over the tailnet

State detection reuses exactly the probes the orchestrator already relies on
-- no new exporters are installed by this project:

    :9106 answers -> Windows        (that separate Grafana project's exporter)
    :9105 answers -> Linux
    :9107/status  -> Windows, and more reliable than :9106, which has died
                     on its own more than once
    icmp          -> the NIC has power, nothing more

Requests from loopback (the kiosk browser) need no token. Requests from
anywhere else need DECK_TOKEN from /etc/flightsim/boot.env, as ?token= or in
an "Authorization: Bearer" header (which keeps it out of the address),
same trust model as windows/boot-agent.ps1: fine behind a home router, not
something to expose to the internet.
"""

from __future__ import annotations

import base64
import binascii
from concurrent.futures import ThreadPoolExecutor
import hmac
import hashlib
import json
import math
import os
import re
import shlex
import shutil
import signal
import secrets
import tempfile
import sys
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlparse

# ── configuration ─────────────────────────────────────────────────────────

BOOT_ENV = Path("/etc/flightsim/boot.env")
ORCHESTRATOR = "/usr/local/bin/flightsim-boot.sh"
UI_DIR = Path(os.environ.get("DECK_UI_DIR", "/opt/flightdeck/deck-ui"))
# tmpfs: the Pi boots off a thumb drive and this file is rewritten on every
# state change. Nothing here needs to survive a reboot.
RUN_DIR = Path("/run/flightdeck")

LOCK_FILE = "/tmp/flightsim-boot.lock"

# Phase 1 is set when a trigger arrives here; 2-5 are derived from the
# orchestrator's own log lines and our probes; 6-7 need the Windows greeting
# to call back, which is not wired in v0.1 — they stay pending.
PHASES = [
    "IDLE",
    "TRIGGER",
    "PROBE",
    "KICK",
    "PING",
    "OS UP",
    "LOGON",
    "LAUNCHED",
]
PHASE_OS_UP = 5
PHASE_LOGON = 6      # greeting's callback at Windows logon
PHASE_LAUNCHED = 7   # greeting's callback after starting the intent's app
PHASE_MAX_V01 = PHASE_OS_UP  # all a linux-target run can observe
# How long a Windows run waits at OS UP for the greeting to call back before
# closing anyway. Auto-logon plus the greeting takes well under a minute; five
# means the callback path is broken, and the run still closes "ok" — a missing
# greeting is a missing observation, not a failed boot.
CALLBACK_GRACE_S = 300


def read_env(path: Path) -> dict:
    """Parse the shell KEY=value file the orchestrator already reads."""
    out = {}
    if not path.is_file():
        return out
    for raw in path.read_text(errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[7:].strip()
        try:
            parts = shlex.split(val, comments=True)
        except ValueError:
            parts = [val.strip()]
        out[key] = parts[0] if parts else ""
    return out


ENV = read_env(BOOT_ENV)


def cfg(key: str, default: str) -> str:
    return os.environ.get(key) or ENV.get(key) or default


WS_LAN = cfg("WS_LAN", "192.168.1.50")
# Liveness probes — "does anything answer HTTP under this OS". These may point
# at something with no metrics at all; on this deployment :9108 simply returns
# the string "linux".
WIN_PORT = int(cfg("WIN_PORT", "9106"))
LINUX_PORT = int(cfg("LINUX_PORT", "9105"))

# Metrics endpoints — a different thing, and often a different address. The
# Linux exporter answers over the point-to-point link rather than the LAN, and
# exporters serve exposition format at /metrics, not at /.
WIN_METRICS_URL = cfg("WIN_METRICS_URL", f"http://{WS_LAN}:9106/metrics")
LINUX_METRICS_URL = cfg("LINUX_METRICS_URL", f"http://{WS_LAN}:9105/metrics")
AGENT_PORT = int(cfg("WIN_AGENT_PORT", "9107"))
AGENT_TOKEN = cfg("WIN_AGENT_TOKEN", "")
# windows/sim-agent — the SimConnect owner, on its own port and its own token.
# Windows-only by construction, and gone whenever MSFS is not running. Both are
# normal operation, so neither is reported as a fault.
# The Linux boot agent, so the panel can stop that OS as well as start it.
# deck-api knew only the Windows one until there was a reason to.
# The point-to-point link, which only exists under the workstation's Linux
# boot and which no DHCP lease can move. The orchestrator has always used it as
# a self-contained "Linux is up" signal; deck-api knew only WS_LAN, so the night
# the workstation's LAN address changed under it the panel called a running
# Linux box "off" while this link sat there answering. Derived from LINUX_SSH
# exactly as flightsim-boot.sh derives it, so boot.env stays the one place.
LINUX_PROBE_IP = cfg("LINUX_PROBE_IP", "") or cfg("LINUX_SSH", "").rpartition("@")[2]
LINUX_AGENT_PORT = int(cfg("LINUX_AGENT_PORT", "9108"))
LINUX_AGENT_TOKEN = cfg("LINUX_AGENT_TOKEN", "")
SIM_PORT = int(cfg("SIM_AGENT_PORT", "9109"))
SIM_TOKEN = cfg("SIM_AGENT_TOKEN", "")
# The Mac mini. Liveness only — it runs no exporter, so the card claims
# nothing beyond what a ping and two TCP handshakes can observe.
MAC_LAN = cfg("MAC_LAN", "192.168.1.68")
# The MacBook. Same liveness-only contract as the mini, but addressed by
# mDNS name, not IP: a laptop's DHCP lease moves with every couch and café,
# and a pinned address would call it "off" from the far side of the room.
# "off" is also what a closed lid reports — that is the truth of a laptop,
# not a fault, so nothing alarms on it.
MOBILE_HOST = cfg("MOBILE_HOST", "DougMobile.local")
# Resolve the tailnet names rather than following a reused LAN lease.
FLEET_PEERS = {"dougacq": cfg("DOUGACQ_HOST", "dougacq"),
               "dougsilentpartner": cfg("DOUGSILENTPARTNER_HOST", "dougsilentpartner")}
# Douglas — the AI. A headless GEEKOM A9 Mega that does nothing but host the
# assistants, reached by its Tailscale MagicDNS name so the same address works
# from this Pi, the phone and DougVoice alike (this Pi must be on the tailnet
# with MagicDNS accepted, or set the full douglas.<tailnet>.ts.net here).
# Ports are the services it is built to run: llama.cpp's OpenAI-compatible
# server, the Open WebUI chat front end, and Wyoming speech-to-text and
# text-to-speech for DougVoice. Each is observed as an open door, nothing more.
DOUGLAS_HOST = cfg("DOUGLAS_HOST", "douglas")
DOUGLAS_LLM_PORT = int(cfg("DOUGLAS_LLM_PORT", "8081"))
DOUGLAS_CHAT_PORT = int(cfg("DOUGLAS_CHAT_PORT", "8080"))
DOUGLAS_STT_PORT = int(cfg("DOUGLAS_STT_PORT", "10300"))
DOUGLAS_TTS_PORT = int(cfg("DOUGLAS_TTS_PORT", "10200"))
# DougVoice — Douglas's ears and mouth: a Pi Zero 2 W under a Whisplay HAT.
# It hears and speaks; every thought happens on Douglas. Liveness, ssh, and
# the Wyoming satellite port it listens for Douglas on.
VOICE_HOST = cfg("VOICE_HOST", "dougvoice")
VOICE_SAT_PORT = int(cfg("VOICE_SAT_PORT", "10700"))
# douglas/douglas-agent.py on Douglas: one JSON for the DOUGLAS surface
# (host, GPU and model-server metrics, voice state, recent transcript) and
# the push-to-talk relay. Token-gated both ways — the transcript is private.
DOUGLAS_AGENT_PORT = int(cfg("DOUGLAS_AGENT_PORT", "9111"))
DOUGLAS_AGENT_TOKEN = cfg("DOUGLAS_AGENT_TOKEN", "")
DOUGLAS_PICTURE_MAX = 11_000_000      # base64 characters: about 8 MB of picture
# Douglas's face: avatar/douglas-avatar.py on the workstation with the
# graphics card. Optional, and off until AVATAR_URL is set: without it the
# routes say so and every screen keeps the voice it has. The token goes in a
# header, never in an address, and is nothing of Douglas's own.
# One address, or several with spaces between: the workstation starts as
# Windows or as Linux and is a different machine on the tailnet as each, so
# it has two names and only ever answers to one of them. Which is in use is
# kept below (avatar_address).
AVATAR_URL = cfg("AVATAR_URL", "").strip()
AVATAR_TOKEN = cfg("AVATAR_TOKEN", "")
AVATAR_IDENTITY = cfg("AVATAR_IDENTITY", "robot")
ROBOT_PORTRAIT = UI_DIR / "assets" / "douglas-robot.jpg"
AVATAR_WAV_MAX = 16_000_000           # base64 characters: two minutes of his voice
DOUGLAS_AUDIO_MAX = 4_500_000         # base64 characters: a recording of half a minute
# Which inputs to offer on a monitor that will NOT declare its own. Empty -
# the default - means offer everything.
#
# This used to default to the HP 32f's list, because that panel refused the DDC
# capabilities request and the operator had to state the fact somewhere. The
# background capabilities probe has since fixed that at the source: the HPs now
# declare vga/hdmi1/hdmi2 for themselves, so the only monitors still falling
# back here are the ones nobody knows anything about.
#
# For those, one desk-wide list is worse than nothing. A 49" Samsung that
# answers no capabilities request and misreports its own input as hdmi2 while
# sitting on DisplayPort got offered VGA, HDMI 1 and HDMI 2 and no way back to
# DP - a button that does nothing costs a tap, and a missing button costs a
# walk to the monitor's OSD.
MON_DEFAULT_INPUTS = [s for s in
                      cfg("MON_DEFAULT_INPUTS", "").split(",") if s.strip()]
# Now-playing under Linux, when someone builds the endpoint: same /media shape
# on this port. Absent is fine — the widget reads "no source".
LINUX_MEDIA_PORT = int(cfg("LINUX_MEDIA_PORT", "9110"))
LINUX_MEDIA_TOKEN = cfg("LINUX_MEDIA_TOKEN", "")
DECK_TOKEN = cfg("DECK_TOKEN", "")
# A second token, for something that should see the fleet and touch nothing
# (Douglas). It opens GET /api/fleet and no other route: not the state the
# panel is drawn from, not Douglas's conversation or memory, and none of the
# routes that boot, shut down or change anything. Set to the deck's own
# token it would be the deck's own token, so then it counts as unset.
DECK_READ_TOKEN = cfg("DECK_READ_TOKEN", "")
if DECK_READ_TOKEN and DECK_READ_TOKEN == DECK_TOKEN:
    print("deck-api: DECK_READ_TOKEN is the same as DECK_TOKEN - ignored, nothing "
          "opens to it until it is a token of its own", file=sys.stderr, flush=True)
    DECK_READ_TOKEN = ""
# DougRing's door on this Pi, and a third token, for Douglas's camera tool:
# it opens the two /api/eyes routes (his switched-on cameras, and a picture
# from one) and nothing else. Shared with the deck's or the fleet's token it
# would be theirs, so then it counts as unset.
DOUGRING_SOCKET = cfg("DOUGRING_SOCKET", "/run/dougring/api.sock")
DECK_CAMERA_TOKEN = cfg("DECK_CAMERA_TOKEN", "")
if DECK_CAMERA_TOKEN and DECK_CAMERA_TOKEN in (DECK_TOKEN, DECK_READ_TOKEN):
    print("deck-api: DECK_CAMERA_TOKEN is the same as another token - ignored",
          file=sys.stderr, flush=True)
    DECK_CAMERA_TOKEN = ""
# WALL-E's door on this Pi (walle/walle.py), and a fourth token, for
# Douglas's five WALL-E tools: it opens POST /api/walle/mcp and nothing else,
# and nothing else opens that route. Shared with another token it would be
# that token's too, so then it counts as unset and the route stays shut.
WALLE_SOCKET = cfg("WALLE_SOCKET", "/run/walle/api.sock")
DECK_WALLE_TOKEN = cfg("DECK_WALLE_TOKEN", "")
if DECK_WALLE_TOKEN and DECK_WALLE_TOKEN in (DECK_TOKEN, DECK_READ_TOKEN, DECK_CAMERA_TOKEN):
    print("deck-api: DECK_WALLE_TOKEN is the same as another token - ignored, WALL-E's tools "
          "stay shut until it is a token of its own", file=sys.stderr, flush=True)
    DECK_WALLE_TOKEN = ""
# DougBeacon's door on this Pi (dougbeacon/dougbeacon.py), the lamp that
# shows what Douglas is doing. Opened for the owner only, on the deck's token:
# Douglas has no route to it, since the lamp follows him and is not his to set.
DOUGBEACON_SOCKET = cfg("DOUGBEACON_SOCKET", "/run/dougbeacon/api.sock")
# This Pi's own services worth knowing the health of, by unit name.
FLEET_UNITS = tuple(cfg("FLEET_UNITS", "deck-api fauxmo k3s tailscaled").split())
# Where the phone page is on HTTPS, if pi/mobile-https.sh has put it there:
# https://<this machine>.<tailnet>.ts.net. The plain page offers it, because
# only an HTTPS page is lent a phone's microphone.
DECK_HTTPS_URL = cfg("DECK_HTTPS_URL", "").rstrip("/")
LISTEN_PORT = int(cfg("DECK_PORT", "8088"))
POLL_IDLE = float(cfg("DECK_POLL_IDLE", "5"))
POLL_BUSY = float(cfg("DECK_POLL_BUSY", "2"))

# The pre-existing jobContext wallboard. Flight Deck displays it and owns
# none of it — no dashboards are provisioned, no metrics are stored, and the
# playlist selection below reproduces wallboard-kiosk.sh's semantics rather
# than inventing new ones. See docs/flight-deck/pi-wallboard-findings.md.
# 127.0.0.1, not "localhost": on Debian localhost resolves to ::1 first, and
# k3s's ServiceLB publishes Grafana's hostPort on IPv4 only — so urllib
# connected to ::1 and got nothing while curl's happy-eyeballs fell back.
GRAFANA_URL = cfg("GRAFANA_URL", "http://127.0.0.1:3000").rstrip("/")
PLAYLIST_PREFIX = cfg("PLAYLIST_PREFIX", "jcmcp-wallboard-")
# Only boards meant for a kiosk get a nav button. Set to "" to list them all.
EVALS_DASH_PREFIX = cfg("EVALS_DASH_PREFIX", "kiosk-")
DASH_CACHE_SECS = float(cfg("EVALS_DASH_CACHE", "60"))
# Nav-label aliases ("uid=LABEL;uid=LABEL") for boards whose uid no longer
# says what they show. kiosk-ollama's uid is load-bearing on the jobContext
# side (playlists reference it) but the board now shows whatever local model
# the workstation serves. An alias only relabels a board Grafana actually
# listed — a vanished uid still vanishes from the nav.
_DASH_ALIASES = {k.strip(): v.strip() for k, _, v in
                 (p.partition("=") for p in
                  cfg("EVALS_DASH_LABELS", "kiosk-ollama=LOCAL MODEL").split(";"))
                 if k.strip() and v.strip()}

def _stamp(path) -> str:
    try:
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(path.stat().st_mtime))
    except OSError:
        return "unknown"


def _ui_stamp() -> str:
    """Newest mtime across the UI bundle.

    The kiosk browser keeps running across a deck-api restart, so installing
    new HTML/CSS/JS changes nothing on screen until the page is reloaded.
    Publishing this lets the page notice and reload itself.
    """
    try:
        newest = max(p.stat().st_mtime for p in UI_DIR.rglob('*') if p.is_file())
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(newest))
    except (OSError, ValueError):
        return "unknown"


try:
    _src = Path(__file__).resolve()
    BUILD = {"file": str(_src), "mtime": _stamp(_src), "ui": _ui_stamp()}
except OSError:
    BUILD = {"file": __file__, "mtime": "unknown", "ui": "unknown"}

# media came back as "audio", and this time it has something to show. It was
# dropped when it was a transport with three buttons on it, which the DECK rail
# does better in a tenth of the space; the rail widget stays for exactly that
# reason. What earns a surface is the spectrum — 2560x720 is a preposterous
# shape for a dashboard and the right one for a spectrum analyser, and 48 bands
# in a 600 px column is a garnish rather than a thing worth looking at.
# squadrons came and went: without a telemetry API the surface was a blind
# macro deck, and its SendInput keystrokes never reached the game anyway.
# nav rides the sim agent's /state (lat/lon/gs/track readouts) via /api/sim —
# no new endpoint, the pass-through already carries it.
# douglas is the AI's own surface: its metrics, the conversation, and a
# push-to-talk that asks DougVoice to listen (this panel has no microphone).
SURFACES = ("deck", "evals", "nav", "sim", "displays", "audio", "douglas", "idle")
# idle is the resting state: a clock and the boot tiles, nothing that updates
# faster than once a second. The panel spends most of its life with nothing
# happening, and its previous default - a dense wallboard for a stack that has
# since moved to cloud LLMs - meant maximum pixels at minimum relevance.
DEFAULT_SURFACE = cfg("DEFAULT_SURFACE", "idle")
if DEFAULT_SURFACE not in SURFACES:
    DEFAULT_SURFACE = "idle"

# Launch profiles the UI offers. Keys are the FLIGHT_INTENT values
# windows/jarvis-greeting.ps1 already understands.
PROFILES = {
    "sim": {"target": "windows", "label": "FLIGHT SIM", "sub": "MSFS 2024"},
    "squadrons": {"target": "windows", "label": "SQUADRONS", "sub": "STAR WARS"},
    "plain": {"target": "windows", "label": "WINDOWS", "sub": "greeting only"},
    "code": {"target": "linux", "label": "LINUX", "sub": "VS Code"},
}

# ── state ─────────────────────────────────────────────────────────────────


class Deck:
    """Everything the UI renders, behind one lock and a version counter."""

    def __init__(self) -> None:
        self._cv = threading.Condition()
        self.version = 0
        self.state = {
            # `since`: when the OS state last CHANGED. `last_alive`: when a
            # probe last got an answer. Two different clocks — the UI once
            # rendered `since` as "last seen", which reads "last seen 0 s" on a
            # host that just went dark. The moment it went dark is not the last
            # time it was seen.
            # `since_seen`: whether that change was seen happening. The first
            # look after this program starts is a change too (from not
            # knowing), and "running Linux since then" would be a lie.
            "workstation": {"os": "unknown", "since": None, "since_seen": False,
                            "last_alive": None, "ip": WS_LAN, "agent": False},
            "boot": {"in_flight": False, "target": None, "intent": None,
                     "phase": 0, "phase_name": "IDLE", "started": None,
                     "elapsed": 0, "result": None, "observable_max": PHASE_MAX_V01,
                     "os_up_at": None},
            "last_boot": None,
            "pi": {"temp_c": None, "load": None, "mem_pct": None,
                   "uptime": None, "cpu_pct": None},
            # Latest sample only — no history is kept anywhere on the Pi.
            "telemetry": {"ts": None, "source": None, "ws": {}, "pi": {}},
            # Coarse sim link, for the nav strip, on the ordinary poll cadence.
            # The SIM surface itself reads /api/sim far faster — see sim_state().
            "sim": {"link": False, "session": False, "aircraft": None,
                    "checked": None},
            # The NAV flight plan: ordered {name, lat, lon}. Held here so a
            # kiosk reload does not eat it; a deck-api restart does, which is
            # acceptable for something rebuilt in a few taps.
            "nav_plan": [],
            # The Mac mini: ping + service-port observations, nothing deeper.
            "mini": {"up": False, "ssh": False, "screen": False,
                     "ip": MAC_LAN, "last_alive": None},
            # The MacBook: same observations, addressed by name — a laptop
            # has no address worth pinning.
            "mobile": {"up": False, "ssh": False, "screen": False,
                       "host": MOBILE_HOST, "last_alive": None},
            **{key: {"up": False, "ssh": False, "last_alive": None} for key in FLEET_PEERS},
            # Douglas: liveness, its service doors, and what the model
            # server says it is doing. `model.state` is absent while Douglas
            # itself cannot be reached — absent is not "stopped".
            "douglas": {"up": False, "ssh": False, "chat": False,
                        "stt": False, "tts": False,
                        "model": {"state": "absent", "name": None},
                        "host": DOUGLAS_HOST, "last_alive": None},
            "voice": {"up": False, "ssh": False, "satellite": False,
                      "host": VOICE_HOST, "last_alive": None},
            # WALL-E, as his gateway reads him to the owner (fetch_walle):
            # never the owner's words, which are read on GET /api/walle.
            "walle": {"installed": False, "answering": False, "last_alive": None},
            # Which copy of this file is actually running. `git pull` updates
            # the checkout; only setup-deck.sh updates /opt/flightdeck, and
            # confusing the two costs an afternoon.
            "version": BUILD,
            "https_url": DECK_HTTPS_URL or None,
            "surface": {"active": DEFAULT_SURFACE, "default": DEFAULT_SURFACE,
                        "previous": None, "episode": None,
                        "manual_in_episode": False, "all": list(SURFACES)},
            # The wallboard, as Flight Deck sees it from outside.
            # `view` is "auto" (the rotating playlist, as the wallboard has
            # always behaved) or a dashboard uid the operator pinned.
            "evals": {"grafana": False, "mode": None, "url": None,
                      "checked": None, "playlist": None,
                      "view": "auto", "view_url": None, "dashboards": []},
            "events": [],
            "profiles": PROFILES,
            "server_time": time.time(),
        }

    # -- mutation -----------------------------------------------------------

    def mutate(self, fn) -> None:
        with self._cv:
            fn(self.state)
            self.state["server_time"] = time.time()
            b = self.state["boot"]
            if b["in_flight"] and b["started"]:
                b["elapsed"] = round(time.time() - b["started"], 1)
            self.version += 1
            self._cv.notify_all()
        self._persist()

    def _persist(self) -> None:
        try:
            RUN_DIR.mkdir(parents=True, exist_ok=True)
            tmp = RUN_DIR / "state.json.tmp"
            tmp.write_text(json.dumps(self.snapshot()))
            tmp.replace(RUN_DIR / "state.json")
        except OSError:
            pass  # a missing /run is not worth failing a boot over

    def snapshot(self) -> dict:
        with self._cv:
            return json.loads(json.dumps(self.state))

    def wait(self, seen: int, timeout: float):
        """Block until the state moves past `seen`. Returns (version, snap)."""
        with self._cv:
            if self.version == seen:
                self._cv.wait(timeout)
            return self.version, json.loads(json.dumps(self.state))

    # -- events -------------------------------------------------------------

    def event(self, source: str, text: str, level: str = "info") -> None:
        entry = {"ts": time.time(), "source": source, "text": text, "level": level}

        def apply(s):
            s["events"].insert(0, entry)
            del s["events"][40:]

        self.mutate(apply)

    def set_phase(self, phase: int, note: str | None = None) -> None:
        def apply(s):
            b = s["boot"]
            if not b["in_flight"]:
                return
            if phase > b["phase"]:
                b["phase"] = phase
                b["phase_name"] = PHASES[phase]

        self.mutate(apply)
        if note:
            self.event("boot", note)

    # -- surfaces -----------------------------------------------------------
    #
    # Automatic switching is scoped to an EPISODE (a boot, a sim session),
    # not to a cooldown timer. A timer either expires mid-boot and yanks the
    # screen away, or outlives the event and stops working. Episode scoping
    # makes "stop switching" last exactly as long as the thing it was told to
    # stop switching for.

    def set_surface(self, name: str, manual: bool) -> None:
        if name not in SURFACES:
            return

        def apply(s):
            sf = s["surface"]
            if manual:
                sf["active"] = name
                if sf["episode"]:
                    sf["manual_in_episode"] = True
            elif not (sf["episode"] and sf["manual_in_episode"]):
                sf["active"] = name

        self.mutate(apply)
        if manual:
            self.event("deck", f"surface: {name} (manual)")

    def open_episode(self, kind: str, surface: str) -> None:
        def apply(s):
            sf = s["surface"]
            if sf["episode"] is None:
                sf["previous"] = sf["active"]
            sf["episode"] = kind
            sf["manual_in_episode"] = False

        self.mutate(apply)
        self.set_surface(surface, manual=False)
        self.event("deck", f"auto-switched to {surface} ({kind} episode)")

    def close_episode(self, kind: str) -> None:
        target = None

        def apply(s):
            nonlocal target
            sf = s["surface"]
            if sf["episode"] != kind:
                return
            if not sf["manual_in_episode"]:
                target = sf["previous"] or sf["default"]
            sf["episode"] = None
            sf["manual_in_episode"] = False
            sf["previous"] = None

        self.mutate(apply)
        if target:
            self.set_surface(target, manual=False)

    def begin(self, target: str, intent: str) -> None:
        # What this run can actually observe: linux ends at OS UP (nothing
        # calls back from that boot); windows gets LOGON from the greeting,
        # and LAUNCHED too when the intent starts an app.
        if target == "windows":
            omax = PHASE_LAUNCHED if intent in ("sim", "squadrons") else PHASE_LOGON
        else:
            omax = PHASE_OS_UP

        def apply(s):
            s["boot"].update({
                "in_flight": True, "target": target, "intent": intent,
                "phase": 1, "phase_name": PHASES[1], "started": time.time(),
                "elapsed": 0, "result": None, "observable_max": omax,
                "os_up_at": None,
            })

        self.mutate(apply)

    def finish(self, result: str, note: str) -> None:
        def apply(s):
            b = s["boot"]
            if not b["in_flight"]:
                return
            b["in_flight"] = False
            b["result"] = result
            b["elapsed"] = round(time.time() - b["started"], 1) if b["started"] else 0
            s["last_boot"] = {
                "target": b["target"], "intent": b["intent"], "result": result,
                "seconds": b["elapsed"], "finished": time.time(),
                "reached_phase": b["phase"],
            }

        self.mutate(apply)
        self.event("boot", note, "ok" if result == "ok" else "warn")
        # Boot over — back to whatever was showing, unless the operator
        # chose something during the episode.
        self.close_episode("boot")


DECK = Deck()

# The page on the panel holds one /api/events stream for as long as it is
# alive, and opens a new one by itself when one breaks. So the number of
# streams held from this machine itself says whether the panel has a page up.
# The kiosk's watchdog could not learn that from /api/state: on 2026-12-30 the
# browser came back from a power cut on an empty page, deck-api answered every
# check, and the panel stayed white until somebody reloaded it by hand.
_PANEL_LOCK = threading.Lock()
_PANEL_STREAMS = [0]


def panel_streams(change: int = 0) -> int:
    with _PANEL_LOCK:
        _PANEL_STREAMS[0] += change
        return _PANEL_STREAMS[0]

# ── probes ────────────────────────────────────────────────────────────────


def http_ok(url: str, timeout: float = 3.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return 200 <= r.status < 400
    except (urllib.error.URLError, OSError, ValueError):
        return False


def tcp_ok(host: str, port: int, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout):
            return True
    except OSError:
        return False


_no_ping = threading.Event()


def os_up_reached(note: str) -> None:
    """The target OS answered. Linux runs close here; Windows runs hold the
    door open for the greeting's LOGON/LAUNCHED callbacks, with the poller
    closing them out after CALLBACK_GRACE_S if the callbacks never come."""
    b = DECK.state["boot"]
    if not b["in_flight"]:
        return
    DECK.set_phase(PHASE_OS_UP)
    if b["target"] == "windows" and b.get("observable_max", 5) > PHASE_OS_UP:
        def apply(s):
            if s["boot"]["in_flight"] and s["boot"]["os_up_at"] is None:
                s["boot"]["os_up_at"] = time.time()
        DECK.mutate(apply)
    else:
        DECK.finish("ok", note)


def greeting_phase(body: dict) -> tuple[int, dict]:
    """The greeting's callback: the only writer phases 6-7 ever have.

    Authenticated with the boot-agent token, which the greeting can read off
    its own disk — same trust domain as the machine doing the logging on.
    """
    token = str(body.get("token") or "")
    if not AGENT_TOKEN or token != AGENT_TOKEN:
        return 403, {"ok": False, "reason": "bad token"}
    phase = str(body.get("phase") or "")
    b = DECK.state["boot"]
    if not b["in_flight"]:
        return 200, {"ok": True, "note": "no run in flight — recorded nothing"}
    if phase == "logon":
        DECK.set_phase(PHASE_LOGON, "greeting: logged on")
        if b.get("observable_max", 5) <= PHASE_LOGON:
            DECK.finish("ok", "logged on — nothing to launch")
        return 200, {"ok": True}
    if phase == "launched":
        DECK.set_phase(PHASE_LAUNCHED)
        DECK.finish("ok", f"launched: {b.get('intent') or 'app'}")
        return 200, {"ok": True}
    return 400, {"ok": False, "reason": "phase must be logon or launched"}


def tcp_open(host: str, port: int, timeout: float = 1.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def fetch_mini() -> dict:
    """The Mac mini's card: liveness and which doors are open, nothing more.

    macOS uses a randomized WiFi MAC, so the DHCP address can in principle
    drift — MAC_LAN in boot.env is the one knob to turn if it does.
    """
    up = pingable(MAC_LAN)
    return {"up": up,
            "ssh": up and tcp_open(MAC_LAN, 22),
            "screen": up and tcp_open(MAC_LAN, 5900),
            "ip": MAC_LAN,
            "last_alive": time.time() if up else
                DECK.state.get("mini", {}).get("last_alive")}


# A name looked up once and kept. A Bonjour name is answered over multicast,
# and on this LAN that answer has taken five to twenty seconds to come: far
# longer than the ping it is for, which takes ten milliseconds. Asked for on
# every look, the lookup alone outran the five seconds a ping is given, and a
# laptop that was on the desk and answering read as AWAY, on and off, for an
# afternoon. It also held up everything probed after it in the same look.
#
# So the lookup is done apart from the look, which waits for it only briefly
# and otherwise goes on what it knew. The address is used until it stops
# answering (a laptop's lease moves) or has been kept a good while.
ADDR_KEEP_S = 600.0
ADDR_WAIT_S = 2.0
_addr_kept: dict[str, dict] = {}
_addr_lock = threading.Lock()


def _look_up(host: str) -> None:
    try:
        ip = socket.gethostbyname(host)
    except OSError:
        ip = ""
    with _addr_lock:
        k = _addr_kept.setdefault(host, {"ip": "", "at": -1e9})
        if ip:
            k.update(ip=ip, at=time.monotonic())
        k["asking"] = None


def address_of(host: str) -> str:
    """The address a name was last seen at, or "" when it is not known yet.
    Never waits longer than ADDR_WAIT_S, however slow the lookup is."""
    with _addr_lock:
        k = _addr_kept.setdefault(host, {"ip": "", "at": -1e9})
        if k["ip"] and time.monotonic() - k["at"] < ADDR_KEEP_S:
            return k["ip"]
        asking = k.get("asking")
        if asking is None:                        # one lookup at a time for a name
            asking = k["asking"] = threading.Thread(target=_look_up, args=(host,), daemon=True)
            asking.start()
    asking.join(ADDR_WAIT_S)
    with _addr_lock:
        return k["ip"]


def address_gone(host: str) -> None:
    """The address kept for a name stopped answering: look it up afresh next
    time, and until that comes back go on trying the old one."""
    with _addr_lock:
        if host in _addr_kept:
            _addr_kept[host]["at"] = -1e9


# What Old Man Douglas reports of himself and of his acquisitions work: the
# laptop's health, and the job counts his own collector reads from the two
# workers' ledgers (tools/peer-health/acq.py). Numbers, and a word only from
# these lists: what a job is about never leaves his machine this way.
ACQ_NUMBERS = ("temp_c memory_pct battery_pct ssd_ok ssd_failed research recovery "
               "cpu_pct load cores disk_pct recovery_pct up_h svc_shopping svc_research "
               "jobs_running jobs_queued jobs_done_24h jobs_incomplete_24h jobs_failed_24h jobs_cancelled_24h "
               "jobs_kept job_s wait_s last_ago_s last_s job_avg_s watches watches_matched "
               "searches refusals failures prices")
ACQ_WORDS = {
    "battery": ("charging", "discharging", "full", "not charging"),
    "job_mode": ("identify", "research", "listings", "prices", "compatibility", "listing", "value", "compare",
                 "availability", "study"),
    "job_stage": ("queued", "planning", "search", "retrieve", "api", "vision"),
    "last_state": ("completed", "incomplete", "failed", "cancelled", "interrupted"),
}
# The last few jobs he was handed, each by the start of its id (what Douglas gives the owner when
# he hands one over), its kind, how it stands and its times. The same rule holds for each: a
# number, or a word from a list. An id is random and says nothing of what the job is about.
ACQ_JOB_WORDS = {"mode": ACQ_WORDS["job_mode"], "stage": ACQ_WORDS["job_stage"],
                 "state": ("queued", "running") + ACQ_WORDS["last_state"]}
ACQ_JOB_NUMBERS = ("ago_s", "run_s", "took_s", "ended_ago_s", "resumed")
ACQ_JOBS = 6


def acq_jobs(said) -> list:
    jobs = []
    for job in said if isinstance(said, list) else ():
        if not (isinstance(job, dict) and isinstance(job.get("id"), str) and re.fullmatch(r"[0-9a-f]{8}", job["id"])
                and isinstance(job.get("state"), str) and job["state"] in ACQ_JOB_WORDS["state"]):
            continue
        kept = {"id": job["id"], "state": job["state"]}
        kept.update({k: job[k] for k in ("mode", "stage")
                     if isinstance(job.get(k), str) and job[k] in ACQ_JOB_WORDS[k]})
        kept.update({k: job[k] for k in ACQ_JOB_NUMBERS
                     if type(job.get(k)) in (int, float) and 0 <= job[k] <= 1000000})
        jobs.append(kept)
        if len(jobs) == ACQ_JOBS:
            break
    return jobs


def peer_sample(key: str) -> dict:
    """Local timer output only. Never forward arbitrary strings to fleet readers."""
    try:
        sample = json.loads((Path("/run/deck-peers") / key).read_text())
        at, values = sample["as_of"], sample["reports"]
        if type(at) not in (int, float) or not 0 <= time.time() - at <= 90:
            return {}
        allowed = (ACQ_NUMBERS if key == "dougacq" else
                   "raw_tb drives drive_c arrays degraded syncing skipped testing warnings test_errors io_mbps")
        report = {k: values[k] for k in allowed.split()
                  if type(values.get(k)) in (int, float) and 0 <= values[k] <= 1000000}
        # A word is passed on only when it is one of a short list this file keeps.
        for k, known in (ACQ_WORDS.items() if key == "dougacq" else ()):
            if isinstance(values.get(k), str) and values[k] in known:
                report[k] = values[k]
        if key == "dougacq" and (jobs := acq_jobs(values.get("jobs"))):
            report["jobs"] = jobs
        return {"reports": report, "as_of": at} if report else {}
    except (OSError, TypeError, ValueError, KeyError, AttributeError):
        return {}


def fetch_peer(key: str, host: str) -> dict:
    """SSH proves reachability too. A ping alone says nothing about the service."""
    at = address_of(host)
    ssh = bool(at) and tcp_open(at, 22, timeout=0.6)
    up = ssh or (bool(at) and pingable(at))
    if at and not up:
        address_gone(host)
    return {**(peer_sample(key) if ssh else {}), "up": up, "ssh": ssh,
            "last_alive": time.time() if up else DECK.state[key]["last_alive"]}


def fetch_mobile() -> dict:
    """The MacBook's card, on the mini's contract: liveness and open doors.

    Found by mDNS name (see MOBILE_HOST) because the address moves, and then
    probed at the address that name gave (see address_of). A sleeping
    laptop's Bonjour records may outlive it on the LAN's sleep proxy, but the
    proxy answers mDNS, not ICMP — so ping stays an honest liveness signal.
    """
    at = address_of(MOBILE_HOST)
    up = bool(at) and pingable(at)
    if at and not up:
        address_gone(MOBILE_HOST)
    return {"up": up,
            "ssh": up and tcp_open(at, 22),
            "screen": up and tcp_open(at, 5900),
            "host": MOBILE_HOST,
            "last_alive": time.time() if up else
                DECK.state.get("mobile", {}).get("last_alive")}


def douglas_model() -> dict:
    """What Douglas's llama.cpp server says, right now.

    llama.cpp's /health answers 503 while the weights are still loading and
    200 once it serves, so loading is observed rather than guessed. The model
    name is the server's own /v1/models id, trimmed to a readable stem."""
    base = f"http://{DOUGLAS_HOST}:{DOUGLAS_LLM_PORT}"
    try:
        with urllib.request.urlopen(f"{base}/health", timeout=3) as r:
            ok = 200 <= r.status < 300
    except urllib.error.HTTPError as e:
        return {"state": "loading" if e.code == 503 else "stopped", "name": None}
    except (urllib.error.URLError, OSError, ValueError):
        return {"state": "stopped", "name": None}
    if not ok:
        return {"state": "stopped", "name": None}
    name = None
    try:
        with urllib.request.urlopen(f"{base}/v1/models", timeout=3) as r:
            data = json.loads(r.read(65536)).get("data") or []
        if data and data[0].get("id"):
            name = os.path.basename(str(data[0]["id"]))
            if name.lower().endswith(".gguf"):
                name = name[:-5]
    except (urllib.error.URLError, OSError, ValueError, AttributeError):
        pass
    return {"state": "running", "name": name}


# How many notices are open on Douglas, for the panel's top bar: asked for
# with the probe, at most three times a minute. Only the count: the notices
# themselves are read by the owner's screens through the memory's route.
NOTICES_EVERY_S = 20.0
_notices_kept: dict = {"at": -1e9, "value": None}


def douglas_notices() -> dict | None:
    """How many notices the watch on Douglas has open, how many warnings and
    worse among them nobody has marked as seen, and whether one of those is
    critical. None when that could not be read, which is not none open."""
    if time.monotonic() - _notices_kept["at"] < NOTICES_EVERY_S:
        return _notices_kept["value"]
    value = None
    if DOUGLAS_AGENT_TOKEN:
        got = _ws_json(f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/memory?token={DOUGLAS_AGENT_TOKEN}"
                       "&op=notices&limit=50", timeout=3)
        if isinstance(got, dict) and got.get("ok"):
            rows = [n for n in got.get("open") or [] if isinstance(n, dict)]
            new = [n for n in rows if not n.get("acked") and n.get("severity") in ("warning", "critical")]
            value = {"open": len(rows), "new": len(new),
                     "worst": ("critical" if any(n.get("severity") == "critical" for n in new)
                               else "warning" if new else None)}
    _notices_kept.update(at=time.monotonic(), value=value)
    return value


def fetch_douglas() -> dict:
    """Douglas's card: is the AI box up, which of its doors are open, and
    what the model server reports. Always-on hardware, so down is a fault
    worth showing — unlike the laptop's AWAY."""
    up = pingable(DOUGLAS_HOST)
    brief = douglas_brief() if up else None      # asked once, for both marks in the top bar
    return {"up": up,
            "ssh": up and tcp_open(DOUGLAS_HOST, 22),
            "chat": up and tcp_open(DOUGLAS_HOST, DOUGLAS_CHAT_PORT),
            "stt": up and tcp_open(DOUGLAS_HOST, DOUGLAS_STT_PORT),
            "tts": up and tcp_open(DOUGLAS_HOST, DOUGLAS_TTS_PORT),
            "model": douglas_model() if up else {"state": "absent", "name": None},
            "notices": douglas_notices() if up else None,
            # A change of his waiting for a yes, and how its page stands: for
            # the mark in the top bar, whichever surface is up.
            "waiting": douglas_waiting(brief) if up else None,
            # A meeting being recorded: for the mark beside it, which shows
            # on every surface for as long as the recording goes on.
            "recording": douglas_recording(brief),
            "host": DOUGLAS_HOST,
            "last_alive": time.time() if up else
                DECK.state.get("douglas", {}).get("last_alive")}


# Douglas watches the other machines and himself, and keeps what he notices
# on his own disk. He cannot notice that he is gone, and a notice kept on a
# machine that is down reaches nobody. So the Pi says that much itself, in
# the events it already shows: when Douglas or his ears stop answering, and
# when they are back. After three looks in a row, so that one lost ping is
# not a machine gone; nothing is kept beyond the event.
_quiet: dict[str, dict] = {}


def gone_or_back(name: str, up: bool) -> None:
    k = _quiet.setdefault(name, {"misses": 0, "gone": False, "seen": False})
    if up:
        if k["gone"]:
            DECK.event("probe", f"{name}: answering again")
        k.update(misses=0, gone=False, seen=True)
    elif k["seen"] and not k["gone"]:             # only of a machine that has been seen up since this started
        k["misses"] += 1
        if k["misses"] >= 3:
            k["gone"] = True
            DECK.event("probe", f"{name}: not answering", "warn")
            # The one notice Douglas cannot raise himself. To a phone too.
            push_soon(f"{name} is not answering", "Three looks in a row from node1 got no answer.",
                      "probe", f"gone-{name}"[:60])


def who_is_gone(douglas: dict, voice: dict) -> None:
    """One look at who should answer: Douglas, his ears, and the watch on
    Douglas. The watch is his agent: with it gone and the machine up, no
    notice is raised and none can be read, and nothing else would say so.
    Of a machine that is down, nothing more is said than that."""
    gone_or_back("DOUGLAS", douglas["up"])
    if douglas["up"] and DOUGLAS_AGENT_TOKEN:
        gone_or_back("the watch on DOUGLAS", tcp_open(DOUGLAS_HOST, DOUGLAS_AGENT_PORT))
    gone_or_back("DOUGVOICE", voice["up"])


def fetch_voice() -> dict:
    """DougVoice's card: liveness, ssh, and whether its satellite is
    listening for Douglas."""
    up = pingable(VOICE_HOST)
    return {"up": up,
            "ssh": up and tcp_open(VOICE_HOST, 22),
            "satellite": up and tcp_open(VOICE_HOST, VOICE_SAT_PORT),
            "host": VOICE_HOST,
            "last_alive": time.time() if up else
                DECK.state.get("voice", {}).get("last_alive")}


def pingable(host: str) -> bool:
    """ICMP liveness. Absence of the binary must not be fatal — without this
    guard a missing iputils-ping kills the poller thread on its first pass and
    the panel freezes on stale state with nothing to show for it."""
    try:
        return subprocess.run(
            ["ping", "-c1", "-W1", host],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
        ).returncode == 0
    except (OSError, subprocess.SubprocessError):
        if not _no_ping.is_set():
            _no_ping.set()
            DECK.event("deck-api",
                       "ping unavailable — 'off' and 'booting' cannot be told apart",
                       "warn")
        return False


def boot_lock_held() -> bool:
    """True while a detached orchestrator run holds its flock."""
    try:
        out = subprocess.run(
            ["flock", "-n", LOCK_FILE, "true"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3,
        )
        return out.returncode != 0
    except (OSError, subprocess.SubprocessError):
        return False


# ── live telemetry ────────────────────────────────────────────────────────
#
# Sampled from the exporters that ALREADY exist (:9105 under Linux, :9106
# under Windows) — this project installs none of its own. Values are passed
# through to the panel as the latest reading and nothing more: deck-api keeps
# no history, writes no series, and stores nothing on disk. The rolling
# window behind the sparklines lives in the browser's memory and dies with
# the page. Flight Deck is a control surface, not an observability platform.

PROM_LINE = re.compile(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(\{[^}]*\})?\s+([-+0-9.eE]+|NaN)$")

# Exporter metric names differ between the two exporters and have changed
# before, so match on shape rather than pinning exact names.
TELEMETRY_KEYS = [
    ("gpu_temp_c",       [r"gpu.*temp", r"temp.*gpu"]),
    ("gpu_util_pct",     [r"gpu.*util", r"util.*gpu"]),
    ("vram_used_bytes",  [r"gpu_memory_used", r"vram.*used"]),
    ("vram_total_bytes", [r"gpu_memory_total", r"vram.*total"]),
    ("cpu_pct",          [r"cpu.*(util|percent|pct)"]),
    ("mem_pct",          [r"mem.*(percent|pct)"]),
]


def parse_prom_text(text: str) -> dict:
    """Prometheus exposition format -> {metric_name: value}.

    Labels are dropped and the first sample of a name wins. That is lossy in
    general and exactly right here: the panel wants one live number per box,
    not a series.
    """
    out = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = PROM_LINE.match(line)
        if not m:
            continue
        name, _labels, val = m.groups()
        if name in out:
            continue
        try:
            out[name] = float(val)
        except ValueError:
            pass
    return out


def canonicalise(raw: dict) -> dict:
    """Map whatever the exporter called things onto the panel's few keys."""
    found = {}
    for key, patterns in TELEMETRY_KEYS:
        for pat in patterns:
            hit = next((n for n in raw if re.search(pat, n, re.I)), None)
            if hit is not None:
                found[key] = raw[hit]
                break
    used, total = found.get("vram_used_bytes"), found.get("vram_total_bytes")
    if used is not None and total:
        found["vram_pct"] = round(100 * used / total, 1)
    return found


_bad_metrics: set[str] = set()


def fetch_telemetry(os_now: str) -> tuple[dict, str | None]:
    """One scrape of the exporter belonging to whichever OS is up.

    The METRICS endpoint is not the liveness probe. WIN_PORT / LINUX_PORT are
    what the orchestrator pings to decide which OS is running, and they may be
    anything that answers HTTP under one OS only — on this deployment :9108
    just returns the string "linux". Metrics live at /metrics, and possibly on
    a different address entirely: the Linux exporter is reachable over the
    point-to-point link rather than the LAN. Hence separate configuration.
    """
    if os_now == "windows":
        # The sim agent first. GPU telemetry used to come only from a Prometheus
        # exporter belonging to another project, and each of the three times it
        # died it took the DECK gauges with it while the machine underneath was
        # perfectly healthy. This agent is ours, runs whenever Windows does, and
        # reads the same nvidia-smi. The exporter stays as the fallback, so a
        # deployment without this agent behaves exactly as it always has.
        if SIM_TOKEN:
            own = _scrape(_sim_url("/metrics"))
            if own:
                return own, f"windows {WS_LAN}:{SIM_PORT}/metrics"
        url, src = WIN_METRICS_URL, "windows"
    elif os_now == "linux":
        url, src = LINUX_METRICS_URL, "linux"
    else:
        return {}, None  # no OS up: a real gap, and the panel shows it as one
    if not url:
        return {}, None
    values = _scrape(url)
    return (values, f"{src} {url}") if values else ({}, None)


def _scrape(url: str) -> dict:
    """One exposition-format endpoint, canonicalised. Empty on any failure.

    Complains once per URL rather than every cycle: a wrong endpoint that says
    so at the panel's poll rate buries the log it is trying to appear in. The
    sim agent's own /metrics answers a comment and no samples when the box has
    no NVIDIA card, which lands here as an ordinary empty scrape - correctly,
    because a machine with no GPU has no GPU telemetry, and that is not a fault
    worth a warning.
    """
    try:
        with urllib.request.urlopen(url, timeout=3) as r:
            body = r.read(512_000).decode("utf-8", "replace")
    except (urllib.error.URLError, OSError, ValueError):
        return {}

    # A directory listing or an error page is not exposition format. Say so
    # once rather than silently reporting an empty scrape forever.
    if body.lstrip()[:1] == "<":
        if url not in _bad_metrics:
            _bad_metrics.add(url)
            DECK.event("deck-api", f"{url} returned HTML, not Prometheus text", "warn")
        return {}

    values = canonicalise(parse_prom_text(body))
    # Only the CONFIGURED exporter is worth complaining about. The sim agent
    # legitimately returns nothing on a box without nvidia-smi, and warning
    # about that would fire forever on a perfectly healthy machine.
    if not values and url not in _bad_metrics and "/metrics" in url \
            and url in (WIN_METRICS_URL, LINUX_METRICS_URL):
        _bad_metrics.add(url)
        DECK.event("deck-api", f"{url} exposes no GPU metrics this panel recognises",
                   "warn")
    return values


def _sim_url(path: str) -> str:
    return f"http://{WS_LAN}:{SIM_PORT}{path}?token={quote(SIM_TOKEN)}"


def audio_spectrum() -> dict:
    """The workstation's output spectrum, for the panel's visualiser.

    Measured where the sound actually is. The panel is on the Pi and the music
    plays on the workstation, so the Edge has no signal of its own to look at -
    and a visualiser driven by anything other than the audio would be the same
    kind of lie the SIM surface refuses to tell about the gear.

    A short timeout on purpose: this is polled fast, and a visualiser that
    stalls the panel waiting for bars is worse than one that drops a frame.
    """
    # Branch on the booted OS, exactly as /media and /monitor do. This asked
    # the sim agent unconditionally for a while, so under Linux it interrogated
    # a Windows service that was not running and the visualiser was simply dead
    # on that boot - while the track name beside it, which does branch, kept
    # working and made it look like a bug rather than a missing half.
    os_now = DECK.state["workstation"]["os"]
    if os_now == "windows" and SIM_TOKEN:
        url = _sim_url("/audio")
    elif os_now == "linux" and LINUX_MEDIA_TOKEN:
        url = (f"http://{linux_host()}:{LINUX_MEDIA_PORT}/audio"
               f"?token={quote(LINUX_MEDIA_TOKEN)}")
    else:
        return {"active": False, "reason": "no agent answering on the booted OS"}
    try:
        with urllib.request.urlopen(url, timeout=1) as r:
            return json.loads(r.read(32_000).decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError):
        return {"active": False, "reason": "no link to the workstation"}


def fetch_sim_link(os_now: str) -> dict:
    """Is the sim agent there, and does it hold a live SimConnect session?

    Cheap enough for the ordinary poll: one /health call, only under Windows.
    The agent lives and dies with that boot, so its absence is not an error and
    is never reported as one — the strip just reads no link.
    """
    blank = {"link": False, "session": False, "aircraft": None,
             "checked": time.time()}
    if os_now != "windows" or not SIM_TOKEN:
        return blank
    try:
        with urllib.request.urlopen(_sim_url("/health"), timeout=2) as r:
            health = json.loads(r.read(64_000).decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError):
        return blank
    sim = health.get("sim") or {}
    return {"link": True,
            # connected means a live SimConnect session, not "a process is up"
            "session": bool(sim.get("connected")),
            "aircraft": sim.get("aircraft") or None,
            "checked": time.time()}


def sim_state() -> dict:
    """One pass-through of the agent's /state, for /api/sim.

    Proxied rather than fetched by the browser directly: the panel would
    otherwise need the agent's token in page JavaScript and a CORS grant on a
    token-guarded LAN endpoint. Neither is worth it when deck-api is already
    talking to the workstation.

    Nothing is reshaped here. The agent publishes normalized Flight Deck state
    and no SimVar name, unit or event id reaches this file — that is the whole
    point of the split, and re-deriving anything here would undo it.
    """
    if not SIM_TOKEN:
        return {"link": False, "session": False,
                "reason": "SIM_AGENT_TOKEN unset in /etc/flightsim/boot.env"}
    try:
        with urllib.request.urlopen(_sim_url("/state"), timeout=2) as r:
            return {"link": True, "session": True,
                    "state": json.loads(r.read(256_000).decode("utf-8", "replace"))}
    except urllib.error.HTTPError as e:
        # Must precede URLError — HTTPError is a subclass. 503 is the agent
        # saying it is up but holds no session: MSFS is not running.
        if e.code == 503:
            return {"link": True, "session": False, "reason": "no simulator session"}
        if e.code == 403:
            return {"link": True, "session": False, "reason": "sim agent rejected the token"}
        return {"link": True, "session": False, "reason": f"sim agent returned {e.code}"}
    except (urllib.error.URLError, OSError, ValueError):
        return {"link": False, "session": False, "reason": "no link to the workstation"}


def _ws_json(url: str, payload: dict | None = None, timeout: float = 3, most: int = 256_000, headers=None) -> dict | None:
    """One JSON round-trip to the workstation; None on any failure."""
    try:
        req = urllib.request.Request(
            url, data=json.dumps(payload).encode() if payload is not None else None,
            headers={**({"Content-Type": "application/json"} if payload is not None else {}), **(headers or {})},
            method="POST" if payload is not None else "GET")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read(most).decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError):
        return None


def _media_url(path: str, os_now: str) -> str | None:
    """One media endpoint on whichever agent the booted OS is running.

    Exists because only ONE of the three media paths branched. /media did, so
    the widget showed the track under Linux; /media/command and /media/art did
    not, so the transport buttons posted at a Windows service that was not
    running and the album art never arrived. Both failed silently, next to a
    working track name, which reads as broken buttons rather than a missing
    half. Same drift the spectrum had: teach the read path about both boots and
    leave the rest dialling Windows.
    """
    if os_now == "windows" and SIM_TOKEN:
        return _sim_url(path)
    if os_now == "linux" and LINUX_MEDIA_TOKEN:
        return (f"http://{linux_host()}:{LINUX_MEDIA_PORT}{path}"
                f"?token={quote(LINUX_MEDIA_TOKEN)}")
    return None


def media_state(os_now: str) -> dict:
    """Now-playing from whichever OS is up. Same normalized shape either way;
    the widget renders the source's absence as "no source", never an error."""
    url = _media_url("/media", os_now)
    if url:
        got = _ws_json(url)
        if got is not None:
            return {"source": os_now, **got}
    return {"source": None, "active": False}


def media_art(os_now: str) -> bytes | None:
    url = _media_url("/media/art", os_now)
    if not url:
        return None
    try:
        with urllib.request.urlopen(url, timeout=3) as r:
            return r.read(2_000_000)
    except (urllib.error.URLError, OSError):
        return None


# ── plan usage (ChatGPT, Claude) ──────────────────────────────────────────
# How much of each subscription is used and when it comes back, for the card
# on DECK. The numbers are read on the workstation, where the sign-ins are
# (linux/media-agent.py, /usage), and only under Linux. This side keeps the
# last true reading of each provider on disk, so the card still has something
# honest to show, with its age, while the workstation is in Windows or off:
# a reset time is a clock time and stays right; a percentage is only as fresh
# as its reading, and the card says how old that is.
#
# Off the SSE state, like media: it is asked for when the card wants it, at
# most once a minute, and the workstation is not asked more often than that.
USAGE_FILE = Path(cfg("DECK_USAGE_FILE", "/var/lib/flightdeck/usage.json"))
USAGE_KEEP_S = 60.0
USAGE_PROVIDERS = ("claude", "chatgpt")
_usage_lock = threading.Lock()
_usage = {"asked": 0.0, "kept": None}


def _usage_row(row: object) -> dict | None:
    """One provider's reading, cut to the fields the card draws: a plan name,
    windows of percent-used and reset time, a few labelled extras, a reason.
    Anything else the workstation sent is dropped here, whatever it was."""
    if not isinstance(row, dict) or row.get("id") not in USAGE_PROVIDERS:
        return None

    def text(v: object, most: int) -> str:
        return v[:most] if isinstance(v, str) else ""

    def number(v: object) -> float | None:
        ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
        return float(v) if ok else None

    windows = []
    for w in (row.get("windows") if isinstance(row.get("windows"), list) else [])[:6]:
        used = number(w.get("used_pct")) if isinstance(w, dict) else None
        if used is None:
            continue
        resets, mins = number(w.get("resets_at")), number(w.get("window_min"))
        windows.append({"label": text(w.get("label"), 24) or "LIMIT",
                        "used_pct": round(min(max(used, 0.0), 999.0), 1),
                        "resets_at": int(resets) if resets and resets > 0 else None,
                        "window_min": int(mins) if mins and mins > 0 else None})
    extras = []
    for e in (row.get("extras") if isinstance(row.get("extras"), list) else [])[:6]:
        if isinstance(e, dict) and text(e.get("k"), 24) and text(e.get("v"), 24):
            extras.append({"k": text(e.get("k"), 24), "v": text(e.get("v"), 24)})
    return {"id": row["id"], "ok": row.get("ok") is True and bool(windows),
            "plan": text(row.get("plan"), 24), "note": text(row.get("note"), 120),
            "at": int(number(row.get("at")) or 0), "windows": windows, "extras": extras}


def _usage_kept() -> dict:
    if _usage["kept"] is None:
        try:
            got = json.loads(USAGE_FILE.read_text())
        except (OSError, ValueError):
            got = {}
        rows = got.get("providers") if isinstance(got, dict) else None
        _usage["kept"] = {r["id"]: r for r in map(_usage_row, rows if isinstance(rows, list) else []) if r}
    return _usage["kept"]


def _store_usage(kept: dict) -> bool:
    try:
        USAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = USAGE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"providers": list(kept.values())}))
        tmp.replace(USAGE_FILE)
        return True
    except OSError:
        return False


def plan_usage(os_now: str) -> dict:
    """The card's data: each provider's newest true reading, and why there is
    no newer one when there is not."""
    with _usage_lock:
        kept, now, reason = _usage_kept(), time.time(), None
        if os_now != "linux":
            reason = "the workstation reads these under Linux, and it is not in Linux now"
        elif not LINUX_MEDIA_TOKEN:
            reason = "LINUX_MEDIA_TOKEN unset in /etc/flightsim/boot.env"
        elif now - _usage["asked"] >= USAGE_KEEP_S:
            _usage["asked"] = now
            # Longer than the other workstation calls: the agent has to start
            # the ChatGPT app's Codex program and wait for its answer.
            got = _ws_json(f"http://{linux_host()}:{LINUX_MEDIA_PORT}/usage"
                           f"?token={quote(LINUX_MEDIA_TOKEN)}", timeout=20)
            rows = got.get("providers") if isinstance(got, dict) else None
            if not isinstance(rows, list):
                reason = "the workstation's agent did not answer with usage (an older agent has no such route)"
            else:
                wrote = False
                for row in filter(None, map(_usage_row, rows)):
                    old = kept.get(row["id"])
                    if row["ok"]:
                        kept[row["id"]], wrote = row, True
                    elif old and old["windows"]:
                        # A reading that failed never erases the one before
                        # it: the last numbers stay, under their own time,
                        # and the reason rides beside them.
                        kept[row["id"]] = {**old, "ok": False, "note": row["note"]}
                    else:
                        kept[row["id"]] = row
                if wrote:
                    _store_usage(kept)
        return {"source": "linux" if reason is None else None, "reason": reason, "now": int(now),
                "providers": [kept.get(i) or {"id": i, "ok": False, "plan": "", "note": "", "at": 0,
                                              "windows": [], "extras": []}
                              for i in USAGE_PROVIDERS]}


_geo_cache: dict[str, list] = {}
_geo_last = 0.0


def geocode(q: str) -> list:
    """Place search via OSM Nominatim, proxied for the panel.

    Proxied rather than fetched by the browser because Nominatim's usage
    policy wants a real identifying User-Agent, which browser fetch cannot
    set. Cached per query, and paced to their 1 req/s ask — searches are
    human-typed on a touch keyboard, so the pacing is invisible.
    """
    global _geo_last
    q = q.strip()[:80]
    if len(q) < 2:
        return []
    key = q.lower()
    if key in _geo_cache:
        return _geo_cache[key]
    wait = 1.1 - (time.time() - _geo_last)
    if wait > 0:
        time.sleep(wait)
    _geo_last = time.time()
    url = ("https://nominatim.openstreetmap.org/search?format=jsonv2&limit=5&q="
           + quote(q))
    req = urllib.request.Request(url, headers={
        "User-Agent": "flightdeck-deck-api/0.1 (personal wall panel; single user)"})
    try:
        with urllib.request.urlopen(req, timeout=6) as r:
            raw = json.loads(r.read(256_000).decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError):
        return []
    out = []
    for hit in raw if isinstance(raw, list) else []:
        try:
            out.append({
                # First comma-part is the place itself; the tail is the
                # address chain, kept short for a 430 px rail.
                "name": str(hit.get("display_name", "")).split(",")[0][:40],
                "detail": ", ".join(str(hit.get("display_name", "")).split(",")[1:3]).strip()[:60],
                "lat": float(hit["lat"]), "lon": float(hit["lon"]),
            })
        except (KeyError, TypeError, ValueError):
            continue
    _geo_cache[key] = out
    return out


def _clean_waypoints(wpts) -> list | None:
    if not isinstance(wpts, list) or len(wpts) > 12:
        return None
    clean = []
    for w in wpts:
        try:
            lat, lon = float(w["lat"]), float(w["lon"])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError
            waypoint = {"name": str(w.get("name", "WPT"))[:40] or "WPT",
                        "lat": lat, "lon": lon}
            if w.get("altitude_ft") is not None:
                altitude = float(w["altitude_ft"])
                if not (0 <= altitude <= 60000):
                    raise ValueError
                waypoint["altitude_ft"] = altitude
            clean.append(waypoint)
        except (KeyError, TypeError, ValueError):
            return None
    return clean


def set_nav_plan(body: dict) -> tuple[int, dict]:
    clean = _clean_waypoints(body.get("waypoints"))
    if clean is None:
        return 400, {"ok": False, "reason": "waypoints must be a valid list of at most 12"}

    def apply(s):
        s["nav_plan"] = clean
    DECK.mutate(apply)
    return 200, {"ok": True, "count": len(clean)}


# Saved plans persist to disk, unlike the live plan: a route worth naming is
# worth keeping across restarts and reboots.
PLANS_FILE = Path(cfg("DECK_PLANS_FILE", "/var/lib/flightdeck/plans.json"))


def _load_plans() -> dict:
    try:
        data = json.loads(PLANS_FILE.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _store_plans(plans: dict) -> bool:
    try:
        PLANS_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = PLANS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(plans))
        tmp.replace(PLANS_FILE)
        return True
    except OSError:
        return False


def nav_plans_op(body: dict) -> tuple[int, dict]:
    action = str(body.get("action") or "")
    name = str(body.get("name") or "").strip()[:24]
    plans = _load_plans()

    if action == "save":
        if not name:
            return 400, {"ok": False, "reason": "a plan needs a name"}
        current = DECK.state["nav_plan"]
        if not current:
            return 400, {"ok": False, "reason": "nothing to save — the plan is empty"}
        if name not in plans and len(plans) >= 20:
            return 400, {"ok": False, "reason": "20 plans is plenty; delete one first"}
        plans[name] = current
        if not _store_plans(plans):
            return 500, {"ok": False, "reason": f"cannot write {PLANS_FILE}"}
        return 200, {"ok": True}

    if action == "load":
        if name not in plans:
            return 404, {"ok": False, "reason": "no such plan"}
        clean = _clean_waypoints(plans[name]) or []

        def apply(s):
            s["nav_plan"] = clean
        DECK.mutate(apply)
        return 200, {"ok": True, "count": len(clean)}

    if action == "delete":
        if plans.pop(name, None) is None:
            return 404, {"ok": False, "reason": "no such plan"}
        if not _store_plans(plans):
            return 500, {"ok": False, "reason": f"cannot write {PLANS_FILE}"}
        return 200, {"ok": True}

    return 400, {"ok": False, "reason": "action must be save, load or delete"}


def _monitor_url(method: str, payload: dict | None = None) -> dict | None:
    """Monitor DDC through whichever agent the booted OS is running.

    Windows answers via the sim agent, Linux via media-agent.py, and both
    publish the identical shape — so SCREENS never learns which OS is
    holding the video cables. The workstation is always in one or the other,
    which is exactly why both need covering.
    """
    os_now = DECK.state["workstation"]["os"]
    if os_now == "windows" and SIM_TOKEN:
        url = _sim_url("/monitor")
    elif os_now == "linux" and LINUX_MEDIA_TOKEN:
        url = (f"http://{linux_host()}:{LINUX_MEDIA_PORT}/monitor"
               f"?token={quote(LINUX_MEDIA_TOKEN)}")
    else:
        return None
    # DDC is slow on both sides: ddcutil probes I2C buses, dxva2 waits on the
    # panel. 20 s beats the default 3 s, which would have timed out honest work.
    return _ws_json(url, payload, timeout=20)


def sim_command(body: dict) -> tuple[int, dict]:
    """Forward one control command to the agent, verbatim.

    `accepted` means the agent transmitted the event to the simulator. It
    never means the aircraft did anything: that only ever shows up as
    observed state moving, which is the only thing the panel renders. A
    command MSFS declines — over the gear speed limit, on the ground, wrong
    aircraft — comes back accepted and then simply never moves anything.
    """
    if not SIM_TOKEN:
        return 503, {"accepted": False,
                     "reason": "SIM_AGENT_TOKEN unset in /etc/flightsim/boot.env"}
    payload = json.dumps({
        "cmd_id": str(body.get("cmd_id") or ""),
        "control": str(body.get("control") or ""),
        "action": str(body.get("action") or ""),
        "value": body.get("value"),
    }).encode()
    req = urllib.request.Request(
        _sim_url("/command"), data=payload,
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            return 200, json.loads(r.read(64_000).decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return e.code, {"accepted": False, "reason": f"sim agent returned {e.code}"}
    except (urllib.error.URLError, OSError, ValueError):
        return 502, {"accepted": False, "reason": "no link to the workstation"}


_prev_cpu: tuple[int, int] | None = None


def pi_cpu_pct() -> float | None:
    """Busy percentage since the previous call, from /proc/stat deltas."""
    global _prev_cpu
    try:
        fields = Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:]
        vals = [int(x) for x in fields]
    except (OSError, ValueError, IndexError):
        return None
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    total = sum(vals)
    prev, _prev_cpu = _prev_cpu, (total, idle)
    if not prev:
        return None
    d_total, d_idle = total - prev[0], idle - prev[1]
    if d_total <= 0:
        return None
    return round(100 * (1 - d_idle / d_total), 1)


# ── the wallboard, observed from outside ──────────────────────────────────


def resolve_playlist(mode: str) -> tuple[str | None, str | None]:
    """Look the playlist up BY NAME and return (url, playlist_name).

    Never bake a uid: wallboard-kiosk.sh's own comment records that Grafana
    re-mints playlist uids, so a hardcoded one "broke every time the playlist
    was recreated". That behaviour is reproduced here, not reinvented.
    """
    name = f"{PLAYLIST_PREFIX}{mode}"
    try:
        with urllib.request.urlopen(f"{GRAFANA_URL}/api/playlists", timeout=5) as r:
            playlists = json.loads(r.read())
    except (urllib.error.URLError, OSError, ValueError):
        return None, name
    for p in playlists:
        if p.get("name") == name and p.get("uid"):
            return f"{GRAFANA_URL}/playlists/play/{p['uid']}?kiosk", name
    return None, name


def playlist_mode(os_now: str, current: str | None) -> str:
    """Which OS playlist to show.

    wallboard-kiosk.sh treats an unresolvable probe as "unknown" and pointedly
    does NOT swap on it, so a network blip cannot flap the display. Here the
    equivalent of unknown is any state that is not definitely one OS or the
    other — mid-boot, powered off, not yet probed.
    """
    if os_now == "windows":
        return "windows"
    if os_now == "linux":
        return "linux"
    return current or "linux"


_dash_cache: tuple[float, list] = (0.0, [])


def list_dashboards() -> list:
    """The boards Grafana currently has, for the EVALS sub-navigation.

    Resolved at runtime by uid, for the same reason playlists are: these are
    jobContext's dashboards and it may add, rename or recreate them at any
    time. Flight Deck provisions none of them and hardcodes none of them.
    """
    global _dash_cache
    age, cached = _dash_cache
    if cached and (time.time() - age) < DASH_CACHE_SECS:
        return cached
    try:
        with urllib.request.urlopen(
                f"{GRAFANA_URL}/api/search?type=dash-db&limit=100", timeout=5) as r:
            items = json.loads(r.read())
    except (urllib.error.URLError, OSError, ValueError):
        return cached  # keep the last good list rather than emptying the nav

    out = []
    for it in items:
        uid, title = it.get("uid"), it.get("title") or ""
        if not uid or (EVALS_DASH_PREFIX and not uid.startswith(EVALS_DASH_PREFIX)):
            continue
        # "kiosk-provenance" -> "PROVENANCE". The real titles are far too long
        # for a nav button ("Provenance — Generation Truth Gate").
        label = (_DASH_ALIASES.get(uid)
                 or uid[len(EVALS_DASH_PREFIX):].replace("-", " ").strip().upper()
                 or uid.upper())
        out.append({"uid": uid, "title": title, "label": label})
    out.sort(key=lambda d: d["label"])
    _dash_cache = (time.time(), out)
    return out


def refresh_evals(os_now: str) -> None:
    healthy = http_ok(f"{GRAFANA_URL}/api/health", timeout=4)
    current = DECK.state["evals"].get("mode")
    mode = playlist_mode(os_now, current)
    url, name = (resolve_playlist(mode) if healthy else (None, None))
    boards = list_dashboards() if healthy else None

    def apply(s):
        e = s["evals"]
        e["grafana"] = healthy
        e["checked"] = time.time()
        if not healthy:
            return
        e["mode"] = mode
        e["playlist"] = name
        # Keep the last good URL rather than blanking the iframe on a
        # single failed lookup.
        if url:
            e["url"] = url
        if boards is not None:
            e["dashboards"] = boards

        # A pinned board stays pinned across an OS flip — same "manual wins"
        # rule the surfaces use. Only AUTO follows the playlist.
        if e["view"] == "auto":
            e["view_url"] = e["url"]
        else:
            e["view_url"] = f"{GRAFANA_URL}/d/{e['view']}?kiosk"

    DECK.mutate(apply)


def read_pi_metrics() -> dict:
    """Local /proc reads. Not an exporter, and nothing is scraped or stored."""
    m = {"temp_c": None, "load": None, "mem_pct": None, "uptime": None,
         "cpu_pct": pi_cpu_pct()}
    try:
        m["temp_c"] = round(
            int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000, 1)
    except (OSError, ValueError):
        pass
    try:
        m["load"] = float(Path("/proc/loadavg").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        pass
    try:
        info = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, _, v = line.partition(":")
            info[k] = int(v.split()[0])
        total, avail = info.get("MemTotal", 0), info.get("MemAvailable", 0)
        if total:
            m["mem_pct"] = round(100 * (1 - avail / total), 1)
    except (OSError, ValueError, IndexError):
        pass
    try:
        m["uptime"] = int(float(Path("/proc/uptime").read_text().split()[0]))
    except (OSError, ValueError, IndexError):
        pass
    return m


def poller() -> None:
    """Derive live OS state, and phases 4-5 when the orchestrator is quiet."""
    prev_os = None
    while True:
        try:
            prev_os = poll_once(prev_os)
        except Exception as exc:  # noqa: BLE001 - a dead poller is a dead panel
            DECK.event("deck-api", f"probe cycle failed: {exc}", "warn")
        time.sleep(POLL_BUSY if DECK.state["boot"]["in_flight"] else POLL_IDLE)


# Where the Linux boot's agents are dialled: the address it last answered a
# probe on. That is the LAN address from boot.env wherever nothing has gone
# wrong, and the point-to-point link when only that answers.
#
# linux_seen() learned the second route the night the LAN address moved, and
# the panel went back to saying "linux". Nothing else learned it: the screens,
# the track, the bars and the off button went on dialling WS_LAN. So with the
# workstation's LAN cable out, the panel showed a running Linux box and NO
# LINK on every surface that has to ask that box something, which at the desk
# read as a fault in the graphics driver.
_linux_at = [WS_LAN]


def linux_host() -> str:
    """The address to dial the Linux boot's agents on."""
    return _linux_at[0]


def linux_seen() -> bool:
    """Linux, by any route this Pi has.

    Three, because the first two both depend on the workstation's LAN address
    being what boot.env says it is - and a machine that is powered off cannot
    defend its DHCP lease, so that assumption has already failed once. The
    point-to-point link is immune: it exists only under the Linux boot and no
    router hands out its addresses.

    The route that answered is the one its agents are dialled on until the
    next probe (linux_host). The LAN address is asked first every time, so it
    is back in use the cycle after it answers again.
    """
    if http_ok(f"http://{WS_LAN}:{LINUX_PORT}/") or tcp_ok(WS_LAN, LINUX_AGENT_PORT):
        _linux_at[0] = WS_LAN
        return True
    if not LINUX_PROBE_IP:
        return False
    if tcp_ok(LINUX_PROBE_IP, 22) or pingable(LINUX_PROBE_IP):
        _linux_at[0] = LINUX_PROBE_IP
        return True
    return False


_peer_pool = ThreadPoolExecutor(max_workers=len(FLEET_PEERS), thread_name_prefix="fleet")


def poll_once(prev_os):
    """One probe cycle. Returns the OS it saw, for the next cycle to diff."""
    # Overlap the two independent checks with the existing probe cycle.
    peers = {key: _peer_pool.submit(fetch_peer, key, host) for key, host in FLEET_PEERS.items()}
    agent = tcp_ok(WS_LAN, AGENT_PORT)
    win = agent or http_ok(f"http://{WS_LAN}:{WIN_PORT}/")
    lin = linux_seen() if not win else False
    alive = win or lin or pingable(WS_LAN)

    if win:
        os_now = "windows"
    elif lin:
        os_now = "linux"
    elif alive:
        os_now = "booting"
    else:
        os_now = "off"

    changed = os_now != prev_os
    ws_telemetry, source = fetch_telemetry(os_now)
    sim_link = fetch_sim_link(os_now)
    mini = fetch_mini()
    mobile = fetch_mobile()
    douglas = fetch_douglas()
    voice = fetch_voice()
    who_is_gone(douglas, voice)
    walle = fetch_walle()
    readings = {key: job.result() for key, job in peers.items()}

    def apply(s):
        w = s["workstation"]
        if changed:
            w["since"] = time.time()
            w["since_seen"] = prev_os is not None
        if alive:
            w["last_alive"] = time.time()
        w["os"] = os_now
        w["agent"] = agent
        s["sim"] = sim_link
        s["mini"] = mini
        s["mobile"] = mobile
        s.update(readings)
        s["douglas"] = douglas
        s["voice"] = voice
        s["walle"] = walle
        s["pi"] = read_pi_metrics()
        # Latest reading only. The browser holds the rolling window.
        s["telemetry"] = {"ts": time.time(), "source": source,
                          "ws": ws_telemetry, "pi": s["pi"]}

    DECK.mutate(apply)

    if changed and prev_os is not None:
        DECK.event("probe", f"workstation: {prev_os} -> {os_now}")
    walle_tell(walle)

    refresh_evals(os_now)

    boot = DECK.state["boot"]
    if boot["in_flight"]:
        target = boot["target"]
        reached = (target == "windows" and win) or (target == "linux" and lin)
        # A Windows run holding the door for greeting callbacks that never
        # came: close it "ok" — a missing greeting is a missing observation,
        # not a failed boot.
        if boot.get("os_up_at") and time.time() - boot["os_up_at"] > CALLBACK_GRACE_S:
            DECK.finish("ok", "closed at OS UP — no greeting callback")
        elif reached:
            os_up_reached(f"{target} is up")
        elif alive:
            DECK.set_phase(4)
        elif not boot_lock_held() and time.time() - (boot["started"] or 0) > 20:
            # The run ended and we never saw its closing log line.
            DECK.finish("failed", "orchestrator exited without reaching target")

    return os_now


# ── following the orchestrator ────────────────────────────────────────────

_journal_ok = threading.Event()


def journal_alive() -> bool:
    return _journal_ok.is_set()


# flightsim-boot.sh's log() emits "[<target>] <message>".
LOG_RE = re.compile(r"^\[(windows|linux)\]\s*(.*)$")

# Ordered: first match wins.
LOG_PHASES = [
    (re.compile(r"trigger received"), 2, None),
    (re.compile(r"sending WOL"), 3, "WOL magic packet sent"),
    (re.compile(r"requesting reboot into"), 3, "reboot requested"),
    (re.compile(r"answers ping but no exporter"), 4, "host answers ping"),
]


def journal_follower() -> None:
    """Read the orchestrator's own logs. It is not modified to support this."""
    cmd = ["journalctl", "-t", "flightsim-boot", "-f", "-n", "0", "-o", "cat"]
    while True:
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True)
        except (OSError, subprocess.SubprocessError):
            _journal_ok.clear()
            DECK.event("deck-api", "journalctl unavailable — phases from probes only",
                       "warn")
            return

        _journal_ok.set()
        assert proc.stdout is not None
        for line in proc.stdout:
            handle_log_line(line.strip())
        _journal_ok.clear()
        time.sleep(3)  # journalctl died; back off and re-attach


def handle_log_line(line: str) -> None:
    if not line:
        return
    m = LOG_RE.match(line)
    target, msg = (m.group(1), m.group(2)) if m else (None, line)

    # A boot we did not start (someone ran the script by hand, or fauxmo is
    # still pointed at it directly). Adopt it so the panel stays honest.
    if "trigger received" in msg and not DECK.state["boot"]["in_flight"]:
        DECK.begin(target or "windows", "unknown")
        DECK.event("orchestrator", "adopted a boot we did not start")
        # Voice, or someone running the script by hand — DECK either way.
        DECK.open_episode("boot", "deck")

    for pattern, phase, note in LOG_PHASES:
        if pattern.search(msg):
            DECK.set_phase(phase, note)
            break

    if "is up — deck online" in msg:
        os_up_reached(f"{target or 'target'} is up — deck online")
    elif "already up — nothing to do" in msg:
        DECK.finish("ok", "already up — nothing to do")
    elif "already up — launching" in msg:
        # Windows was already up and the greeting task was kicked — its
        # callbacks are coming, so hold the door like any other windows run.
        os_up_reached("already up — launch requested")
    elif msg.startswith("gave up after"):
        DECK.finish("failed", msg)
    elif "already running" in msg:
        DECK.event("orchestrator", "duplicate trigger ignored", "warn")
    elif msg.startswith("WARN:"):
        DECK.event("orchestrator", msg, "warn")


# ── actions ───────────────────────────────────────────────────────────────


def fire_boot(target: str, intent: str) -> tuple[bool, str]:
    if target not in ("windows", "linux"):
        return False, "target must be windows or linux"
    if not Path(ORCHESTRATOR).is_file():
        return False, f"{ORCHESTRATOR} not installed"
    if DECK.state["boot"]["in_flight"]:
        return False, "a boot is already in flight"

    env = dict(os.environ, FLIGHT_INTENT=intent)
    try:
        # "bg" makes the script re-exec detached and return at once, exactly
        # as it does for fauxmo.
        subprocess.run([ORCHESTRATOR, target, "bg"], env=env, timeout=10,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"could not start orchestrator: {exc}"

    DECK.begin(target, intent)
    DECK.event("deck", f"trigger: {intent} -> {target}")
    # A boot shows DECK regardless of where it came from.
    DECK.open_episode("boot", "deck")
    return True, "started"


def fire_shutdown() -> tuple[bool, str]:
    """Power the workstation off, through whichever OS is holding it.

    Refused while a boot is in flight: the two would race, and there is
    already a control for stopping a boot. ABORT stops a launch; this stops a
    machine, and conflating them would make the more destructive one reachable
    by accident.
    """
    os_now = DECK.state["workstation"]["os"]
    if os_now == "off":
        return False, "the workstation is already off"
    if DECK.state["boot"]["in_flight"]:
        return False, "a boot is in flight - abort it first"
    if os_now == "windows":
        if not AGENT_TOKEN:
            return False, "WIN_AGENT_TOKEN unset in /etc/flightsim/boot.env"
        url = f"http://{WS_LAN}:{AGENT_PORT}/shutdown?token={AGENT_TOKEN}"
    elif os_now == "linux":
        if not LINUX_AGENT_TOKEN:
            return False, "LINUX_AGENT_TOKEN unset in /etc/flightsim/boot.env"
        url = f"http://{linux_host()}:{LINUX_AGENT_PORT}/shutdown?token={LINUX_AGENT_TOKEN}"
    else:
        return False, f"nothing to shut down: workstation is {os_now}"
    if http_ok(url, timeout=5):
        DECK.event("deck", f"shutdown requested via the {os_now} agent")
        return True, "powering off"
    return False, "the boot agent did not answer"


def fire_launch() -> tuple[bool, str]:
    if not AGENT_TOKEN:
        return False, "WIN_AGENT_TOKEN unset in /etc/flightsim/boot.env"
    url = f"http://{WS_LAN}:{AGENT_PORT}/launch?token={AGENT_TOKEN}"
    if http_ok(url, timeout=5):
        DECK.event("deck", "launch requested via boot-agent")
        return True, "launching"
    return False, "boot-agent did not answer"


def douglas_status() -> dict:
    """The DOUGLAS surface's frame: douglas-agent's /status, passed through.

    `agent: false` when it cannot be read — the surface then shows what the
    fleet probe already knows and says plainly that the detail is missing,
    rather than drawing zeros that look like an idle machine."""
    if not DOUGLAS_AGENT_TOKEN:
        return {"agent": False, "why": "DOUGLAS_AGENT_TOKEN unset in boot.env"}
    url = (f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/status"
           f"?token={DOUGLAS_AGENT_TOKEN}")
    # Room for the lines of his record that come with it: read short, it is
    # no JSON at all, and the surface shows no reading where he has plenty.
    got = _ws_json(url, timeout=3, most=2_000_000)
    if not isinstance(got, dict):
        return {"agent": False, "why": "douglas-agent did not answer"}
    got["agent"] = True
    # For the faces on the phone page and in the app, which follow this and
    # not /api/avatar/state: whether the turn in hand is one they keep out of.
    if isinstance(got.get("voice"), dict):
        got["voice"]["quiet"] = face_quiet(got["voice"].get("line"))
    return got


PICTURE_ID = re.compile(r"p-[0-9a-f]{12}")


def douglas_picture(pid: str) -> tuple[int, bytes | dict, str]:
    """A picture Douglas drew, by the id its line in his transcript carries
    ("image"), for a screen to show: the bytes and their type."""
    if not PICTURE_ID.fullmatch(pid or ""):
        return 400, {"ok": False, "message": "no such picture"}, ""
    if not DOUGLAS_AGENT_TOKEN:
        return 502, {"ok": False, "message": "DOUGLAS_AGENT_TOKEN unset in boot.env"}, ""
    url = (f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/picture"
           f"?token={DOUGLAS_AGENT_TOKEN}&id={quote(pid)}")
    try:
        with urllib.request.urlopen(url, timeout=8) as r:
            kind, body = r.headers.get_content_type(), r.read(16_000_000)
    except urllib.error.HTTPError as e:
        return (404 if e.code == 404 else 502), {"ok": False, "message": "no such picture"}, ""
    except (urllib.error.URLError, OSError):
        return 502, {"ok": False, "message": "douglas-agent did not answer"}, ""
    if kind not in ("image/jpeg", "image/png"):
        return 502, {"ok": False, "message": "that is not a picture"}, ""
    return 200, body, kind


def douglas_ptt(action: str) -> tuple[bool, str]:
    """Press or release the push-to-talk. The panel has no microphone: this
    asks Douglas to have DougVoice listen, exactly as its own button does."""
    if action not in ("start", "stop", "cancel"):
        return False, "action must be start, stop or cancel"
    if not DOUGLAS_AGENT_TOKEN:
        return False, "DOUGLAS_AGENT_TOKEN unset in boot.env"
    url = (f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/ptt"
           f"?token={DOUGLAS_AGENT_TOKEN}")
    got = _ws_json(url, {"action": action, "via": "deck"}, timeout=4)
    if not isinstance(got, dict):
        return False, "douglas-agent did not answer"
    return bool(got.get("ok")), str(got.get("message") or "")


def douglas_owner(what: str, body: dict) -> tuple[int, dict]:
    """Pass validated commands from the owner's screens to Douglas's agent."""
    if not DOUGLAS_AGENT_TOKEN:
        return 502, {"ok": False, "message": "DOUGLAS_AGENT_TOKEN unset in boot.env"}
    if what == "approval" and "ack" in body:
        # Not an answer: the owner saying that a page about what is waiting
        # has reached them. It is asked for by the same number, and it goes
        # to a door of Douglas's that can answer nothing (/page), so that no
        # mistake here or there turns "I have seen it" into a yes. One that
        # comes with a yes beside it, or with anything but a plain true, is
        # neither.
        pid = body.get("id")
        if not isinstance(pid, str) or not pid or body.get("ack") is not True or "yes" in body:
            return 400, {"ok": False, "message": "a page is acknowledged by the number of what is waiting and "
                                                 "ack: true, and nothing else"}
        what, ask = "page", {"id": pid[:32], "do": "ack", "via": "phone" if body.get("via") == "phone" else "deck"}
    elif what == "approval":
        pid, yes = body.get("id"), body.get("yes")
        if not isinstance(pid, str) or not pid or not isinstance(yes, bool):
            return 400, {"ok": False, "message": "an answer is the number of what is waiting, and yes: true or false"}
        ask = {"id": pid[:32], "yes": yes, "via": "phone" if body.get("via") == "phone" else "deck"}
    elif what == "chat":
        # His conversations: a new one, another put in front of him, a name
        # for one, one deleted. A number of his making, and a few words.
        op, cid, title = body.get("op"), body.get("id") or "", body.get("title") or ""
        if op not in ("new", "switch", "rename", "delete") or not isinstance(cid, str) \
                or not isinstance(title, str) or (cid and not re.fullmatch(r"[0-9a-f]{12}", cid)):
            return 400, {"ok": False, "message": "a conversation is asked for by op (new, switch, rename, "
                                                 "delete) and its number"}
        ask = {"op": op, "id": cid, "title": " ".join(title.split())[:80]}
    elif what == "mute":
        # The house's microphone, muted or not: kept on Douglas, by his pipeline.
        if not isinstance(body.get("on"), bool):
            return 400, {"ok": False, "message": "the microphone is muted with on: true or false"}
        ask = {"on": body["on"]}
    elif what == "voice-preset":
        op, voice, daniel = body.get("op"), body.get("voice"), body.get("daniel")
        if op == "show":
            ask = {"op": "show"}
        elif op == "set" and voice in ("default", "douglas_v1") and type(daniel) is int and 0 <= daniel <= 100:
            ask = {"op": "set", "voice": voice, "daniel": daniel}
        else:
            return 400, {"ok": False, "message": "invalid voice preset or blend"}
    else:
        tool, on = body.get("tool"), body.get("on")
        if not isinstance(tool, str) or not re.fullmatch(r"[a-z_]{1,24}", tool) or not isinstance(on, bool):
            return 400, {"ok": False, "message": "a switch is a tool, and on: true or false"}
        ask = {"tool": tool, "on": on}
    got = _ws_json(f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/{what}?token={DOUGLAS_AGENT_TOKEN}", ask, timeout=8)
    if not isinstance(got, dict):
        return 502, {"ok": False, "message": "douglas-agent did not answer"}
    return 200, got


# A phone on a poor link sends a question again when the first copy got no
# answer, and sometimes that copy had arrived and only the reply was lost. So
# the page gives each question an id, and one Douglas has already taken is
# acknowledged again without being asked twice.
SAID_KEEP_S = 900
SAID_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")
_said: dict[str, float] = {}                    # id -> when Douglas took it
_saying: dict[str, tuple[threading.Lock, float]] = {}
_said_guard = threading.Lock()


def douglas_say(text: str, via: str, image: object = None,
                ask_id: object = None) -> tuple[bool, str]:
    """A typed turn for Douglas, from the panel or the phone, with or without
    a picture (base64, as the phone page sends it). Answered asynchronously:
    the reply arrives in /api/douglas's transcript. With an id, the same
    question sent twice reaches Douglas once."""
    text = " ".join(str(text or "").split())
    image = image if isinstance(image, str) else ""
    if not text and not image:
        return False, "nothing to say"
    if len(image) > DOUGLAS_PICTURE_MAX:
        return False, "that picture is too big"
    if not DOUGLAS_AGENT_TOKEN:
        return False, "DOUGLAS_AGENT_TOKEN unset in boot.env"
    url = (f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/say"
           f"?token={DOUGLAS_AGENT_TOKEN}")
    # Whole: it used to be cut at 2,000 characters here, without a word.
    # What is too long is Douglas's to say, and he says so.
    payload = {"text": text[:60000], "via": via if via in ("deck", "phone") else "deck"}
    if image:
        payload["image"] = image

    def send() -> tuple[bool, str]:
        got = _ws_json(url, payload, timeout=20 if image else 5)
        if not isinstance(got, dict):
            return False, "douglas-agent did not answer"
        return bool(got.get("ok")), str(got.get("message") or "")

    return _once(ask_id, send)


def douglas_hear(audio: object, rate: object, via: str,
                 ask_id: object = None) -> tuple[bool, str]:
    """A turn recorded on a phone's own microphone (base64 16-bit mono PCM).
    Douglas transcribes and answers it; the reply lands in the transcript and
    its audio waits on Douglas to be collected with douglas_speech()."""
    audio = audio if isinstance(audio, str) else ""
    if not audio:
        return False, "nothing recorded"
    if len(audio) > DOUGLAS_AUDIO_MAX:
        return False, "that recording is too long"
    if not DOUGLAS_AGENT_TOKEN:
        return False, "DOUGLAS_AGENT_TOKEN unset in boot.env"
    try:
        rate = int(rate or 16000)
    except (TypeError, ValueError):
        rate = 16000
    url = (f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/hear"
           f"?token={DOUGLAS_AGENT_TOKEN}")
    payload = {"audio": audio, "rate": rate, "via": via if via in ("deck", "phone") else "phone",
               "id": ask_id if isinstance(ask_id, str) and SAID_ID.fullmatch(ask_id) else ""}

    def send() -> tuple[bool, str]:
        got = _ws_json(url, payload, timeout=25)
        if not isinstance(got, dict):
            return False, "douglas-agent did not answer"
        return bool(got.get("ok")), str(got.get("message") or "")

    return _once(ask_id, send)


AVATAR_TURN = re.compile(r"[A-Za-z0-9_.-]{1,80}")
_avatar = {"at": 0.0, "got": None}
# Which of AVATAR_URL's addresses is in use, and which last answered.
_avatar_use = {"of": (), "i": 0, "answered": ""}
_avatar_lock = threading.Lock()


def avatar_addresses() -> tuple:
    """Where his face may be: AVATAR_URL's addresses, in the order given.
    Spaces between them; a comma is taken for one."""
    return tuple(a.rstrip("/") for a in AVATAR_URL.replace(",", " ").split() if a.rstrip("/"))


def avatar_address() -> str:
    """The address in use: the first, until it cannot be reached. "" when
    AVATAR_URL names none."""
    of = avatar_addresses()
    with _avatar_lock:
        if _avatar_use["of"] != of:              # the setting is not what it was: begin at its first
            _avatar_use.update(of=of, i=0, answered="")
        return of[_avatar_use["i"]] if of else ""


def _avatar_host(address: str) -> str:
    """An address's host, as something safe to print or pass on: a name or
    a number, never the rest of the address."""
    try:
        host = urlparse(address).hostname or ""
    except ValueError:
        host = ""
    return host if re.fullmatch(r"[A-Za-z0-9.:_-]{1,60}", host) else ""


def _avatar_missed(address: str) -> None:
    """That address could not be reached. The next asking goes to the next
    one: this asking is not made again, so that a workstation which is off
    costs one wait, as it always did, and not one for each of its names."""
    with _avatar_lock:
        of, i = _avatar_use["of"], _avatar_use["i"]
        if len(of) > 1 and i < len(of) and of[i] == address:   # not if somebody has moved on already
            _avatar_use["i"] = (i + 1) % len(of)


def _avatar_answered(address: str) -> None:
    """That address answered. Said once in the journal when it is not the
    one that answered before, and only where there is more than one: that
    is the workstation having started as its other system. Not said for
    every address tried while it is off, which is most of the time."""
    with _avatar_lock:
        if _avatar_use["answered"] == address:
            return
        _avatar_use["answered"] = address
        if len(_avatar_use["of"]) < 2:
            return
    print(f"avatar: his face answers at {_avatar_host(address) or 'another address'}", file=sys.stderr, flush=True)


def avatar_open(method: str, path: str, data: bytes | None = None, turn: str = "",
                ctype: str = "", timeout: float = 4):
    """One request to douglas-avatar, at the address in use; the caller
    reads and closes it. What is open stays with the address it was opened
    at: only a request that never reached the service moves the next one."""
    headers = {"Authorization": f"Bearer {AVATAR_TOKEN}"} if AVATAR_TOKEN else {}
    if ctype:
        headers["Content-Type"] = ctype
    if turn and AVATAR_TURN.fullmatch(turn):
        headers["X-Turn"] = turn
    address = avatar_address()
    req = urllib.request.Request(address + path, data=data, headers=headers, method=method)
    try:
        r = urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError:
        _avatar_answered(address)                # it said no, which is an answer: it is there
        raise
    except (urllib.error.URLError, OSError):
        _avatar_missed(address)
        raise
    _avatar_answered(address)
    return r


def _workstation_avatar_status() -> dict:
    """Whether there is a face to show. Asked of the workstation at most
    every three seconds, and never for long: it is often off, or gaming.
    With two addresses, each asking is of one of them: the one that does
    not answer gives way to the other for the asking after."""
    if not avatar_addresses():
        return {"configured": False, "up": False}
    now = time.monotonic()
    if _avatar["got"] is not None and now - _avatar["at"] < 3:
        return _avatar["got"]
    out = {"configured": True, "up": False}
    try:
        with avatar_open("GET", "/health", timeout=1.5) as r:
            got, answered = json.loads(r.read(20_000)), r.url
        out.update(up=bool(got.get("ok")), renderer=str(got.get("renderer") or "")[:40],
                   # which of its names answered: under which system it is drawing
                   node=_avatar_host(answered),
                   loops=[x for x in got.get("loops") or [] if x in ("idle", "listening", "thinking", "approval", "error", "sleeping", "completed")],
                   size=got.get("size"), fps=got.get("fps"), busy=bool(got.get("busy")),
                   # which portrait it is drawing: a screen asks for the still and the
                   # loops by it, so that a changed portrait is not hidden by its cache
                   look=got["look"] if re.fullmatch(r"[0-9a-f]{1,32}", str(got.get("look") or "")) else "")
    except (urllib.error.URLError, OSError, ValueError):
        pass
    _avatar.update(at=now, got=out)
    return out



def avatar_status() -> dict:
    raw = _workstation_avatar_status()
    if AVATAR_IDENTITY == "legacy":
        return raw
    if raw.get("up") and raw.get("renderer") == "robot":
        return dict(raw, identity="robot", animated=True)
    return {"configured": True, "up": True, "identity": "robot",
            "animated": False, "renderer": "static", "look": "da20261204", "loops": []}


def robot_static() -> bool:
    return AVATAR_IDENTITY != "legacy" and not avatar_status().get("animated")


_avatar_state = {"at": 0.0, "got": None}
FACE_CUES = ("amused", "exasperated", "curious", "satisfied", "excited")
AVATAR_STATES = ("idle", "listening", "thinking", "speaking", "sleeping", "error")


# Which lines the face on the panel is for. A turn that came in on any other
# (the chat page, a code editor, ChatGPT: somebody at a keyboard somewhere
# else) is not one the room is part of, and the panel is left as it was while
# he works on it. DECK_FACE_LINES in boot.env: the lines' names, with spaces
# between. A pipeline that does not say which line a turn is on (an older
# one) is followed as before: every turn brings the face up.
FACE_LINES = frozenset(cfg("DECK_FACE_LINES", "voice deck phone chat").split())


def face_quiet(line: object) -> bool:
    """Whether a face keeps out of the turn in hand: it came in on a line,
    and that line is not one of the face's."""
    return isinstance(line, str) and bool(line) and line not in FACE_LINES


def avatar_state() -> dict:
    """What Douglas is doing, in one word, whether something of his is
    waiting for a yes, and whether the turn in hand is one a face in the
    house keeps out of ("quiet"): all a face needs to follow him, and all
    it is given. None of what was said, and not which line it is.
    "absent" when he cannot be asked, which a screen takes as no face.
    Asked of douglas-agent's /voice, which reads one file; kept for 400 ms,
    so several screens are one question."""
    now = time.monotonic()
    if _avatar_state["got"] is not None and now - _avatar_state["at"] < 0.4:
        return _avatar_state["got"]
    out = {"state": "absent", "pending": False}
    if DOUGLAS_AGENT_TOKEN:
        got = _ws_json(f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/voice?token={DOUGLAS_AGENT_TOKEN}",
                       timeout=2, most=2000)
        if isinstance(got, dict) and got.get("state") in AVATAR_STATES:
            out = {"state": got["state"], "pending": bool(got.get("pending")), "quiet": face_quiet(got.get("line"))}
            if got.get("avatar_error") is True:
                out["error"] = True
            for flag in ("muted", "completed"):
                if got.get(flag) is True:
                    out[flag] = True
            # How his workshop job stands, and a cue for how his face may be
            # set for a moment: one known word each, or nothing.
            if got.get("job") in ("running", "done", "failed"):
                out["job"] = got["job"]
            if got.get("expression") in FACE_CUES:
                out["cue"] = got["expression"]
            recording = douglas_recording(got)
            if recording:
                out["recorder"] = recording["state"]
            if recording:
                out["meeting"] = True
    _avatar_state.update(at=now, got=out)
    return out


def douglas_speech(ask_id: str) -> tuple[int, bytes | dict]:
    """The reply to a recorded turn, for the phone that sent it to play: a
    WAV once Douglas has it ready, and his word on where it stands until
    then ({"state": "thinking" | "nothing" | "failed" | "unknown"})."""
    if not SAID_ID.fullmatch(ask_id or ""):
        return 400, {"ok": False, "state": "unknown"}
    if not DOUGLAS_AGENT_TOKEN:
        return 502, {"ok": False, "state": "failed",
                     "message": "DOUGLAS_AGENT_TOKEN unset in boot.env"}
    url = (f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/speech"
           f"?token={DOUGLAS_AGENT_TOKEN}&id={quote(ask_id)}")
    try:
        with urllib.request.urlopen(url, timeout=6) as r:
            body = r.read(8_000_000)
            if r.headers.get_content_type() == "audio/wav":
                return 200, body
            return r.status, json.loads(body)
    except urllib.error.HTTPError as e:         # he answered: an id he does not know
        try:
            return e.code, json.loads(e.read(4096))
        except (ValueError, OSError):
            return e.code, {"ok": False, "state": "unknown"}
    except (urllib.error.URLError, OSError, ValueError):
        return 502, {"ok": False, "state": "failed", "message": "douglas-agent did not answer"}


def _once(ask_id: object, send) -> tuple[bool, str]:
    """Send a question to Douglas unless one with this id has already been
    taken. Without a proper id every copy is sent."""
    if not (isinstance(ask_id, str) and SAID_ID.fullmatch(ask_id)):
        return send()
    now = time.time()
    with _said_guard:
        for old in [k for k, when in _said.items() if now - when > SAID_KEEP_S]:
            del _said[old]
        for old in [k for k, (_, when) in _saying.items() if now - when > SAID_KEEP_S]:
            del _saying[old]
        lock = _saying.setdefault(ask_id, (threading.Lock(), now))[0]
    # A second copy that arrives while the first is still with Douglas waits
    # here, then finds the first one's outcome rather than racing it.
    with lock:
        if ask_id in _said:
            return True, "already sent"
        ok, msg = send()
        if ok:
            _said[ask_id] = time.time()
        return ok, msg


def fire_abort() -> tuple[bool, str]:
    killed = subprocess.run(
        ["pkill", "-f", ORCHESTRATOR],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ).returncode == 0
    DECK.finish("aborted", "aborted by operator")
    # Worth saying plainly: a magic packet already on the wire cannot be recalled.
    DECK.event("deck", "abort — a WOL packet already sent cannot be recalled", "warn")
    return True, "aborted" if killed else "no run was active"


# ── http ──────────────────────────────────────────────────────────────────

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json",
    ".webmanifest": "application/manifest+json",
    ".png": "image/png",
}


# What Douglas remembers is kept on Douglas, and his agent has the owner's
# door to it. This passes one question on and hands the answer back. Looking
# and changing are separate lists, so that a GET changes nothing whatever it
# asks; and only these names travel, each as one plain value.
MEMORY_LOOKS = ("list", "get", "events", "stats", "notices")
MEMORY_CHANGES = ("entities","export_archive","backup_memory","delete_selected","correct", "add", "delete", "restore", "purge", "notice_ack", "notice_prefs", "import_reviews","import_dismiss","import_preview","import_page","import_matches","import_commit","import_rollback","publish_memory","review_attribution","enroll_member","revoke_member","member_recall","owner_recall","pending_corrections","resolve_correction")
MEMORY_FIELDS = ("entity","id", "kind", "status", "q", "limit", "offset", "text", "subject", "confidence", "done",
                 "severity", "tell", "aloud", "quiet_from", "quiet_to")
REVIEW_FIELDS = {"pending_corrections":(),"resolve_correction":("id","approve","text"),"enroll_member":("subject_entity",),"revoke_member":("subject_entity",),
                 "owner_recall":("text",),"member_recall":("text","member_key"),"import_reviews":(),"import_dismiss":("session","key"),"import_preview":("document","save_review"),"import_page":("session","offset"),
                 "import_matches":("session","key","text","subject_entity"),"import_commit":("session",),
                 "import_rollback":("batch",),"publish_memory":("id","revision","audience","ordinary"),
                 "review_attribution":("id","revision","subject_entity","text")}


def douglas_memory(op: object, fields: dict, change: bool) -> tuple[int, dict]:
    """One question about what Douglas remembers, from the owner's screen:
    to read it (change=False) or to put it right (change=True)."""
    if not isinstance(op, str) or op not in (MEMORY_CHANGES if change else MEMORY_LOOKS):
        return 400, {"ok": False, "text": "That is not something to ask of his memory this way."}
    if not DOUGLAS_AGENT_TOKEN:
        return 502, {"ok": False, "text": "DOUGLAS_AGENT_TOKEN unset in boot.env"}
    ask = {k: fields[k] for k in REVIEW_FIELDS.get(op,MEMORY_FIELDS) if isinstance(fields.get(k), (str, int, float))}
    if op in ("import_commit","delete_selected") and isinstance(fields.get("choices"),list):
        ask["choices"] = fields["choices"]
    ask["op"] = op
    url = f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/memory?token={DOUGLAS_AGENT_TOKEN}"
    relay_key = hmac.digest(DECK_TOKEN.encode(), b"douglas-owner-memory-v1", "sha256").hex()
    headers = {"X-Memory-Owner":relay_key}
    got = (_ws_json(url, ask, timeout=120 if op == "import_commit" else 45, headers=headers) if change
           else _ws_json(url+"&"+urlencode(ask),timeout=8,headers=headers))
    if not isinstance(got, dict):
        return 502, {"ok": False, "text": "douglas-agent did not answer"}
    if change and op.startswith("notice"):
        _notices_kept["at"] = -1e9                # seen on a screen: the top bar's count is asked for afresh
    return 200, got


# Retro Lab is kept on Douglas too, and his agent has the owner's door to
# it. The same shape as the memory's route: looking and changing are
# separate lists, so that a GET changes nothing whatever it asks, and only
# these names travel, each as one plain value. A piece of an upload is the
# one large thing that passes.
RETRO_LOOKS = ("capabilities", "storage", "devices", "device", "machines", "images", "image", "incoming",
               "jobs", "job", "history", "upload_status", "compatibility", "proof", "stations", "evaluation", "files", "file", "search",
               "games", "game", "saves", "readers", "emulators", "emulator", "screenshot")
RETRO_CHANGES = ("import", "acquire", "inspect", "cancel", "verify", "retry", "keep", "remove", "rename",
                 "upload_begin", "upload_piece", "upload_end", "recover", "backup", "check_backup", "export", "attest", "convert",
                 "save", "favorite", "known", "cartridge", "start", "stop", "keys", "pointer", "bundle", "play", "press", "unlock", "restart", "snapshot", "revert", "station", "evaluate")
RETRO_FIELDS = ("id", "name", "kind", "label", "machine", "note", "q", "state", "limit", "sure", "size",
                "sha256", "offset", "data", "image", "before", "after", "order", "what", "platform", "fresh", "on",
                "text", "x", "y", "click", "ids", "key", "down", "password", "recovery", "share", "done", "total", "bad", "drives")
RETRO_PIECE_MAX = 1_500_000               # a megabyte, as base64


def douglas_retro(op: object, fields: dict, change: bool) -> tuple[int, dict]:
    """One question about Retro Lab, from the owner's screen: to read it
    (change=False) or to have something done (change=True)."""
    if not isinstance(op, str) or op not in (RETRO_CHANGES if change else RETRO_LOOKS):
        return 400, {"ok": False, "text": "That is not something to ask of Retro Lab this way."}
    if not DOUGLAS_AGENT_TOKEN:
        return 502, {"ok": False, "text": "DOUGLAS_AGENT_TOKEN unset in boot.env"}
    ask = {k: fields[k] for k in RETRO_FIELDS if isinstance(fields.get(k), (str, int, float))
           and (not isinstance(fields[k], str) or len(fields[k]) <= (RETRO_PIECE_MAX if k == "data" else 500))}
    ask["op"] = op
    url = f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/retro?token={DOUGLAS_AGENT_TOKEN}"
    got = (_ws_json(url, ask, timeout=25, most=700_000) if change       # a picture of a machine's screen is the one large answer
           else _ws_json(url + "&" + urlencode(ask), timeout=25, most=9_000_000 if op == "screenshot" else 700_000))
    if not isinstance(got, dict):
        return 502, {"ok": False, "text": "douglas-agent did not answer"}
    return 200, got


# The workstation's card and the work sent to it, kept by douglas-compute on
# Douglas and asked through his agent. Looking and changing are separate
# lists here as well. Nothing that comes back has words in it: it is which
# system the workstation is in, whether the card is to be had, how much is
# waiting and where it is being done.
COMPUTE_LOOKS = ("overview", "jobs")
COMPUTE_CHANGES = ("card", "lane", "cancel", "forget", "look")
COMPUTE_FIELDS = ("id", "group", "state", "limit", "on", "batch", "finished")


def douglas_compute(op: object, fields: dict, change: bool) -> tuple[int, dict]:
    """One question about the card, from the owner's screen: to read how it
    stands (change=False) or to have something done (change=True)."""
    if not isinstance(op, str) or op not in (COMPUTE_CHANGES if change else COMPUTE_LOOKS):
        return 400, {"ok": False, "text": "That is not something to ask about the card this way."}
    if not DOUGLAS_AGENT_TOKEN:
        return 502, {"ok": False, "text": "DOUGLAS_AGENT_TOKEN unset in boot.env"}
    ask = {k: fields[k] for k in COMPUTE_FIELDS if isinstance(fields.get(k), (str, int))
           and (not isinstance(fields[k], str) or len(fields[k]) <= 200)}
    ask["op"] = op
    url = f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/compute?token={DOUGLAS_AGENT_TOKEN}"
    got = (_ws_json(url, ask, timeout=25, most=500_000) if change
           else _ws_json(url + "&" + urlencode(ask), timeout=8, most=500_000))
    if not isinstance(got, dict):
        return 502, {"ok": False, "text": "douglas-agent did not answer"}
    return 200, got


# Meetings, recorded and written down by douglas-secretary on Douglas and
# asked through his agent. Looking and changing are separate lists here as
# well. A recording is begun by the screen that holds the microphone, with
# the word that those present have agreed: that word is the service's to
# insist on, and is only carried here. A piece of sound is the one large
# thing passed on, as base64, the way a piece of an upload is.
SECRETARY_LOOKS = ("overview", "session", "transcript", "summary")
SECRETARY_CHANGES = ("start", "piece", "pause", "resume", "bookmark", "stop", "finish", "cancel", "delete", "title",
                     "private", "again", "summarize", "approve", "dismiss")
SECRETARY_FIELDS = ("id", "scope", "consent", "by", "title", "private", "n", "t0", "last", "at", "note", "pieces",
                    "on", "text", "from", "limit", "words", "audio")
SECRETARY_PIECE_MAX = 1_800_000           # forty seconds of sound, as base64


def douglas_secretary(op: object, fields: dict, change: bool) -> tuple[int, dict]:
    """One question about a meeting, from the owner's screen: to read it
    (change=False) or to have something done (change=True)."""
    if not isinstance(op, str) or op not in (SECRETARY_CHANGES if change else SECRETARY_LOOKS):
        return 400, {"ok": False, "text": "That is not something to ask about a meeting this way."}
    if not DOUGLAS_AGENT_TOKEN:
        return 502, {"ok": False, "text": "DOUGLAS_AGENT_TOKEN unset in boot.env"}
    ask = {k: fields[k] for k in SECRETARY_FIELDS if isinstance(fields.get(k), (str, int, float))
           and (not isinstance(fields[k], str) or len(fields[k]) <= (SECRETARY_PIECE_MAX if k == "audio" else 300))}
    if not change:
        ask.pop("audio", None)                # sound is given, never asked for: and never in an address
    ask["op"] = op
    url = f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/secretary?token={DOUGLAS_AGENT_TOKEN}"
    got = (_ws_json(url, ask, timeout=30, most=1_000_000) if change
           else _ws_json(url + "&" + urlencode(ask), timeout=25, most=1_000_000))
    if not isinstance(got, dict):
        return 502, {"ok": False, "text": "douglas-agent did not answer"}
    return 200, got


SECRETARY_EXPORTS = ("all", "notes", "transcript")
PDF_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,90}\.pdf")


def douglas_meeting_pdf(ident: object, what: object) -> tuple[int, bytes | dict, str]:
    """A meeting as a PDF, for the owner's screen to save: the document
    douglas-secretary made of it, and a name for the file. It is made when
    asked for, handed on, and kept nowhere on the way."""
    if not isinstance(ident, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{5,39}", ident):
        return 400, {"ok": False, "text": "That is not a meeting."}, ""
    if not DOUGLAS_AGENT_TOKEN:
        return 502, {"ok": False, "text": "DOUGLAS_AGENT_TOKEN unset in boot.env"}, ""
    ask = {"op": "export", "id": ident, "what": what if what in SECRETARY_EXPORTS else "all"}
    url = f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/secretary?token={DOUGLAS_AGENT_TOKEN}&{urlencode(ask)}"
    try:
        with urllib.request.urlopen(url, timeout=75) as r:
            got = json.loads(r.read(6_000_000).decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError):
        return 502, {"ok": False, "text": "douglas-agent did not answer"}, ""
    if not isinstance(got, dict) or not got.get("ok"):
        text = str(got.get("text") or "") if isinstance(got, dict) else ""
        return 200, {"ok": False, "text": text[:300] or "There is no document of that."}, ""
    try:
        data = base64.b64decode(str(got.get("pdf") or ""), validate=True)
    except ValueError:
        data = b""
    if not data.startswith(b"%PDF-"):
        return 502, {"ok": False, "text": "What came back is not a PDF."}, ""
    name = str(got.get("name") or "")
    return 200, data, name if PDF_NAME.fullmatch(name) else "meeting.pdf"


def douglas_transcript(before: object, limit: object, chat: object = "") -> tuple[int, dict]:
    """Older lines of his conversation, for a screen scrolled up past what
    /api/douglas carries. Only numbers are passed on to the agent."""
    if not DOUGLAS_AGENT_TOKEN:
        return 502, {"ok": False, "text": "DOUGLAS_AGENT_TOKEN unset in boot.env"}
    ask = {}
    try:
        b = float(before)
        if math.isfinite(b):
            ask["before"] = repr(b)
    except (TypeError, ValueError):
        pass
    try:
        ask["limit"] = str(max(1, min(100, int(limit))))
    except (TypeError, ValueError):
        pass
    if isinstance(chat, str) and re.fullmatch(r"[0-9a-f]{12}", chat):
        ask["chat"] = chat                       # one conversation's lines, by its number
    url = f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/transcript?token={DOUGLAS_AGENT_TOKEN}"
    # Read here rather than through _ws_json: a hundred long lines can be
    # more than the quarter megabyte it stops at.
    try:
        with urllib.request.urlopen(url + ("&" + urlencode(ask) if ask else ""), timeout=8) as r:
            got = json.loads(r.read(4_000_000).decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError):
        got = None
    if not isinstance(got, dict):
        return 502, {"ok": False, "text": "douglas-agent did not answer"}
    return 200, got


# ── the fleet, as a reading ───────────────────────────────────────────────
#
# What this Pi knows about the machines in the house, put together for a
# reader that may look and not touch: which machines there are, what each is
# for, whether it answered the last probe and when it last did, and whatever
# it reports about itself. It is made from the state the panel is drawn from,
# so nothing new is probed for it, plus two things read here when asked: how
# full this Pi's disk is and whether its own services are up.
#
# What is left out on purpose: addresses, anything that can be pressed, the
# flight plan, and everything of Douglas's but his machine's health. His
# conversation and his memory are not fleet state, and this route must never
# be a way round to them.

FLEET_ROLES = {
    "node1": ("DOUG PRIME", "Raspberry Pi 4: runs Mission Control and draws the wall panel"),
    "workstation": ("DOUG DUALBOOT", "the dual-boot workstation: Windows for the flight simulator "
                                     "and games, Linux for work"),
    "douglas": ("DOUGLAS", "the inference machine: the language model, the voice pipeline and "
                           "the workshop"),
    "dougvoice": ("DOUGVOICE", "Raspberry Pi Zero: the microphone and speaker in the room"),
    "mini": ("MINIDOUG4", "Mac mini"),
    "mobile": ("DOUGMOBILE", "MacBook: comes and goes"),
    "dougacq": ("OLD MAN DOUGLAS", "DougAcquisitions: 2012 MacBook Pro for research and recovery"),
    "dougsilentpartner": ("SILENT PARTNER", "Mac Pro archive server"),
    "walle": ("WALL-E", "physical operations"),
    "dougbeacon": ("DOUGBEACON", "the lamp in the room: shows what Douglas is doing"),
}
# What is taken out of an event's text before a reader sees it: where a
# machine is (an address of either kind, a hardware address, a name on the
# tailnet) and anything given as a credential, however it is put.
AN_ADDRESS = re.compile(
    r"\b\d{1,3}(?:\.\d{1,3}){3}\b"                                   # 192.0.2.7
    r"|\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b"                          # a hardware address
    r"|(?<![\w:])(?=[0-9a-f:]*[0-9a-f])[0-9a-f:]*::[0-9a-f:]*(?![\w:])"  # fe80::1, 2001:db8::7
    r"|(?<![\w:])(?:[0-9a-f]{1,4}:){5,7}[0-9a-f]{1,4}(?![\w:])"         # the long form (a time has two colons)
    r"|\b[\w-]+(?:\.[\w-]+)*\.(?:ts\.net|local|lan|home|internal)\b", re.I)
A_TOKEN = re.compile(
    r"\b([\w-]*(?:token|key|secret|password|passwd|authorization|bearer|credential)[\w-]*)"
    r"(\s*(?:=|:|\bis\b)\s*|\s+)(?:bearer\s+)?[^\s&,;\"']{3,}", re.I)
_units_kept: dict = {"at": 0.0, "value": None, "asked": False}
_units_lock = threading.Lock()
FLEET_KEEP_S = 2.0
_fleet_kept: dict = {"at": 0.0, "value": None}
_fleet_lock = threading.Lock()


def own_units() -> list[dict] | None:
    """Whether this Pi's own services are up, since when, and how often
    systemd has had to start them again. Asked of systemd with a fixed
    command, at most every fifteen seconds; None when it cannot be asked."""
    with _units_lock:
        if _units_kept["asked"] and time.monotonic() - _units_kept["at"] < 15:
            return _units_kept["value"]            # "could not be asked" is kept as long as an answer is
        _units_kept.update(at=time.monotonic(), asked=True, value=None)
        try:
            ran = subprocess.run(
                ["systemctl", "show", *[u + ".service" for u in FLEET_UNITS], "-p",
                 "Id,LoadState,ActiveState,SubState,NRestarts,ActiveEnterTimestampMonotonic,Result,UnitFileState"],
                capture_output=True, text=True, timeout=4)
            up = float(Path("/proc/uptime").read_text().split()[0])
        except (OSError, subprocess.SubprocessError, ValueError, IndexError):
            return None
        out = ran.stdout
        if ran.returncode and not out.strip():
            return None                            # systemd would not say: not known, which is not "none"
        units, now = [], time.time()
        for block in out.strip().split("\n\n"):
            p = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
            if not p.get("Id") or p.get("LoadState") != "loaded":
                continue                           # not installed here: not a service of this Pi
            try:
                since = now - (up - int(p.get("ActiveEnterTimestampMonotonic") or 0) / 1e6)
                restarts = int(p.get("NRestarts") or 0)
            except ValueError:
                since, restarts = None, None
            units.append({"unit": p["Id"].removesuffix(".service"), "state": p.get("ActiveState"),
                          "sub": p.get("SubState"), "restarts": restarts, "result": p.get("Result"),
                          "enabled": p.get("UnitFileState") or None,
                          "since": round(since) if since and p.get("ActiveState") == "active" else None})
        _units_kept.update(at=time.monotonic(), value=units)
        return units


def own_disk() -> dict | None:
    try:
        d = shutil.disk_usage("/")
    except OSError:
        return None
    return {"path": "/", "total_bytes": d.total, "used_bytes": d.used, "free_bytes": d.free}


def fleet() -> dict:
    """The machines, for a reader. Every reading has when it was taken:
    `seen` is the last time a machine answered a probe, `as_of` the moment
    its numbers were read."""
    # Made at most every two seconds: each making asks Douglas's agent for
    # his machine's account, and a reader asking in a loop should not be
    # able to keep two machines busy with it.
    with _fleet_lock:
        if _fleet_kept["value"] is not None and time.monotonic() - _fleet_kept["at"] < FLEET_KEEP_S:
            return _fleet_kept["value"]
        return _fleet_made()


def _fleet_made() -> dict:
    s, now = DECK.snapshot(), time.time()
    ws, tel, d, v = s["workstation"], s["telemetry"], s["douglas"], s["voice"]
    boot = s["boot"]

    def machine(key: str, up: bool, seen, **more) -> dict:
        name, role = FLEET_ROLES[key]
        return dict({"id": key, "name": name, "role": role, "up": bool(up), "seen": seen}, **more)

    ws_up = ws["os"] in ("windows", "linux")
    machines = [
        machine("node1", True, now, as_of=now,
                reports=dict({k: s["pi"].get(k) for k in ("temp_c", "load", "mem_pct", "cpu_pct")},
                             uptime_s=s["pi"].get("uptime"), disk=own_disk()),
                services=own_units()),
        # How long it has been in this state is known only if the change was
        # seen. Otherwise all there is to say is how long it has been watched.
        machine("workstation", ws_up, ws["last_alive"], state=ws["os"],
                since=ws["since"] if ws.get("since_seen") else None,
                watched_since=None if ws.get("since_seen") else ws["since"],
                as_of=tel["ts"] if ws_up else None, reports=tel["ws"] if ws_up else {},
                booting=({"to": boot["target"], "phase": boot["phase_name"]} if boot["in_flight"] else None)),
        machine("douglas", d["up"], d["last_alive"], model=d.get("model"),
                doors={"chat page": d["chat"], "speech to text": d["stt"], "text to speech": d["tts"]}),
        machine("dougvoice", v["up"], v["last_alive"], doors={"voice satellite": v["satellite"]}),
        machine("mini", s["mini"]["up"], s["mini"]["last_alive"],
                doors={"ssh": s["mini"]["ssh"], "screen sharing": s["mini"]["screen"]}),
        machine("mobile", s["mobile"]["up"], s["mobile"]["last_alive"],
                doors={"ssh": s["mobile"]["ssh"], "screen sharing": s["mobile"]["screen"]}),
        *(machine(key, s[key]["up"], s[key]["last_alive"], doors={"ssh": s[key]["ssh"]},
                  reports=s[key].get("reports", {}), as_of=s[key].get("as_of"))
          for key in FLEET_PEERS),
    ]
    # The lamp, where it is installed: whether it answers, when it last did,
    # and the one word for what it shows. It is put last, so that nothing
    # above has moved.
    lamp = beacon_fleet()
    if lamp:
        machines.append(machine("dougbeacon", lamp["up"], lamp["seen"], state=lamp["showing"],
                                doors={"service": lamp["service"], "lamp": lamp["lamp"]}))
    if d["up"] and DOUGLAS_AGENT_TOKEN:
        # His machine's own account of itself, where it gives one. Only its
        # health: never what was said to him, and never what he remembers.
        got = douglas_status()
        if got.get("agent"):
            machines[2].update(as_of=got.get("ts"), reports={
                k: got[k] for k in ("host", "gpu", "llm", "disks") if got.get(k) is not None},
                services=got.get("units"))
    if s["walle"].get("installed"):
        # Only once his gateway is on this Pi: before that he is not part of
        # the fleet. His state as read to the owner on the last round, cut to
        # what a reader may see: never the rooms, the switches, or anything
        # of a request waiting for a yes.
        wl = s["walle"]
        machines.append(machine(
            "walle", wl.get("answering") is True and wl.get("reachable") is True, wl.get("last_alive"),
            state=wl.get("state") if wl.get("answering") else "unknown",
            as_of=wl.get("as_of"), age_s=wl.get("age_s"),
            reports={k: wl.get(k) for k in ("battery", "charging", "docked", "error", "trouble", "needs_signin")}
            if wl.get("answering") else {},
            trouble=None if wl.get("answering") else wl.get("why")))
    events = [{"ts": e.get("ts"), "level": e.get("level"), "source": e.get("source"),
               "text": A_TOKEN.sub(r"\1=...", AN_ADDRESS.sub("(an address)", str(e.get("text") or "")))[:200]}
              for e in s["events"][:20]]
    view = {"ts": now, "machines": machines, "events": events,
            "deck": {"version": s["version"].get("mtime"), "ui": s["version"].get("ui"),
                     "panel_showing": s["surface"]["active"]},
            "not_reported": "DOUGVOICE, MINIDOUG4 and DOUGMOBILE say only whether they answer; "
                            "the workstation reports only while an exporter on it is running."}
    _fleet_kept.update(at=time.monotonic(), value=view)
    return view


# ── DougRing: the Ring cameras, through the service that holds them ──────
# dougring (dougring/dougring.py) runs on this Pi with the Ring tokens and
# keeps every camera rule itself. deck-api only carries requests to its
# socket and says who is asking: the owner (the panel and the phone, on the
# deck's own token) or Douglas (on DECK_CAMERA_TOKEN, which opens the two
# /api/eyes routes and nothing else). No picture is written down here.

def dougring_call(method: str, path: str, role: str, body: dict | None = None,
                  timeout: float = 15) -> tuple[int, dict, bytes]:
    """(status, headers, body) from dougring's socket; 503 if it is not there."""
    data = json.dumps(body).encode() if body is not None else b""
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(timeout)
    try:
        s.connect(DOUGRING_SOCKET)
        s.sendall((f"{method} {path} HTTP/1.0\r\nX-DougRing-Role: {role}\r\n"
                   f"Content-Type: application/json\r\nContent-Length: {len(data)}\r\n\r\n").encode() + data)
        raw = b""
        while len(raw) < 20_000_000:
            chunk = s.recv(65536)
            if not chunk:
                break
            raw += chunk
    except OSError as e:
        return 503, {}, json.dumps({"error": "dougring did not answer", "why": type(e).__name__}).encode()
    finally:
        s.close()
    head, _, payload = raw.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    try:
        code = int(lines[0].split()[1])
    except (IndexError, ValueError):
        return 502, {}, b'{"error": "dougring answered nonsense"}'
    headers = {}
    for line in lines[1:]:
        k, _, v = line.partition(":")
        headers[k.strip().lower()] = v.strip()
    return code, headers, payload


def dougring_json(method: str, path: str, role: str, body: dict | None = None) -> tuple[int, dict]:
    code, _, payload = dougring_call(method, path, role, body)
    try:
        out = json.loads(payload or b"{}")
    except ValueError:
        out = {"error": "not JSON"}
    return code, out if isinstance(out, dict) else {"value": out}


def cameras_view() -> dict:
    """Everything the owner's camera panel shows, in one reading."""
    code, st = dougring_json("GET", "/status", "owner")
    if code != 200:
        return {"installed": code != 503, "up": False, "error": st.get("error", f"HTTP {code}")}
    out = {"installed": True, "up": True, "status": st, "cameras": [], "journal": []}
    code, cams = dougring_json("GET", "/cameras", "owner")
    if code == 200:
        out["cameras"] = cams.get("cameras", [])
    else:
        out["cameras_error"] = cams.get("code") or cams.get("error") or f"HTTP {code}"
    code, j = dougring_json("GET", "/journal", "owner")
    if code == 200:
        out["journal"] = j.get("journal", [])[:50]
    return out


CAMERA_OPS = {"switch", "enable", "disable", "name", "forget", "refresh"}


def cameras_change(body: dict) -> tuple[int, dict]:
    """One of the owner's changes, passed on as it is; dougring checks it."""
    op = body.get("op")
    if op not in CAMERA_OPS:
        return 400, {"ok": False, "message": "op is one of " + ", ".join(sorted(CAMERA_OPS))}
    if op == "switch":
        return dougring_json("POST", "/switch", "owner", {"on": body.get("on") is True})
    if op == "forget":
        return dougring_json("POST", "/forget", "owner", {})
    if op == "refresh":
        return dougring_json("POST", "/devices/refresh", "owner", {})
    cid = str(body.get("id") or "")
    if not cid or len(cid) > 200:
        return 400, {"ok": False, "message": "which camera (id)"}
    return dougring_json("POST", f"/cameras/{quote(cid, safe='')}/{op}", "owner",
                         {"name": str(body.get("name") or "")[:40]} if op == "name" else {})


# ── WALL-E: the robot vacuum, through the program that keeps his rules ────
# walle (walle/walle.py) runs on this Pi behind a Unix socket and keeps every
# rule itself: the switches, the room list, the owner's word, the waiting
# yes, the journal. deck-api carries requests to it and says who is asking:
# the owner (the panel, the phone page, the iPhone app, on the deck's own
# token) or Douglas (on DECK_WALLE_TOKEN, through his five tools at
# /api/walle/mcp). See docs/agent/walle.md for the shapes.
#
# Every path that reaches the socket is one of the fixed few below; no
# caller's text is ever part of a path or a header. Room names, his error
# text and the owner's words are data from an account or a person: they are
# passed on, never written to the journal here.

WALLE_PATHS = {("GET", "/status"), ("GET", "/rooms"), ("GET", "/journal"),
               ("POST", "/switch"), ("POST", "/clean"), ("POST", "/pause"), ("POST", "/dock"),
               ("POST", "/yes"), ("POST", "/no")}
WALLE_ROLES = ("owner", "douglas")
WALLE_ANSWER_MAX = 1_000_000           # the journal, a hundred entries, is the largest answer
WALLE_ABSENT = "WALL-E is not installed on node1: his gateway's socket is not there"
WALLE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
WALLE_SWITCH = re.compile(r"[a-z]{1,16}")
WALLE_ROOMS_MAX = 32                   # the bridge's own limit, and the gateway's
WALLE_ROOM_MAX = 64
WALLE_WORDS_MAX = 400
WALLE_LINE_MAX = 32
WALLE_OWNER_POSTS = ("switch", "clean", "pause", "dock", "yes", "no")
# What of his reading goes into the frame every screen is sent. Not the
# owner's words, nor the line they were said on: those are read on
# GET /api/walle, behind the deck's token, like Douglas's own waiting change.
WALLE_FRAME = ("name", "state", "battery", "charging", "docked", "error", "age_s", "reachable",
               "trouble", "needs_signin", "rooms", "switches", "bridge", "robot", "robots_seen",
               "suction", "signal", "model")


def walle_installed() -> bool:
    return os.path.exists(WALLE_SOCKET)


def walle_ask(method: str, path: str, role: str, body: dict | None = None,
              timeout: float | None = None) -> tuple[int, dict]:
    """(status, answer) from walle's socket. A refusal comes back as walle
    gave it; when walle cannot be asked, 503 and why, in the same shape."""
    if (method, path) not in WALLE_PATHS or role not in WALLE_ROLES:
        return 400, {"error": "refused", "why": "not something WALL-E is asked"}
    # A reading is quick. A command waits for the broker to take it, which
    # walle allows five seconds.
    timeout = timeout or (3.0 if method == "GET" else 10.0)
    data = json.dumps(body or {}).encode() if method == "POST" else b""
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(timeout)
    raw = b""
    try:
        s.connect(WALLE_SOCKET)
        s.sendall((f"{method} {path} HTTP/1.0\r\nX-WallE-Role: {role}\r\n"
                   f"Content-Type: application/json\r\nContent-Length: {len(data)}\r\n\r\n").encode() + data)
        while len(raw) <= WALLE_ANSWER_MAX:
            chunk = s.recv(65536)
            if not chunk:
                break
            raw += chunk
    except FileNotFoundError:
        return 503, {"error": "refused", "why": WALLE_ABSENT}
    except OSError as e:
        return 503, {"error": "refused", "why": f"WALL-E's gateway did not answer ({type(e).__name__})"}
    finally:
        s.close()
    head, _, payload = raw.partition(b"\r\n\r\n")
    try:
        code = int(head.split(b"\r\n", 1)[0].split()[1])
        out = json.loads(payload) if len(raw) <= WALLE_ANSWER_MAX else None
    except (IndexError, ValueError):
        out = None
    if not isinstance(out, dict):
        return 502, {"error": "refused", "why": "WALL-E's gateway answered nonsense"}
    return code, out


def walle_view() -> tuple[int, dict]:
    """GET /api/walle: the owner's reading, or that he is not installed."""
    if not walle_installed():
        return 200, {"installed": False}
    code, out = walle_ask("GET", "/status", "owner")
    return code, dict(out, installed=True)


def walle_clean_args(args: dict) -> tuple[dict | None, str]:
    """rooms and passes for a clean, each of its type, or (None, why). Absent
    is absent: walle decides what none means (the whole floor, one pass)."""
    out = {}
    if "rooms" in args:
        rooms = args["rooms"]
        if (not isinstance(rooms, list) or len(rooms) > WALLE_ROOMS_MAX
                or not all(isinstance(r, str) and 0 < len(r) <= WALLE_ROOM_MAX for r in rooms)):
            return None, f"rooms is a list of at most {WALLE_ROOMS_MAX} names from his room list"
        out["rooms"] = rooms
    if "passes" in args:
        passes = args["passes"]
        if type(passes) is not int or passes not in (1, 2):
            return None, "passes is 1 or 2"
        out["passes"] = passes
    return out, ""


def walle_owner(what: str, body: dict, screen: str) -> tuple[int, dict]:
    """One of the owner's requests, from only its documented fields. `screen`
    is deck-api's own word for where it came from, never the body's."""
    if what == "switch":
        name, on = body.get("name"), body.get("on")
        if not isinstance(name, str) or not WALLE_SWITCH.fullmatch(name) or not isinstance(on, bool):
            return 400, {"error": "refused", "why": "a switch is a name and on, true or false"}
        return walle_ask("POST", "/switch", "owner", {"name": name, "on": on, "screen": screen})
    if what == "clean":
        args, why = walle_clean_args({k: body[k] for k in ("rooms", "passes") if body.get(k) is not None})
        if args is None:
            return 400, {"error": "refused", "why": why}
        return walle_ask("POST", "/clean", "owner", dict(args, screen=screen))
    if what in ("pause", "dock"):
        return walle_ask("POST", f"/{what}", "owner", {"screen": screen})
    if what in ("yes", "no"):
        pid = body.get("id")
        if not isinstance(pid, str) or not WALLE_ID.fullmatch(pid):
            return 400, {"error": "refused", "why": "which request (id)"}
        return walle_ask("POST", f"/{what}", "owner", {"id": pid, "screen": screen})
    return 404, {"error": "not found"}


def fetch_walle() -> dict:
    """His reading for the frame, once a round: one question to the local
    socket, and nothing at all when he is not installed."""
    prev = DECK.state.get("walle") or {}
    if not walle_installed():
        return {"installed": False, "answering": False, "last_alive": prev.get("last_alive")}
    code, out = walle_ask("GET", "/status", "owner")
    if code != 200:
        return {"installed": True, "answering": False, "last_alive": prev.get("last_alive"),
                "why": str(out.get("why") or out.get("error") or f"HTTP {code}")[:200]}
    now = time.time()
    frame = {k: out.get(k) for k in WALLE_FRAME}
    p = out.get("pending")
    frame["pending"] = ({k: p.get(k) for k in ("id", "rooms", "passes", "why", "left_s")}
                        if isinstance(p, dict) else None)
    return dict(frame, installed=True, answering=True, as_of=now,
                last_alive=now if out.get("reachable") is True else prev.get("last_alive"))


# What the phone has been told: the id of the request it last heard was
# waiting, and his error code as last seen (None before the first look, so
# that a deck-api that has just started does not ring for an old error).
_walle_told: dict = {"pending": "", "error": None}


def walle_tell(now: dict) -> None:
    """A notice on the phone, and a line in the events, when a request starts
    waiting for the owner's yes, and when WALL-E starts reporting an error.
    What goes through Apple says neither the rooms nor anybody's words: those
    are read in the app."""
    if not now.get("answering"):
        return
    p = now.get("pending")
    pid = str(p.get("id") or "") if isinstance(p, dict) else ""
    if pid and pid != _walle_told["pending"]:
        DECK.event("walle", "WALL-E: a clean Douglas asked for is waiting for the owner's yes", "warn")
        push_soon("WALL-E is waiting for a yes",
                  "A clean Douglas asked for. Open the app to read it and answer.", "walle", "walle-yes")
    _walle_told["pending"] = pid
    err = now.get("error")
    code = err.get("code") if isinstance(err, dict) and isinstance(err.get("code"), int) else 0
    if code and _walle_told["error"] == 0:
        DECK.event("walle", f"WALL-E reports an error (code {code})", "warn")
        push_soon("WALL-E reports an error", f"Error {code}. Open the app to see it.", "walle", "walle-error")
    _walle_told["error"] = code


# Douglas's side: an MCP server over plain HTTP, JSON-RPC 2.0, one answer per
# request, no stream and no session. Five tools and nothing else; who is
# speaking travels in params._meta.walle, set by his program, never in the
# arguments, which the model writes.
WALLE_MCP_MAX = 16 * 1024
MCP_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
_NOTHING = {"type": "object", "properties": {}, "additionalProperties": False}
WALLE_TOOLS = (
    {"name": "walle_status", "title": "WALL-E: how he is",
     "description": "WALL-E's state (docked, cleaning, paused, returning, idle, error), battery, "
                    "whether he is charging and reachable, any error in words, and how old the "
                    "reading is. A reading is never live.",
     "inputSchema": _NOTHING},
    {"name": "walle_rooms", "title": "WALL-E: his rooms",
     "description": "The rooms on WALL-E's map, by name, as the SharkClean app has them. "
                    "Choose rooms for a clean from this list.",
     "inputSchema": _NOTHING},
    {"name": "walle_clean", "title": "WALL-E: clean",
     "description": "Start a clean. rooms: names from walle_rooms; none is the whole floor. "
                    "passes: 1, or 2 for a deeper clean of named rooms. It goes at once only when "
                    "the owner asked for exactly those rooms in his own words; otherwise it waits "
                    "three minutes for his yes, and the answer says so.",
     "inputSchema": {"type": "object", "additionalProperties": False, "properties": {
         "rooms": {"type": "array", "maxItems": WALLE_ROOMS_MAX,
                   "items": {"type": "string", "minLength": 1, "maxLength": WALLE_ROOM_MAX}},
         "passes": {"type": "integer", "enum": [1, 2]}}}},
    {"name": "walle_pause", "title": "WALL-E: pause",
     "description": "Pause a clean in progress.", "inputSchema": _NOTHING},
    {"name": "walle_dock", "title": "WALL-E: go home",
     "description": "Send WALL-E back to his dock.", "inputSchema": _NOTHING},
)
WALLE_TOOL_CALLS = {"walle_status": ("GET", "/status"), "walle_rooms": ("GET", "/rooms"),
                    "walle_clean": ("POST", "/clean"), "walle_pause": ("POST", "/pause"),
                    "walle_dock": ("POST", "/dock")}
WALLE_TOOL_ARGS = {"walle_clean": ("rooms", "passes")}


WALLE_TURN = re.compile(r"[A-Za-z0-9_-]{8,64}")


def walle_meta(params: dict) -> tuple[dict | None, str]:
    """Who is speaking, from params._meta.walle, each of its type: (fields, "")
    or (None, why). owner_line counts only as the JSON value true."""
    meta = params.get("_meta")
    meta = {} if meta is None else meta
    if not isinstance(meta, dict):
        return None, "_meta is an object"
    w = meta.get("walle")
    w = {} if w is None else w
    if not isinstance(w, dict):
        return None, "_meta.walle is an object"
    line, words, yes, no = w.get("line", ""), w.get("words", ""), w.get("yes"), w.get("no")
    turn = w.get("turn", "")
    if not isinstance(line, str) or len(line) > WALLE_LINE_MAX:
        return None, f"_meta.walle.line is the line's name, at most {WALLE_LINE_MAX} characters"
    if not isinstance(words, str):
        return None, "_meta.walle.words is the owner's words, as a string"
    out = {"line": line, "owner_line": w.get("owner_line") is True,
           # Words past the cap are not passed on at all rather than cut:
           # cutting could take a "don't" off the end and turn a request that
           # would wait into one that goes. Without them a clean waits for
           # the owner's yes, and a spoken yes is not one.
           "words": words if len(words) <= WALLE_WORDS_MAX else "",
           # The mark Douglas's program gives the turn. walle takes a yes
           # only under another mark than the request's.
           "turn": turn if isinstance(turn, str) and WALLE_TURN.fullmatch(turn) else ""}
    if yes is not None and no is not None:
        return None, "_meta.walle carries a yes or a no, never both"
    for key, value in (("yes", yes), ("no", no)):
        if value is not None:
            if not isinstance(value, str) or not WALLE_ID.fullmatch(value):
                return None, f"_meta.walle.{key} is the waiting request's id"
            out[key] = value
    return out, ""


def walle_mcp(req: object) -> tuple[int, dict | None, str]:
    """One JSON-RPC message from Douglas's program: (HTTP status, answer or
    None for a notification, a word for the journal line)."""
    def error(code: int, message: str, rid=None, status: int = 200):
        return status, {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}, "error"

    if not isinstance(req, dict):
        return error(-32600, "one JSON-RPC request at a time, as an object", status=400)
    method = req.get("method")
    if req.get("jsonrpc") != "2.0" or not isinstance(method, str):
        return error(-32600, "not a JSON-RPC 2.0 request", status=400)
    if "id" not in req:
        # A notification: nothing is answered and nothing is done, whatever
        # it is. notifications/initialized is the one a client sends.
        return 202, None, "notification"
    rid = req["id"]
    if isinstance(rid, bool) or not isinstance(rid, (str, int)):
        return error(-32600, "the request's id is a string or a whole number", status=400)
    params = req.get("params")
    params = {} if params is None else params
    if not isinstance(params, dict):
        return error(-32602, "params is an object", rid)

    def result(value: dict):
        return 200, {"jsonrpc": "2.0", "id": rid, "result": value}, method

    if method == "initialize":
        asked = params.get("protocolVersion")
        return result({"protocolVersion": asked if asked in MCP_VERSIONS else MCP_VERSIONS[0],
                       "capabilities": {"tools": {"listChanged": False}},
                       "serverInfo": {"name": "walle", "title": "WALL-E", "version": "0.1"}})
    if method == "ping":
        return result({})
    if method == "tools/list":
        return result({"tools": json.loads(json.dumps(WALLE_TOOLS))})
    if method != "tools/call":
        return error(-32601, "no such method", rid)

    name = params.get("name")
    if not isinstance(name, str) or name not in WALLE_TOOL_CALLS:
        return error(-32602, "no such tool", rid)
    args = params.get("arguments")
    args = {} if args is None else args
    if not isinstance(args, dict):
        return error(-32602, "arguments is an object", rid)
    extra = set(args) - set(WALLE_TOOL_ARGS.get(name, ()))
    if extra:
        return error(-32602, f"{name} takes no such argument", rid)
    said, why = walle_meta(params)
    if said is None:
        return error(-32602, why, rid)
    yes, no = said.pop("yes", None), said.pop("no", None)
    if yes is not None or no is not None:
        # The owner's spoken yes or no to a waiting request: sent by his
        # program, never offered to the model, and only ever as a bare
        # walle_clean.
        if name != "walle_clean" or args:
            return error(-32602, "a yes or a no is walle_clean with no arguments", rid)
        if yes is not None:
            method_path, body = ("POST", "/yes"), {"id": yes, **said}
        else:
            method_path, body = ("POST", "/no"), {"id": no, "line": said["line"], "owner_line": said["owner_line"]}
    else:
        method_path = WALLE_TOOL_CALLS[name]
        if name == "walle_clean":
            got, why = walle_clean_args(args)
            if got is None:
                return error(-32602, why, rid)
            body = dict(got, **said)
        elif method_path[0] == "POST":
            body = {"line": said["line"], "owner_line": said["owner_line"]}
        else:
            body = None
    code, out = walle_ask(*method_path, "douglas", body)
    return 200, {"jsonrpc": "2.0", "id": rid, "result": {
        "content": [{"type": "text", "text": json.dumps(out)}], "isError": code != 200}}, \
        f"{name}{' yes' if yes else ' no' if no else ''}: HTTP {code}"


# ── DougBeacon: the lamp, through the service that drives it ─────────────
# dougbeacon (dougbeacon/dougbeacon.py) runs on this Pi, follows Douglas's
# state by itself and keeps every rule about the lamp. deck-api only carries
# the owner's requests to its socket: what it shows, a look set by hand for
# a time, a test, the brightness, quiet hours and the map. Nothing here
# decides what the lamp shows, and a lamp or a service that is away is an
# answer like any other: nothing else on the deck waits for it.
BEACON_OPS = {"override": "/override", "release": "/release", "test": "/test", "settings": "/settings"}
BEACON_ANSWER_MAX = 200_000
BEACON_ABSENT = "DougBeacon is not installed on node1 (dougbeacon/setup.sh)"


def beacon_ask(method: str, path: str, body: dict | None = None, timeout: float = 8) -> tuple[int, dict]:
    """(status, answer) from dougbeacon's socket, as the owner. 503 and why
    when it cannot be asked."""
    if not os.path.exists(DOUGBEACON_SOCKET):
        return 503, {"ok": False, "installed": False, "message": BEACON_ABSENT}
    data = json.dumps(body).encode() if body is not None else b""
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(timeout)
    raw = b""
    try:
        s.connect(DOUGBEACON_SOCKET)
        s.sendall((f"{method} {path} HTTP/1.0\r\nX-DougBeacon-Role: owner\r\n"
                   f"Content-Type: application/json\r\nContent-Length: {len(data)}\r\n\r\n").encode() + data)
        while len(raw) <= BEACON_ANSWER_MAX:
            chunk = s.recv(65536)
            if not chunk:
                break
            raw += chunk
    except OSError as e:
        return 503, {"ok": False, "installed": True, "message": "DougBeacon did not answer", "why": type(e).__name__}
    finally:
        s.close()
    head, _, payload = raw.partition(b"\r\n\r\n")
    try:
        code = int(head.split()[1])
        out = json.loads(payload) if len(raw) <= BEACON_ANSWER_MAX else None
    except (IndexError, ValueError):
        out = None
    if not isinstance(out, dict):
        return 502, {"ok": False, "installed": True, "message": "DougBeacon answered nonsense"}
    return code, out


def beacon_view() -> dict:
    """GET /api/beacon: everything the owner's card shows, or that the lamp's
    service is not installed or not answering."""
    code, out = beacon_ask("GET", "/status")
    return dict(out, installed=out.get("installed", True), up=code == 200)


def beacon_change(body: dict) -> tuple[int, dict]:
    """One of the owner's requests, passed on as it is; dougbeacon checks it."""
    op = body.get("op")
    if not isinstance(op, str) or op not in BEACON_OPS:
        return 400, {"ok": False, "message": "op is one of " + ", ".join(sorted(BEACON_OPS))}
    return beacon_ask("POST", BEACON_OPS[op], {k: v for k, v in body.items() if k != "op"})


def beacon_fleet() -> dict | None:
    """The lamp as one line of the fleet. None where it is not installed.
    Up means its service answers and the lamp answers its service."""
    if not os.path.exists(DOUGBEACON_SOCKET):
        return None
    code, st = beacon_ask("GET", "/status", timeout=2)
    lamp = st.get("lamp") if code == 200 and isinstance(st.get("lamp"), dict) else {}
    showing = st.get("showing") if code == 200 and isinstance(st.get("showing"), dict) else {}
    seen = lamp.get("last_ok")
    word = showing.get("state")
    return {"service": code == 200, "lamp": lamp.get("online") is True,
            "up": code == 200 and lamp.get("online") is True,
            "seen": seen if isinstance(seen, (int, float)) and not isinstance(seen, bool) else None,
            "showing": word if isinstance(word, str) and re.fullmatch(r"[a-z]{0,16}", word) else ""}


# -- push: a notice or a waiting yes, on a phone whose app is closed ---------
#
# The screens show a notice for as long as somebody is looking at them. The
# phone app (phone/) can be told when nobody is: it hands this Pi the token
# Apple gave it, and the Pi sends a notification through Apple's push service
# for each new warning or critical notice, for a change of Douglas's that is
# waiting for a yes, and for a machine that has stopped answering.
#
# Apple wants two things the standard library has not got: a token signed
# with ES256, and HTTP/2. Both are on the Pi already as programs, openssl and
# curl, so this installs nothing. The key is the .p8 from the developer
# account (pi/push-setup.sh puts it in place); without it none of this runs
# and /api/push says so.
#
# What goes through Apple is the notice's own sentence. Of a change waiting
# for a yes only its kind goes, never the words read back: those are read in
# the app, where the yes is given.
APNS_KEY_FILE = cfg("APNS_KEY_FILE", "")
APNS_KEY_ID = cfg("APNS_KEY_ID", "")
APNS_TEAM_ID = cfg("APNS_TEAM_ID", "")
APNS_TOPIC = cfg("APNS_TOPIC", "")                # the app's bundle identifier
PUSH_FILE = Path(cfg("DECK_PUSH_FILE", "/var/lib/flightdeck/push.json"))
PUSH_EVERY_S = float(cfg("DECK_PUSH_EVERY", "20"))
APNS_HOSTS = {"production": "api.push.apple.com", "development": "api.sandbox.push.apple.com"}
DEVICE_TOKEN = re.compile(r"[0-9a-f]{64,200}")
PUSH_DEVICES_MAX = 8
_push_lock = threading.Lock()
_apns_jwt: dict = {"at": -1e9, "value": None}

PUSH_WHAT = {"push": "A push", "job": "A job", "forget": "Forgetting", "records": "A change to your records"}
PUSH_WHERE = {"webui": "the chat page", "phone": "the phone", "deck": "the panel", "voice": "by voice",
              "chat": "a chat window"}


def push_why() -> str:
    """Why nothing can be pushed, or "" when it can."""
    missing = [k for k, v in (("APNS_KEY_FILE", APNS_KEY_FILE), ("APNS_KEY_ID", APNS_KEY_ID),
                              ("APNS_TEAM_ID", APNS_TEAM_ID), ("APNS_TOPIC", APNS_TOPIC)) if not v]
    if missing:
        return f"{', '.join(missing)} unset in boot.env (pi/push-setup.sh)"
    if not Path(APNS_KEY_FILE).is_file():
        return f"{APNS_KEY_FILE} is not there, or deck-api may not read it"
    for tool in ("openssl", "curl"):
        if not shutil.which(tool):
            return f"{tool} is not installed on node1"
    return ""


def push_devices() -> list[dict]:
    try:
        data = json.loads(PUSH_FILE.read_text())
    except (OSError, ValueError):
        return []
    rows = data.get("devices") if isinstance(data, dict) else None
    return [r for r in rows or [] if isinstance(r, dict) and DEVICE_TOKEN.fullmatch(str(r.get("token") or ""))]


def _store_devices(rows: list[dict]) -> bool:
    try:
        PUSH_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = PUSH_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"devices": rows}))
        os.chmod(tmp, 0o600)                      # a device token is an address, and nobody else's to read
        tmp.replace(PUSH_FILE)
        return True
    except OSError:
        return False


def push_register(body: dict) -> tuple[int, dict]:
    """A phone hands over the token Apple gave it. The same phone again
    replaces its line; the oldest goes when there are too many."""
    token = str(body.get("token") or "").lower()
    if not DEVICE_TOKEN.fullmatch(token):
        return 400, {"ok": False, "message": "a device is registered by the token Apple gave it"}
    env = body.get("env") if body.get("env") in APNS_HOSTS else "development"
    model = " ".join(str(body.get("model") or "").split())[:40]
    with _push_lock:
        rows = [r for r in push_devices() if r["token"] != token]
        rows.append({"token": token, "env": env, "model": model, "since": int(time.time())})
        ok = _store_devices(rows[-PUSH_DEVICES_MAX:])
    if not ok:
        return 500, {"ok": False, "message": f"could not write {PUSH_FILE}"}
    return 200, {"ok": True, "configured": not push_why(), "why": push_why()}


def push_forget(body: dict) -> tuple[int, dict]:
    token = str(body.get("token") or "").lower()
    with _push_lock:
        rows = push_devices()
        kept = [r for r in rows if r["token"] != token]
        if len(kept) != len(rows) and not _store_devices(kept):
            return 500, {"ok": False, "message": f"could not write {PUSH_FILE}"}
    return 200, {"ok": True}


def push_view(token: str = "") -> dict:
    """For the app's own card: whether node1 can push at all, to how many
    phones, and whether the one asking is among them."""
    rows, why = push_devices(), push_why()
    return {"ok": True, "configured": not why, "why": why, "devices": len(rows),
            "here": any(r["token"] == token.lower() for r in rows),
            # Douglas's pages, as this Pi has sent them since it started: how
            # many went out, how many reached no phone and why the last one
            # did not, how many were held back by this Pi's own limits.
            "pages": dict(PAGE_STATS, cooldown_s=PAGE_COOLDOWN_S, per_hour=PAGE_PER_HOUR)}


def der_to_raw(der: bytes) -> bytes | None:
    """An ECDSA signature as openssl writes it (two integers in DER) as the
    64 bytes a JWT carries: r then s, each padded to 32."""
    def length(at: int) -> tuple[int, int]:
        n = der[at]
        if n < 0x80:
            return n, at + 1
        k = n & 0x7F
        return int.from_bytes(der[at + 1:at + 1 + k], "big"), at + 1 + k
    try:
        if der[0] != 0x30:
            return None
        _, at = length(1)
        out = b""
        for _ in range(2):
            if der[at] != 0x02:
                return None
            n, at = length(at + 1)
            part = der[at:at + n].lstrip(b"\x00")
            if len(part) > 32:
                return None
            out += part.rjust(32, b"\x00")
            at += n
        return out
    except IndexError:
        return None


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def apns_jwt() -> str | None:
    """The token Apple's service is spoken to with: signed with the key from
    the developer account, and good for an hour. Made again every forty
    minutes, which is inside what Apple allows (not more often than every
    twenty, not older than sixty)."""
    if time.monotonic() - _apns_jwt["at"] < 2400 and _apns_jwt["value"]:
        return _apns_jwt["value"]
    head = _b64url(json.dumps({"alg": "ES256", "kid": APNS_KEY_ID}, separators=(",", ":")).encode())
    claims = _b64url(json.dumps({"iss": APNS_TEAM_ID, "iat": int(time.time())}, separators=(",", ":")).encode())
    signing = f"{head}.{claims}".encode()
    try:
        got = subprocess.run(["openssl", "dgst", "-sha256", "-sign", APNS_KEY_FILE],
                             input=signing, capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    raw = der_to_raw(got.stdout) if got.returncode == 0 else None
    if not raw:
        return None
    value = f"{head}.{claims}.{_b64url(raw)}"
    _apns_jwt.update(at=time.monotonic(), value=value)
    return value


def _curl_quoted(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def apns_send(token: str, env: str, payload: dict, collapse: str = "") -> tuple[int, str]:
    """One notification to one phone: (HTTP status, Apple's reason). Status
    0 when Apple was not reached at all. Everything curl is told, the signed
    token included, goes to it on stdin and so is on no command line."""
    jwt = apns_jwt()
    if not jwt:
        return 0, "the key did not sign"
    lines = [f"url = {_curl_quoted(f'https://{APNS_HOSTS[env]}/3/device/{token}')}",
             "http2", "silent", "max-time = 15", 'request = "POST"',
             f"header = {_curl_quoted('authorization: bearer ' + jwt)}",
             f"header = {_curl_quoted('apns-topic: ' + APNS_TOPIC)}",
             'header = "apns-push-type: alert"', 'header = "apns-priority: 10"',
             f"data-binary = {_curl_quoted(json.dumps(payload))}",
             'write-out = "\\n%{http_code}"']
    if collapse:
        lines.append(f"header = {_curl_quoted('apns-collapse-id: ' + collapse[:60])}")
    try:
        got = subprocess.run(["curl", "--config", "-"], input="\n".join(lines).encode(),
                             capture_output=True, timeout=25)
    except (OSError, subprocess.SubprocessError):
        return 0, "curl did not run"
    said, _, code = got.stdout.decode("utf-8", "replace").rpartition("\n")
    if got.returncode != 0 or not code.strip().isdigit():
        return 0, f"curl exit {got.returncode}"
    try:
        reason = str((json.loads(said or "{}") or {}).get("reason") or "")
    except ValueError:
        reason = ""
    return int(code), reason


def push(title: str, text: str, kind: str, collapse: str = "", approval: str = "",
         badge: int | None = None, urgent: bool = False) -> dict:
    """One notification to every registered phone: {sent, failed, why}.
    A phone Apple says is gone is dropped. A phone built for the other of
    Apple's two services (a build from Xcode uses the sandbox) is found by
    trying that one, and remembered.

    `approval` is the number of the change it is about, for the app to open
    on: a number of Douglas's making that says nothing and opens nothing by
    itself. `badge` is the count for the app's icon. `urgent` asks the phone
    to show it through a Focus (it does where the app has been allowed to).
    With no title, nothing is shown or sounded and only the count is set."""
    why = push_why()
    rows = push_devices()
    if why or not rows:
        return {"sent": 0, "failed": 0, "why": why or "no phone is registered"}
    aps: dict = {"alert": {"title": title[:120], "body": text[:600]}, "sound": "default"} if title else {}
    if badge is not None:
        aps["badge"] = max(0, int(badge))
    if urgent and title:
        aps["interruption-level"] = "time-sensitive"
    payload = {"aps": aps, "kind": kind}
    if APPROVAL_ID.fullmatch(approval or ""):
        payload["approval"] = approval
    sent, failed, last = 0, 0, ""
    gone: set = set()                             # phones Apple says no longer have the app
    moved: dict = {}                              # phones found on the other of Apple's two services
    for r in rows:
        env = r.get("env") if r.get("env") in APNS_HOSTS else "development"
        code, reason = apns_send(r["token"], env, payload, collapse)
        if code == 400 and reason == "BadDeviceToken":
            other = "production" if env == "development" else "development"
            code, reason = apns_send(r["token"], other, payload, collapse)
            if code == 200:
                moved[r["token"]] = other
        if code == 200:
            sent += 1
        else:
            failed += 1
            last = reason or (f"HTTP {code}" if code else "Apple was not reached")
        if code == 410 or (code == 400 and reason == "BadDeviceToken"):
            gone.add(r["token"])
    if gone or moved:
        # From the file as it is now: a phone registered while this was
        # sending is kept.
        with _push_lock:
            _store_devices([dict(r, env=moved.get(r["token"], r.get("env"))) for r in push_devices()
                            if r["token"] not in gone])
    print(f"push: {kind} to {sent} of {len(rows)}" + (f", last refusal: {last}" if failed else ""),
          file=sys.stderr, flush=True)
    return {"sent": sent, "failed": failed, "why": last}


def push_soon(title: str, text: str, kind: str, collapse: str = "") -> None:
    """The same, from a thread that must not wait on Apple."""
    if push_why() or not push_devices():
        return
    threading.Thread(target=push, args=(title, text, kind, collapse), daemon=True).start()


def push_due(rows: list, seen: set | None) -> tuple[list[dict], set]:
    """Which open notices have not been pushed yet, and the set to remember.
    Warnings and worse that nobody has marked as seen, each once. The first
    look (seen is None) only remembers: a phone that has just been
    registered, or a deck-api that has just started, is not sent the
    backlog. A notice that is over is forgotten, so one that comes back is
    news again."""
    open_now = [n for n in rows if isinstance(n, dict) and n.get("id") is not None]
    ids = {n["id"] for n in open_now}
    if seen is None:
        return [], ids
    due = [n for n in open_now if n["id"] not in seen and not n.get("acked")
           and n.get("severity") in ("warning", "critical")]
    return due, ids


def waiting_now(status: object) -> dict | None:
    """The change of Douglas's that is waiting for a yes, from his status as
    just read, or None. Only one that can still be answered: with no number,
    or past its time, or where the time cannot be read, there is none.
    Nothing is rung or counted for what cannot be verified."""
    if not isinstance(status, dict) or not status.get("agent"):
        return None
    w = (status.get("voice") or {}).get("pending") if isinstance(status.get("voice"), dict) else None
    if not isinstance(w, dict) or not APPROVAL_ID.fullmatch(str(w.get("id") or "")):
        return None
    until = w.get("until")
    if not isinstance(until, (int, float)) or isinstance(until, bool) or until <= time.time():
        return None
    return w


def waiting_told(waiting: dict | None, told: dict) -> str:
    """What the phones are to be told about what is waiting for a yes, given
    what they were told last: "ask" (a change they have not heard of),
    "clear" (the one on the app's icon is over: take the number off), or ""
    for nothing. `told` is updated: {"asked": the numbers already
    announced, "badged": the one the icon's number stands for}."""
    pid = waiting["id"] if waiting else ""
    if pid and pid not in told["asked"]:
        told["asked"].add(pid)
        if len(told["asked"]) > 200:
            told["asked"] = {pid}
        told["badged"] = pid
        return "ask"
    if not pid and told["badged"]:
        told["badged"] = ""
        return "clear"
    return ""


def push_watch() -> None:
    """Looks at Douglas's notices and at what is waiting for a yes, and
    pushes what is new. Only while there is a phone to push to. When what
    was waiting is over, the number on the app's icon is taken off again."""
    seen: set | None = None
    while True:
        time.sleep(PUSH_EVERY_S)
        try:
            if push_why() or not push_devices() or not DOUGLAS_AGENT_TOKEN:
                seen = None
                continue
            got = _ws_json(f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/memory?token={DOUGLAS_AGENT_TOKEN}"
                           "&op=notices&limit=50", timeout=3)
            if isinstance(got, dict) and got.get("ok"):
                due, seen = push_due(got.get("open") or [], seen)
                for n in due:
                    push(f"{str(n.get('severity')).upper()} · {n.get('subject') or 'Douglas'}",
                         str(n.get("text") or ""), "notice", f"notice-{n['id']}")
            status = douglas_status()
            waiting = waiting_now(status)
            with _page_lock:
                what = waiting_told(waiting, _told) if status.get("agent") else ""
            if what == "ask":
                push("Douglas is waiting for a yes",
                     f"{PUSH_WHAT.get(waiting.get('kind'), 'A change')}, asked on "
                     f"{PUSH_WHERE.get(waiting.get('via'), 'another line')}. Open the app to read it and answer.",
                     "approval", "approval", approval=waiting["id"], badge=1)
            elif what == "clear":
                push("", "", "badge", badge=0)
        except Exception as exc:  # noqa: BLE001 - a dead watch pushes nothing, and says nothing
            DECK.event("deck-api", f"push look failed: {exc}", "warn")


# -- a page: Douglas ringing for the owner ------------------------------------
#
# Douglas can be given a doorbell (douglas/douglas-voice.py, page_frank):
# when a change of his is waiting for a yes that has to be given on one of
# the owner's screens, he may ask for the owner to be paged about it. He
# reaches nobody himself. The page is in his state, beside the change, and
# this is what reads it there and rings: one notification to the registered
# phones, through the same service as the notices, and word back to him of
# how many it reached, so that every screen shows the same thing.
#
# What goes through Apple, and so onto a locked screen, is the same few
# words every time and the number of the change, for the app to open on.
# Never what the change is, what kind it is, where it was asked for, or his
# reason: those are read in the app, behind the deck's token.
#
# A page is not an answer and this cannot give one: it reads his state and
# reports a count, and the only thing it ever sends him is that count. It
# rings once for a change. It keeps limits of its own, whatever he asks for:
#   DECK_PAGE_EVERY       seconds between looks for a page to send (5)
#   DECK_PAGE_COOLDOWN    seconds between one page and the next (60)
#   DECK_PAGE_PER_HOUR    no more than this many in any hour (12); 0 sends none
# A limit that cannot be read is taken as "send none".
APPROVAL_ID = re.compile(r"[0-9a-f]{4,32}")
PAGE_TITLE, PAGE_TEXT = "Douglas is paging you", "He is waiting for your yes. Open the app to read it and answer."
# A page about what his code editor has of his: there is nothing to answer in
# the app, and a locked screen is not told where the waiting is.
PAGE_TEXT_ELSEWHERE = "Something of his is waiting on you. Open the app to see what."
PAGE_TRIES = 4                                    # sendings of one page, when Apple is not reached


def _page_number(name: str, default: str, least: float) -> float | None:
    try:
        v = float(cfg(name, default))
    except ValueError:
        return None
    return v if least <= v < 1e9 else None


PAGE_EVERY_S = _page_number("DECK_PAGE_EVERY", "5", 1) or 5.0
PAGE_COOLDOWN_S = _page_number("DECK_PAGE_COOLDOWN", "60", 0)
PAGE_PER_HOUR = _page_number("DECK_PAGE_PER_HOUR", "12", 0)
_page_lock = threading.Lock()
_told: dict = {"asked": set(), "badged": ""}      # what the phones have been told is waiting
_pages: dict = {"sent": [], "by": {}}             # when pages went out, and each change's page: {tries, last, done}
PAGE_STATS: dict = {"sent": 0, "failed": 0, "held": 0, "last": None, "why": ""}


def page_due(waiting: dict | None, book: dict, now: float) -> tuple[str, str]:
    """Whether the page about the change that is waiting is to be sent now:
    ("send", ""), ("wait", why) for one that is held back for now, or
    ("", why) for nothing to do. `book` is what has been sent so far.

    Sent once for a change, and tried again only where Apple was not
    reached, a few times and further apart each time. Not for one the owner
    has said they saw, not for one that has gone out, and never beyond this
    Pi's own limits. Where those cannot be read, nothing is sent."""
    page = waiting.get("page") if waiting else None
    if not isinstance(page, dict) or not isinstance(page.get("at"), (int, float)):
        return "", "no page"
    if page.get("acked"):
        return "", "seen"
    if isinstance(page.get("sent"), dict) and page["sent"].get("to"):
        return "", "sent"
    mine = book["by"].get(waiting["id"]) or {"tries": 0, "last": 0.0, "done": False}
    if mine["done"]:
        return "", "sent"
    if mine["tries"] >= PAGE_TRIES:
        return "", "given up"
    if PAGE_COOLDOWN_S is None or PAGE_PER_HOUR is None or PAGE_PER_HOUR < 1:
        return "wait", "paging is off on node1"
    if mine["tries"] and now - mine["last"] < PAGE_EVERY_S * 2 ** mine["tries"]:
        return "wait", "trying again shortly"
    recent = [t for t in book["sent"] if now - t < 3600]
    if recent and now - recent[-1] < PAGE_COOLDOWN_S:
        return "wait", "cooldown"
    if len(recent) >= PAGE_PER_HOUR:
        return "wait", "hourly limit"
    return "send", ""


def page_send(waiting: dict, book: dict, now: float) -> dict:
    """Ring: the page about this change, to every registered phone. What
    became of it is written in `book`, counted, said in the deck's events
    and returned: {to, of, why}."""
    # What his code editor has is not something the app can answer: the
    # page says so in other words, and puts no number on the app's icon.
    elsewhere = waiting.get("what") == "editor"
    got = push(PAGE_TITLE, PAGE_TEXT_ELSEWHERE if elsewhere else PAGE_TEXT, "page", "approval",
               approval=waiting["id"], badge=None if elsewhere else 1, urgent=True)
    to, of = got["sent"], got["sent"] + got["failed"]
    mine = book["by"].setdefault(waiting["id"], {"tries": 0, "last": 0.0, "done": False})
    mine.update(tries=mine["tries"] + 1, last=now, done=to > 0, got={"to": to, "of": of})
    for old in list(book["by"])[:-50]:
        del book["by"][old]
    if to:
        book["sent"] = [t for t in book["sent"] if now - t < 3600] + [now]
        if not elsewhere:
            _told["asked"].add(waiting["id"])     # the phones know of it now: no second, plainer notification
            _told["badged"] = waiting["id"]
        PAGE_STATS["sent"] += 1
    else:
        PAGE_STATS["failed"] += 1
    PAGE_STATS.update(last=now, why="" if to else got["why"])
    # How many it reached, and Apple's own word where it reached none: never what it was about.
    DECK.event("deck-api", f"a page from Douglas reached {to} of {of} phones" if to else
               f"a page from Douglas reached no phone: {got['why'] or 'no reason given'}", "info" if to else "warn")
    return {"to": to, "of": of, "why": got["why"]}


def douglas_brief() -> dict | None:
    """His agent's /voice: what he is doing in a word, and the short of what
    is waiting for a yes (its number, its times, how its page stands; never
    what it is). It reads one file there, so it can be asked every few
    seconds. None where he cannot be asked."""
    if not DOUGLAS_AGENT_TOKEN:
        return None
    got = _ws_json(f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/voice?token={DOUGLAS_AGENT_TOKEN}",
                   timeout=2, most=4000)
    return got if isinstance(got, dict) else None


def douglas_recording(brief: dict | None) -> dict | None:
    """For the frame every screen is sent: that a meeting is being recorded
    on Douglas, by what, how it stands and for how long by his own clock,
    so that the mark for it shows wherever the panel is, for as long as it
    goes on. Passed on only in the shape it is known to have. Never which
    meeting, its title, or a word of it."""
    r = brief.get("recording") if isinstance(brief, dict) else None
    if not isinstance(r, dict) or r.get("state") not in ("recording", "paused"):
        return None
    t = r.get("elapsed_s")
    return {"state": r["state"], "scope": r.get("scope") if r.get("scope") in ("phone", "house") else "",
            "elapsed_s": float(t) if isinstance(t, (int, float)) and not isinstance(t, bool) and 0 <= t < 1e7 else 0.0,
            "interrupted": r.get("interrupted") is True, "asked": r.get("asked") is True}


def douglas_waiting(brief: object = ...) -> dict | None:
    """For the frame every screen is sent: that a change of Douglas's is
    waiting for a yes, since when and until when, and how the page about it
    stands, so that the mark for it can show wherever the panel is. Passed
    on only in the shape it is known to have, and only while it can still
    be answered. Never what the change is: that is read where it is
    answered, behind the deck's token."""
    brief = douglas_brief() if brief is ... else brief
    w = waiting_now({"agent": True, "voice": {"pending": brief.get("waiting")}}) if brief else None
    if not w:
        return None
    num = lambda x: x if isinstance(x, (int, float)) and not isinstance(x, bool) else None      # noqa: E731
    count = lambda x: x if isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 64 else 0   # noqa: E731
    page = w.get("page") if isinstance(w.get("page"), dict) and num(w["page"].get("at")) else None
    sent = page.get("sent") if page and isinstance(page.get("sent"), dict) else None
    out = {"id": w["id"], "asked": num(w.get("asked")), "until": w["until"],
           "page": {"at": page["at"], "sent": {"to": count(sent.get("to")), "of": count(sent.get("of"))} if sent else None,
                    "acked": num(page.get("acked")),
                    "acked_via": page.get("acked_via") if page.get("acked_via") in ("deck", "phone") else ""}
                   if page else None}
    if w.get("what") == "editor":
        # Not a change: calls of his that his code editor has and has not
        # come back with. The mark says so, and nothing here answers it.
        out["what"] = "editor"
    return out


def page_look(book: dict, now: float | None = None) -> str:
    """One look for a page to send, and the sending. What was done: "sent",
    "failed", "held" or "". Douglas is asked in a few words (his agent's
    /voice, which reads one file), so this can look every few seconds.
    Where he cannot be asked, or what he says is waiting cannot be verified
    (no number, past its time), nothing is sent."""
    brief = douglas_brief()
    if not brief or brief.get("page") != "due":
        return ""
    waiting = waiting_now({"agent": True, "voice": {"pending": brief.get("waiting")}})
    now = time.time() if now is None else now
    with _page_lock:
        do, why = page_due(waiting, book, now)
        if do == "wait":
            if book.get("held") != (waiting["id"], why):
                book["held"] = (waiting["id"], why)
                PAGE_STATS["held"] += 1
                print(f"page: held back ({why})", file=sys.stderr, flush=True)
            return "held"
        # What this Pi made of the page already, and what he has heard of it.
        mine = (book["by"].get(waiting["id"]) or {}).get("got") if waiting else None
        heard = waiting["page"].get("sent") if mine else None
        again = bool(mine) and (not isinstance(heard, dict) or (mine["to"] > 0 and not heard.get("to")))
        if do != "send" and not again:
            return ""
        got = page_send(waiting, book, now) if do == "send" else mine
    # Word back to him of how many it reached, for every screen to show. His
    # "due" outlasting a page this Pi has sent means that word was lost: it
    # is said again, and the phone is not rung again.
    _ws_json(f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/page?token={DOUGLAS_AGENT_TOKEN}",
             {"id": waiting["id"], "do": "sent", "to": got["to"], "of": got["of"]}, timeout=4)
    return "" if do != "send" else "sent" if got["to"] else "failed"


def page_watch() -> None:
    """Looks, every few seconds, for a page of Douglas's to send. On a
    thread of its own: nothing of his waits on Apple, or on this."""
    while True:
        time.sleep(PAGE_EVERY_S)
        try:
            page_look(_pages)
        except Exception as exc:  # noqa: BLE001 - a dead watch rings nobody, and says nothing
            DECK.event("deck-api", f"page look failed: {type(exc).__name__}", "warn")


def relay_owner_chat(body, name="conversation"):
    if not DOUGLAS_AGENT_TOKEN:
        return 503, {"ok":False,"text":"Douglas is unavailable."}
    key = hmac.digest(DECK_TOKEN.encode(), b"douglas-owner-memory-v1", "sha256").hex()
    url = f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/{name}?token={DOUGLAS_AGENT_TOKEN}"
    result = _ws_json(url, body, timeout=150, most=10_000_000 if name=="conversation" else 20_000_000 if name=="gallery" else 256_000,
                      headers={"X-Memory-Owner":key})
    if not isinstance(result,dict):
        return 502, {"ok":False,"text":"Douglas did not answer. Check before retrying a change."}
    return 200,result


SAVE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\.md")

# The PhotoLab gallery (douglas-gallery on Douglas): the pictures he made,
# kept. The owner's, like his conversation, and asked for the same way: what
# may be asked is this list, and handing a picture in is not on it.
GALLERY_OPS = ("list", "get", "update", "collect", "collection_new", "collection_rename", "collection_delete",
               "delete", "restore", "purge", "stats")
GALLERY_ART = re.compile(r"g-[0-9a-f]{16}")


def gallery_image(ident, size):
    """One artwork's picture from the gallery: (status, bytes or a dict
    saying why not, its type, a file name for it). A vector artwork also
    has its SVG source ("svg") and a PNG drawn from it 3840 wide ("4k");
    any other size asked for is the full picture."""
    if not isinstance(ident, str) or not GALLERY_ART.fullmatch(ident):
        return 400, {"ok": False, "text": "That is not an artwork."}, "", ""
    size = size if size in ("thumb", "svg", "4k") else "full"
    code, got = relay_owner_chat({"op": "image", "id": ident, "size": size}, "gallery")
    if code != 200 or not got.get("ok"):
        return (code if code != 200 else 404), {"ok": False, "text": str(got.get("text") or "No picture.")[:200]}, "", ""
    kind = got.get("kind")
    try:
        data = base64.b64decode(str(got.get("picture") or ""), validate=True)
    except ValueError:
        data = b""
    if size == "svg":
        # The source is text he wrote: it must say it is SVG and read as
        # UTF-8 with an <svg in it, or it is not passed on as one.
        try:
            ok = kind == "image/svg+xml" and "<svg" in data.decode("utf-8")
        except UnicodeDecodeError:
            ok = False
    else:
        ok = (kind == "image/jpeg" and data[:3] == b"\xff\xd8\xff") or (kind == "image/png" and data[:8] == b"\x89PNG\r\n\x1a\n")
    if not ok:
        return 502, {"ok": False, "text": "What Douglas sent back is not a picture."}, "", ""
    if size == "svg":
        return 200, data, kind, f"photolab-{ident}.svg"
    return 200, data, kind, f"photolab-{ident}{'-4k' if size == '4k' else ''}.{'png' if kind == 'image/png' else 'jpg'}"


def save_to_workstation(name, text):
    """A file for the owner, into the Downloads folder of whichever system
    the workstation is running, through that system's boot agent (POST
    /save, the file base64 in the body). Returns (ok, where it went or why
    it did not)."""
    os_now = DECK.state["workstation"]["os"]
    if os_now == "windows":
        token, base = AGENT_TOKEN, f"http://{WS_LAN}:{AGENT_PORT}"
    elif os_now == "linux":
        token, base = LINUX_AGENT_TOKEN, f"http://{linux_host()}:{LINUX_AGENT_PORT}"
    else:
        return False, f"The workstation is {os_now}, so there is no Downloads folder to send it to."
    if not token:
        return False, f"No token for the {os_now} agent in /etc/flightsim/boot.env."
    if not isinstance(name, str) or not SAVE_NAME.fullmatch(name):
        name = time.strftime("douglas-papers-%Y-%m-%d.md")
    req = urllib.request.Request(f"{base}/save?{urlencode({'token': token, 'name': name})}",
                                 data=base64.b64encode(text.encode("utf-8")), method="POST",
                                 headers={"Content-Type": "text/plain"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return True, r.read(2000).decode("utf-8", "replace").strip()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False, f"The {os_now} boot agent is older than this: rerun its setup to give it /save."
        return False, f"The {os_now} boot agent refused it ({e.code})."
    except OSError:
        return False, f"The {os_now} boot agent did not answer."


def papers_save():
    """The Douglas Papers' transcript, from Douglas into the workstation's Downloads."""
    code, result = relay_owner_chat({"op": "papers_export"})
    if code != 200 or not result.get("ok") or not isinstance(result.get("markdown"), str):
        return code if code != 200 else 502, {"ok": False, "text": result.get("text") or "Douglas did not answer."}
    ok, where = save_to_workstation(result.get("filename"), result["markdown"])
    if ok:
        DECK.event("deck", "the Douglas Papers were saved to the workstation's Downloads")
        return 200, {"ok": True, "path": where, "text": "Saved to " + where}
    return 200, {"ok": False, "text": where}


PANEL_DEVICE = Path("/var/lib/flightdeck/owner-panel")
PANEL_GRANT = RUN_DIR / "panel-enrollment"
PANEL_COOKIE = "douglas_panel"
panel_lock = threading.Lock()
PANEL_SESSION = "douglas_panel_session"
panel_session_digest = ""  # A service restart locks the screen and preserves its enrollment.


def panel_cookie(name, value, age=None):
    cookie = f"{name}={value}; Path=/api/douglas/; HttpOnly; SameSite=Strict"
    return cookie if age is None else cookie + f"; Max-Age={age}"


def panel_pin_hash(pin, salt):
    # The server-side key also changes if the owner rotates the deck token.
    material = hmac.digest(DECK_TOKEN.encode(), ("panel-pin:" + pin).encode(), "sha256")
    return hashlib.scrypt(material, salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()



def panel_digest(value):
    return hmac.digest(DECK_TOKEN.encode(), ("panel-device-v1:" + value).encode(), "sha256").hex()


def write_private(path, value):
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            f.write(value)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def panel_matches(path, secret):
    if not DECK_TOKEN or not re.fullmatch(r"[A-Za-z0-9_-]{43}", secret):
        return False
    try:
        return hmac.compare_digest(path.read_bytes(), panel_digest(secret).encode())
    except OSError:
        return False


def prepare_panel_enrollment():
    """Run as the kiosk service account. Only the local browser receives this single-use grant."""
    if not DECK_TOKEN:
        raise SystemExit("Deck credential unavailable.")
    destination = Path(os.environ["XDG_RUNTIME_DIR"]) / "flightdeck-enroll.html"
    grant = secrets.token_urlsafe(32)
    write_private(PANEL_GRANT, panel_digest(grant))
    write_private(destination, '<meta name="referrer" content="no-referrer"><form method="post" '
                  f'action="http://127.0.0.1:{LISTEN_PORT}/api/douglas/panel-device">'
                  f'<input type="hidden" name="grant" value="{grant}"></form>'
                  '<script>document.forms[0].submit()</script>')
    print(destination)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "deck-api/0.1"

    def log_message(self, fmt, *args):  # noqa: A003 - quieter journal
        pass

    def handle(self):
        # A phone that goes to sleep resets the connections it was keeping
        # open between requests. That is how a visit ends, not an error, and
        # a traceback for each one buries the journal lines that matter.
        try:
            super().handle()
        except (ConnectionResetError, BrokenPipeError):
            pass

    # -- helpers ------------------------------------------------------------

    def _proxied(self) -> str:
        """Who a local proxy says this request is really from, or "". The
        phone page is put on HTTPS by `tailscale serve`, which forwards to
        this port: every one of those requests arrives from 127.0.0.1, and
        says in its headers whose it is."""
        for h in ("X-Forwarded-For", "Tailscale-User-Login", "X-Real-IP", "Forwarded"):
            v = self.headers.get(h)
            if v:
                return v.split(",")[0].strip()[:60] or "a proxy"
        return ""

    def _client(self) -> str:
        return self._proxied() or self.client_address[0]

    def _token(self, query: dict) -> str:
        """The token this request carries: ?token= where the address has
        one, as a page in a browser sends it, and otherwise the one in an
        "Authorization: Bearer" header, which is how an app sends it and
        which no address bar, history or proxy log gets to keep."""
        given = (query.get("token") or [""])[0]
        if given:
            return given
        scheme, _, value = (self.headers.get("Authorization") or "").partition(" ")
        return value.strip() if scheme.lower() == "bearer" else ""

    def _authorised(self, query: dict) -> bool:
        # The panel on this Pi needs no token: it is the only thing that
        # reaches this port from loopback of its own accord. A request a
        # proxy passed on is somebody else's, and needs one like any other.
        if self.client_address[0] in ("127.0.0.1", "::1") and not self._proxied():
            return True
        if not DECK_TOKEN:
            return False
        return hmac.compare_digest(self._token(query).encode(), DECK_TOKEN.encode())

    def _local_panel(self):
        return (self.client_address[0] == "127.0.0.1" and not self._proxied()
                and self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"
                and not any(self.headers.get(h) for h in ("X-Forwarded-Host", "X-Forwarded-Proto", "Via")))

    def _panel_origin(self):
        origin = self.headers.get("Origin")
        return (self._local_panel() and self.headers.get("Sec-Fetch-Site") in (None, "same-origin")
                and (origin == "http://" + self.headers["Host"] or (not origin and self.command == "GET")))

    def _cookie(self, key):
        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == key and re.fullmatch(r"[A-Za-z0-9_-]{43}", value):
                return value
        return ""

    def _panel_state(self):
        secret = self._cookie(PANEL_COOKIE)
        if not self._panel_origin() or not secret or not DECK_TOKEN:
            return None
        try:
            raw = PANEL_DEVICE.read_text()
            state = {"device":raw} if re.fullmatch(r"[a-f0-9]{64}",raw) else json.loads(raw)
            if isinstance(state,dict) and hmac.compare_digest(state["device"],panel_digest(secret)):
                return state
        except (OSError,ValueError,KeyError,TypeError):
            pass
        return None

    def _paired_panel(self):
        session = self._cookie(PANEL_SESSION)
        return bool(session and panel_session_digest and self._panel_state()
                    and hmac.compare_digest(panel_session_digest,panel_digest(session)))

    def _panel_pin(self, state, op):
        global panel_session_digest
        pin = op.get("pin")
        if not isinstance(pin,str) or not re.fullmatch(r"[0-9]{6}",pin):
            return self._json(400,{"ok":False,"text":"Enter six digits."})
        now = time.time()
        if state.get("retry_at",0) > now:
            return self._json(429,{"ok":False,"text":"Too many attempts. Try again in five minutes."})
        if op["op"] == "set_pin":
            if "hash" in state:
                return self._json(409,{"ok":False,"text":"This panel already has a PIN."})
            state["salt"]=secrets.token_hex(16)
            state["hash"]=panel_pin_hash(pin,state["salt"])
        elif "hash" not in state:
            return self._json(409,{"ok":False,"text":"Choose a PIN on this panel first."})
        elif not hmac.compare_digest(state["hash"],panel_pin_hash(pin,state["salt"])):
            failures = state.get("failures",0)+1
            state.update(failures=failures%5, retry_at=now+300 if failures>=5 else 0)
            write_private(PANEL_DEVICE,json.dumps(state))
            return self._json(429 if failures>=5 else 403,{"ok":False,"text":
                "Too many attempts. Try again in five minutes." if failures>=5 else "Incorrect PIN."})
        state.update(failures=0,retry_at=0)
        write_private(PANEL_DEVICE,json.dumps(state))
        session=secrets.token_urlsafe(32)
        panel_session_digest=panel_digest(session)
        return self._send(200,b'{"ok":true}',"application/json",{"Set-Cookie":panel_cookie(PANEL_SESSION,session)})

    def _owner_bearer(self):
        auth = self.headers.get("Authorization", "")
        return bool(DECK_TOKEN) and hmac.compare_digest(auth.encode(), ("Bearer " + DECK_TOKEN).encode())

    def _owner_completion(self):
        if not self._owner_bearer():
            self._drop_body()
            return self._json(401, {"error":{"message":"An individual owner credential is required."}})
        try:
            n = int(self.headers.get("Content-Length","0"))
        except ValueError:
            n = -1
        if not 0 < n <= 512000:
            self.close_connection = True
            return self._json(413, {"error":{"message":"Conversation request too large."}})
        body = self._body() or {}
        messages = body.get("messages")
        last = messages[-1] if isinstance(messages,list) and messages else None
        if not isinstance(last,dict) or last.get("role") != "user" or not isinstance(last.get("content"),str) or body.get("tools"):
            return self._json(400, {"error":{"message":"Send a user text turn. Douglas supplies the tools for this endpoint."}})
        rid = self.headers.get("Idempotency-Key") or secrets.token_hex(16)
        code,r = relay_owner_chat({"op":"turn","via":"webui","request_id":rid,"text":last["content"]})
        if not r.get("ok"):
            return self._json(code if code!=200 else 409,{"error":{"message":r.get("text","Could not answer.")}})
        # An OpenAI-compatible client can persist its own transcript independently.
        # Protected career content stays on the in-memory surface for this same thread.
        answer=("I’ve put the private reply in this conversation on your authenticated Flight Deck or phone."
                if r.get("ephemeral") else r.get("text",""))
        if r.get("approval"):
            answer+="\nConfirm the proposed change on your phone or Flight Deck."
        meta={"id":"chatcmpl-"+rid,"model":"douglas","created":int(time.time())}
        if body.get("stream") is True:
            payload=dict(meta,object="chat.completion.chunk",choices=[
                {"index":0,"delta":{"role":"assistant","content":answer},"finish_reason":None}])
            stop=dict(meta,object="chat.completion.chunk",choices=[{"index":0,"delta":{},"finish_reason":"stop"}])
            events="".join("data: "+json.dumps(o)+"\n\n" for o in (payload,stop))+"data: [DONE]\n\n"
            return self._send(200,events.encode(),"text/event-stream")
        return self._json(200,dict(meta,object="chat.completion",choices=[
            {"index":0,"message":{"role":"assistant","content":answer},"finish_reason":"stop"}]))

    def _panel_device(self):
        global panel_session_digest
        if not self._local_panel():
            self._drop_body()
            return self._json(403, {"ok":False})
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = -1
        if not 0 < size <= 512:
            self.close_connection = True
            return self._json(400, {"ok":False})
        form = self.headers.get_content_type() == "application/x-www-form-urlencoded"
        raw = self.rfile.read(size)
        with panel_lock:
            if form:
                grant = parse_qs(raw.decode("ascii", "replace")).get("grant", [""])[0]
                if (self.headers.get("Origin") != "null" or not panel_matches(PANEL_GRANT, grant)
                        or not 0 <= time.time() - PANEL_GRANT.stat().st_mtime <= 120):
                    return self._json(403, {"ok":False})
                PANEL_GRANT.unlink()
            else:
                if not self._panel_origin():
                    return self._json(403, {"ok":False})
                try:
                    op = json.loads(raw)
                except ValueError:
                    op = {}
                state = self._panel_state()
                if state and isinstance(op,dict) and op.get("op") in ("unlock","set_pin"):
                    return self._panel_pin(state,op)
                if op == {"op":"lock"} and (state or self._owner_bearer()):
                    panel_session_digest=""
                    return self._send(200,b'{"ok":true}',"application/json",
                                      {"Set-Cookie":panel_cookie(PANEL_SESSION,"",0)})
                if op != {"op":"trust"} or not self._owner_bearer():
                    return self._json(403, {"ok":False})
            secret = secrets.token_urlsafe(32)
            panel_session_digest=""
            write_private(PANEL_DEVICE,json.dumps({"device":panel_digest(secret)}))
            headers = {"Set-Cookie": panel_cookie(PANEL_COOKIE,secret,34560000)}
            if form:
                headers["Location"] = "/"
            return self._send(303 if form else 200, b'{"ok":true}', "application/json", headers)

    def _may_read(self, query: dict) -> bool:
        """For the one route that is a reading and nothing else: whoever may
        use the deck, and whoever holds the read token. That token is looked
        at here and nowhere else, so no other route can open to it."""
        if self._authorised(query):
            return True
        given = self._token(query)
        return bool(DECK_READ_TOKEN) and hmac.compare_digest(given.encode(), DECK_READ_TOKEN.encode())

    def _may_see(self, query: dict) -> bool:
        """Douglas's camera token, looked at here and nowhere else."""
        given = self._token(query)
        return bool(DECK_CAMERA_TOKEN) and hmac.compare_digest(given.encode(), DECK_CAMERA_TOKEN.encode())

    def _may_ask_walle(self, query: dict) -> bool:
        """Douglas's WALL-E token, looked at here and nowhere else. Nothing
        else opens his route: not the deck's token, not loopback."""
        given = self._token(query)
        return bool(DECK_WALLE_TOKEN) and hmac.compare_digest(given.encode(), DECK_WALLE_TOKEN.encode())

    def _screen(self, query: dict) -> str:
        """Which of the owner's screens a request came from, for WALL-E's
        journal, told the way this file already tells them apart: the panel
        is loopback that no proxy passed on; the phone page carries the
        token in its address (?token=); the iPhone app sends it only in an
        Authorization header. Never taken from the body."""
        if self.client_address[0] in ("127.0.0.1", "::1") and not self._proxied():
            return "panel"
        if (query.get("token") or [""])[0]:
            return "phone"
        if self._token(query):
            return "app"
        return "remote"

    def _walle_mcp(self, query: dict) -> None:
        """POST /api/walle/mcp: Douglas's five WALL-E tools, always as the
        role douglas, on DECK_WALLE_TOKEN alone."""
        # No browser has any business here: a request a page made (it says
        # where from) is refused, so a page cannot be turned against it.
        if not self._may_ask_walle(query) or self.headers.get("Origin"):
            self._drop_body()
            return self._json(403, {"error": "forbidden"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not 0 < n <= WALLE_MCP_MAX:
            self.close_connection = True
            return self._json(413, {"jsonrpc": "2.0", "id": None,
                                    "error": {"code": -32600, "message": "request too large"}})
        try:
            raw = self.rfile.read(n)
        except OSError:
            self.close_connection = True
            return None
        try:
            req = json.loads(raw) if len(raw) == n else None
            bad = req is None
        except ValueError:
            bad = True
        if bad:
            return self._json(400, {"jsonrpc": "2.0", "id": None,
                                    "error": {"code": -32700, "message": "not JSON"}})
        code, out, what = walle_mcp(req)
        self._note(f"walle mcp {what}")
        if out is None:
            return self._send(202, b"", "application/json")
        return self._json(code, out)

    def _picture(self, role: str, body: dict) -> None:
        """A picture from dougring, passed through with what it says of it."""
        cam = str(body.get("camera") or "")[:200]
        t0 = time.time()
        code, headers, payload = dougring_call("POST", "/image", role,
                                               {"camera": cam, "fresh": body.get("fresh", True) is not False},
                                               timeout=150)
        self._note(f"camera picture for {role}: HTTP {code}, {len(payload) // 1024} KB in {time.time() - t0:.1f} s")
        if code != 200 or not headers.get("content-type", "").startswith("image/"):
            try:
                out = json.loads(payload or b"{}")
            except ValueError:
                out = {}
            return self._json(code if code != 200 else 502, out if isinstance(out, dict) else {})
        try:
            self.send_response(200)
            self.send_header("Content-Type", headers["content-type"])
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Observation", headers.get("x-observation", "{}"))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def _send(self, code: int, body: bytes, ctype: str, more: dict | None = None) -> None:
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (more or {}).items():
                self.send_header(k, v)
            if self.close_connection:
                self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # The other end left before the answer: a phone that went to
            # sleep, a tab that closed. Nobody is there to tell, and a
            # twenty-line traceback in the journal for each one buries the
            # lines that matter.
            self.close_connection = True

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj).encode(), "application/json")

    def _pass_on(self, r, cache: str = "no-store") -> int:
        """An upstream answer handed on as it comes, never held here whole.
        Returns how many bytes went. The connection ends with it."""
        self._passing = True                           # from here on there is no other answer to give
        self.send_response(r.status)
        for h in ("Content-Type", "Content-Length"):
            if r.headers.get(h):
                self.send_header(h, r.headers[h])
        self.send_header("Cache-Control", cache)
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        self.connection.settimeout(20)               # a screen that has stopped taking it is let go of
        sent = 0
        while True:
            block = r.read1(65536)                     # whatever has come, at once
            if not block:
                return sent
            self.wfile.write(block)
            self.wfile.flush()
            sent += len(block)

    def _drop_body(self, most: int = 2_000_000) -> None:
        """Read and discard a request body nobody is going to use."""
        try:
            left = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            left = -1
        if not 0 <= left <= most:
            self.close_connection = True
            return
        try:
            while left > 0:
                chunk = self.rfile.read(min(left, 65536))
                if not chunk:
                    break
                left -= len(chunk)
        except OSError:
            pass
        if left:
            self.close_connection = True

    def _note(self, what: str) -> None:
        """One journal line about a request: who, which route, what happened.
        Never the query (it carries the token) and never what was said."""
        print(f"http: {urlparse(self.path).path} from {self._client()}: "
              f"{' '.join(what.split())[:200]}", file=sys.stderr, flush=True)

    def _body(self) -> dict | None:
        """The request's JSON body: {} when there is none or it is not a JSON
        object, None when it did not arrive whole.

        A phone on a poor link can lose the connection part-way through a
        photo. Half a request is not a request: it is never acted on, and the
        journal says so, because otherwise it only looks empty and there is
        nothing to show for it."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n)
        except OSError as e:
            self._note(f"body did not arrive ({type(e).__name__})")
            return None
        except ValueError:
            return {}
        if len(raw) < n:
            self._note(f"body cut short, {len(raw)} of {n} bytes")
            return None
        try:
            got = json.loads(raw or b"{}")
        except ValueError:
            return {}
        return got if isinstance(got, dict) else {}

    # -- routes -------------------------------------------------------------

    def do_GET(self):  # noqa: N802
        url = urlparse(self.path)
        query = parse_qs(url.query)
        path = url.path

        if path == "/api/douglas/v1/models":
            if not self._owner_bearer():
                return self._json(401, {"error":{"message":"An individual owner credential is required."}})
            return self._json(200, {"object":"list","data":[{"id":"douglas","object":"model","owned_by":"douglas"}]})
        if path == "/api/douglas/panel-device":
            if not self._panel_origin() and not self._owner_bearer():
                return self._json(403,{"ok":False,"eligible":False,"trusted":False})
            state = self._panel_state()
            return self._json(200, {"ok":True, "eligible":self._panel_origin(), "paired":bool(state),
                                    "pin_set":bool(state and state.get("hash")), "trusted":self._paired_panel()})

        if path == "/api/state":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            return self._json(200, DECK.snapshot())

        if path == "/api/douglas/external-events":
            if not (self._paired_panel() or self._owner_bearer()):
                return self._json(403, {"ok":False})
            return self._external_stream()
        if path == "/api/events":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            return self._sse()
        if path == "/api/panel":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            return self._json(200, {"streams": panel_streams()})

        # Deliberately outside the SSE state. The SIM surface polls this several
        # times a second while it is on screen, and gear travel takes about five
        # seconds end to end — far too fast for the 2-5 s state poll to catch.
        # Routing it through DECK.mutate instead would bump the version, wake
        # every SSE client and rewrite state.json to the SD card at the same
        # rate, which is not a trade worth making for one surface.
        if path == "/api/sim":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            return self._json(200, sim_state())

        if path == "/api/audio":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            return self._json(200, audio_spectrum())

        if path == "/api/monitor":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            got = _monitor_url("GET")
            return self._json(200, {"available": bool(got),
                                    "default_inputs": MON_DEFAULT_INPUTS,
                                    "reason": None if got else
                                    "no agent answering on the booted OS",
                                    **(got or {})})

        if path == "/api/nav/geocode":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            return self._json(200, {"results": geocode((query.get("q") or [""])[0])})

        if path == "/api/nav/plans":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            plans = _load_plans()
            return self._json(200, {"plans": [
                {"name": n, "count": len(w)} for n, w in sorted(plans.items())
            ]})

        # Fast-poll family, like /api/sim and /api/media: read only while the
        # DOUGLAS surface is showing, and kept off the SSE state.
        if path == "/api/douglas":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            return self._json(200, douglas_status())

        # The reply to a turn the phone recorded, for the phone to play.
        if path == "/api/push":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            # Which phone is asking comes in a header: a device token is
            # no more for an address than the deck's own.
            return self._json(200, push_view(self.headers.get("X-Push-Device") or ""))

        if path == "/api/douglas/speech":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            code, out = douglas_speech((query.get("id") or [""])[0])
            if isinstance(out, bytes):
                return self._send(200, out, "audio/wav")
            return self._json(code, out)

        # Douglas's face. Every one of these is optional: a workstation that
        # is off, busy or not set up is an answer, and the voice goes on.
        if path == "/api/avatar":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            return self._json(200, avatar_status())

        if path == "/api/avatar/state":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            return self._json(200, avatar_state())

        if path in ("/api/avatar/portrait", "/api/avatar/loop", "/api/avatar/house"):
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            if path.endswith("portrait") and AVATAR_IDENTITY != "legacy":
                try:
                    return self._send(200, ROBOT_PORTRAIT.read_bytes(), "image/jpeg")
                except OSError:
                    return self._json(503, {"ok": False, "message": "canonical portrait missing"})
            if robot_static() or not avatar_addresses():
                return self._json(404, {"ok": False, "message": "animation unavailable"})
            if path.endswith("loop"):
                state = (query.get("state") or [""])[0]
                if state not in ("idle", "listening", "thinking", "approval", "error", "sleeping", "completed"):
                    return self._json(400, {"ok": False, "message": "invalid avatar state"})
                upstream, cache = f"/loop?state={state}", "private, max-age=3600"
            elif path.endswith("portrait"):
                upstream, cache = "/portrait", "private, max-age=3600"
            else:
                upstream, cache = "/house/watch", "no-store"
            self._passing = False
            try:
                with avatar_open("GET", upstream, timeout=8) as r:
                    if r.status == 204:                # nothing is being said in the house
                        return self._send(204, b"", "application/octet-stream")
                    self._pass_on(r, cache)
                return None
            except urllib.error.HTTPError as e:
                return self._json(e.code, {"ok": False, "message": "the avatar has none"})
            except (urllib.error.URLError, OSError):
                if self._passing:                    # it was being sent, and one end went away
                    self.close_connection = True
                    return None
                return self._json(502, {"ok": False, "message": "the avatar did not answer"})

        if path == "/api/fleet":
            if not self._may_read(query):
                return self._json(403, {"error": "forbidden"})
            return self._json(200, fleet())

        if path == "/api/eyes/cameras":
            if not self._may_see(query):
                return self._json(403, {"error": "forbidden"})
            code, out = dougring_json("GET", "/cameras", "douglas")
            return self._json(code, out)

        if path == "/api/cameras":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            return self._json(200, cameras_view())

        # Douglas's WALL-E route answers POST only: no stream, no session.
        if path == "/api/walle/mcp":
            if not self._may_ask_walle(query):
                return self._json(403, {"error": "forbidden"})
            return self._send(405, b'{"error": "POST only"}', "application/json", {"Allow": "POST"})

        if path in ("/api/walle", "/api/walle/journal"):
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            code, out = walle_view() if path == "/api/walle" else walle_ask("GET", "/journal", "owner")
            return self._json(code, out)

        if path == "/api/beacon":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            return self._json(200, beacon_view())

        # What he remembers and what he did, for the owner to read.
        if path == "/api/douglas/memory":
            if not self._paired_panel() and (not DECK_TOKEN or not hmac.compare_digest(self._token(query).encode(), DECK_TOKEN.encode())):
                return self._json(403, {"error": "forbidden"})
            fields = {k: v[0] for k, v in query.items()}
            code, out = douglas_memory(fields.get("op"), fields, change=False)
            return self._json(code, out)

        # Retro Lab: the archive, the drives, the jobs, for the owner to read.
        if path == "/api/douglas/retro":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            fields = {k: v[0] for k, v in query.items()}
            code, out = douglas_retro(fields.get("op"), fields, change=False)
            return self._json(code, out)

        # The workstation's card and the work sent to it, for the owner to read.
        if path == "/api/douglas/compute":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            fields = {k: v[0] for k, v in query.items()}
            code, out = douglas_compute(fields.get("op"), fields, change=False)
            return self._json(code, out)

        # Meetings: which are kept, what was said in one, and what is
        # proposed from it, for the owner to read.
        if path == "/api/douglas/secretary":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            fields = {k: v[0] for k, v in query.items()}
            code, out = douglas_secretary(fields.get("op"), fields, change=False)
            return self._json(code, out)

        # A meeting as a PDF, to save: asked for by the owner, on the owner's
        # screen. That one was made is noted; which meeting is not.
        if path == "/api/douglas/secretary/pdf":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            code, out, name = douglas_meeting_pdf((query.get("id") or [""])[0], (query.get("what") or [""])[0])
            self._note("secretary export" + ("" if isinstance(out, bytes) else " refused"))
            if isinstance(out, bytes):
                return self._send(200, out, "application/pdf", {"Content-Disposition": f'attachment; filename="{name}"'})
            return self._json(code, out)

        # A running machine's screen or sound, passed on as it comes, for as
        # long as it runs and this screen is there to take it.
        if path in ("/api/douglas/retro/screen", "/api/douglas/retro/sound"):
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            ident = (query.get("id") or [""])[0]
            if not re.fullmatch(r"[0-9a-f]{1,12}", ident):
                return self._json(400, {"ok": False, "text": "That is not a machine."})
            if not DOUGLAS_AGENT_TOKEN:
                return self._json(502, {"ok": False, "text": "DOUGLAS_AGENT_TOKEN unset in boot.env"})
            what = path.rsplit("/", 1)[1]
            try:
                with urllib.request.urlopen(f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/retro/{what}?token={DOUGLAS_AGENT_TOKEN}"
                                            f"&id={ident}" + "".join(f"&{k}=1" for k in ("wav", "one") if (query.get(k) or [""])[0] == "1"),
                                            timeout=30) as r:
                    self.send_response(200)
                    for h in ("Content-Type", "Content-Length", "X-Sound-Rate"):
                        if r.headers.get(h):
                            self.send_header(h, r.headers[h])
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.close_connection = True
                    self.connection.settimeout(20)           # a screen that has stopped taking it is let go of
                    if (query.get("one") or [""])[0] != "1":     # a line for watching, not for each picture of it
                        self._note(f"retro {what} of a machine watched")
                    while True:
                        block = r.read1(65536)                 # whatever has come, at once: a picture waits for nothing
                        if not block:
                            break
                        self.wfile.write(block)
                        self.wfile.flush()
                return None
            except urllib.error.HTTPError as e:
                try:
                    return self._json(e.code, json.loads(e.read(65536)))
                except ValueError:
                    return self._json(502, {"ok": False, "text": "douglas-agent did not hand it over"})
            except (urllib.error.URLError, OSError):
                self.close_connection = True
                return None

        # A recovered file, its PDF, an image or a zip of several, passed on
        # as it comes: never held here whole. The owner's token only.
        if path == "/api/douglas/retro/file":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            what, ident = (query.get("what") or [""])[0], (query.get("id") or [""])[0]
            if what not in ("file", "pdf", "preview", "media", "master", "bundle", "save") or not re.fullmatch(r"[0-9a-f]{1,12}", ident):
                return self._json(400, {"ok": False, "text": "That is not something Retro Lab hands over."})
            if not DOUGLAS_AGENT_TOKEN:
                return self._json(502, {"ok": False, "text": "DOUGLAS_AGENT_TOKEN unset in boot.env"})
            try:
                with urllib.request.urlopen(f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/retro/file?token={DOUGLAS_AGENT_TOKEN}"
                                            f"&what={what}&id={ident}", timeout=30) as r:
                    self.send_response(200)
                    for h in ("Content-Type", "Content-Length", "Content-Disposition"):
                        if r.headers.get(h):
                            self.send_header(h, r.headers[h])
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    while True:
                        block = r.read(65536)
                        if not block:
                            break
                        self.wfile.write(block)
                # Which kind of thing and which number: never its name.
                self._note(f"retro {what} {ident} handed over")
                return None
            except urllib.error.HTTPError as e:
                try:
                    return self._json(e.code, json.loads(e.read(65536)))
                except ValueError:
                    return self._json(502, {"ok": False, "text": "douglas-agent did not hand it over"})
            except (urllib.error.URLError, OSError):
                self.close_connection = True
                return None

        # Older lines of his conversation, for a screen scrolled up. The
        # owner's token, never the read token: his words are not fleet state.
        if path == "/api/douglas/transcript":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            code, out = douglas_transcript((query.get("before") or [""])[0],
                                           (query.get("limit") or [""])[0], (query.get("chat") or [""])[0])
            return self._json(code, out)

        # A picture from the gallery: the owner's, by the owner's credential
        # in a header (or the paired panel), never a token in the address.
        if path == "/api/douglas/gallery/image":
            if not self._owner_bearer() and not self._paired_panel():
                return self._json(403, {"ok": False, "text": "Owner credential required."})
            code, out, kind, name = gallery_image((query.get("id") or [""])[0], (query.get("size") or ["full"])[0])
            if not isinstance(out, bytes):
                return self._json(code, out)
            more = {"X-Content-Type-Options": "nosniff"}
            if (query.get("download") or [""])[0] == "1" or kind == "image/svg+xml":
                more["Content-Disposition"] = f'attachment; filename="{name}"'
            if kind == "image/svg+xml":
                # An SVG can carry script. From this origin it is only ever
                # saved, never shown as a page: an attachment, asked for or
                # not, and sandboxed with nothing allowed if a browser opens
                # it anyway.
                more["Content-Security-Policy"] = "sandbox; default-src 'none'"
            return self._send(200, out, kind, more)

        # A picture he drew, for the line of his it came with.
        if path == "/api/douglas/picture":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            code, out, kind = douglas_picture((query.get("id") or [""])[0])
            if isinstance(out, bytes):
                return self._send(200, out, kind)
            return self._json(code, out)

        # Media and squadrons ride the same fast-poll pattern as /api/sim and
        # stay off the SSE state for the same reasons.
        if path == "/api/media":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            return self._json(200, media_state(DECK.state["workstation"]["os"]))

        if path == "/api/usage":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            return self._json(200, plan_usage(DECK.state["workstation"]["os"]))

        if path == "/api/media/art":
            if not self._authorised(query):
                return self._json(403, {"error": "forbidden"})
            art = media_art(DECK.state["workstation"]["os"])
            if art is None:
                return self._json(404, {"error": "no art"})
            return self._send(200, art, "image/jpeg")


        if path.startswith("/api/"):
            return self._json(404, {"error": "not found"})

        return self._static(path)

    def do_POST(self):  # noqa: N802
        url = urlparse(self.path)
        query = parse_qs(url.query)

        # The greeting's phase callback authenticates itself with the
        # boot-agent token in its body — it has never held DECK_TOKEN, so it
        # cannot pass the blanket gate below and must be routed first.
        # `retry` tells a caller the failure is the kind that passes: sending
        # the same thing again is worth doing.
        cut_short = {"ok": False, "retry": True, "message": "the request did not arrive whole"}
        if url.path == "/api/douglas/mcp":
            if not self._owner_bearer() or self.headers.get("Origin"):
                self._drop_body()
                return self._json(403,{"error":"Individual owner credential required."})
            try:
                length=int(self.headers.get("Content-Length","0"))
            except ValueError:length=0
            if not 0<length<=32768:
                self.close_connection=True
                return self._json(413,{"error":"Invalid request size."})
            code,result=relay_owner_chat({"op":"knowledge_rpc","request":self._body()})
            if code==200 and "reply" in result:
                return self._json(200,result["reply"]) if result["reply"] is not None else self._send(202,b"","text/plain")
            return self._json(code if code!=200 else 503,{"error":"Knowledge service unavailable."})
        if url.path == "/api/douglas/v1/chat/completions":
            return self._owner_completion()
        if url.path == "/api/douglas/panel-device":
            return self._panel_device()
        if url.path == "/api/douglas/gallery":
            if not self._owner_bearer() and not self._paired_panel():
                self._drop_body()
                return self._json(403, {"ok": False, "text": "Owner credential required."})
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if not 0 < length <= 16384:
                self.close_connection = True
                return self._json(413, {"ok": False, "text": "Gallery request too large."})
            body = self._body() or {}
            if not isinstance(body, dict) or body.get("op") not in GALLERY_OPS:
                return self._json(400, {"ok": False, "text": "Unknown gallery operation."})
            panel = not self._owner_bearer()
            code, result = relay_owner_chat(body, "gallery")
            if panel and not self._paired_panel():
                return self._json(403, {"ok": False, "text": "Owner session locked."})
            return self._json(code, result)

        if url.path in ("/api/douglas/jobcontext", "/api/douglas/conversation"):
            conversation = url.path.endswith("/conversation")
            if not self._owner_bearer() and not self._paired_panel():
                self._drop_body()
                return self._json(403, {"ok": False, "text": "Owner credential required."})
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if not 0 < length <= (12*1024*1024 if conversation else 16384):
                self.close_connection = True
                return self._json(413, {"ok": False, "text": "Private request too large."})
            body = self._body() or {}
            operations = (("turn", "history", "confirm", "new", "resume", "delete", "room_turn", "panel_capture", "picture",
                           "papers_journal", "papers_journal_delete", "papers_export", "papers_save",
                           "papers_conversations", "papers_conversation") if conversation else
                          ("career_chat", "career_confirm", "career_close", "career_status"))
            if body.get("op") not in operations:
                return self._json(400, {"ok": False, "text": "Unknown private chat operation."})
            panel = not self._owner_bearer()
            if body.get("op") == "papers_save":
                code, result = papers_save()
            else:
                code, result = relay_owner_chat(body,"conversation" if conversation else "jobcontext")
            if panel and not self._paired_panel():
                return self._json(403, {"ok":False,"text":"Owner session locked."})
            return self._json(code,result)

        if url.path == "/api/douglas/member-recall":
            scheme, _, key = (self.headers.get("Authorization") or "").partition(" ")
            if scheme.lower() != "bearer" or not re.fullmatch(r"[a-zA-Z0-9_-]{43}",key):
                self._drop_body()
                return self._json(403, {"ok":False,"text":"Member credential required."})
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = -1
            if not 0 < length <= 8192:
                self.close_connection = True
                return self._json(413, {"ok":False,"text":"Question too large."})
            body = self._body() or {}
            code,out = douglas_memory("member_recall",{"member_key":key,"text":str(body.get("text") or "")[:1500]},True)
            return self._json(code if out.get("ok") else 403,out)
        if url.path == "/api/douglas/memory" and not self._paired_panel() and (not DECK_TOKEN or
                not hmac.compare_digest(self._token(query).encode(),DECK_TOKEN.encode())):
            self._drop_body()
            return self._json(403, {"error":"Owner credential required."})

        if url.path == "/api/phase":
            body = self._body()
            if body is None:
                return self._json(400, cut_short)
            code, out = greeting_phase(body)
            return self._json(code, out)

        # Douglas's camera tool holds its own token, not the deck's: routed
        # before the gate below, and to nothing but a picture.
        if url.path == "/api/eyes/image":
            if not self._may_see(query):
                self._drop_body()
                return self._json(403, {"error": "forbidden"})
            body = self._body()
            if body is None:
                return self._json(400, cut_short)
            return self._picture("douglas", body)

        # Douglas's WALL-E tools hold their own token, not the deck's: routed
        # before the gate below, and to nothing but walle's socket.
        if url.path == "/api/walle/mcp":
            return self._walle_mcp(query)

        if not self._authorised(query):
            # Refused, and its body has to go somewhere first. Left unread on
            # a connection that is kept open - and a proxy in front keeps its
            # connections, and shares them between callers - it would be
            # taken for the start of the next request. A body of ordinary
            # size is read and dropped, so the caller hears its 403; anything
            # bigger, or cut short, ends the connection instead.
            self._drop_body()
            return self._json(403, {"error": "forbidden"})

        body = self._body()
        if body is None:
            return self._json(400, cut_short)
        path = url.path

        if path == "/api/cameras/image":
            return self._picture("owner", body)
        if path == "/api/cameras":
            code, out = cameras_change(body)
            self._note(f"cameras {body.get('op')}: HTTP {code}")
            return self._json(code, out)
        if path.startswith("/api/walle/") and path[len("/api/walle/"):] in WALLE_OWNER_POSTS:
            what = path[len("/api/walle/"):]
            # These move a machine. A request let in as the panel, on loopback
            # with no token, has to be the panel's own page asking: not a page
            # from somewhere else open in a browser on this Pi (it says where
            # it is from), and not a name pointed at this machine (the panel
            # asks for 127.0.0.1 and nothing else).
            tokened = bool(DECK_TOKEN) and hmac.compare_digest(self._token(query).encode(), DECK_TOKEN.encode())
            if not tokened and not (self._local_panel()
                                    and self.headers.get("Sec-Fetch-Site") in (None, "same-origin", "none")):
                self._note(f"walle {what}: refused, not the panel's own page")
                return self._json(403, {"error": "forbidden"})
            screen = self._screen(query)
            code, out = walle_owner(what, body, screen)
            # Which request, from which screen, and how it went: never the
            # rooms or the reason, which are the account's words.
            self._note(f"walle {what} from the {screen}: HTTP {code}")
            return self._json(code, out)

        if path == "/api/beacon":
            code, out = beacon_change(body)
            self._note(f"beacon {body.get('op')}: HTTP {code}")
            return self._json(code, out)

        if path in ("/api/push/register", "/api/push/forget"):
            code, out = (push_register if path.endswith("register") else push_forget)(body)
            # That a phone was added or taken away: never its token.
            self._note(("registered" if path.endswith("register") else "forgotten")
                       + ("" if out.get("ok") else " refused"))
            return self._json(code, out)
        if path == "/api/push/test":
            got = push("Doug Mission Control", "A test from node1: this phone gets notices and approvals.",
                       "test", "test")
            self._note(f"test to {got['sent']}, {got['failed']} refused")
            return self._json(200 if got["sent"] else 502,
                              {"ok": bool(got["sent"]), "sent": got["sent"], "failed": got["failed"],
                               "message": "" if got["sent"] else got["why"]})

        if path == "/api/boot":
            intent = str(body.get("intent") or "plain")
            target = str(body.get("target")
                         or PROFILES.get(intent, {}).get("target") or "windows")
            ok, msg = fire_boot(target, intent)
            return self._json(200 if ok else 409, {"ok": ok, "message": msg})

        if path == "/api/shutdown":
            ok, msg = fire_shutdown()
            return self._json(200 if ok else 409, {"ok": ok, "message": msg})

        if path == "/api/launch":
            ok, msg = fire_launch()
            return self._json(200 if ok else 502, {"ok": ok, "message": msg})

        if path == "/api/douglas/say":
            image = body.get("image")
            began = time.monotonic()
            ok, msg = douglas_say(body.get("text"), str(body.get("via") or "deck"), image,
                                  body.get("id"))
            # Sizes and the outcome, not the words. Whether a phone's photo
            # arrived whole, and how long Douglas took to accept it, is what
            # answers "the button went grey and nothing happened".
            kb = len(image) * 3 // 4096 if isinstance(image, str) else 0
            self._note(f"{len(str(body.get('text') or ''))} chars"
                       + (f" and a {kb} KB picture" if kb else "")
                       + (" accepted" if ok and msg != "already sent"
                          else " again: Douglas already has it" if ok else f" refused ({msg})")
                       + f" in {time.monotonic() - began:.1f} s")
            # Douglas not answering is the one refusal that passes by itself.
            retry = not ok and msg == "douglas-agent did not answer"
            return self._json(200 if ok else 502, {"ok": ok, "message": msg, "retry": retry})

        if path == "/api/douglas/hear":
            audio, began = body.get("audio"), time.monotonic()
            ok, msg = douglas_hear(audio, body.get("rate"), str(body.get("via") or "phone"),
                                   body.get("id"))
            try:
                secs = len(audio) * 3 / 4 / (int(body.get("rate") or 16000) * 2)
            except (TypeError, ValueError, ZeroDivisionError):
                secs = 0.0
            self._note(f"{secs:.1f} s recorded"
                       + (" accepted" if ok and msg != "already sent"
                          else " again: Douglas already has it" if ok else f" refused ({msg})")
                       + f" in {time.monotonic() - began:.1f} s")
            retry = not ok and msg == "douglas-agent did not answer"
            return self._json(200 if ok else 502, {"ok": ok, "message": msg, "retry": retry})

        if path == "/api/douglas/memory":
            op = body.get("op")
            code, out = douglas_memory(op, body, change=True)
            # Which change, to which memory, and whether it took. Never the
            # words: what he remembers is not for the journal.
            which = body.get("id")
            known = isinstance(op, str) and op in MEMORY_CHANGES
            self._note((op if known else "not a change")
                       + (f" of {'notice' if known and op.startswith('notice') else 'memory'} {which}"
                          if isinstance(which, int) else "")
                       + ("" if out.get("ok") else " refused"))
            return self._json(code, out)

        if path == "/api/douglas/retro":
            op = body.get("op")
            code, out = douglas_retro(op, body, change=True)
            # Which thing, to which image or job, and whether it took. Never
            # a name: a drive's, a file's and a computer's are the owner's.
            # The pieces of an upload, and the keys typed on a running machine,
            # are not a line each: and what was typed is never in one.
            if op not in ("upload_piece", "keys", "pointer", "press", "station") or not out.get("ok"):
                which = body.get("id")
                known = isinstance(op, str) and op in RETRO_CHANGES
                self._note("retro " + (op if known else "not a change")
                           + (f" {which}" if known and (isinstance(which, int) or isinstance(which, str)
                                                         and re.fullmatch(r"[0-9a-f]{1,8}", which)) else "")
                           + ("" if out.get("ok") else " refused"))
            return self._json(code, out)

        if path == "/api/douglas/compute":
            op = body.get("op")
            code, out = douglas_compute(op, body, change=True)
            # Which switch and which way, or which thing was done, and
            # whether it took. A job's number is the caller's own and is
            # not written down.
            known = isinstance(op, str) and op in COMPUTE_CHANGES
            self._note("compute " + (op if known else "not a change")
                       + (f" {'on' if body.get('on') else 'off'}" if op == "card" and isinstance(body.get("on"), bool) else "")
                       + (f" {body.get('batch')}" if op == "lane" and body.get("batch") in ("open", "shut") else "")
                       + ("" if out.get("ok") else " refused"))
            return self._json(code, out)

        if path == "/api/douglas/secretary":
            op = body.get("op")
            code, out = douglas_secretary(op, body, change=True)
            # Which thing was done and whether it took. Never which meeting,
            # its title, a note or what was approved: and the pieces of a
            # recording are not a line each.
            if op != "piece" or not out.get("ok"):
                known = isinstance(op, str) and op in SECRETARY_CHANGES
                self._note("secretary " + (op if known else "not a change") + ("" if out.get("ok") else " refused"))
            return self._json(code, out)

        if path == "/api/douglas/approval":
            code, out = douglas_owner("approval", body)
            # That an answer was given and which way, or that a page was
            # said to be seen: never what it was to.
            self._note(("seen" if "ack" in body else "yes" if body.get("yes") is True
                        else "no" if body.get("yes") is False else "not an answer")
                       + ("" if out.get("ok") else " refused"))
            return self._json(code, out)

        if path == "/api/douglas/chat":
            code, out = douglas_owner("chat", body)
            # Which thing was done with a conversation: never its name.
            op = body.get("op")
            self._note((op if op in ("new", "switch", "rename", "delete") else "not a thing to do")
                       + ("" if out.get("ok") else " refused"))
            return self._json(code, out)

        if path == "/api/douglas/mute":
            code, out = douglas_owner("mute", body)
            self._note(("muted" if body.get("on") is True else "not muted" if body.get("on") is False
                        else "not a switch") + ("" if out.get("ok") else " refused"))
            return self._json(code, out)

        if path == "/api/douglas/voice-preset":
            code, out = douglas_owner("voice-preset", body)
            return self._json(code, out)

        if path == "/api/douglas/switch":
            code, out = douglas_owner("switch", body)
            tool = body.get("tool")
            self._note((f"{tool[:24]} " if isinstance(tool, str) and re.fullmatch(r"[a-z_]{1,24}", tool) else "")
                       + ("on" if body.get("on") is True else "off" if body.get("on") is False else "not a switch")
                       + ("" if out.get("ok") else " refused"))
            return self._json(code, out)

        # His face saying what a screen is about to play: the sound that
        # screen already holds goes to the workstation, and silent frames
        # come back as they are drawn. No words pass through here, only
        # sound; nothing is asked of Douglas and nothing is said again.
        if path == "/api/avatar/render":
            if robot_static() or not avatar_addresses():
                return self._json(404, {"ok": False, "message": "AVATAR_URL unset in boot.env"})
            audio, turn = body.get("audio"), str(body.get("turn") or "")
            if not isinstance(audio, str) or not audio or len(audio) > AVATAR_WAV_MAX:
                return self._json(400, {"ok": False, "message": "audio must be a WAV in base64, of two minutes at most"})
            try:
                wav = base64.b64decode(audio, validate=True)
            except (ValueError, binascii.Error):
                return self._json(400, {"ok": False, "message": "audio is not base64"})
            began, sent = time.monotonic(), 0
            self._passing = False
            try:
                with avatar_open("POST", "/render", wav, turn, "audio/wav", timeout=15) as r:
                    sent = self._pass_on(r)
                self._note(f"{len(wav) // 1024} KB of speech drawn, {sent // 1024} KB of frames "
                           f"in {time.monotonic() - began:.1f} s")
                return None
            except urllib.error.HTTPError as e:
                self._note(f"the avatar refused {len(wav) // 1024} KB of speech (HTTP {e.code})")
                return self._json(502, {"ok": False, "message": "the avatar refused it"})
            except (urllib.error.URLError, OSError) as e:
                if self._passing:                    # part-way: the screen left, or cut him off
                    self._note(f"drawing stopped part-way, {time.monotonic() - began:.1f} s in ({type(e).__name__})")
                    self.close_connection = True
                    return None
                self._note(f"face not drawn ({type(e).__name__})")
                return self._json(502, {"ok": False, "message": "the avatar did not answer"})

        if path == "/api/avatar/cancel":
            if robot_static() or not avatar_addresses():
                return self._json(404, {"ok": False})
            try:
                with avatar_open("POST", "/cancel", b"", str(body.get("turn") or ""), timeout=2) as r:
                    return self._json(200, json.loads(r.read(2000)))
            except (urllib.error.URLError, OSError, ValueError):
                return self._json(502, {"ok": False})

        if path == "/api/douglas/ptt":
            action = str(body.get("action") or "")
            ok, msg = douglas_ptt(action)
            self._note(f"{action[:12] or 'no action'}" + ("" if ok else f" refused ({msg})"))
            return self._json(200 if ok else 502, {"ok": ok, "message": msg})

        if path == "/api/sim/command":
            code, out = sim_command(body)
            return self._json(code, out)

        if path == "/api/monitor":
            payload = {"input": str(body.get("input") or "")}
            if isinstance(body.get("index"), int):
                payload["index"] = body["index"]
            got = _monitor_url("POST", payload)
            return self._json(200 if got else 502,
                              got or {"ok": False, "reason": "no agent answering"})

        if path == "/api/nav/plan":
            code, out = set_nav_plan(body)
            return self._json(code, out)

        if path == "/api/nav/plans":
            code, out = nav_plans_op(body)
            return self._json(code, out)

        if path == "/api/media/command":
            url = _media_url("/media/command", DECK.state["workstation"]["os"])
            got = _ws_json(url, {"action": str(body.get("action") or "")}) \
                if url else None
            return self._json(200 if got else 502, got or {"sent": False})


        if path == "/api/abort":
            ok, msg = fire_abort()
            return self._json(200, {"ok": ok, "message": msg})

        if path == "/api/evals/view":
            view = str(body.get("view") or "auto")
            known = {d["uid"] for d in DECK.state["evals"].get("dashboards", [])}
            if view != "auto" and view not in known:
                return self._json(400, {"ok": False,
                                        "message": f"unknown dashboard {view!r}"})

            def apply(s, _v=view):
                e = s["evals"]
                e["view"] = _v
                e["view_url"] = (e["url"] if _v == "auto"
                                 else f"{GRAFANA_URL}/d/{_v}?kiosk")

            DECK.mutate(apply)
            DECK.event("deck", f"evals view: {view}")
            return self._json(200, {"ok": True, "view": view,
                                    "url": DECK.state["evals"]["view_url"]})

        if path == "/api/surface":
            name = str(body.get("surface") or "")
            if name not in SURFACES:
                return self._json(400, {"ok": False,
                                        "message": f"surface must be one of {list(SURFACES)}"})
            # Manual always wins, and suppresses automatic switching for the
            # rest of the current episode.
            DECK.set_surface(name, manual=True)
            return self._json(200, {"ok": True, "surface": name})

        if path == "/api/hook/greeting":
            # Not wired in v0.1 — jarvis-greeting.ps1 is unmodified. The route
            # exists so the Windows side can be added later without an API
            # change, and so phases 6-7 light up the moment it is.
            phase = 7 if body.get("launched") else 6
            DECK.set_phase(phase, "greeting reported from Windows")
            return self._json(200, {"ok": True})

        return self._json(404, {"error": "not found"})

    # -- SSE ----------------------------------------------------------------

    def _external_stream(self):
        """An owner-only observer. A locked PIN revokes even an already-open subscription."""
        url = f"http://{DOUGLAS_HOST}:{DOUGLAS_AGENT_PORT}/external-events?token={DOUGLAS_AGENT_TOKEN}"
        headers = {"X-Memory-Owner":hmac.digest(DECK_TOKEN.encode(), b"douglas-owner-memory-v1", "sha256").hex()}
        cursor = self.headers.get("Last-Event-ID", "")
        self.send_response(200)
        self.send_header("Content-Type","text/event-stream")
        self.send_header("Cache-Control","no-store")
        self.send_header("Connection","close")
        self.close_connection = True
        self.end_headers()
        try:
            while self._paired_panel() or self._owner_bearer():
                result = _ws_json(url, timeout=3, most=2_000_000, headers=headers)
                if not (self._paired_panel() or self._owner_bearer()):
                    break
                for event in (result or {}).get("events",[]):
                    key = f"{event['at']:022.6f}-{event['phase']}"
                    if key <= cursor:
                        continue
                    self.wfile.write(f"id: {key}\nevent: turn\ndata: {json.dumps(event)}\n\n".encode())
                    cursor = key
                self.wfile.write(b": heartbeat\n\n")
                self.wfile.flush()
                time.sleep(1)
            self.wfile.write(b"event: locked\ndata: {}\n\n")
            self.wfile.flush()
        except (BrokenPipeError,ConnectionResetError,OSError):
            pass

    def _sse(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        # No Content-Length and no chunking: the body is close-delimited, so
        # the connection must not be advertised as reusable.
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()

        # One line per stream, not per frame: enough to answer "did the kiosk
        # come back after a restart, and did it get frames" from the journal.
        print(f"sse: open {self._client()}:{self.client_address[1]}",
              file=sys.stderr, flush=True)
        # The panel's own page, told the way _authorised tells it: loopback
        # that no proxy passed on. The phone's streams arrive from loopback
        # too (tailscale serve) and say whose they are, so they do not count.
        own = self.client_address[0] in ("127.0.0.1", "::1") and not self._proxied()
        if own:
            panel_streams(+1)
        seen = -1
        sent = 0
        try:
            while True:
                seen, snap = DECK.wait(seen, timeout=15)
                payload = json.dumps(snap)
                self.wfile.write(f"data: {payload}\n\n".encode())
                self.wfile.flush()
                sent += 1
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass  # kiosk reloaded or navigated away
        finally:
            if own:
                panel_streams(-1)
            print(f"sse: closed {self._client()}:{self.client_address[1]}"
                  f" after {sent} frame(s)", file=sys.stderr, flush=True)

    # -- static -------------------------------------------------------------

    def _static(self, path: str) -> None:
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        # The phone page: /m is a directory with its own index. Served like
        # every other static file — no token — because it holds no state;
        # every request it makes carries the token the phone was given.
        if rel in ("m", "m/"):
            rel = "m/index.html"
        target = (UI_DIR / rel).resolve()
        try:
            target.relative_to(UI_DIR.resolve())
        except ValueError:
            return self._json(403, {"error": "forbidden"})
        if not target.is_file():
            return self._json(404, {"error": "not found"})
        # A served index.html IS the self-reload mechanism observably working —
        # the one journal line that says the kiosk actually fetched a new page.
        if rel == "index.html":
            print(f"ui: served index.html to {self.client_address[0]}",
                  file=sys.stderr, flush=True)
        ctype = CONTENT_TYPES.get(target.suffix, "application/octet-stream")
        self._send(200, target.read_bytes(), ctype)


def main() -> None:
    try:
        RUN_DIR.mkdir(parents=True, exist_ok=True)
    except OSError:
        # systemd's RuntimeDirectory= normally creates this. Running by hand
        # as an ordinary user is still useful, just without the state file.
        pass

    for fn in (poller, journal_follower, push_watch, page_watch):
        threading.Thread(target=fn, daemon=True).start()

    server = ThreadingHTTPServer(("0.0.0.0", LISTEN_PORT), Handler)
    server.daemon_threads = True

    def bye(*_):
        # shutdown() blocks until serve_forever() returns, and the signal
        # handler runs in the thread that IS serve_forever() — calling it
        # here directly deadlocks until systemd's stop timeout kills us.
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)

    DECK.event("deck-api",
               f"listening on :{LISTEN_PORT} — {BUILD['file']} ({BUILD['mtime']})"
               f" ui {BUILD['ui']}")
    server.serve_forever()


if __name__ == "__main__":
    if sys.argv[1:] == ["--enroll-local-panel"]:
        prepare_panel_enrollment()
    else:
        main()
