#!/usr/bin/env python3
"""dougvoice's logic without a Pi, a HAT or a Douglas. Runs anywhere.

    python3 dougvoice/test_dougvoice.py
"""

import asyncio
import importlib.util
import os
import pathlib
import sys

FAILS = 0


def check(name, got, want):
    global FAILS
    ok = got == want
    FAILS += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: got {got!r}" + ("" if ok else f", want {want!r}"))


spec = importlib.util.spec_from_file_location(
    "dougvoice", os.path.join(os.path.dirname(os.path.abspath(__file__)), "dougvoice.py"))
dv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dv)


def flag(argv, name):
    return argv[argv.index(name) + 1] if name in argv else None


# ── satellite command line ───────────────────────────────────────────────
print("satellite argv")
a = dv.satellite_argv({})
check("listens on :10700 for Douglas", flag(a, "--uri"), "tcp://0.0.0.0:10700")
check("mic from the Whisplay card, 16 kHz mono",
      flag(a, "--mic-command"),
      "arecord -D plughw:CARD=whisplaysound,DEV=0 -r 16000 -c 1 -f S16_LE -t raw")
check("events go to the face", flag(a, "--event-uri"), "tcp://127.0.0.1:10500")
check("no wake word = no wake service (stream mode)", "--wake-uri" in a, False)
check("mode with no wake word", dv.listen_mode({"WAKE_WORD": ""}), "stream")
w = dv.satellite_argv({"WAKE_WORD": "ok_nabu", "MIC_VOLUME": "2.0",
                       "SATELLITE_EXTRA_ARGS": "--debug --awake-wav '/a b.wav'"})
check("wake word points the satellite at the face's shim, not openWakeWord",
      flag(w, "--wake-uri"), "tcp://127.0.0.1:10400")
check("wake word name passed", flag(w, "--wake-word-name"), "ok_nabu")
check("mic volume passed", flag(w, "--mic-volume-multiplier"), "2.0")
check("extra args shell-split", w[-3:], ["--debug", "--awake-wav", "/a b.wav"])
check("openWakeWord stays on loopback behind the shim",
      flag(dv.wake_argv({"WAKE_WORD": "hey_jarvis"}), "--uri"), "tcp://127.0.0.1:10401")
check("douglas-agent url",
      dv.douglas_url({"DOUGLAS_AGENT_TOKEN": "t0k"}, "/ptt"), "http://douglas:9111/ptt?token=t0k")

# ── state ────────────────────────────────────────────────────────────────
print("state tracker")
T = dv.StateTracker()
check("nothing heard yet = idle (no token, satellite only)", T.current(0), "idle")
T.event("satellite-disconnected", 1)
check("satellite dropped = offline", T.current(1), "offline")
T.event("satellite-connected", 2)
T.event("streaming-start", 2.1)
check("streaming-start is not the user talking", T.current(2.1), "idle")
T.event("detection", 3)
check("detection = listening", T.current(3), "listening")
T.event("transcript", 5)
check("transcript = thinking", T.current(5), "thinking")
T.event("synthesize", 7)
check("synthesize = speaking", T.current(7), "speaking")
T.event("played", 9)
check("played = idle", T.current(9), "idle")
T.event("transcript", 10)
check("a lost 'played' cannot pin the face", T.current(10 + 46), "idle")

