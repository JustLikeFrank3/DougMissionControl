#!/usr/bin/env bash
# Pins linux/media-agent.py's ddcutil parsing against real `ddcutil detect
# --brief` layouts, with ddcutil stubbed — the parser is the half that failed
# silently in the field, because every error path collapses to an empty
# monitor list and SCREENS renders that identically to "no monitors here".
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

python3 - "$repo_dir" <<'PY'
import importlib.util
import json
import sys
import time

spec = importlib.util.spec_from_file_location(
    "media_agent", f"{sys.argv[1]}/linux/media-agent.py")
ma = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ma)

failures = []

# The capabilities probe spawns a background thread and is exercised on its own
# at the end. Everywhere else it is stubbed off, so no probe races an assertion
# or leaves a cached answer behind for the next section to trip over.
real_cached_inputs = ma._cached_inputs
ma._cached_inputs = lambda bus: None


def detect(text):
    """Run _detect() with ddcutil stubbed to return `text`."""
    ma._buses = None
    ma._last_error = None
    ma._ddcutil = lambda args, timeout=10, quiet=False: text
    return ma._detect()


def check(name, got, want):
    if got != want:
        failures.append(f"{name}\n     got:  {got}\n     want: {want}")


# The layout ddcutil actually emits: the bus path sits mid-line after
# "I2C bus:", not at the start of it. Anchoring to the start of the line found
# nothing and returned [] on a machine where DDC worked perfectly.
check("brief layout", detect("""Display 1
   I2C bus:  /dev/i2c-4
   DRM connector: card1-DP-1
   Monitor:  DEL:DELL U2415:7MT018AK0DPL

Display 2
   I2C bus:  /dev/i2c-5
   Monitor:  ACM:VG270U:0x12345678
"""), [{"bus": "4", "model": "DELL U2415", "connector": "card1-DP-1"},
       {"bus": "5", "model": "VG270U", "connector": ""}])

# An EDID synopsis block interleaves "Model:" lines that must not be mistaken
# for the "Monitor:" line the model is read from.
check("edid synopsis", detect("""Display 1
   I2C bus:  /dev/i2c-7
   EDID synopsis:
      Mfg id:    GSM
      Model:     WRONG VALUE
   Monitor:  GSM:LG ULTRAWIDE:0001
"""), [{"bus": "7", "model": "LG ULTRAWIDE", "connector": ""}])

# A bare path is still accepted, so the fix is a widening and not a swap.
check("bare path", detect("""Display 1
   /dev/i2c-4
   Monitor:  DEL:DELL U2415:7MT
"""), [{"bus": "4", "model": "DELL U2415", "connector": ""}])

check("no displays", detect(""), [])

# An empty result must not be cached: the unit starts at boot under linger,
# possibly before the i2c group or the GPU driver is ready, and caching []
# there would keep SCREENS dark until someone restarted the service.
ma._buses = None
ma._last_error = None
ma._ddcutil = lambda args, timeout=10, quiet=False: ""
ma._detect()
ma._ddcutil = lambda args, timeout=10, quiet=False: """Display 1
   I2C bus:  /dev/i2c-3
   Monitor:  DEL:DELL:X
"""
if ma._detect() != [{"bus": "3", "model": "DELL", "connector": ""}]:
    failures.append("empty detection was cached; a later probe could not recover")

# An empty monitor list has to say why, or a blank SCREENS is undiagnosable.
ma._buses = None
ma._last_error = "ddcutil: permission denied opening /dev/i2c-4"
ma._ddcutil = lambda args, timeout=10, quiet=False: ""
payload = ma.monitors()
if payload.get("monitors") != []:
    failures.append(f"expected no monitors, got {payload}")
if "permission denied" not in (payload.get("reason") or ""):
    failures.append(f"empty monitor list lost its reason: {payload}")

# --- geometry: resolution, desktop order, and what happens without either ---

# DRM spells a connector "card1-HDMI-A-1" where xrandr says "HDMI-1", and
# amdgpu says "DisplayPort-1" where DRM says "DP-1". Same port either way.
for drm, server in [("card1-HDMI-A-1", "HDMI-1"), ("card1-DP-1", "DP-1"),
                    ("card1-DP-1", "DisplayPort-1"), ("card1-HDMI-A-1", "HDMI-A-1")]:
    if ma._conn_key(drm) != ma._conn_key(server):
        failures.append(f"connector {drm} did not match {server}")


