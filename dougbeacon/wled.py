#!/usr/bin/env python3
"""wled.py — one WLED lamp, spoken to over its JSON API on the local network.

A transport and nothing more. It knows what a lamp can be told (on or off,
how bright, a colour, a way of moving) and how to find out whether the lamp
took it. It knows nothing of Douglas, and nothing of what a colour means:
dougbeacon.py decides that and hands over a "look". Another kind of lamp is
another file with the same few methods (ready, connect, apply, off, read,
shows, snapshot, restore, arm, disarm, health), and nothing above it changes.

A look is what any lamp could be asked for:

    {"on": true, "color": [r, g, b], "brightness": 1..100,
     "motion": "steady" | "breathe" | "pulse" | "chase", "speed": 0..100}

What this keeps to:

  * One lamp. The address is fixed when the object is made, the paths are
    the four below, a redirect is refused and no proxy is used: a request
    cannot be sent anywhere else, whatever the lamp answers.
  * Nothing is written to the lamp's own storage. No preset is saved, no
    setting changed: the LED count, the pin, the segments' bounds and the
    current limit are the lamp's and stay as they are. Only what the
    segments show is set, and that is gone at the lamp's next restart.
  * Effects are found by name in the lamp's own list (/json/effects): their
    numbers differ between firmware versions, and none is assumed here.
  * Every write asks for the state back and is compared with what was sent.
    A look the lamp already shows is not sent again.
  * A request that fails is tried again a bounded number of times, and a
    lamp that goes on failing is left alone for longer each time, up to
    BACKOFF_MAX_S. Nothing here ever waits longer than that.

System python3 only. The clock and the sleep are passed in, so
test_dougbeacon.py runs all of it against a stand-in lamp without waiting.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request

PATHS = ("/json/info", "/json/state", "/json/effects")
MAX_ANSWER = 256 * 1024
TIMEOUT_S = 1.5              # one request
RETRIES = 2                  # more tries of one request, after the first
RETRY_WAIT_S = 0.15          # before the first of them; doubled for the next
BACKOFF_S = 1.0              # a lamp that failed is left alone this long,
BACKOFF_MAX_S = 30.0         # doubled for every failure in a row, up to this
REARM_GAP_S = 0.3            # the lamp's timer restarts only when it has seen "off" first

# Which of the lamp's effects is each way of moving: the first name its list
# has. `speed` and `depth` are WLED's own two dials (0..255) where the look
# does not give a speed.
MOTIONS = {
    "steady":  {"effects": ("Solid",), "speed": 128, "depth": 128},
    "breathe": {"effects": ("Breathe", "Fade"), "speed": 45, "depth": 128},
    "pulse":   {"effects": ("Breathe", "Fade"), "speed": 120, "depth": 128},
    # On and off, about once in a second and a third, half of it on. WLED's
    # Blink goes to the second colour, which is dark.
    "blink":   {"effects": ("Blink", "Strobe"), "speed": 190, "depth": 128},
    "chase":   {"effects": ("Chase", "Chase 2", "Running", "Scan"), "speed": 40, "depth": 160},
}
# How dim the second colour of a chase is against the first, so that the lamp
# is never mostly dark between the moving parts.
CHASE_FLOOR = 0.12
SEGMENT_KEEP = ("id", "on", "bri", "fx", "sx", "ix", "pal", "col", "c1", "c2", "c3", "o1", "o2", "o3", "frz")
HOST = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?")


class WLEDError(Exception):
    """The lamp could not be told, or did not take it. `why` is one short
    word for a screen: timeout, refused, http, nonsense, unverified,
    waiting, effects."""

    def __init__(self, why: str, detail: str = ""):
        super().__init__(f"{why}{': ' + detail if detail else ''}")
        self.why = why


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None                      # the lamp's own address, or nowhere


def clean_look(look) -> dict | None:
    """A look in the one shape it is known to have, or None."""
    if not isinstance(look, dict):
        return None
    if look.get("on") is False:
        return {"on": False}
    color, bri = look.get("color"), look.get("brightness")
    motion, speed = look.get("motion", "steady"), look.get("speed")
    if (not isinstance(color, (list, tuple)) or len(color) != 3
            or not all(isinstance(c, int) and not isinstance(c, bool) and 0 <= c <= 255 for c in color)):
        return None
    if not isinstance(bri, (int, float)) or isinstance(bri, bool) or not 0 < bri <= 100:
        return None
    if motion not in MOTIONS:
        return None
    if speed is not None and (not isinstance(speed, (int, float)) or isinstance(speed, bool) or not 0 <= speed <= 100):
        return None
    out = {"on": True, "color": [int(c) for c in color], "brightness": float(bri), "motion": motion}
    if speed is not None:
        out["speed"] = float(speed)
    return out


class WLED:
    def __init__(self, host: str, port: int = 80, *, timeout: float = TIMEOUT_S, retries: int = RETRIES,
                 clock=time.monotonic, wall=time.time, sleep=time.sleep):
        if not isinstance(host, str) or not HOST.fullmatch(host) or not 0 < int(port) < 65536:
            raise ValueError("a lamp is one host name or address, and a port")
        self.base = f"http://{host}:{int(port)}"
        self.timeout, self.retries = timeout, max(0, int(retries))
        self.clock, self.wall, self.sleep = clock, wall, sleep
        self._open = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect()).open
        self.connected = False
        self.effects: dict[str, int] = {}        # name -> the lamp's own number for it
        self.segments: list[int] = []            # the segments it has, by id
        self.info: dict = {}
        self.timer_was: dict = {}                # the lamp's own timer settings, to hand back
        self.applied: dict | None = None         # the last write the lamp confirmed
        self.last_ok: float | None = None        # wall clock: the last time it answered
        self.last_error = ""
        self.fails = 0
        self.next_try = 0.0
        self.requests = 0                        # how many were sent, for the tests and the card

    # ── one request ──────────────────────────────────────────────────────

    def ready(self, now: float | None = None) -> bool:
        """Whether the lamp may be spoken to now, or is being left alone
        after failing."""
        return (self.clock() if now is None else now) >= self.next_try

    def _call(self, path: str, body: dict | None = None):
        if path not in PATHS:
            raise WLEDError("refused", "not a path of this lamp")
        if not self.ready():
            raise WLEDError("waiting")
        data = None if body is None else json.dumps(body, separators=(",", ":")).encode()
        why, detail = "timeout", ""
        for attempt in range(1 + self.retries):
            if attempt:
                self.sleep(RETRY_WAIT_S * 2 ** (attempt - 1))
            self.requests += 1
            try:
                req = urllib.request.Request(self.base + path, data=data,
                                             headers={"Content-Type": "application/json"} if data else {})
                with self._open(req, timeout=self.timeout) as r:
                    raw = r.read(MAX_ANSWER + 1)
                if len(raw) > MAX_ANSWER:
                    raise ValueError("too long")
                got = json.loads(raw)
            except urllib.error.HTTPError as e:
                why, detail = "http", str(e.code)
                e.close()
                if e.code < 500:
                    break                        # asking again would get the same answer
                continue
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
                reason = getattr(e, "reason", e)
                why = "timeout" if isinstance(reason, TimeoutError) or "timed out" in str(reason) else "refused"
                detail = type(reason).__name__
                continue
            except ValueError:
                why, detail = "nonsense", ""
                continue
            self.fails, self.last_error, self.next_try = 0, "", 0.0
            self.last_ok = self.wall()
            return got
        self.fails += 1
        self.last_error = why
        self.connected = False
        self.applied = None
        self.next_try = self.clock() + min(BACKOFF_MAX_S, BACKOFF_S * 2 ** (self.fails - 1))
        raise WLEDError(why, detail)

    # ── what the lamp is ─────────────────────────────────────────────────

    def connect(self) -> dict:
        """Learn the lamp: what it is, the effects it has by name, and its
        segments. Asked again after every failure and every restart of the
        lamp, since a new firmware numbers its effects anew."""
        info = self._call("/json/info")
        names = self._call("/json/effects")
        state = self._call("/json/state")
        if not isinstance(info, dict) or not isinstance(names, list) or not isinstance(state, dict):
            raise self._bad("nonsense")
        self.effects = {n: i for i, n in reversed(list(enumerate(names))) if isinstance(n, str) and n}
        self.segments = [g["id"] for g in state.get("seg") or []
                         if isinstance(g, dict) and isinstance(g.get("id"), int)
                         and (g.get("stop") or 0) > (g.get("start") or 0)]
        if not self.segments or "Solid" not in self.effects:
            raise self._bad("effects")
        if not self.timer_was:
            nl = state.get("nl") if isinstance(state.get("nl"), dict) else {}
            self.timer_was = {k: nl[k] for k in ("dur", "mode", "tbri") if isinstance(nl.get(k), int)}
        self.info = self._info(info)
        self.connected = True
        self.applied = None
        return self.info

    def _bad(self, why: str) -> WLEDError:
        self.connected = False
        self.fails += 1
        self.last_error = why
        self.next_try = self.clock() + min(BACKOFF_MAX_S, BACKOFF_S * 2 ** (self.fails - 1))
        return WLEDError(why)

    @staticmethod
    def _info(info: dict) -> dict:
        leds = info.get("leds") if isinstance(info.get("leds"), dict) else {}
        wifi = info.get("wifi") if isinstance(info.get("wifi"), dict) else {}
        def num(v):
            return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        return {"firmware": str(info.get("ver") or "")[:32], "chip": str(info.get("arch") or "")[:16],
                "uptime_s": num(info.get("uptime")), "leds": num(leds.get("count")),
                "power_ma": num(leds.get("pwr")), "limit_ma": num(leds.get("maxpwr")),
                "signal_pct": num(wifi.get("signal"))}

    def look_again(self) -> bool:
        """Read what the lamp is again. True when it has restarted since the
        last look (its uptime went backwards): what it showed is gone."""
        before = self.info.get("uptime_s")
        info = self._call("/json/info")
        if not isinstance(info, dict):
            raise self._bad("nonsense")
        self.info = self._info(info)
        now = self.info.get("uptime_s")
        restarted = isinstance(before, (int, float)) and isinstance(now, (int, float)) and now < before
        if restarted:
            self.connected = False
            self.applied = None
        return restarted

    def effect_for(self, motion: str) -> tuple[int, str]:
        """The lamp's number and name for a way of moving: the first of its
        candidates the lamp has, and Solid when it has none of them."""
        for name in MOTIONS[motion]["effects"]:
            if name in self.effects:
                return self.effects[name], name
        return self.effects["Solid"], "Solid"

    def motions(self) -> dict:
        """Which effect each way of moving became on this lamp, for a screen."""
        return {m: self.effect_for(m)[1] for m in MOTIONS} if self.connected else {}

    # ── a look, on the lamp ──────────────────────────────────────────────

    def _wire(self, look: dict) -> dict:
        if not look.get("on", True):
            return {"on": False}
        m = MOTIONS[look["motion"]]
        fx, _ = self.effect_for(look["motion"])
        speed = look.get("speed")
        sx = m["speed"] if speed is None else round(float(speed) * 2.55)
        color = [int(c) for c in look["color"]]
        second = [round(c * CHASE_FLOOR) for c in color] if look["motion"] == "chase" else [0, 0, 0]
        return {"on": True, "bri": max(1, min(255, round(float(look["brightness"]) * 2.55))),
                "seg": [{"id": i, "on": True, "frz": False, "fx": fx, "sx": max(0, min(255, sx)), "ix": m["depth"],
                         "pal": 0, "col": [color, second, [0, 0, 0]]} for i in self.segments]}

    @staticmethod
    def _agrees(state, wire: dict) -> bool:
        """Whether a state the lamp gave is the one that was asked for."""
        if not isinstance(state, dict) or state.get("on") is not wire["on"]:
            return False
        if not wire["on"]:
            return True
        if state.get("bri") != wire["bri"]:
            return False
        segs = {g.get("id"): g for g in state.get("seg") or [] if isinstance(g, dict)}
        for want in wire["seg"]:
            got = segs.get(want["id"])
            if not got or got.get("on") is False:
                return False
            if any(got.get(k) != want[k] for k in ("fx", "sx", "ix", "pal")):
                return False
            col = got.get("col") or []
            if [list(c[:3]) for c in col[:2] if isinstance(c, list)] != want["col"][:2]:
                return False
        return True

    def apply(self, look: dict, *, fade_ds: int = 4, force: bool = False) -> bool:
        """Put a look on the lamp and see that it took. False when the lamp
        already shows it and nothing was sent. `fade_ds` is how long the
        change takes, in tenths of a second, for this change only."""
        want = clean_look(look)
        if want is None:
            raise ValueError("not a look")
        if not self.connected:
            self.connect()
        wire = self._wire(want)
        if not force and wire == self.applied:
            return False
        got = self._call("/json/state", dict(wire, tt=max(0, min(50, int(fade_ds))), v=True))
        if not self._agrees(got, wire):
            got = self._call("/json/state")          # asked once more: an answer may trail a change
            if not self._agrees(got, wire):
                # It answered and did not take it. Counted as a failure like
                # any other: it is learned again and left alone for a while,
                # and nothing above is told that the look is on.
                self.applied = None
                raise self._bad("unverified")
        self.applied = wire
        return True

    def off(self) -> bool:
        return self.apply({"on": False})

    def read(self) -> dict:
        """What the lamp says it is showing now."""
        got = self._call("/json/state")
        if not isinstance(got, dict):
            raise self._bad("nonsense")
        return got

    def shows(self, state: dict | None = None) -> bool:
        """Whether the lamp still shows what was last put on it. False after
        its restart, or when somebody set it by hand from its own page."""
        if self.applied is None:
            return False
        return self._agrees(self.read() if state is None else state, self.applied)

    # ── what the lamp showed before, kept and given back ─────────────────

    def snapshot(self) -> dict:
        """What the lamp shows now, in the shape it can be given back in."""
        s = self.read()
        nl = s.get("nl") if isinstance(s.get("nl"), dict) else {}
        return {"on": bool(s.get("on")), "bri": s.get("bri") if isinstance(s.get("bri"), int) else 128,
                "nl": {k: nl[k] for k in ("on", "dur", "mode", "tbri") if k in nl and k != "rem"},
                "seg": [{k: g[k] for k in SEGMENT_KEEP if k in g}
                        for g in s.get("seg") or [] if isinstance(g, dict) and isinstance(g.get("id"), int)]}

    def restore(self, snap: dict) -> None:
        """Give the lamp back what snapshot() kept. What is put on it by
        apply() afterwards is sent whole again."""
        if not isinstance(snap, dict) or not isinstance(snap.get("seg"), list):
            raise ValueError("not a snapshot")
        self.applied = None
        body = {"on": bool(snap.get("on")), "bri": snap.get("bri", 128), "seg": snap["seg"], "tt": 4}
        if isinstance(snap.get("nl"), dict) and snap["nl"]:
            body["nl"] = snap["nl"]
        self._call("/json/state", body)

    # ── the lamp's own timer: dark when nobody speaks to it ──────────────

    def arm(self, minutes: int = 1) -> bool:
        """Start the lamp's own timer afresh: in `minutes` it turns itself
        off, unless this is called again first. Stock WLED (its "timed
        light"), no firmware of ours. It restarts only when it has seen
        "off" first, so this is two requests with a moment between."""
        self._call("/json/state", {"nl": {"on": False}})
        self.sleep(REARM_GAP_S)
        got = self._call("/json/state", {"nl": {"on": True, "dur": max(1, min(255, int(minutes))),
                                                "mode": 0, "tbri": 0}, "v": True})
        nl = got.get("nl") if isinstance(got, dict) else None
        return isinstance(nl, dict) and nl.get("on") is True

    def disarm(self) -> None:
        """Stop the timer, and leave its settings as the lamp had them."""
        self._call("/json/state", {"nl": dict({"on": False}, **self.timer_was)})

    # ── for a screen ─────────────────────────────────────────────────────

    def health(self) -> dict:
        wait = max(0.0, self.next_try - self.clock())
        return dict(self.info if self.connected else {}, online=self.connected and not self.fails,
                    last_ok=self.last_ok, last_error=self.last_error, failures=self.fails,
                    retry_in_s=round(wait, 1), motions=self.motions())
