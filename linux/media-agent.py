#!/usr/bin/env python3
"""media-agent.py — now-playing and monitor input switching under Linux, :9110.

The Linux counterpart to the sim-agent on the Windows boot: deck-api polls
whichever OS is up, and both serve the SAME normalized shapes, so the panel
neither knows nor cares which OS is playing the music or holding the video
cables. Now-playing reads MPRIS via playerctl (Spotify, browsers, VLC, anything
speaking the standard); monitor switching drives DDC/CI via ddcutil.

    GET  /             -> 200 "media-agent"     (liveness, no token)
    GET  /media?token=       -> the now-playing shape
    GET  /media/art?token=   -> jpeg/png bytes, 404 when the track has none
    POST /media/command?token=  {"action": "play_pause"|"next"|"prev"}
    GET  /monitor?token=     -> {"monitors": [...]} — drives SCREENS
    POST /monitor?token=     {"input": "hdmi1", "index": n}  (index < 0 = all)
    GET  /speak?token=       -> {"available": bool, ...} — can speech play here now
    POST /speak?token=&rate=&channels=&width=   body: raw PCM; plays it on the
                             default output and answers when it has finished
    POST /speak/stop?token=  cut the current utterance short
    GET  /usage?token=       -> how much of the ChatGPT and Claude plans is
                             used and when each comes back (numbers only)

Token: first line of /etc/dualboot/media-agent.token, owned by the desktop
user at 0600 — this runs as that user, so root-owned would not be readable.
Same guard rules as every other agent in this repo: wrong token 403, private
addresses only - RFC1918, plus the tailnet's 100.64.0.0/10, because Douglas
reaches this machine by its Tailscale name.

Installed by linux/setup.sh as a systemd USER unit
(flightsim-media-agent.service), which is forced rather than chosen: playerctl
needs the user's session bus, which a system unit cannot reach. DDC then needs
/dev/i2c-*, so setup.sh also installs ddcutil, loads i2c-dev, and puts the
desktop user in the i2c group.

Monitor cards are ordered left-to-right by desktop geometry, asked of xrandr,
then wlr-randr, then swaymsg. A compositor that answers none of them (GNOME on
Wayland has no CLI for this) leaves the order to MON_ORDER in
/etc/dualboot/media-agent.env — an operator statement about the desk. Each card
keeps its ddcutil ordinal as "index" through the sort, because POST /monitor
selects by it.

Verify after install — DDC is the half that fails silently, because every
ddcutil error path here collapses to "no monitors found":
    python3 media-agent.py --check      # playerctl parsing, now-playing
    python3 media-agent.py --monitors   # ddcutil parsing, expect "ddc": true
An empty --monitors list means ddcutil reached no bus. Group membership does
not apply to already-open sessions, so log out and back in before believing it.
"""

from __future__ import annotations

import ipaddress
import json
import math
import os
import queue
import re
import subprocess
import sys
import threading
import time
import urllib.parse
from datetime import datetime
from hashlib import md5
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = 9110
TOKEN_FILE = Path("/etc/dualboot/media-agent.token")


def token() -> str:
    try:
        return TOKEN_FILE.read_text().splitlines()[0].strip()
    except (OSError, IndexError):
        return ""


def playerctl(*args: str) -> str | None:
    try:
        out = subprocess.run(["playerctl", *args], capture_output=True,
                             text=True, timeout=3)
        return out.stdout.strip() if out.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def snapshot() -> dict:
    """The same shape the Windows agent serves — keep them in lockstep."""
    status = playerctl("status")
    if status not in ("Playing", "Paused"):
        return {"active": False}

    def meta(key: str) -> str:
        return playerctl("metadata", key) or ""

    title, artist, album = meta("title"), meta("artist"), meta("album")
    art_url = meta("mpris:artUrl")
    art_id = md5(f"{title}{artist}{album}".encode()).hexdigest()[:12]

    def secs(v: str | None, scale: float = 1.0) -> int:
        try:
            return int(float(v) * scale)
        except (TypeError, ValueError):
            return 0

    return {
        "active": True,
        "playing": status == "Playing",
        "title": title, "artist": artist, "album": album,
        "app": playerctl("--list-all") or "",
        "position_s": secs(playerctl("position")),
        # mpris:length is microseconds
        "duration_s": secs(meta("mpris:length"), 1e-6),
        "art_id": art_id,
        "art_url": art_url,   # consumed by /media/art, not by clients
        "can": {"play_pause": True, "next": True, "prev": True},
    }


def art_bytes() -> bytes | None:
    url = snapshot().get("art_url") or ""
    if url.startswith("file://"):
        try:
            return Path(urllib.parse.unquote(url[7:])).read_bytes()
        except OSError:
            return None
    return None   # http art urls are the player's business, not ours


# Tailscale hands out 100.64.0.0/10 (carrier-grade NAT space). Python does not
# call that range private, but on this fleet it is the private overlay network.
_TAILNET = ipaddress.ip_network("100.64.0.0/10")