class _Ran:
    def __init__(self, stdout):
        self.returncode, self.stdout, self.stderr = 0, stdout, ""


def monitors_with(xrandr, buses):
    ma._buses = [dict(b) for b in buses]
    ma._last_error = None
    ma._ddcutil = lambda args, timeout=10, quiet=False: "VCP 60 SNC x12"
    if xrandr is None:
        def boom(*a, **k):
            raise FileNotFoundError("xrandr")
        ma.subprocess.run = boom
    else:
        ma.subprocess.run = lambda *a, **k: _Ran(xrandr)
    try:
        return ma.monitors()["monitors"]
    finally:
        ma.subprocess.run = subprocess_run_real


import subprocess as _sp
subprocess_run_real = _sp.run

BUSES = [{"bus": "5", "model": "HP M32f FHD", "connector": "card1-HDMI-A-1"},
         {"bus": "6", "model": "HP M32f FHD", "connector": "card1-DP-1"}]

# ddcutil enumerates by I2C bus, which says nothing about how the desks are
# arranged. With DP physically on the left, the cards must come out DP first —
# while each card keeps the ddcutil ordinal, because POST /monitor selects by
# it and reordering the list must not redirect the buttons.
got = monitors_with("""DP-1 connected primary 1920x1080+0+0 (normal) 698mm x 392mm
HDMI-1 connected 1920x1080+1920+0 (normal) 698mm x 392mm
""", BUSES)
check("desktop order", [(m["index"], m["position"], m["x"]) for m in got],
      [(1, "LEFT", 0), (0, "RIGHT", 1920)])
if not got[0]["primary"] or got[1]["primary"]:
    failures.append(f"primary flag followed the wrong panel: {got}")

# Without a display server there is no honest answer for desktop position, so
# it must be omitted rather than invented — the panel renders what arrives.
got = monitors_with(None, BUSES)
for m in got:
    if "x" in m or m["position"] != "":
        failures.append(f"invented a desktop position with no display server: {m}")
check("order preserved without geometry", [m["index"] for m in got], [0, 1])


# The wlroots and sway paths, for compositors with no xrandr view. Same desk
# either way: DP on the left, HDMI on the right, so the ddcutil order reverses.
WLR = """HDMI-A-1 "HP Inc. HP M32f FHD 3CM30811V7"
  Enabled: yes
  Modes:
    1920x1080 px, 60.000000 Hz (preferred, current)
  Position: 1920,0
DP-1 "HP Inc. HP M32f FHD 3CM1171SHX"
  Enabled: yes
  Modes:
    1920x1080 px, 60.000000 Hz (preferred, current)
  Position: 0,0
"""
SWAY = json.dumps([
    {"name": "HDMI-A-1", "active": True,
     "rect": {"x": 1920, "y": 0, "width": 1920, "height": 1080}},
    {"name": "DP-1", "active": True, "primary": True,
     "rect": {"x": 0, "y": 0, "width": 1920, "height": 1080}}])


def monitors_from(tool, text, env=None):
    """Only `tool` answers; every other display-server query fails."""
    ma._buses = [dict(b) for b in BUSES]
    ma._last_error = None
    ma._ddcutil = lambda args, timeout=10, quiet=False: "VCP 60 SNC x12"
    ma.os.environ.pop("MON_ORDER", None)
    if env:
        ma.os.environ.update(env)

    def fake(cmd, **kw):
        class R:
            returncode, stdout, stderr = 1, "", ""
        if cmd[0] == tool:
            R.returncode, R.stdout = 0, text
        return R

    ma.subprocess.run = fake
    try:
        return ma.monitors()["monitors"]
    finally:
        ma.subprocess.run = subprocess_run_real
        ma.os.environ.pop("MON_ORDER", None)


for tool, text in [("wlr-randr", WLR), ("swaymsg", SWAY)]:
    got = monitors_from(tool, text)
    check(f"{tool} layout",
          [(m["index"], m["position"], m["x"]) for m in got],
          [(1, "LEFT", 0), (0, "RIGHT", 1920)])

# MON_ORDER is the last resort for compositors that will not say — GNOME on
# Wayland has no CLI for this. It must order the cards WITHOUT inventing an x:
# an ordinal is not a pixel offset, and the panel prints x as one.
got = monitors_from("nothing-answers", "", env={"MON_ORDER": "dp1,hdmi1"})
check("MON_ORDER labels", [(m["index"], m["position"]) for m in got],
      [(1, "LEFT"), (0, "RIGHT")])