print("state tracker with Douglas")
T = dv.StateTracker()
T.douglas(None, 0)
check("token but Douglas never answered = offline", T.current(0), "offline")
T.douglas({"state": "idle", "satellite": True}, 1)
check("Douglas idle", T.current(1), "idle")
T.hint("listening", 2)                          # button press
T.douglas({"state": "idle", "satellite": True}, 2.5)
check("Douglas's unchanged idle does not overrule a fresh press", T.current(2.5), "listening")
T.douglas({"state": "thinking", "satellite": True}, 4)
check("Douglas's change wins", T.current(4), "thinking")
T.douglas({"state": "speaking", "satellite": True}, 5)
T.event("played", 6)
check("newer local event wins over older remote", T.current(6), "idle")
T.douglas({"state": "listening", "satellite": True}, 7)
T.hint("thinking", 8)
T.douglas({"state": "listening", "satellite": True}, 47)
check("unconfirmed hint still newer", T.current(47), "thinking")
T.douglas({"state": "listening", "satellite": True}, 54)
check("expired hint falls back to Douglas, not idle", T.current(54), "listening")
check("polls stop answering = offline", T.current(54 + dv.DOUGLAS_TIMEOUT_S + 1), "offline")
T.douglas({"state": "absent", "satellite": False}, 60)
check("no pipeline on Douglas = offline", T.current(60), "offline")
T.douglas({"state": "idle", "satellite": False}, 61)
check("pipeline not connected to the satellite = offline", T.current(61), "offline")
T.douglas({"state": "idle", "satellite": True}, 62)
check("and back", T.current(62), "idle")
T.douglas({"state": "weird", "satellite": True}, 63)
check("unknown state from Douglas is ignored", T.current(63), "idle")

print("what this microphone is being used for")
HOUSE = {"mode": "recording", "mic": "session", "muted": False, "session": {"scope": "house", "state": "recording", "fed": True}}
check("a meeting recorded with the house's microphones: recording", dv.mic_of(HOUSE), "recording")
check("paused", dv.mic_of({**HOUSE, "mode": "recording_paused", "session": {"scope": "house", "state": "paused"}}), "paused")
check("a stopped or unknown house session does not light the recording indicator",
      [dv.mic_of({**HOUSE, "session": {"scope": "house", "state": state}})
       for state in ("stopped", "processing", None)], [None, None, None])
check("one recorded by a phone has the phone's microphone, not this one",
      dv.mic_of({"mode": "recording", "mic": "", "muted": False, "session": {"scope": "phone", "state": "recording"}}), None)
check("muted", dv.mic_of({"mode": "muted", "mic": "", "muted": True}), "muted")
check("muted, and a meeting with the house's microphones all the same: it is the recording that is said",
      dv.mic_of({**HOUSE, "muted": True}), "recording")
check("nothing of the kind", dv.mic_of({"mode": "standby", "mic": "wake", "muted": False}), None)
check("an older Douglas, or anything not in its shape, says nothing",
      [dv.mic_of(a) for a in (None, "recording", [], {"session": "house"}, {"muted": "yes"}, {"session": {"scope": 1}})],
      [None] * 6)
T = dv.StateTracker()
T.douglas({"state": "idle", "satellite": True, "audio": HOUSE}, 100)
check("Douglas says a meeting is being recorded here: the face says so", T.current(100), "recording")
T.hint("listening", 101)
T.event("synthesize", 101.5)
check("and nothing here overrules it: not a press, not the satellite", T.current(102), "recording")
T.douglas({"state": "idle", "satellite": True,
           "audio": {**HOUSE, "mode": "recording_paused", "session": {"scope": "house", "state": "paused"}}}, 103)
check("paused", T.current(103), "paused")
check("Douglas no longer answering is still offline: what he last said is not kept up",
      T.current(103 + dv.DOUGLAS_TIMEOUT_S + 1), "offline")
T = dv.StateTracker()
T.douglas({"state": "idle", "satellite": True, "audio": HOUSE}, 200)
T.douglas({"state": "idle", "satellite": True, "audio": {"mode": "standby", "mic": "", "muted": False}}, 201)
check("the meeting over: idle again", T.current(201), "idle")
T.douglas({"state": "idle", "satellite": True, "audio": {"mode": "muted", "mic": "", "muted": True}}, 202)
check("muted", T.current(202), "muted")
T.douglas({"state": "speaking", "satellite": True, "audio": {"mode": "speaking", "mic": "", "muted": True}}, 203)
check("muted, he may still speak: that is what shows", T.current(203), "speaking")
T.douglas({"state": "idle", "satellite": True, "audio": {"mode": "muted", "mic": "", "muted": True}}, 204)
check("and muted again when he has", T.current(204), "muted")
T.douglas({"state": "idle", "satellite": True}, 205)
check("a Douglas that says nothing about the microphone: as it always was", T.current(205), "idle")