def is_lan(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    return ip.is_private or ip in _TAILNET


class Handler(BaseHTTPRequestHandler):
    server_version = "media-agent/0.1"

    def log_message(self, fmt, *args):  # noqa: A003
        pass

    def _lan(self) -> bool:
        return is_lan(self.client_address[0])

    def _authed(self, q: dict) -> bool:
        t = token()
        return bool(t) and (q.get("token") or [""])[0] == t

    def _json(self, code: int, obj: dict) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        url = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(url.query)
        if not self._lan():
            return self._json(403, {"error": "forbidden"})
        if url.path == "/monitor" and self._authed(q):
            return self._json(200, monitors())
        if url.path == "/":
            body = b"media-agent\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if not self._authed(q):
            return self._json(403, {"error": "forbidden"})
        if url.path == "/audio":
            return self._json(200, audio())
        if url.path == "/media":
            snap = snapshot()
            snap.pop("art_url", None)
            return self._json(200, snap)
        if url.path == "/media/art":
            art = art_bytes()
            if not art:
                return self._json(404, {"error": "no art"})
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(art)))
            self.end_headers()
            self.wfile.write(art)
            return
        if url.path == "/speak":
            return self._json(200, speak_status())
        if url.path == "/usage":
            return self._json(200, usage())
        self._json(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        url = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(url.query)
        if not self._lan() or not self._authed(q):
            return self._json(403, {"error": "forbidden"})
        if url.path == "/monitor":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
            except (ValueError, OSError):
                return self._json(400, {"ok": False, "reason": "bad body"})
            idx = body.get("index")
            return self._json(200, monitor_switch(
                str(body.get("input") or ""),
                idx if isinstance(idx, int) else -1))
        if url.path == "/media/command":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
            except (ValueError, OSError):
                return self._json(400, {"sent": False})
            action = {"play_pause": "play-pause", "next": "next",
                      "prev": "previous"}.get(str(body.get("action")))
            if action is None:
                return self._json(400, {"sent": False, "reason": "unknown action"})
            ok = playerctl(action) is not None
            return self._json(200, {"sent": ok})
        if url.path == "/speak":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                rate = int((q.get("rate") or ["22050"])[0])
                channels = int((q.get("channels") or ["1"])[0])
                width = int((q.get("width") or ["2"])[0])
                if not (0 < n <= SPEAK_MAX_BYTES and 8000 <= rate <= 192000
                        and channels in (1, 2) and width == 2):
                    raise ValueError
                pcm = self.rfile.read(n)
            except (ValueError, OSError):
                return self._json(400, {"played": False, "reason": "bad request"})
            return self._json(200, speak_play(pcm, rate, channels))
        if url.path == "/speak/stop":
            return self._json(200, speak_stop())
        self._json(404, {"error": "not found"})


# ── monitors (DDC/CI via ddcutil) ─────────────────────────────────────────
# The Linux counterpart to the sim-agent's DdcBridge, publishing the SAME
# shape so deck-api and the SCREENS surface never learn which OS answered.
# ddcutil talks to the same VCP 0x60 the Windows side does.
#
# `ddcutil detect` is slow (it probes every I2C bus), so the bus list is
# cached; only the per-monitor input read repeats. The list is detected again
# when the kernel's own account of what is plugged in changes. Reading that
# account costs a few small files under /sys/class/drm, so it is read on every
# request; the detection it leads to runs on its own thread, and the request
# that noticed is answered from the list it already has.
#
# The list only grows. Two things depend on that:
#   - POST /monitor selects a monitor by its place in this list, and the panel
#     holds that place on a card between polls. A place must go on meaning the
#     same bus, or a button pressed just after a monitor left would command
#     its neighbour.
#   - A monitor sent to another input drops its hotplug line, so the kernel
#     calls it disconnected, and yet it still answers DDC. That is the one way
#     the panel can bring it back, so its bus has to be kept.
# What is truly gone is left out of the answer instead: see monitors().

MON_INPUTS = {"vga": 0x01, "dp1": 0x0F, "dp2": 0x10, "hdmi1": 0x11, "hdmi2": 0x12}
DRM_DIR = Path("/sys/class/drm")
_buses: list[dict] | None = None
_buses_under: frozenset[str] = frozenset()    # _plugged() when _buses was detected
_last_error: str | None = None

# A monitor can be connected, as the kernel sees it, a moment before its I2C
# bus answers, and one detection at that moment must not be the last word. So
# a detection that leaves a connected connector unaccounted for is followed by
# another look, this long after it. The looks are counted because the
# difference can also be permanent (a laptop's own panel, a display on a USB
# dock), and then every further look is a slow probe for nothing.
_LOOK_AGAIN_S = (5.0, 20.0, 60.0)
_looks = 0                          # looks spent on the account in _buses_under
_look_at: float | None = None       # monotonic time the next one is due, if any
# And never two detections closer together than this, whatever the kernel
# says: a monitor hunting for a signal raises and drops its hotplug line every
# few seconds, and each of those is a change.
_LOOK_GAP_S = 5.0
_look_from = 0.0                    # monotonic time before which none is started
_looking: threading.Thread | None = None
_look_lock = threading.Lock()

# What each monitor DECLARES it has, cached, and never probed on the request
# path. `ddcutil capabilities` is the slow call: the HP 32f refuses it outright
# and takes about a minute to say so, which hangs /monitor and takes the whole
# SCREENS surface down with it. So the probe runs once per bus on its own
# thread and callers are served from cache; until it lands the monitor reports
# None and the panel falls back to deck-api's stated default. A panel's input
# list cannot change, so one attempt is enough. This mirrors
# DdcBridge.CachedInputs on the Windows side deliberately — the two agents
# publish the same shape, and they should reach it the same way.
#
# The cache is keyed by bus, and a bus can change hands: see _forget_inputs.
_caps: dict[str, list[str] | None] = {}
_caps_asked: dict[str, object] = {}     # bus -> the one asking whose answer counts
_caps_lock = threading.Lock()

# ddcutil emits the input list two different ways depending on version and on
# whether --brief was honoured. The raw MCCS string carries "60(01 11 12)"
# inline; the pretty-printed form has a "Feature: 60" heading with one indented
# "11: HDMI-1" per value beneath it. Parse either rather than pinning a version
# and finding out on the workstation.
_CAPS_INLINE_RE = re.compile(r"(?<![0-9A-Fa-f])60\s*\(([0-9A-Fa-f ]*)\)")
_CAPS_FEATURE_RE = re.compile(r"Feature:\s*60\b")
_CAPS_VALUE_RE = re.compile(r"^\s+([0-9A-Fa-f]{2}):")


def _parse_caps_inputs(text: str) -> list[str] | None:
    """Input names a capabilities reply declares, or None if it names none."""
    codes: list[int] = []
    inline = _CAPS_INLINE_RE.search(text)
    if inline:
        codes = [int(t, 16) for t in inline.group(1).split()]
    else:
        lines = text.splitlines()
        for i, line in enumerate(lines):
            if not _CAPS_FEATURE_RE.search(line):
                continue
            for nxt in lines[i + 1:]:
                # The values are indented under the feature. A line back at the
                # margin, or the next Feature:, ends this one — without that
                # the input list would swallow every value of every feature
                # below it and offer buttons for colour presets.
                if nxt.strip() and not nxt[0].isspace():
                    break
                if "Feature:" in nxt:
                    break
                found = _CAPS_VALUE_RE.match(nxt)
                if found:
                    codes.append(int(found.group(1), 16))
            break
    names = [name for code in codes
             for name, value in MON_INPUTS.items() if value == code]
    return names or None


def _declared_inputs(bus: str) -> list[str] | None:
    text = _ddcutil(["capabilities", "--bus", bus, "--brief"],
                    timeout=25, quiet=True)
    return _parse_caps_inputs(text) if text else None


def _cached_inputs(bus: str) -> list[str] | None:
    """This monitor's declared inputs if we have them, else None right now and
    a background probe so the next poll can do better."""
    with _caps_lock:
        if bus in _caps:
            return _caps[bus]
        if bus in _caps_asked:
            return None                       # already in flight
        mine = _caps_asked[bus] = object()

    def probe() -> None:
        got = _declared_inputs(bus)
        with _caps_lock:
            # Only if this is still the asking waited for. The bus may have
            # been forgotten while this ran, and then the answer belongs to a
            # monitor that is no longer on it.
            if _caps_asked.get(bus) is mine:
                _caps[bus] = got

    threading.Thread(target=probe, daemon=True, name="ddc-caps").start()
    return None


def _forget_inputs(buses: set[str]) -> None:
    """Drop what these buses declared, so each is asked again when next shown.

    For a bus that a different monitor now sits on: what the one before it
    declared would put the wrong buttons on the new one's card. An asking still
    in flight for such a bus is disowned with it."""
    with _caps_lock:
        for bus in buses:
            _caps.pop(bus, None)
            _caps_asked.pop(bus, None)


def _ddcutil(args: list[str], timeout: float = 10,
             quiet: bool = False) -> str | None:
    """Run ddcutil, keeping why it failed. Every caller here treats None as
    "no monitors", so without _last_error an empty SCREENS cannot tell a
    missing binary from a permission denial from a GPU that has no DDC.

    `quiet` suppresses that bookkeeping, for calls whose failure is not a
    fault: a capabilities probe that a monitor refuses is ordinary, and
    letting it write _last_error would have SCREENS report ddcutil as broken
    while it was busy working perfectly for every other call."""
    global _last_error

    def fail(msg: str) -> None:
        global _last_error
        if not quiet:
            _last_error = msg

    try:
        out = subprocess.run(["ddcutil", *args], capture_output=True, text=True,
                             timeout=timeout)
    except FileNotFoundError:
        fail("ddcutil is not installed")
        return None
    except (OSError, subprocess.SubprocessError) as e:
        fail(f"ddcutil did not run: {e}")
        return None
    if out.returncode != 0:
        fail((out.stderr or out.stdout or "").strip()[:400]
             or f"ddcutil exited {out.returncode}")
        return None
    if not quiet:
        _last_error = None
    return out.stdout


# "I2C bus:  /dev/i2c-4" — the path sits mid-line, so anchoring a match to the
# start of the line finds nothing and yields an empty monitor list on a machine
# where DDC works perfectly. Match the path wherever it appears.
_BUS_RE = re.compile(r"/dev/i2c-(\d+)")


def _drm_status(connector: str) -> str:
    """The kernel's word on one connector: "connected", "disconnected",
    "unknown", or "" where it knows no connector of that name."""
    try:
        return (DRM_DIR / connector / "status").read_text().strip()
    except OSError:
        return ""


def _plugged() -> frozenset[str]:
    """What the kernel says is plugged in right now: each connected connector,
    with a digest of the EDID it read there.

    These are attributes the kernel already holds, so reading them probes no
    bus and needs no privilege. The EDID is part of it so that one monitor
    exchanged for another on the same cable is a change as well; by the
    connector's name alone that would look like nothing happened."""
    found = set()
    try:
        names = [p.name for p in DRM_DIR.glob("card*-*")]
    except OSError:
        return frozenset()
    for name in names:
        if _drm_status(name) != "connected":
            continue
        try:
            edid = (DRM_DIR / name / "edid").read_bytes()
        except OSError:
            edid = b""
        found.add(f"{name} {md5(edid).hexdigest()}")
    return frozenset(found)


def _unaccounted(found: list[dict], plugged: frozenset[str]) -> bool:
    """Whether the kernel has something connected that this detection missed."""
    names = {entry.split(" ")[0] for entry in plugged}
    reached = {d["connector"] for d in found if d["connector"]}
    if reached:
        return bool(names - reached)
    # An older ddcutil names no connector, which leaves only the count.
    return len(found) < len(names)


def _note(found: list[dict], plugged: frozenset[str]) -> None:
    """Record what a detection was made under, and whether to look again."""
    global _buses_under, _looks, _look_at, _look_from
    with _look_lock:
        if plugged != _buses_under:
            _looks = 0                      # a new account gets its own looks
        _buses_under = plugged
        now = time.monotonic()
        _look_from = now + _LOOK_GAP_S
        if _unaccounted(found, plugged) and _looks < len(_LOOK_AGAIN_S):
            _look_at = now + _LOOK_AGAIN_S[_looks]
            _looks += 1
        else:
            _look_at = None


def _look(plugged: frozenset[str]) -> None:
    """Detect again and fold the result into the list, off the request path."""
    global _buses
    found = _scan()
    fresh = {d["bus"]: d for d in found}
    was = _buses or []
    # Every bus already known keeps its place, with what ddcutil says of it
    # now where it says anything; buses it has not seen before go on the end.
    now = [fresh.pop(d["bus"], d) for d in was] + list(fresh.values())
    _forget_inputs({old["bus"] for old, new in zip(was, now)
                    if old["model"] != new["model"]})
    _buses = now
    _note(found, plugged)


def _look_if_due(plugged: frozenset[str]) -> None:
    """Start a detection on its own thread if one is called for: the kernel's
    account has changed since the last, or a further look has come due. Never
    while one is running, and never inside the gap after one."""
    global _looking
    with _look_lock:
        now = time.monotonic()
        due = _look_at is not None and now >= _look_at
        if not (due or plugged != _buses_under) or now < _look_from:
            return
        if _looking is not None and _looking.is_alive():
            return
        _looking = threading.Thread(target=_look, args=(plugged,),
                                    daemon=True, name="ddc-detect")
        _looking.start()


def _detect() -> list[dict]:
    """Displays ddcutil has reached, cached — detection probes every I2C bus.

    The first detection is waited for, there being nothing to answer with
    before it. Any later one is started here and not waited for: the caller
    gets the list as it stands, and whoever asks after the detection has
    finished gets the new one."""
    global _buses
    # Taken before the detection it is recorded with, so that a change while
    # ddcutil was still probing is seen as a change by the next request.
    plugged = _plugged()
    if _buses:
        _look_if_due(plugged)
        return _buses
    found = _scan()
    with _look_lock:
        if _buses:
            # Another request's first detection finished while this one ran.
            # Its list stands, so that no place in it changes.
            return _buses
        # Deliberately not caching an empty result. The unit starts at boot
        # under linger, which can be before the i2c group or the GPU driver is
        # ready — caching [] there would keep SCREENS dark until someone
        # restarted the service, long after the machine had become perfectly
        # capable.
        _buses = found
    if found:
        _note(found, plugged)
    return found


def _scan() -> list[dict]:
    """One `ddcutil detect`: the displays it reaches, in the order it gives."""
    found: list[dict] = []
    text = _ddcutil(["detect", "--brief"], timeout=25) or ""
    bus, model, conn = None, "", ""

    def flush() -> None:
        nonlocal bus, model, conn
        if bus is not None:
            found.append({"bus": bus, "model": model, "connector": conn})
        bus, model, conn = None, "", ""

    for line in text.splitlines():
        s = line.strip()
        # Records start at "Display N" and are blank-line separated; keying on
        # both survives either layout. An "Invalid display" block still names a
        # bus, so it is kept and simply reads back no VCP value — SCREENS shows
        # it as a monitor with ddc false, which is truer than hiding it.
        if s.startswith("Display ") or s.startswith("Invalid display"):
            flush()
            continue
        if not s:
            flush()
            continue
        m = _BUS_RE.search(s)
        if m:
            bus = m.group(1)
        elif s.startswith("DRM connector:"):
            # "card1-HDMI-A-1" — the only link between an I2C bus and a thing
            # the display server has an opinion about, so resolution and
            # desktop position hang off this.
            conn = s.split(":", 1)[1].strip()
        elif s.startswith("Monitor:"):
            parts = s.split(":", 1)[1].split(":")
            model = parts[1].strip() if len(parts) > 1 else ""
    flush()
    return found


def _input_now(bus: str, quiet: bool = False) -> int | None:
    """The input this bus reads back (VCP 0x60), or None if nothing answered."""
    text = _ddcutil(["getvcp", "60", "--bus", bus, "--brief"], quiet=quiet) or ""
    # brief form: "VCP 60 SNC x11"
    parts = text.split()
    if len(parts) >= 4 and parts[-1].startswith("x"):
        try:
            return int(parts[-1][1:], 16)
        except ValueError:
            return None
    return None


def _conn_key(name: str) -> str:
    """Normalize a connector name so ddcutil's DRM spelling and the display
    server's meet. DRM says "card1-HDMI-A-1", xrandr says "HDMI-1" for the
    same port, and amdgpu says "DisplayPort-0" where DRM says "DP-1" — so
    reduce both to protocol + trailing number."""
    s = re.sub(r"^card\d+-", "", name).strip().lower()
    m = re.match(r"([a-z]+)", s)
    proto = m.group(1) if m else s
    proto = {"displayport": "dp"}.get(proto, proto)
    nums = re.findall(r"\d+", s)
    return proto + (nums[-1] if nums else "")


def _sysfs_mode(connector: str) -> tuple[int, int] | None:
    """Resolution straight from DRM. Needs no display server and no session,
    which matters because this unit lingers and may run before either."""
    if not connector:
        return None
    try:
        first = (DRM_DIR / connector / "modes").read_text().split("\n")[0]
    except OSError:
        return None
    m = re.match(r"(\d+)x(\d+)", first.strip())
    return (int(m.group(1)), int(m.group(2))) if m else None


_XRANDR_RE = re.compile(
    r"^(\S+)\s+connected\s+(primary\s+)?(\d+)x(\d+)\+(\d+)\+(\d+)")


def _run_env(cmd: list[str]) -> str | None:
    """Run a display-server query with a session environment guessed in. The
    unit lingers, so it may have started with no session at all and picked up
    none of these — which is survivable, since every caller treats an empty
    answer as "geometry unknown"."""
    env = dict(os.environ)
    env.setdefault("DISPLAY", ":0")
    env.setdefault("WAYLAND_DISPLAY", "wayland-0")
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    try:
        out = subprocess.run(cmd, capture_output=True, text=True,
                             timeout=5, env=env)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout if out.returncode == 0 else None


def _layout_xrandr() -> dict[str, dict]:
    text = _run_env(["xrandr", "--query"])
    if not text:
        return {}
    found = {}
    for line in text.splitlines():
        m = _XRANDR_RE.match(line.strip())
        if m:
            found[_conn_key(m.group(1))] = {
                "w": int(m.group(3)), "h": int(m.group(4)),
                "x": int(m.group(5)), "y": int(m.group(6)),
                "primary": bool(m.group(2)),
                # xrandr's own spelling of the output, kept so the layout can
                # be handed straight back to xrandr --output. The normalized
                # key cannot be: "hdmi1" is not an output name.
                "_out": m.group(1),
            }
    return found


def _layout_wlr() -> dict[str, dict]:
    """wlr-randr, for wlroots compositors (sway, labwc, Hyprland). Connector
    names come out bare — "HDMI-A-1" — and the rectangle is spread over
    "Position:" plus whichever mode is marked current."""
    text = _run_env(["wlr-randr"])
    if not text:
        return {}
    found: dict[str, dict] = {}
    name = None
    for raw in text.splitlines():
        if raw and not raw[0].isspace():
            name = _conn_key(raw.split()[0])
            found[name] = {}
            continue
        if name is None:
            continue
        s = raw.strip()
        m = re.match(r"Position:\s*(-?\d+),\s*(-?\d+)", s)
        if m:
            found[name]["x"], found[name]["y"] = int(m.group(1)), int(m.group(2))
            continue
        m = re.match(r"(\d+)x(\d+)\s+px.*current", s)
        if m:
            found[name]["w"], found[name]["h"] = int(m.group(1)), int(m.group(2))
    return {k: v for k, v in found.items() if "x" in v}


def _layout_sway() -> dict[str, dict]:
    text = _run_env(["swaymsg", "-t", "get_outputs", "-r"])
    if not text:
        return {}
    try:
        outs = json.loads(text)
    except ValueError:
        return {}
    found = {}
    for o in outs:
        r = o.get("rect") or {}
        if not o.get("active") or "x" not in r:
            continue
        found[_conn_key(str(o.get("name") or ""))] = {
            "w": r.get("width"), "h": r.get("height"),
            "x": r.get("x"), "y": r.get("y"),
            "primary": bool(o.get("primary")),
        }
    return found


def _layout_configured() -> dict[str, dict]:
    """Operator-stated left-to-right order, for the compositors that will not
    say. MON_ORDER=hdmi1,dp1 in the agent's environment names the connectors
    across the desk; the x values it invents are ordinals, not pixels, and
    exist only to sort by. Resolution still comes from DRM, so nothing here
    fabricates anything the panel presents as measured."""
    raw = os.environ.get("MON_ORDER", "")
    keys = [_conn_key(s) for s in raw.split(",") if s.strip()]
    # _order sorts; it is deliberately not "x", because an ordinal is not a
    # pixel offset and the panel would have printed it as one.
    return {k: {"_order": i} for i, k in enumerate(keys)}


def _layout() -> dict[str, dict]:
    """Desktop rectangles, keyed by _conn_key. Only the display server knows
    which panel is on the left, so where none will answer the geometry is
    omitted rather than guessed — unless the operator has stated the order,
    which is a fact rather than a guess."""
    for source in (_layout_xrandr, _layout_wlr, _layout_sway, _layout_configured):
        found = source()
        if found:
            return found
    return {}


def _position_labels(count: int) -> list[str]:
    if count == 1:
        return [""]
    if count == 2:
        return ["LEFT", "RIGHT"]
    if count == 3:
        return ["LEFT", "CENTER", "RIGHT"]
    return [str(i + 1) for i in range(count)]


def monitors() -> dict:
    """Same payload as the Windows agent's /monitor.

    Geometry is best-effort and every field is optional: DRM gives resolution
    without a session, but only a display server knows which panel sits on the
    left, and under a bare Wayland compositor there may be no way to ask. The
    panel renders whatever arrives and omits the rest, so a missing rectangle
    costs a label, never the input buttons.
    """
    out = []
    layout = _layout()
    known = _detect()
    for i, disp in enumerate(known):
        conn = disp.get("connector") or ""
        # Asked of the kernel only where ddcutil named the connector, and only
        # a plain "disconnected" counts: no answer at all is not a statement.
        unplugged = bool(conn) and _drm_status(conn) == "disconnected"
        # A read that fails on a connector with nothing in it is not a fault,
        # so it is kept out of the reason an empty SCREENS gives.
        raw = _input_now(disp["bus"], quiet=unplugged)
        if unplugged and raw is None:
            # Not connected and not answering: unplugged, so no card. It keeps
            # its place in the list, though, and is asked again on every poll.
            # A monitor sent to another input looks the same to the kernel and
            # may fall silent while it changes over, and its card has to come
            # back by itself when it answers again.
            continue
        name = None if raw is None else next(
            (k for k, v in MON_INPUTS.items() if v == raw), "other")
        rec = {
            # The ddcutil ordinal, NOT this monitor's place in the sorted list:
            # POST /monitor selects by it, so it has to survive the reordering
            # below or the buttons would drive the wrong panel.
            "index": i,
            "desc": disp["model"] or f"i2c-{disp['bus']}",
            "position": "",
            "ddc": raw is not None,
            "input_raw": raw,
            "input": name,
            # Cached/background — never blocks this response. See _cached_inputs.
            # Not asked of a monitor that has not answered yet: one that was
            # plugged in a moment ago would refuse, and a refusal is kept.
            "inputs": _cached_inputs(disp["bus"]) if raw is not None else None,
        }
        # DRM knows the mode with no display server and no session, so
        # resolution is reported even when nothing will say where a panel sits.
        mode = _sysfs_mode(conn)
        if mode:
            rec["w"], rec["h"] = mode
        geo = dict(layout.get(_conn_key(conn)) or {})
        order = geo.pop("_order", None)
        geo.pop("_out", None)      # xrandr's output name is ours, not the panel's
        for k, v in geo.items():
            if v is not None:
                rec[k] = v
        # Sort by where a compositor put the panel, else by the operator's
        # stated order. A panel's place across the desk is where its middle
        # is, not where it begins: a wide panel set above two others begins at
        # the same left edge as the left-hand one, and is the one in the
        # middle. Kept off the payload either way.
        across = None
        if geo.get("x") is not None:
            across = geo["x"] + (geo.get("w") or 0) / 2
        rec["_order"] = order if order is not None else across
        out.append(rec)

    # Order the cards the way the monitors are actually arranged, so the
    # leftmost panel is the leftmost card. ddcutil enumerates by I2C bus, which
    # bears no relation to how the desks are laid out — that ordering is what
    # made the two HP panels come out reversed. Sorted by left edge, a wide
    # panel above the two came out LEFT and the left-hand panel CENTER.
    if out and all(m["_order"] is not None for m in out):
        out.sort(key=lambda m: (m["_order"], m.get("y", 0)))
        for label, m in zip(_position_labels(len(out)), out):
            m["position"] = label
    for m in out:
        m.pop("_order", None)

    if out:
        return {"monitors": out}
    # An empty list is the one answer SCREENS cannot act on and cannot explain,
    # so say why. deck-api passes this through untouched and the panel renders
    # the surface from "monitors" alone, so the extra key costs nothing there.
    why = ("no monitor is plugged in or answering" if known
           else "ddcutil reached no I2C bus")
    return {"monitors": [], "reason": _last_error or why}


# How long to wait before checking whether the desktop survived a switch.
# The monitor has to drop its input, settle, and re-assert hotplug; the display
# server then reconfigures. Under about 4 s and the check races that.
_RESTORE_AFTER_S = 6.0
# Off with MEDIA_NO_RESTORE=1 in /etc/dualboot/media-agent.env, for a desk whose
# monitors keep hotplug asserted on the inactive input — there the re-apply is
# a no-op, but a no-op that costs an xrandr call per switch.
RESTORE_LAYOUT = os.environ.get("MEDIA_NO_RESTORE", "") not in ("1", "true", "yes")


def _restore_layout(before: dict[str, dict]) -> None:
    """Put the desktop back the way it was before an input switch.

    Sending a monitor to another input usually drops its hotplug line. The
    display server sees the output vanish, tears it down, and when the monitor
    returns the driver brings it back at whatever mode it can prove is safe —
    1024x768, typically, on a panel whose EDID it no longer trusts. That is why
    switching away and back leaves a black screen or a 4:3 desktop.

    None of this is DDC's doing and none of it is DDC's to fix; the switch
    worked. But the agent is the only thing that knows a switch just happened,
    so it is the only thing positioned to put the mode back.
    """
    time.sleep(_RESTORE_AFTER_S)
    after = _layout()
    if not before or not after:
        return                      # no display server either side: nothing to do
    for key, was in before.items():
        now = after.get(key)
        out = was.get("_out")
        if not now or not out:
            continue
        same = (now.get("w"), now.get("h"), now.get("x"), now.get("y")) == \
               (was.get("w"), was.get("h"), was.get("x"), was.get("y"))
        if same:
            continue
        _run_env(["xrandr", "--output", out,
                  "--mode", f"{was['w']}x{was['h']}",
                  "--pos", f"{was['x']}x{was['y']}"])


def monitor_switch(input_name: str, index: int) -> dict:
    """Command one monitor (or all when index < 0). "sent" means ddcutil
    returned success — the read-back is the only proof anything moved."""
    code = MON_INPUTS.get(input_name)
    if code is None:
        return {"ok": False, "reason": "input must be one of " + "/".join(MON_INPUTS)}
    # Captured BEFORE the switch: once the monitor leaves this input the
    # display server has already forgotten what the mode was.
    before = _layout() if RESTORE_LAYOUT else {}
    results, any_ok = [], False
    for i, disp in enumerate(_detect()):
        if index >= 0 and i != index:
            continue
        sent = _ddcutil(["setvcp", "60", hex(code), "--bus", disp["bus"]]) is not None
        any_ok |= sent
        results.append({"index": i, "desc": disp["model"], "sent": sent})
    if not results:
        return {"ok": False, "reason": f"no monitor at index {index}"}
    # In the background: the panel gets its answer immediately, and the reply
    # still means only "the DDC write returned success". Whether the desktop
    # came back is a separate question from whether the input changed.
    if any_ok and before:
        threading.Thread(target=_restore_layout, args=(before,),
                         daemon=True).start()
    return {"ok": any_ok, "input": input_name, "monitors": results}


# ── audio spectrum (PipeWire/PulseAudio monitor capture) ──────────────────
# The Linux twin of the sim agent's AudioBridge, publishing the SAME shape so
# the panel's AUDIO surface never learns which OS measured the sound. The
# workstation is always in one boot or the other, and the visualiser was
# Windows-only for exactly as long as nobody rebooted.
#
# parec on the default MONITOR source: that is the loopback of whatever is
# being played, so it needs no virtual cable and changes nothing about what
# reaches the interface. @DEFAULT_MONITOR@ follows the default sink, which is
# what you want on a desk where the sink changes when a monitor with speakers
# is plugged in.
#
# The bands are real. Silence is a flat spectrum because silence IS a flat
# spectrum; there is no idle animation and no fallback pattern, for the same
# reason SIM never draws a commanded gear position.

AUDIO_BANDS = 64
_AUDIO_FFT = 4096          # 11.7 Hz per bin at 48 kHz - see AudioBridge.cs
_AUDIO_RATE = 48000
_AUDIO_PUBLISH = 0.05      # 20 Hz

_audio_lock = threading.Lock()
_audio_bands = [0.0] * AUDIO_BANDS
_audio_peak = 0.0
_audio_active = False
_audio_why = "not started"

try:
    import numpy as _np
except ImportError:                     # noqa: BLE001 - absence is a fact, not a fault
    _np = None


def _audio_fail(why: str) -> None:
    global _audio_active, _audio_why, _audio_peak
    with _audio_lock:
        _audio_active = False
        _audio_why = why
        _audio_peak = 0.0
        for i in range(AUDIO_BANDS):
            _audio_bands[i] = 0.0


def _audio_edges() -> list:
    """Fractional FFT-bin edges for each band, log-spaced 30 Hz to 16 kHz.

    Linear spacing would put four fifths of the bars above 5 kHz, where music
    has almost nothing, and the bass would be one bar wide.
    """
    hz_per_bin = _AUDIO_RATE / _AUDIO_FFT
    lo, hi = 30.0, min(16000.0, _AUDIO_RATE / 2 - hz_per_bin)
    return [(lo * (hi / lo) ** (b / AUDIO_BANDS)) / hz_per_bin
            for b in range(AUDIO_BANDS + 1)]


def _audio_map(mag) -> list:
    """Bin magnitudes onto the bars, matching AudioBridge.MapBands exactly.

    A band narrower than one bin INTERPOLATES between its neighbours rather
    than clamping to one of them. Clamping is what made the first nine bands
    on the Windows side carry an identical number, so the whole bottom of the
    spectrum moved as one block.
    """
    edges = _audio_edges()
    bins = len(mag)
    out = []
    for b in range(AUDIO_BANDS):
        x0, x1 = edges[b], edges[b + 1]
        i0 = max(1, min(int(math.ceil(x0)), bins - 1))
        i1 = max(0, min(int(math.floor(x1)), bins - 1))
        if i1 >= i0:
            v = max(mag[i0:i1 + 1])
        else:
            x = min(max((x0 + x1) / 2.0, 1), bins - 2)
            i = int(x)
            f = x - i
            v = mag[i] * (1 - f) + mag[i + 1] * f
        db = 20 * math.log10(v + 1e-9)
        out.append(max(0.0, min(1.0, (db + 60) / 60.0)))
    return out


def _audio_pump() -> None:
    global _audio_active, _audio_why, _audio_peak
    window = _np.zeros(_AUDIO_FFT, dtype=_np.float32) if _np is not None else None
    hann = _np.hanning(_AUDIO_FFT).astype(_np.float32) if _np is not None else None

    while True:
        if _np is None:
            # A pure-Python 4096-point FFT at 20 Hz is several seconds of CPU
            # per second of audio. Saying so beats shipping a visualiser that
            # pins a core and still stutters.
            _audio_fail("numpy is not installed (pip install numpy)")
            time.sleep(30)
            continue
        proc = None
        try:
            proc = subprocess.Popen(
                ["parec", "--format=float32le", f"--rate={_AUDIO_RATE}",
                 "--channels=2", "--latency-msec=50", "-d", "@DEFAULT_MONITOR@"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            with _audio_lock:
                _audio_active, _audio_why = True, ""
            chunk = 2048 * 2 * 4          # frames * channels * float32
            last = 0.0
            while True:
                raw = proc.stdout.read(chunk)
                if not raw:
                    raise OSError("parec stopped")
                # Mono-mix: a spectrum is about content, not stereo image, and
                # one set of bars cannot honestly show two channels.
                samples = _np.frombuffer(raw, dtype=_np.float32)
                if samples.size % 2:
                    samples = samples[:-1]
                mono = samples.reshape(-1, 2).mean(axis=1)
                if mono.size >= _AUDIO_FFT:
                    window[:] = mono[-_AUDIO_FFT:]
                else:
                    window[:-mono.size] = window[mono.size:]
                    window[-mono.size:] = mono

                now = time.monotonic()
                if now - last < _AUDIO_PUBLISH:
                    continue
                last = now
                spec = _np.abs(_np.fft.rfft(window * hann)) / (_AUDIO_FFT / 2)
                bands = _audio_map(spec.tolist())
                with _audio_lock:
                    for i, v in enumerate(bands):
                        # Attack fast, release slow. A spectrum that falls as
                        # fast as it rises reads as flicker.
                        _audio_bands[i] = v if v > _audio_bands[i] \
                            else _audio_bands[i] * 0.75 + v * 0.25
                    _audio_peak = max(bands)
        except FileNotFoundError:
            _audio_fail("parec is not installed (pulseaudio-utils)")
            time.sleep(30)
        except Exception as e:                      # noqa: BLE001
            _audio_fail(f"{type(e).__name__}: {e}")
            time.sleep(3)
        finally:
            if proc is not None:
                proc.kill()


def audio() -> dict:
    """The current spectrum, in the sim agent's /audio shape."""
    with _audio_lock:
        return {"active": _audio_active,
                "peak": round(_audio_peak, 4),
                "bands": [round(v, 4) for v in _audio_bands],
                "reason": _audio_why or None}


# ── speech: Douglas's voice through this machine's speakers ───────────────
# Douglas's own speaker is a 1 W puck. When this desktop is up and its output
# is not muted, the voice pipeline sends each utterance here instead, as raw
# PCM, and it plays on the default sink like any other sound. "Available" is
# checked per utterance and answered honestly - a logged-out session or a
# muted output says no, and Douglas falls back to his own speaker rather
# than talk into a void.
SPEAK_MAX_BYTES = 32 * 1024 * 1024
_speak_lock = threading.Lock()
_speak_proc: subprocess.Popen | None = None


def _pulse(args: list[str], timeout: float = 3) -> str | None:
    env = dict(os.environ)
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    try:
        out = subprocess.run(args, capture_output=True, text=True, timeout=timeout, env=env)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def speak_status() -> dict:
    sink = _pulse(["pactl", "get-default-sink"])
    if not sink:
        return {"available": False, "reason": "no sound server in this session"}
    mute = _pulse(["pactl", "get-sink-mute", "@DEFAULT_SINK@"]) or ""
    if mute.lower().endswith("yes"):
        return {"available": False, "reason": "the default output is muted", "sink": sink}
    return {"available": True, "sink": sink}


def speak_stop() -> dict:
    with _speak_lock:
        proc = _speak_proc
    if proc is not None and proc.poll() is None:
        proc.terminate()
        return {"stopped": True}
    return {"stopped": False}


def speak_play(pcm: bytes, rate: int, channels: int) -> dict:
    """Play 16-bit PCM on the default output; returns when it has finished,
    so the caller knows when Douglas has stopped talking."""
    global _speak_proc
    st = speak_status()
    if not st["available"]:
        return {"played": False, "reason": st["reason"]}
    speak_stop()                          # a new utterance replaces the old
    env = dict(os.environ)
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    try:
        proc = subprocess.Popen(
            ["paplay", "--raw", "--format=s16le", f"--rate={rate}",
             f"--channels={channels}", "--client-name=Douglas",
             "--stream-name=Douglas speaking"],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, env=env)
    except OSError:
        return {"played": False, "reason": "paplay is not installed (pulseaudio-utils)"}
    with _speak_lock:
        _speak_proc = proc
    try:
        proc.stdin.write(pcm)
        proc.stdin.close()
    except OSError:
        pass                              # stopped mid-utterance
    rc = proc.wait()
    with _speak_lock:
        if _speak_proc is proc:
            _speak_proc = None
    if rc == 0:
        return {"played": True, "seconds": round(len(pcm) / (rate * channels * 2), 2)}
    return {"played": False, "stopped": rc < 0,
            "reason": "stopped" if rc < 0 else f"paplay exited {rc}"}


# ── plan usage (ChatGPT, Claude) ──────────────────────────────────────────
# How much of each subscription's allowance is spent and when it comes back,
# for the card on DECK. This runs here because the sign-ins live here, under
# the desktop user.
#
# Numbers only. What goes out is a percentage, a reset time and the plan's
# name. No token is read by this program and none leaves this machine, and
# neither does an account's id or address: each provider's own program is
# asked the one question, over its own stdio protocol, and holds (and renews)
# its own sign-in. ChatGPT's is the Codex the ChatGPT app ships; Claude's is
# the Claude Code the Claude app ships, signed in once with `claude auth
# login`. Neither is sent a prompt, so asking costs nothing of either plan.
#
# A provider that cannot be read says why ("ok": false, "note"), and is never
# given numbers it did not report: deck-api keeps the last true reading and
# shows its age instead.

USAGE_KEEP_S = 60.0          # one asking a minute, however often the card is opened
CODEX_WAIT_S = 12.0
CLAUDE_WAIT_S = 15.0
# The ChatGPT desktop app ships Codex beside itself. A `codex` on PATH is a
# last resort: on this desk that one is a separate install with no sign-in.
CODEX_BINS = ("/usr/lib/chatgpt/resources/codex", "/opt/chatgpt/resources/codex")
# The Claude desktop app keeps each Claude Code it has fetched under its own
# version, and a new one arrives with every update: the newest is the one.
CLAUDE_BIN_DIR = Path.home() / ".config" / "Claude" / "claude-code"
# Where Claude Code is started from: a folder with nothing in it, so no
# project's settings, hooks or instructions come along for the question.
CLAUDE_CWD = Path.home() / ".cache" / "flightdeck" / "usage"

_usage_lock = threading.Lock()
_usage_kept: dict = {"at": 0.0, "got": None}


def _on_path(name: str) -> str | None:
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        path = os.path.join(folder, name)
        if folder and os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def _codex_bin() -> str | None:
    named = os.environ.get("CODEX_BIN", "").strip()
    for path in ((named,) if named else ()) + CODEX_BINS:
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return _on_path("codex")


def _version_key(path: Path) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", path.parent.parent.name))


def _claude_bin() -> str | None:
    named = os.environ.get("CLAUDE_BIN", "").strip()
    if named:
        return named if os.path.isfile(named) and os.access(named, os.X_OK) else None
    try:
        found = [f for f in CLAUDE_BIN_DIR.glob("*/*/claude") if os.access(f, os.X_OK)]
    except OSError:
        found = []
    return str(max(found, key=_version_key)) if found else _on_path("claude")


class _Asked:
    """A program that takes a line of JSON and answers in lines of JSON, kept
    for one question and then put away. Nothing waits on it past `timeout`."""

    def __init__(self, argv: list[str], timeout: float, cwd: Path | None = None):
        self._end = time.monotonic() + timeout
        self._lines: queue.Queue = queue.Queue()
        self._proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, text=True,
                                      cwd=str(cwd or Path.home()))
        threading.Thread(target=self._pump, daemon=True, name="asked-out").start()

    def _pump(self) -> None:
        try:
            for line in self._proc.stdout:
                self._lines.put(line)
        except (OSError, ValueError):
            pass
        self._lines.put(None)

    def send(self, obj: dict) -> None:
        self._proc.stdin.write(json.dumps(obj) + "\n")
        self._proc.stdin.flush()

    def answer(self, mine) -> dict | None:
        """The first line `mine` says is the answer; None once the program
        stops or the time is up. Everything else it says is passed over."""
        while True:
            left = self._end - time.monotonic()
            if left <= 0:
                return None
            try:
                line = self._lines.get(timeout=left)
            except queue.Empty:
                return None
            if line is None:
                return None
            try:
                got = json.loads(line)
            except ValueError:
                continue
            if isinstance(got, dict) and mine(got):
                return got

    def close(self) -> None:
        # Closing its input is how both programs are told the asking is over;
        # the signals are for one that does not take the hint.
        for stop, wait in ((self._proc.stdin.close, 3), (self._proc.terminate, 2), (self._proc.kill, 2)):
            try:
                stop()
                self._proc.wait(wait)
                return
            except (OSError, subprocess.TimeoutExpired):
                continue


def _codex_ask(binary: str, method: str, timeout: float = CODEX_WAIT_S) -> tuple[dict | None, str]:
    """One question of Codex's app server (JSON-RPC, a line each way).
    Returns (result, "") or (None, why)."""
    try:
        asked = _Asked([binary, "app-server"], timeout)
    except OSError as e:
        return None, f"Codex would not start ({type(e).__name__})"
    try:
        asked.send({"method": "initialize", "id": 0, "params": {"clientInfo": {
            "name": "flightdeck", "title": "Flight Deck", "version": "0.1"}}})
        if asked.answer(lambda m: m.get("id") == 0) is None:
            return None, "Codex did not answer"
        asked.send({"method": "initialized", "params": {}})
        asked.send({"method": method, "id": 1})
        got = asked.answer(lambda m: m.get("id") == 1)
        if got is None:
            return None, "Codex did not answer"
        if isinstance(got.get("result"), dict):
            return got["result"], ""
        err = got.get("error") if isinstance(got.get("error"), dict) else {}
        return None, str(err.get("message") or "Codex refused the question")[:120]
    except (OSError, ValueError):
        return None, "Codex stopped before it answered"
    finally:
        asked.close()


def _claude_ask(binary: str, what: str, timeout: float = CLAUDE_WAIT_S) -> tuple[dict | None, str]:
    """One question of Claude Code over the control channel its own apps use
    (`-p` with JSON lines both ways). No prompt is sent, so no model is run
    and nothing is spent; no session is kept and none of the user's MCP
    servers are started. Returns (response, "") or (None, why)."""
    try:
        CLAUDE_CWD.mkdir(parents=True, exist_ok=True)
        asked = _Asked([binary, "-p", "--input-format", "stream-json", "--output-format", "stream-json",
                        "--verbose", "--no-session-persistence", "--strict-mcp-config"],
                       timeout, cwd=CLAUDE_CWD)
    except OSError as e:
        return None, f"Claude Code would not start ({type(e).__name__})"

    def reply(rid: str):
        return lambda m: (m.get("type") == "control_response" and isinstance(m.get("response"), dict)
                          and m["response"].get("request_id") == rid)

    try:
        asked.send({"type": "control_request", "request_id": "hello", "request": {"subtype": "initialize"}})
        if asked.answer(reply("hello")) is None:
            return None, "Claude Code did not answer"
        asked.send({"type": "control_request", "request_id": "ask", "request": {"subtype": what}})
        got = asked.answer(reply("ask"))
        if got is None:
            return None, "Claude Code did not answer"
        res = got["response"]
        if res.get("subtype") == "success" and isinstance(res.get("response"), dict):
            return res["response"], ""
        return None, str(res.get("error") or "Claude Code refused the question")[:120]
    except (OSError, ValueError):
        return None, "Claude Code stopped before it answered"
    finally:
        asked.close()


def _window_label(minutes) -> str:
    """A window's length as the plans name it: 300 minutes is the 5-hour
    limit, 10080 the weekly one."""
    if not isinstance(minutes, (int, float)) or minutes <= 0:
        return "LIMIT"
    if minutes == 10080:
        return "WEEKLY"
    if minutes % 1440 == 0:
        return f"{int(minutes // 1440)} DAY"
    if minutes % 60 == 0:
        return f"{int(minutes // 60)} HOUR"
    return f"{int(minutes)} MIN"


def _number(v) -> float | None:
    ok = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    return float(v) if ok else None


def _epoch(v) -> int | None:
    """A reset time as seconds since 1970, from either way it is written."""
    n = _number(v)
    if n is not None:
        return int(n) if n > 0 else None
    if isinstance(v, str):
        try:
            return int(datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp())
        except ValueError:
            return None
    return None


def codex_windows(limits: object, prefix: str = "") -> list[dict]:
    """Codex's rate-limit snapshot as the card's windows. A window Codex did
    not report (the 5-hour one comes and goes with the plan) is simply absent."""
    out = []
    if not isinstance(limits, dict):
        return out
    for key in ("primary", "secondary"):
        w = limits.get(key)
        used = _number(w.get("usedPercent")) if isinstance(w, dict) else None
        if used is None:
            continue
        mins, resets = _number(w.get("windowDurationMins")), _number(w.get("resetsAt"))
        out.append({"label": (prefix + " " if prefix else "") + _window_label(mins),
                    "used_pct": round(used, 1),
                    "window_min": int(mins) if mins else None,
                    "resets_at": int(resets) if resets else None})
    return out


def chatgpt_usage() -> dict:
    base = {"id": "chatgpt", "ok": False, "at": int(time.time()), "windows": [], "extras": []}
    binary = _codex_bin()
    if not binary:
        return {**base, "note": "the ChatGPT app's Codex program is not on this machine"}
    got, why = _codex_ask(binary, "account/rateLimits/read")
    if got is None:
        signed_out = "authentication" in why.lower()
        return {**base, "note": "ChatGPT is signed out on the workstation" if signed_out else why}
    main = got.get("rateLimits") if isinstance(got.get("rateLimits"), dict) else {}
    windows = codex_windows(main)
    # Limits kept apart from the main one (a model with its own allowance)
    # carry the name Codex gives them.
    others = got.get("rateLimitsByLimitId")
    for lid, lim in (others.items() if isinstance(others, dict) else ()):
        if isinstance(lim, dict) and lid != main.get("limitId"):
            windows += codex_windows(lim, str(lim.get("limitName") or lid).upper()[:14])
    extras = []
    resets = got.get("rateLimitResetCredits")
    count = resets.get("availableCount") if isinstance(resets, dict) else None
    if isinstance(count, int) and not isinstance(count, bool) and count > 0:
        extras.append({"k": "FREE RESETS", "v": str(count)})
    credits = main.get("credits") if isinstance(main.get("credits"), dict) else {}
    if credits.get("unlimited") is True:
        extras.append({"k": "CREDITS", "v": "unlimited"})
    elif credits.get("hasCredits") is True:
        extras.append({"k": "CREDITS", "v": str(credits.get("balance") or "")[:16]})
    if main.get("rateLimitReachedType"):
        extras.append({"k": "LIMIT REACHED", "v": str(main["rateLimitReachedType"])[:24]})
    if not windows:
        return {**base, "note": "Codex answered with no limits on it"}
    return {**base, "ok": True, "plan": str(main.get("planType") or "")[:24],
            "windows": windows[:6], "extras": extras, "note": ""}


# Claude names a limit by the group it is in; the length of each is what the
# card needs to show how far through it the clock is. A group not listed here
# is still shown, under its own name, without that.
CLAUDE_GROUPS = {"weekly": ("WEEKLY", 10080), "session": ("5 HOUR", 300), "five_hour": ("5 HOUR", 300),
                 "daily": ("DAILY", 1440)}
# Before Claude listed its limits, it named each one. Still read, for a
# Claude Code that answers the old way.
CLAUDE_NAMED = (("five_hour", "5 HOUR", 300), ("seven_day", "WEEKLY · ALL MODELS", 10080),
                ("seven_day_opus", "WEEKLY · OPUS", 10080), ("seven_day_sonnet", "WEEKLY · SONNET", 10080))


def _shown_name(v: object) -> str:
    return str(v.get("display_name") or "") if isinstance(v, dict) else ""


def claude_windows(limits: object) -> list[dict]:
    """Claude's limits as the card's windows, in the order Claude lists them:
    the allowance for everything, then any kept for one model."""
    out = []
    if not isinstance(limits, dict):
        return out
    for row in limits.get("limits") if isinstance(limits.get("limits"), list) else []:
        if not isinstance(row, dict):
            continue
        used = _number(row.get("percent_precise"))
        used = _number(row.get("percent")) if used is None else used
        if used is None:
            continue
        group = str(row.get("group") or "").lower()
        label, mins = CLAUDE_GROUPS.get(group, (group.replace("_", " ").upper() or "LIMIT", None))
        scope = row.get("scope") if isinstance(row.get("scope"), dict) else {}
        whose = _shown_name(scope.get("model")) or _shown_name(scope.get("surface"))
        if whose:
            label += " · " + whose.upper()
        elif str(row.get("kind") or "").endswith("_all"):
            label += " · ALL MODELS"
        out.append({"label": label[:24], "used_pct": round(used, 1), "window_min": mins,
                    "resets_at": _epoch(row.get("resets_at"))})
    if out:
        return out
    for key, label, mins in CLAUDE_NAMED:
        w = limits.get(key)
        if not isinstance(w, dict):
            continue
        used = _number(w.get("utilization_precise"))
        used = _number(w.get("utilization")) if used is None else used
        if used is not None:
            out.append({"label": label, "used_pct": round(used, 1), "window_min": mins,
                        "resets_at": _epoch(w.get("resets_at"))})
    return out


def claude_usage() -> dict:
    base = {"id": "claude", "ok": False, "at": int(time.time()), "windows": [], "extras": []}
    binary = _claude_bin()
    if not binary:
        return {**base, "note": "the Claude app's Claude Code program is not on this machine"}
    got, why = _claude_ask(binary, "get_usage")
    if got is None:
        return {**base, "note": why}
    limits = got.get("rate_limits")
    if not isinstance(limits, dict):
        signed_in = bool(got.get("subscription_type"))
        return {**base, "note": "Claude Code gave no limits for this plan" if signed_in else
                "Claude Code is signed out on the workstation (claude auth login)"}
    windows = claude_windows(limits)
    if not windows:
        return {**base, "note": "Claude Code answered with no limits on it"}
    extras = []
    # Where the week's use went, by product, largest first: Claude's own split.
    split = limits.get("seven_day_breakdown")
    rows = split.get("rows") if isinstance(split, dict) and isinstance(split.get("rows"), list) else []
    shares = [(_number(r.get("percent")), str(r.get("display_name") or ""))
              for r in rows if isinstance(r, dict)]
    for share, name in sorted((s for s in shares if s[0] and s[1]), reverse=True)[:3]:
        extras.append({"k": name.upper()[:24], "v": f"{round(share)}% of the week's use"})
    extra = limits.get("extra_usage")
    if isinstance(extra, dict) and isinstance(extra.get("is_enabled"), bool):
        extras.append({"k": "EXTRA USAGE", "v": "on" if extra["is_enabled"] else "off"})
    return {**base, "ok": True, "plan": str(got.get("subscription_type") or "")[:24],
            "windows": windows[:6], "extras": extras, "note": ""}


def usage() -> dict:
    with _usage_lock:
        now = time.time()
        if _usage_kept["got"] and now - _usage_kept["at"] < USAGE_KEEP_S:
            return _usage_kept["got"]
        # Side by side: each waits on a program of its own, and together they
        # must still answer inside the time deck-api gives this route.
        rows: dict = {}
        asks = [threading.Thread(target=lambda n=n, f=f: rows.__setitem__(n, f()), daemon=True, name=f"usage-{n}")
                for n, f in (("claude", claude_usage), ("chatgpt", chatgpt_usage))]
        for t in asks:
            t.start()
        for t in asks:
            t.join(max(CODEX_WAIT_S, CLAUDE_WAIT_S) + 8)
        blank = {"ok": False, "at": int(now), "windows": [], "extras": [], "note": "the reader did not finish"}
        got = {"at": int(now), "providers": [rows.get(n) or {"id": n, **blank} for n in ("claude", "chatgpt")]}
        _usage_kept.update(at=now, got=got)
        return got


def main() -> int:
    if "--check" in sys.argv:
        print(json.dumps(snapshot(), indent=2))
        return 0
    if "--audio" in sys.argv:
        threading.Thread(target=_audio_pump, daemon=True, name="audio").start()
        time.sleep(2)
        print(json.dumps(audio(), indent=2))
        return 0
    if "--monitors" in sys.argv:
        print(json.dumps(monitors(), indent=2))
        return 0
    if "--usage" in sys.argv:
        print(json.dumps(usage(), indent=2))
        return 0
    threading.Thread(target=_audio_pump, daemon=True, name="audio").start()
    ThreadingHTTPServer(("", PORT), Handler).serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