for m in got:
    if "x" in m:
        failures.append(f"MON_ORDER leaked an ordinal as a pixel offset: {m}")

# --- the invariant that decides whether SCREENS commands the right panel ---
#
# The cards are ordered by desktop geometry, but each card carries the ddcutil
# ordinal as its "index" and POSTs that back. So for EVERY card, switching by
# its index must reach the bus of the monitor that card is labelled for. If the
# sort renumbered the cards instead, LEFT would command the right-hand panel.
def switched_bus(index):
    """Which I2C bus does monitor_switch actually write to for this index?"""
    seen = []

    def spy(args, timeout=10, quiet=False):
        if args and args[0] == "setvcp":
            seen.append(args[args.index("--bus") + 1])
            return "ok"
        return "VCP 60 SNC x12"

    ma._ddcutil = spy
    ma.monitor_switch("hdmi1", index)
    return seen


# DP on the LEFT (x=0) but SECOND in ddcutil's bus order — the arrangement
# where a renumbering bug is visible and an index-preserving sort is not.
ma._buses = [dict(b) for b in BUSES]
ma._last_error = None
ma._ddcutil = lambda args, timeout=10, quiet=False: "VCP 60 SNC x12"
ma.subprocess.run = lambda *a, **k: _Ran(
    "DP-1 connected primary 1920x1080+0+0 (normal) 698mm x 392mm\n"
    "HDMI-1 connected 1920x1080+1920+0 (normal) 698mm x 392mm\n")
cards = ma.monitors()["monitors"]
ma.subprocess.run = subprocess_run_real

bus_of = {"card1-DP-1": "6", "card1-HDMI-A-1": "5"}   # from BUSES above
want = {"LEFT": bus_of["card1-DP-1"], "RIGHT": bus_of["card1-HDMI-A-1"]}
for card in cards:
    ma._buses = [dict(b) for b in BUSES]
    got = switched_bus(card["index"])
    if got != [want[card["position"]]]:
        failures.append(
            f"the {card['position']} card (index {card['index']}) wrote to bus "
            f"{got} but that panel is on bus {want[card['position']]}")

# index -1 is "every monitor", and must reach both buses.
ma._buses = [dict(b) for b in BUSES]
if sorted(switched_bus(-1)) != ["5", "6"]:
    failures.append("index -1 did not reach every monitor")

# ── declared inputs ────────────────────────────────────────────────────────
# Which inputs a card offers. Getting this wrong is not cosmetic: the panel
# only draws buttons for inputs it believes exist, so an input left off the
# list is an input the monitor cannot be brought back to from the touchscreen.

caps = ma._parse_caps_inputs

# The raw MCCS string, which is what --brief gives. Feature 14's values must
# not be swallowed into feature 60's, or the panel offers colour presets as
# though they were inputs.
check("caps, inline MCCS", caps(
    "(prot(monitor)type(lcd)model(S27)cmds(01 02 03)"
    "vcp(02 04 14(01 05 08) 60(01 11 12 0F) AC B6)mswhql(1))"),
    ["vga", "hdmi1", "hdmi2", "dp1"])

# Codes this panel has no button for are dropped rather than rendered as a
# button that cannot be pressed.
check("caps, unknown code dropped", caps("vcp(60(01 21))"), ["vga"])

# The pretty-printed form, which some ddcutil versions emit even with --brief.
check("caps, pretty printed", caps("""Model: SAMSUNG
VCP Features:
   Feature: 60 (Input Source)
      Values:
         0f: DisplayPort-1
         11: HDMI-1
   Feature: 62 (Audio speaker volume)
      Values:
         01: Fixed
"""), ["dp1", "hdmi1"])

# A monitor that answers but declares no input list at all is "unknown", which
# the panel reads as "offer the operator's default" — never as "no inputs".
check("caps, no feature 60", caps("vcp(02 04 10 12)"), None)
check("caps, empty reply", caps(""), None)

# The probe never blocks the response: the first call reports nothing and
# starts the work, and a later poll gets the answer.
ma._caps, ma._caps_asked = {}, set()
ma._declared_inputs = lambda bus: ["dp1", "hdmi1"]
check("first call does not block", real_cached_inputs("9"), None)
for _ in range(200):
    if "9" in ma._caps:
        break
    time.sleep(0.01)