# ── button ───────────────────────────────────────────────────────────────
print("button")
B = dv.Button("stream")
check("press while idle = start", B.press("idle", 0), "start")
check("release after a real hold = stop", B.release(2), "stop")
check("press", B.press("idle", 10), "start")
check("a brush shorter than MIN_HOLD = cancel", B.release(10.1), "cancel")
check("press while speaking = cancel (barge-in)", B.press("speaking", 20), "cancel")
check("its release sends nothing", B.release(21), None)
check("press while offline = nothing", B.press("offline", 30), None)
check("its release sends nothing", B.release(31), None)
check("release with no press = nothing", B.release(32), None)
check("press while a meeting is recorded here, paused, or muted = nothing",
      [B.press(s, 40) for s in dv.MIC_STATES], [None] * 3)
check("its release sends nothing", B.release(41), None)
W = dv.Button("wake")
check("wake mode: press = wake", W.press("idle", 0), "wake")
check("wake mode: release = nothing (VAD ends the turn)", W.release(3), None)
check("wake mode: offline = nothing", W.press("offline", 4), None)
check("wake mode: a meeting recorded here, or muted = nothing", [W.press(s, 5) for s in dv.MIC_STATES], [None] * 3)

# ── what it looks like ───────────────────────────────────────────────────
print("face")
check("rgb565 white", dv.rgb565(255, 255, 255), b"\xff\xff")
check("rgb565 pure red, high byte first", dv.rgb565(255, 0, 0), b"\xf8\x00")
check("rgb565 pure blue", dv.rgb565(0, 0, 255), b"\x00\x1f")
os.environ["DOUGVOICE_AVATAR"] = "legacy"
for s in dv.STATES:
    f = dv.render(s)
    check(f"{s}: full 240x280 RGB565 frame", len(f), 240 * 280 * 2)
    centre = (130 * 240 + 120) * 2
    want = dv.rgb565(0, 0, 0) if s == "offline" else dv.rgb565(*dv.COLOURS[s])
    check(f"{s}: centre pixel ({'ring' if s == 'offline' else 'disc'})",
          f[centre:centre + 2], want)
check("every state's word is in the font",
      all(c in dv.FONT for s in dv.STATES for c in s.upper() + "DOUGVOICE"), True)
check("frames differ per state", len({dv.render(s) for s in dv.STATES}), len(dv.STATES))
check("listening LED is steady full", dv.led_rgb("listening", 0), dv.led_rgb("listening", 0.4))
check("thinking LED breathes", dv.led_rgb("thinking", 0.3) != dv.led_rgb("thinking", 0.9), True)
check("thinking LED never goes dark",
      min(max(dv.led_rgb("thinking", t / 10)) for t in range(13)) > 0, True)
check("unknown state LED = off", dv.led_rgb("nope", 0), (0, 0, 0))
for s in dv.MIC_STATES:
    f = dv.render(s)
    check(f"{s}: full 240x280 RGB565 frame", len(f), 240 * 280 * 2)
    centre = (130 * 240 + 120) * 2
    check(f"{s}: centre pixel ({'ring' if s in dv.RINGS else 'disc'})", f[centre:centre + 2],
          dv.rgb565(0, 0, 0) if s in dv.RINGS else dv.rgb565(*dv.COLOURS[s]))
check("their words are in the font too", all(c in dv.FONT for s in dv.MIC_STATES for c in s.upper()), True)
check("and none looks like another state, or like each other",
      len({dv.render(s) for s in dv.STATES + dv.MIC_STATES}), len(dv.STATES) + 3)
check("a recording's light is red, steady and as bright as any here",
      (dv.led_rgb("recording", 0), dv.led_rgb("recording", 0.4), max(dv.led_rgb("recording", 0)) >= max(dv.led_rgb("listening", 0))),
      ((255, 0, 40), (255, 0, 40), True))
check("and is not the dim red of offline", dv.led_rgb("recording", 0) != dv.led_rgb("offline", 0), True)
check("paused: lit, and not the recording's", (max(dv.led_rgb("paused", 0)) > 0, dv.led_rgb("paused", 0) != dv.led_rgb("recording", 0)),
      (True, True))