check("the probe lands in the cache", real_cached_inputs("9"), ["dp1", "hdmi1"])

# A panel that refuses caches its refusal, so it is asked exactly once and
# never again — the HP 32f takes about a minute to say no.
asked = []
ma._caps, ma._caps_asked = {}, set()
ma._declared_inputs = lambda bus: asked.append(bus)
real_cached_inputs("4")
for _ in range(200):
    if "4" in ma._caps:
        break
    time.sleep(0.01)
real_cached_inputs("4")
real_cached_inputs("4")
check("a refusal is asked once, not every poll", asked, ["4"])

# ── audio spectrum ─────────────────────────────────────────────────────────
# The band mapping exists twice - here and in AudioBridge.cs - because the
# workstation has two boots and the panel must not be able to tell which one
# measured the sound. Two implementations of one contract is exactly how a
# contract drifts, so both are held to the same properties, and both were
# checked against each other numerically when this was written (worst
# disagreement 5e-7, which is float32 rounding).

audio_map = ma._audio_map

check("64 bands out", len(audio_map([0.5] * 2049)), 64)

# A rising spectrum must give 64 distinct, rising values. Bands narrower than
# an FFT bin used to clamp to that bin on the Windows side, which made the
# first nine of them carry an identical number and moved the whole bottom of
# the display as one block.
ramp = audio_map([0.001 + i * 0.0004 for i in range(2049)])
ties = sum(1 for i in range(1, len(ramp)) if ramp[i] == ramp[i - 1])
slips = sum(1 for i in range(1, len(ramp)) if ramp[i] < ramp[i - 1])
check("no two bands share a value on a ramp", ties, 0)
check("a rising spectrum rises across the bars", slips, 0)
check("the lowest twelve bands are twelve values", len(set(ramp[:12])), 12)

# Silence is a floor, and one tone is a few bars rather than a lit-up bottom end.
check("silence maps to zero everywhere",
      any(v > 0 for v in audio_map([0.0] * 2049)), False)
spike = [0.0] * 2049
spike[400] = 1.0
check("a single tone lights a few bars", sum(1 for v in audio_map(spike) if v > 0.5) <= 4, True)

# Absent numpy is a stated fact, not a crash: the endpoint must still answer.
snap = ma.audio()
check("audio() answers the sim agent's shape",
      sorted(snap), ["active", "bands", "peak", "reason"])
check("and 64 bands even before capture starts", len(snap["bands"]), 64)

# ── speech: /speak plays PCM on the default output, and says when it cannot ──
import os, stat, subprocess, tempfile
stub = tempfile.mkdtemp()
def tool(name, body):
    path = os.path.join(stub, name)
    with open(path, "w") as f:
        f.write("#!/bin/sh\n" + body + "\n")
    os.chmod(path, 0o755)
got = os.path.join(stub, "played.raw")
tool("pactl", 'case "$1" in get-default-sink) cat "%s/sink";; get-sink-mute) cat "%s/mute";; esac' % (stub, stub))
tool("paplay", 'echo "$@" > "%s/args"; cat > "%s"' % (stub, got))
os.environ["PATH"] = stub + os.pathsep + os.environ["PATH"]
open(os.path.join(stub, "sink"), "w").write("fake_sink\n")
open(os.path.join(stub, "mute"), "w").write("Mute: no\n")
check("a sound server with an unmuted output is available",
      ma.speak_status(), {"available": True, "sink": "fake_sink"})
pcm = bytes(range(256)) * 172                      # ~1 s of 22.05 kHz mono
res = ma.speak_play(pcm, 22050, 1)
check("speech is played to the end", (res["played"], res["seconds"]), (True, 1.0))
check("exactly the bytes sent reach the player", open(got, "rb").read() == pcm, True)
check("with the format it was told", "--rate=22050 --channels=1" in open(os.path.join(stub, "args")).read(), True)
open(os.path.join(stub, "mute"), "w").write("Mute: yes\n")
check("a muted output is not available, and says why",
      ma.speak_play(pcm, 22050, 1), {"played": False, "reason": "the default output is muted"})
open(os.path.join(stub, "sink"), "w").write("")
check("no sound server is not available", ma.speak_status()["available"], False)
open(os.path.join(stub, "sink"), "w").write("fake_sink\n")
open(os.path.join(stub, "mute"), "w").write("Mute: no\n")
tool("paplay", "exec sleep 30")                    # an utterance that will not end by itself
import threading as _th
out = {}
t = _th.Thread(target=lambda: out.update(ma.speak_play(b"\x00" * 4096, 22050, 1)))
t.start()
for _ in range(100):
    if ma._speak_proc is not None:
        break
    time.sleep(0.02)
check("stop cuts a running utterance", ma.speak_stop(), {"stopped": True})
t.join(5)
check("and the play call reports it was stopped", (out.get("played"), out.get("stopped")), (False, True))
check("stop with nothing playing is a no-op", ma.speak_stop(), {"stopped": False})
check("tailnet and LAN clients are allowed, the internet is not",
      [ma.is_lan(a) for a in ("192.168.68.61", "100.64.196.84", "127.0.0.1", "8.8.8.8", "nonsense")],
      [True, True, True, False, False])

# ── plan usage ────────────────────────────────────────────────────────────
# Codex is stood in for by a program that speaks the same lines on stdio, so
# the asking itself is exercised: no ChatGPT app, sign-in or network needed.
def codex_stub(name, reply):
    path = os.path.join(stub, name)
    with open(path, "w") as f:
        f.write("#!/usr/bin/env python3\nimport json, sys, time\n"
                "open(sys.argv[0] + '.runs', 'a').write('x')\n"
                "for line in sys.stdin:\n"
                "    m = json.loads(line)\n"
                "    if m.get('method') == 'initialize':\n"
                "        print(json.dumps({'id': m['id'], 'result': {}}), flush=True)\n"
                "    elif 'id' in m:\n"
                f"        reply = {reply!r}\n"
                "        if reply == 'silence': time.sleep(30)\n"
                "        print(json.dumps({'id': m['id'], **reply}), flush=True)\n")
    os.chmod(path, 0o755)
    return path

ANSWER = {"result": {
    "accountId": "an-account-id",
    "rateLimits": {"limitId": "codex", "planType": "prolite",
                   "primary": {"usedPercent": 68, "windowDurationMins": 10080, "resetsAt": 1797657991},
                   "secondary": None, "credits": {"hasCredits": False, "unlimited": False, "balance": "0"}},
    "rateLimitsByLimitId": {
        "codex": {"limitId": "codex", "primary": {"usedPercent": 68, "windowDurationMins": 10080, "resetsAt": 1797657991}},
        "other": {"limitId": "other", "limitName": "Spark",
                  "primary": {"usedPercent": 12.34, "windowDurationMins": 300, "resetsAt": 1797640000}}},
    "rateLimitResetCredits": {"availableCount": 1, "credits": [{"id": "a-credit-id"}]}}}

os.environ["CODEX_BIN"] = codex_stub("codex-ok", ANSWER)
got = ma.chatgpt_usage()
check("ChatGPT's limits, as the card's windows",
      (got["ok"], got["plan"], [(w["label"], w["used_pct"], w["window_min"], w["resets_at"]) for w in got["windows"]]),
      (True, "prolite", [("WEEKLY", 68.0, 10080, 1797657991), ("SPARK 5 HOUR", 12.3, 300, 1797640000)]))
check("a free reset is said, an empty credit balance is not", got["extras"], [{"k": "FREE RESETS", "v": "1"}])
check("no account id and no credit id goes out", [w for w in ("an-account-id", "a-credit-id") if w in json.dumps(got)], [])
check("a window Codex did not report is absent, not zero", ma.codex_windows({"primary": None, "secondary": {}}), [])
check("windows are named as the plans name them",
      [ma._window_label(m) for m in (300, 10080, 1440, 4320, 90, None, 0)],
      ["5 HOUR", "WEEKLY", "1 DAY", "3 DAY", "90 MIN", "LIMIT", "LIMIT"])

os.environ["CODEX_BIN"] = codex_stub("codex-out", {"error": {"code": -32600,
    "message": "codex account authentication required to read rate limits"}})
got = ma.chatgpt_usage()
check("signed out is said plainly, with no numbers",
      (got["ok"], got["windows"], got["note"]), (False, [], "ChatGPT is signed out on the workstation"))

check("a Codex that never answers is given up on",
      ma._codex_ask(codex_stub("codex-mute", "silence"), "account/rateLimits/read", timeout=0.6),
      (None, "Codex did not answer"))