check("muted: dark", dv.led_rgb("muted", 0), (0, 0, 0))


# ── Wyoming framing ──────────────────────────────────────────────────────
print("wyoming framing")


async def roundtrip(blob):
    r = asyncio.StreamReader()
    r.feed_data(blob)
    r.feed_eof()
    out = []
    while (ev := await dv.read_event(r)) is not None:
        out.append(ev)
    return out


blob = (dv.encode_event("transcript", {"text": "hello Douglas"})
        + dv.encode_event("audio-chunk", {"rate": 16000}, b"\x01\x02\x03\x04")
        + dv.encode_event("played"))
evs = asyncio.run(roundtrip(blob))
check("three events back", [e["type"] for e in evs], ["transcript", "audio-chunk", "played"])
check("data survives", evs[0]["data"], {"text": "hello Douglas"})
check("payload survives", evs[1]["payload"], b"\x01\x02\x03\x04")
check("re-encoding is lossless", b"".join(dv.raw_event(e) for e in evs), blob)
inline = b'{"type": "detection", "data": {"name": "ok_nabu"}}\n'
check("inline data (older peers) is read too",
      asyncio.run(roundtrip(inline))[0]["data"], {"name": "ok_nabu"})


# ── the face's event server, end to end on a real socket ────────────────
async def event_server():
    face = dv.Face.__new__(dv.Face)                  # no board, no env needed
    face.tracker = dv.StateTracker()
    srv = await asyncio.start_server(face.serve_events, "127.0.0.1", 0)
    port = srv.sockets[0].getsockname()[1]
    _, w = await asyncio.open_connection("127.0.0.1", port)
    w.write(dv.encode_event("satellite-connected") + dv.encode_event("voice-started"))
    await w.drain()
    await asyncio.sleep(0.1)
    w.close()
    srv.close()
    return face.tracker.current(face.tracker.local[1])


print("event server")
check("satellite events over TCP move the face", asyncio.run(event_server()), "listening")

async def wake_shim(with_oww):
    """satellite ⇄ shim ⇄ fake openWakeWord, then a button press."""
    got_by_oww = []

    async def oww(r, w):
        while (ev := await dv.read_event(r)) is not None:
            got_by_oww.append(ev["type"])
            if ev["type"] == "describe":
                w.write(dv.encode_event("info", {"wake": [{"name": "openwakeword"}]}))
                await w.drain()

    up = await asyncio.start_server(oww, "127.0.0.1", 0)
    face = dv.Face.__new__(dv.Face)
    face.env = {"WAKE_WORD": "ok_nabu",
                "WAKE_PORT": str(up.sockets[0].getsockname()[1] if with_oww else 1)}
    face.wake_clients = set()
    shim = await asyncio.start_server(face.serve_wake, "127.0.0.1", 0)
    r, w = await asyncio.open_connection("127.0.0.1", shim.sockets[0].getsockname()[1])
    w.write(dv.encode_event("describe"))
    await w.drain()
    info = await asyncio.wait_for(dv.read_event(r), 2)
    w.write(dv.encode_event("audio-chunk", {"rate": 16000}, b"\0\0"))
    await w.drain()
    await asyncio.sleep(0.1)
    face.inject_detection()
    det = await asyncio.wait_for(dv.read_event(r), 2)
    w.close()
    shim.close()
    up.close()
    return info["data"]["wake"][0]["name"], det["type"], det["data"]["name"], got_by_oww


print("wake shim")
check("proxies openWakeWord, button injects a detection", asyncio.run(wake_shim(True)),
      ("openwakeword", "detection", "ok_nabu", ["describe", "audio-chunk"]))
check("without openWakeWord it answers describe itself; button still wakes",
      asyncio.run(wake_shim(False))[:3], ("dougvoice-button", "detection", "ok_nabu"))