os.environ.pop("CODEX_BIN")
real_bins, real_path = ma.CODEX_BINS, os.environ.get("PATH", "")
ma.CODEX_BINS, os.environ["PATH"] = (), os.path.join(stub, "nowhere")
got = ma.chatgpt_usage()
check("no Codex on the machine is said, not guessed around",
      (got["ok"], got["note"]), (False, "the ChatGPT app's Codex program is not on this machine"))
ma.CODEX_BINS, os.environ["PATH"] = real_bins, real_path

# Claude Code is stood in for the same way, on its own protocol: a control
# request in, a control response out, and no prompt anywhere.
def claude_stub(name, reply):
    path = os.path.join(stub, name)
    with open(path, "w") as f:
        f.write("#!/usr/bin/env python3\nimport json, sys, time\n"
                "open(sys.argv[0] + '.runs', 'a').write('x')\n"
                "open(sys.argv[0] + '.args', 'w').write(' '.join(sys.argv[1:]))\n"
                "for line in sys.stdin:\n"
                "    m = json.loads(line)\n"
                "    if m.get('type') != 'control_request': open(sys.argv[0] + '.prompted', 'w').write(line)\n"
                "    sub, rid = m['request']['subtype'], m['request_id']\n"
                "    def say(res): print(json.dumps({'type': 'control_response', 'response': {'request_id': rid, **res}}), flush=True)\n"
                "    print(json.dumps({'type': 'system', 'subtype': 'commands_changed'}), flush=True)\n"
                "    if sub == 'initialize': say({'subtype': 'success', 'response': {}})\n"
                "    else:\n"
                f"        reply = {reply!r}\n"
                "        if reply == 'silence': time.sleep(30)\n"
                "        say(reply)\n")
    os.chmod(path, 0o755)
    return path

def claude_says(name, response):
    os.environ["CLAUDE_BIN"] = claude_stub(name, {"subtype": "success", "response": response})
    return ma.claude_usage()

ma.CLAUDE_CWD = ma.Path(stub) / "claude-cwd"
WEEK_END = "2026-12-20T05:00:00+00:00"                      # 1797742800
LIMITS = {
    "five_hour": None,
    "seven_day": {"utilization": 28, "utilization_precise": 27.1, "resets_at": WEEK_END},
    "limits": [
        {"kind": "weekly_all", "group": "weekly", "percent": 28, "percent_precise": 27.1,
         "resets_at": WEEK_END, "scope": None},
        {"kind": "weekly_scoped", "group": "weekly", "percent": 50, "percent_precise": 49.1, "resets_at": WEEK_END,
         "scope": {"model": {"id": None, "display_name": "Fable"}, "surface": None}, "scope_key": "fable"},
        {"kind": "session", "group": "session", "percent": 12, "resets_at": 1797650000, "scope": None},
        {"kind": "something_new", "group": "lunar_cycle", "percent": 5, "resets_at": None, "scope": None},
        {"kind": "weekly_all", "group": "weekly", "percent": "lots"}, "junk"],
    "extra_usage": {"is_enabled": False, "used_credits": 0.0},
    "seven_day_breakdown": {"rows": [
        {"key": "chat", "display_name": "Chats", "percent": 1}, {"key": "other", "display_name": "Other", "percent": 0},
        {"key": "claude_code", "display_name": "Claude Code", "percent": 96},
        {"key": "cowork", "display_name": "Cowork", "percent": 3}]}}
got = claude_says("claude-ok", {"subscription_type": "max", "rate_limits_available": True, "rate_limits": LIMITS,
                               "account_uuid": "an-account-id", "email": "someone@example.com"})
check("Claude's limits, in Claude's order, by the finer percentage where it gives one",
      (got["ok"], got["plan"], [(w["label"], w["used_pct"], w["window_min"], w["resets_at"]) for w in got["windows"]]),
      (True, "max", [("WEEKLY · ALL MODELS", 27.1, 10080, 1797742800), ("WEEKLY · FABLE", 49.1, 10080, 1797742800),
                     ("5 HOUR", 12.0, 300, 1797650000), ("LUNAR CYCLE", 5.0, None, None)]))
check("where the week went, largest first, and nothing for a product not used",
      got["extras"], [{"k": "CLAUDE CODE", "v": "96% of the week's use"}, {"k": "COWORK", "v": "3% of the week's use"},
                      {"k": "CHATS", "v": "1% of the week's use"}, {"k": "EXTRA USAGE", "v": "off"}])
check("no account id and no address goes out", [w for w in ("an-account-id", "someone@example.com") if w in json.dumps(got)], [])
runs = os.environ["CLAUDE_BIN"]
check("it is asked without a prompt, a kept session or the user's MCP servers",
      (os.path.exists(runs + ".prompted"), open(runs + ".args").read()),
      (False, "-p --input-format stream-json --output-format stream-json --verbose --no-session-persistence --strict-mcp-config"))

got = claude_says("claude-old", {"subscription_type": "pro", "rate_limits": {
    "five_hour": {"utilization": 6.0, "resets_at": "2026-12-19T04:00:00Z"},
    "seven_day": {"utilization": 35.0, "resets_at": WEEK_END}, "seven_day_opus": {"utilization": 0.0, "resets_at": None},
    "seven_day_sonnet": None}})
check("a Claude Code that names its limits the old way is still read",
      [(w["label"], w["used_pct"], w["window_min"], w["resets_at"]) for w in got["windows"]],
      [("5 HOUR", 6.0, 300, 1797652800), ("WEEKLY · ALL MODELS", 35.0, 10080, 1797742800), ("WEEKLY · OPUS", 0.0, 10080, None)])

got = claude_says("claude-out", {"subscription_type": None, "rate_limits_available": False, "rate_limits": None})
check("signed out is said, with the way back in",
      (got["ok"], got["windows"], got["note"]), (False, [], "Claude Code is signed out on the workstation (claude auth login)"))
got = claude_says("claude-api", {"subscription_type": "max", "rate_limits_available": False, "rate_limits": None})
check("a plan with no limits to give says so", (got["ok"], got["note"]), (False, "Claude Code gave no limits for this plan"))

os.environ["CLAUDE_BIN"] = claude_stub("claude-no", {"subtype": "error", "error": "Unknown control request"})
check("a refusal is passed on in its own words", (ma.claude_usage()["ok"], ma.claude_usage()["note"]), (False, "Unknown control request"))
check("a Claude Code that never answers is given up on",
      ma._claude_ask(claude_stub("claude-mute", "silence"), "get_usage", timeout=0.6), (None, "Claude Code did not answer"))
os.environ["CLAUDE_BIN"] = os.path.join(stub, "nowhere", "claude")
check("no Claude Code on the machine is said, not guessed around",
      (ma.claude_usage()["ok"], ma.claude_usage()["note"]), (False, "the Claude app's Claude Code program is not on this machine"))

# The newest Claude Code the app has fetched is the one asked.
os.environ.pop("CLAUDE_BIN")
real_dir = ma.CLAUDE_BIN_DIR
ma.CLAUDE_BIN_DIR = ma.Path(stub) / "claude-code"
for version in ("2.1.99", "2.1.345", "2.10.2", "2.9.40"):
    home = ma.CLAUDE_BIN_DIR / version / "abc123"
    home.mkdir(parents=True)
    (home / "claude").write_text("#!/bin/sh\n")
    (home / "claude").chmod(0o755)
check("the newest by number, not by spelling", ma._claude_bin(), str(ma.CLAUDE_BIN_DIR / "2.10.2" / "abc123" / "claude"))
ma.CLAUDE_BIN_DIR = real_dir

os.environ["CODEX_BIN"] = codex_stub("codex-count", ANSWER)
os.environ["CLAUDE_BIN"] = claude_stub("claude-count", {"subtype": "success", "response": {
    "subscription_type": "max", "rate_limits": LIMITS}})
first, again = ma.usage(), ma.usage()
check("both providers answer, Claude first", [(r["id"], r["ok"]) for r in first["providers"]], [("claude", True), ("chatgpt", True)])
check("each asked once a minute however often the card is opened",
      (again is first, len(open(os.environ["CODEX_BIN"] + ".runs").read()), len(open(os.environ["CLAUDE_BIN"] + ".runs").read())),
      (True, 1, 1))
os.environ.pop("CODEX_BIN")
os.environ.pop("CLAUDE_BIN")

if failures:
    print("FAIL: media-agent ddcutil parsing", file=sys.stderr)
    for f in failures:
        print(f"  - {f}", file=sys.stderr)
    raise SystemExit(1)
print("media-agent ddcutil parsing tests passed")
PY