os.environ.pop("DOUGVOICE_AVATAR", None)
portrait = (pathlib.Path(dv.__file__).parent / "douglas-robot.rgb565").read_bytes()
check("robot portrait on the satellite", dv.render("idle")[:len(portrait)] == portrait, True)
for s_ in dv.MIC_STATES:
    f_ = dv.render(s_)
    check(f"{s_}: what this microphone is doing is the screen, not the robot's portrait over it",
          (f_[:len(portrait)] != portrait, len(f_)), (True, 240 * 280 * 2))
    check(f"{s_}: the centre of the screen is the ring or disc the earlier face had",
          f_[(130 * 240 + 120) * 2:(130 * 240 + 120) * 2 + 2],
          dv.rgb565(0, 0, 0) if s_ in dv.RINGS else dv.rgb565(*dv.COLOURS[s_]))

visual = dv.StateTracker()
visual.douglas({"state":"idle", "pending": True, "satellite":True}, 10)
check("approval is a visual hint, not a button state", (visual.visual(10), visual.current(10)), ("approval","idle"))
visual.douglas({"state":"idle", "avatar_error":True, "satellite":True}, 11)
check("error is a visual hint", visual.visual(11), "error")
check("a stale error is no longer shown", visual.visual(14), "idle")
check("recording is told apart from every other screen, the idle robot included",
      len({dv.render(s_) for s_ in dv.STATES + dv.MIC_STATES}), len(dv.STATES) + 3)

visual.douglas({"state":"speaking", "pending":True, "satellite":True,
                "audio":{"muted":True}}, 20, "recording")
check("independent indicators during speech", (visual.visual(20),visual.signals(20)),
      ("speaking",("recording",True,True)))
visual.douglas({"state":"thinking", "pending":False, "satellite":True}, 21, "paused")
check("approval resolves while recording is paused", (visual.visual(21),visual.signals(21)),
      ("thinking",("paused",False,False)))
visual.douglas({"state":"idle", "avatar_completed":True, "satellite":True}, 22)
check("completion ends even if no fresh poll arrives", (visual.visual(22),visual.visual(25)),("completed","idle"))
visual.event("satellite-disconnected", 26)
check("offline clears indications", (visual.visual(26),visual.signals(26)), ("offline",("",False,False)))
visual.douglas({"state":"idle", "satellite":True}, 27)
check("reconnected idle", visual.visual(27), "idle")
check("dimmed offline portrait", dv.render("offline")[:len(portrait)] != portrait, True)
check("both tips pulse while body is available", dv.antenna_band(portrait,.2) != dv.antenna_band(portrait,.9), True)
check("recording, mute and approval can share one strip",len(dv.indicator_strip("recording",True,True)),240*16*2)

# ── what this microphone is doing is what the screen says ────────────────
print("the microphone's state overrides the expression")
PAUSED = {**HOUSE, "mode": "recording_paused", "session": {"scope": "house", "state": "paused"}}
MUTED = {"mode": "muted", "mic": "", "muted": True}
busy = {"pending": True, "avatar_error": True, "avatar_completed": True, "satellite": True}
for name, audio, want in (("recording", HOUSE, "recording"), ("paused", PAUSED, "paused"), ("muted", MUTED, "muted")):
    V = dv.StateTracker()
    V.douglas({"state": "idle", "audio": audio, **busy}, 300)
    check(f"{name}: the screen says so over an approval, an error and a completion",
          (V.visual(300), V.current(300)), (want, want))
    V.douglas({"state": "idle", "audio": audio, "satellite": True}, 301)
    check(f"{name}: and over the quiet robot", V.visual(301), want)
    check(f"{name}: a press of the button is not heard",
          (dv.Button("stream").press(V.visual(301), 302), dv.Button("wake").press(V.visual(301), 302)), (None, None))
V = dv.StateTracker()
V.douglas({"state": "speaking", "audio": MUTED, "satellite": True}, 310)
check("muted, he may still speak: the same as current() says", (V.visual(310), V.current(310)), ("speaking", "speaking"))
V.douglas({"state": "thinking", "audio": HOUSE, "satellite": True}, 311)
check("a turn in hand does not overrule a recording", V.visual(311), "recording")
check("Douglas no longer answering: offline, not a recording last heard of",
      V.visual(311 + dv.DOUGLAS_TIMEOUT_S + 1), "offline")
V.douglas({"state": "idle", "satellite": True}, 330)
check("the meeting over: the robot's own expression again", V.visual(330), "idle")


# ── the draw loop, on a board that records what it is told ──────────────
class FakeBoard:
    """What the Whisplay driver is, as far as the face can tell: it keeps
    what was drawn and what the LED was set to, and fails when told to."""

    def __init__(self, fail_next=0, fail_always=False):
        self.draws, self.rgbs = [], []
        self.fail_next, self.fail_always, self.calls = fail_next, fail_always, 0

    def set_backlight(self, _v): pass
    def on_button_press(self, _cb): pass
    def on_button_release(self, _cb): pass

    def set_rgb(self, *rgb):
        self.rgbs.append(rgb)

    def draw_image(self, x, y, w, h, data):
        self.calls += 1
        if self.fail_always or self.fail_next:
            self.fail_next = max(0, self.fail_next - 1)
            raise OSError("SPI transfer failed")
        self.draws.append((x, y, w, h, bytes(data)))


def make_face(board, poses=False):
    real, dv.open_board = dv.open_board, lambda _env: board
    try:
        env = {"DOUGVOICE_REDUCED_MOTION": "0" if poses else "1"}
        return dv.Face(env)
    finally:
        dv.open_board = real


def screen(board):
    """The last whole-screen frame, and the last LED value."""
    whole = [d[4] for d in board.draws if d[:4] == (0, 0, 240, 280)]
    return (whole[-1] if whole else None), (board.rgbs[-1] if board.rgbs else None)


def feed(face, state, audio=None, **more):
    voice = {"state": state, "satellite": True, **more}
    if audio:
        voice["audio"] = audio
    face.tracker.douglas(voice, dv.time.monotonic())


async def running(face, script):
    """The face's own tasks, as run() starts them, while `script` plays the
    part of Douglas."""
    tasks = [asyncio.ensure_future(face.display()), asyncio.ensure_future(face.led_loop())]
    try:
        return await script()
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


SETTLE = 0.45


async def through_the_states():
    board = FakeBoard()
    face = make_face(board)
    seen = []

    async def script():
        for name, audio, shows in (("idle", None, "idle"), ("recording", HOUSE, "recording"),
                                   ("paused", PAUSED, "paused"), ("muted", MUTED, "muted"),
                                   ("recording", HOUSE, "recording"), ("idle", None, "idle")):
            feed(face, "idle", audio)
            await asyncio.sleep(SETTLE)
            frame, rgb = screen(board)
            seen.append((name, frame == dv.render(shows), rgb == dv.led_rgb(shows, 0)))
    await running(face, script)
    return seen, board


print("the draw loop: idle, recording, paused, muted, idle")
seen, board = asyncio.run(through_the_states())
for name, frame_ok, led_ok in seen:
    check(f"{name}: the whole screen is that state's frame", frame_ok, True)
    check(f"{name}: and the LED follows", led_ok, True)
frame, _ = screen(board)
check("a recording is a full red disc and not a smiling robot",
      (dv.render("recording")[(130 * 240 + 120) * 2:][:2], dv.render("recording")[:len(portrait)] == portrait),
      (dv.rgb565(*dv.COLOURS["recording"]), False))
check("the recording's strip is still drawn under it",
      any(d[:4] == (0, 262, 240, 16) and d[4] == dv.indicator_strip("recording", False, False) for d in board.draws), True)


async def recording_with_an_approval_waiting():
    board = FakeBoard()
    face = make_face(board)

    async def script():
        feed(face, "idle", HOUSE, pending=True)
        await asyncio.sleep(SETTLE)
        face.tracker.douglas({"state": "idle", "satellite": True, "audio": HOUSE, "pending": True}, dv.time.monotonic(), "recording")
        await asyncio.sleep(SETTLE)
    await running(face, script)
    return board


board = asyncio.run(recording_with_an_approval_waiting())
check("a recording with an approval waiting: the red disc, the strip says both, no glow where there is no antenna",
      (screen(board)[0] == dv.render("recording"),
       any(d[:4] == (0, 262, 240, 16) and d[4] == dv.indicator_strip("recording", False, True) for d in board.draws),
       len([d for d in board.draws if d[:4] == (0, 0, 240, 24)])), (True, True, 0))


async def with_the_real_poses():
    board = FakeBoard()
    face = make_face(board, poses=True)

    async def script():
        feed(face, "thinking")
        await asyncio.sleep(SETTLE)
        feed(face, "idle", HOUSE)
        await asyncio.sleep(SETTLE)
        return screen(board)
    return await running(face, script)


frame, rgb = asyncio.run(with_the_real_poses())
check("thinking with the poses on, then a recording: the red disc and the red light",
      (frame == dv.render("recording"), rgb), (True, dv.led_rgb("recording", 0)))

print("a display that fails")
dv.LCD_BACKOFF_S = 0.05


async def transient(fail_next, feeds):
    board = FakeBoard(fail_next=fail_next)
    face = make_face(board)
    marks = []

    async def script():
        for audio, wait in feeds:
            feed(face, "idle", audio)
            await asyncio.sleep(wait)
            marks.append(screen(board) + (len(board.rgbs),))
    await running(face, script)
    return board, marks


board, marks = asyncio.run(transient(2, [(HOUSE, 1.0), (None, 1.0)]))
check("an error twice running does not stop the screen: the recording frame comes",
      marks[0][0] == dv.render("recording"), True)
check("and the light was red", marks[0][1], dv.led_rgb("recording", 0))
check("the recording over: the screen is the idle robot, not a stale recording",
      marks[1][0] == dv.render("idle"), True)
check("and the light is the idle one", marks[1][1], dv.led_rgb("idle", 0))

dv.LCD_RETRIES = 50                       # a long outage: the LED must go on without the screen


async def outage():
    board = FakeBoard()
    face = make_face(board)
    log = []

    async def script():
        feed(face, "idle", HOUSE)
        await asyncio.sleep(SETTLE)
        board.fail_always = True          # the LCD goes
        feed(face, "idle")
        await asyncio.sleep(SETTLE)
        log.append(("recording over, LCD down: LED", board.rgbs[-1]))
        feed(face, "idle", HOUSE)
        await asyncio.sleep(SETTLE)
        log.append(("recording again, LCD down: LED", board.rgbs[-1]))
        feed(face, "idle", MUTED)
        await asyncio.sleep(SETTLE)
        log.append(("muted, LCD down: LED", board.rgbs[-1]))
        feed(face, "idle")
        board.fail_always = False         # the LCD comes back
        await asyncio.sleep(1.0)
        log.append(("LCD back: screen", screen(board)[0] == dv.render("idle")))
    await running(face, script)
    return log


log = asyncio.run(outage())
check("while the screen is down the LED goes on following the microphone, and the screen is put right when it is back",
      log, [("recording over, LCD down: LED", dv.led_rgb("idle", 0)),
            ("recording again, LCD down: LED", dv.led_rgb("recording", 0)),
            ("muted, LCD down: LED", dv.led_rgb("muted", 0)),
            ("LCD back: screen", True)])

dv.LCD_RETRIES = 2
dv.LCD_STABLE_S = 0.3


async def stable_between():
    board = FakeBoard(fail_next=1)
    face = make_face(board)
    out = []

    async def script():
        feed(face, "idle")
        await asyncio.sleep(0.8)          # recovered, and running for longer than LCD_STABLE_S
        board.fail_next = 1
        feed(face, "idle", HOUSE)
        await asyncio.sleep(0.8)
        out.append(screen(board)[0] == dv.render("recording"))
    await running(face, script)
    return out


check("failures far apart are each the first: one retry each is enough to go on", asyncio.run(stable_between()), [True])

dv.LCD_RETRIES = 4


async def hopeless():
    board = FakeBoard(fail_always=True)
    face = make_face(board)
    try:
        await asyncio.wait_for(face.display(), 10)
    except OSError:
        return "re-raised", board.calls
    return "returned", board.calls


check("a screen that never comes back ends the process, for systemd to restart, after LCD_RETRIES tries",
      asyncio.run(hopeless()), ("re-raised", 4))

print("dougvoice tests passed" if not FAILS else f"{FAILS} FAILED")
sys.exit(1 if FAILS else 0)
