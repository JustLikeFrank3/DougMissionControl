#!/usr/bin/env python3
"""Who has the house's microphone: the voice pipeline with douglas_audio.py
wired into it. A meeting being recorded (silence in the house, no spoken
turn), one recorded with the house's own microphones (handed to the real
douglas-secretary a piece at a time), the owner's mute, and the wake word,
against the real douglas-wake with its stand-in for a model.

    python3 douglas/test_douglas_ears.py

No microphone, no model and no speaker: the sound is made here, and time
that matters to a rule is a clock the test moves. What a real room, a real
voice and openWakeWord itself do is not shown by any of it.
"""

import array
import importlib.util
import json
import math
import os
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer

FAILS = 0


def check(name, got, want):
    global FAILS
    ok = got == want
    FAILS += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: got {got!r}" + ("" if ok else f", want {want!r}"))


def until(pred, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        got = pred()
        if got:
            return got
        time.sleep(0.01)
    return pred()


tmp = tempfile.mkdtemp(prefix="de-")
voice_file = os.path.join(tmp, "run", "voice.json")
transcript_file = os.path.join(tmp, "lib", "transcript.jsonl")
sec_state = os.path.join(tmp, "sec", "state.json")
mute_file = os.path.join(tmp, "lib", "muted")
os.makedirs(os.path.dirname(sec_state))
os.environ.update({
    "VOICE_STATE_FILE": voice_file, "TRANSCRIPT_FILE": transcript_file, "VOICE_MIN_LISTEN_S": "0.1",
    "VOICE_MAX_LISTEN_S": "60", "DOUGLAS_AGENT_TOKEN": "t", "VOICE_PTT_URL": "",
    "WAKE": "0", "WAKE_BACKEND": "stand-in", "WAKE_WORD": "hey_jarvis", "WAKE_REFRACTORY_S": "2",
})
here = os.path.dirname(os.path.abspath(__file__))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(here, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


voice = load("voice", "douglas-voice.py")
agent = load("agent", "douglas-agent.py")      # the reader of what the pipeline writes
face = load("dougvoice", os.path.join("..", "dougvoice", "dougvoice.py"))   # and the reader of what the agent says


def at_the_microphone():
    """What DougVoice's own face makes of it, by way of douglas-agent."""
    return face.mic_of(agent.voice_state()["audio"])


voice.wants_change = lambda said, ask=None: False           # the questions it puts to the model on its own
voice.lookup_wanted = lambda tool, said, ask=None: None     # are stood in for: no model is reached for here
voice.HISTORY_IDLE_S = 3600.0
JOURNAL = []
voice.log = lambda msg: JOURNAL.append(str(msg))

RATE = 16000
FMT = {"rate": RATE, "width": 2, "channels": 1}


def tone(ms, amp, rate=RATE, channels=1):
    n = rate * ms // 1000
    one = [int(amp * math.sin(2 * math.pi * 440 * i / rate)) for i in range(n)]
    return array.array("h", [v for v in one for _ in range(channels)]).tobytes()


QUIET = array.array("h", [3, -3] * 800).tobytes()      # a tenth of a second of a quiet room
VOICE = tone(100, 3000)                                 # a tenth of a second of somebody speaking
WORD = tone(300, 30000)                                 # what the stand-in detector takes for the word
SECOND = VOICE * 10

NOW = [1_000_000.0]                                     # the clock the rules are held to
SENT, SEEN = [], {}


def fake_stt(audio, fmt):
    SEEN["stt"] = (len(audio), fmt)
    return "What time is it in Lisbon?"


def fake_llm(messages):
    SEEN["llm"] = SEEN.get("llm", 0) + 1
    return "It is ten past nine in Lisbon."


def fake_tts(text):
    SEEN["tts"] = text
    return b"\x00\x10" * (RATE // 10 * SEEN.get("tts_tenths", 1)), (RATE, 2, 1)


def sender(*a):
    SENT.append(a[0])
    if a[0] == "audio-stop" and not SEEN.get("deaf"):  # the satellite plays it, and says so
        threading.Timer(0.02, voice.PIPE.satellite_event, ("played", {}, None)).start()
    return True


def rig(link=None, hand=None, clock=None, state_path=sec_state, door=""):
    st = voice.StateFile(voice_file)
    pipe = voice.Pipeline(st, voice.Transcript(transcript_file), send=sender, snd_format=lambda: (RATE, 2, 1),
                          stt=fake_stt, llm=fake_llm, tts=fake_tts)
    pipe.ears = voice.Ears(pipe, state_path=state_path, door=door, mute_file=mute_file, link=link,
                           clock=clock or (lambda: NOW[0]), hand=hand)
    voice.PIPE = pipe
    st.more = voice.state_more
    st.heartbeat()
    return pipe


def feed(pipe, pcm, fmt=FMT, tenth=3200):
    for i in range(0, len(pcm), tenth):
        pipe.satellite_event("audio-chunk", fmt, pcm[i:i + tenth])


def told(**kw):
    """What douglas-secretary's small file says, as of now."""
    NOW[0] += 0.3                                       # the file is looked at four times a second at most
    with open(sec_state + ".new", "w") as f:
        json.dump(dict({"ts": NOW[0]}, **kw), f)
    os.replace(sec_state + ".new", sec_state)


def on_disk():
    with open(voice_file) as f:
        return json.load(f)


def said():
    try:
        with open(transcript_file) as f:
            return [json.loads(x) for x in f]
    except OSError:
        return []


print("-- with nothing else there, it is the pipeline it was --")
check("the rules are beside it", voice.audmod is not None, True)
pipe = rig()
ears = pipe.ears
check("nobody has the microphone, nothing is muted and there is no word",
      ears.shown(), {"mode": "standby", "mic": "", "muted": False, "wake": False, "word": "off"})
check("the screens are told so, beside his state", on_disk()["audio"], ears.shown())
check("and douglas-agent passes it on, in the shape it knows", agent.voice_state()["audio"], ears.shown())
check("a shape it does not know is not passed on",
      [agent._audio(x) for x in (None, "standby", {"mode": "dreaming"}, {"mic": "turn"})], [None] * 4)
check("and of one it does, only what it knows",
      agent._audio({"mode": "recording", "mic": "somebody", "muted": "yes", "wake": 1, "word": "maybe", "title": "x",
                    "session": {"scope": "house", "state": "paused", "id": "meet-1", "fed": True, "said": "words"},
                    "counts": {"heard": 3, "accepted": True, "what": 9}}),
      {"mode": "recording", "mic": "", "muted": False, "wake": False, "word": "off",
       "session": {"scope": "house", "state": "paused", "fed": True}, "counts": {"heard": 3}})
feed(pipe, SECOND)
check("sound while nothing is asked is dropped, as it always was", (bytes(pipe._audio), ears.ring.held()), (b"", 0.0))
check("a press", pipe.ptt("start", "deck"), (True, "listening"))
check("is a turn's", (ears.mode(), ears.shown()["mic"]), ("listening", "turn"))
feed(pipe, SECOND * 2)
feed(pipe, QUIET * 30)                                  # a pause in what is said: a press is not ended by one
check("which ends when the button is let go, and not before", pipe.state, "listening")
check("let go", pipe.ptt("stop", "deck"), (True, "thinking"))
check("and answered aloud", until(lambda: pipe.state == "idle" and "audio-stop" in SENT), True)
check("all five seconds of it were heard", SEEN["stt"], (5 * 32000, (RATE, 2, 1)))
check("a recording may begin", (agent.may_record("phone"), agent.may_record(None)), ("", ""))

print("-- a meeting is being recorded, by a phone --")
told(recording=True, state="recording", scope="phone", id="meet-0001", started=NOW[0] - 5, elapsed_s=5.0, next=0)
ears.follow()
check("it is a meeting's time: the phone has its own microphone, and nobody has the house's",
      (ears.mode(), ears.shown()["mic"], ears.shown()["session"]), ("recording", "", {"scope": "phone", "state": "recording"}))
check("the screens know at once, not at the next heartbeat", on_disk()["audio"]["mode"], "recording")
check("DougVoice's face does not say its microphone is being recorded: it is not", at_the_microphone(), None)
check("of the meeting they are told that there is one, and nothing of it",
      sorted(agent.voice_state()["audio"]["session"]), ["scope", "state"])
check("a press is refused, and says why", pipe.ptt("start", "deck"), (False, "a meeting is being recorded"))
check("letting go and cancelling are never refused", pipe.ptt("cancel", "deck"), (True, "cancelled"))
check("a turn spoken into a phone is refused too", pipe.hear(SECOND, RATE, "phone", "ask-1"),
      (False, "a meeting is being recorded"))
SENT.clear()
SEEN.clear()
n = len(said())
check("a typed turn is taken", pipe.say("What time is it in Lisbon?", "deck", True), (True, "thinking"))
check("and answered on the screens, in words", until(lambda: pipe.state == "idle" and len(said()) == n + 2) and said()[-1]["text"],
      "It is ten past nine in Lisbon.")
check("not aloud: no voice was made, and nothing went to the speaker", (SEEN.get("tts"), "audio-start" in SENT), (None, False))
check("a notice is not said into it either: it waits", pipe.announce("The card is too hot."), False)
feed(pipe, SECOND)
check("the house's sound is nobody's", (bytes(pipe._audio), ears.ring.held(), len(ears._pieces)), (b"", 0.0, 0))
told(recording=True, state="paused", scope="phone", id="meet-0001", started=NOW[0] - 9, elapsed_s=9.0, next=2)
ears.follow()
check("paused, it is still a meeting", (ears.mode(), pipe.ptt("start", "deck")[0], ears.may_voice()),
      ("recording_paused", False, False))
told(recording=False)
ears.follow()
check("over, he is as he was", (ears.mode(), pipe.announce("The card is too hot."), pipe.ptt("start", "deck")[0]),
      ("standby", True, True))
pipe.ptt("cancel")

print("-- one begins while he is speaking, or listening --")
SEEN.update(deaf=True, tts_tenths=30)                   # three seconds to say, and nobody says it was played
SENT.clear()
pipe.say("What time is it in Lisbon?", "deck", True)
check("he is speaking", until(lambda: pipe.state == "speaking"), True)
told(recording=True, state="recording", scope="phone", id="meet-0002", started=NOW[0], elapsed_s=0.0, next=0)
ears.follow()
check("and stops, at once", until(lambda: pipe.state == "idle", 1.0), True)
SEEN.update(deaf=False, tts_tenths=1)
told(recording=False)
ears.follow()
pipe.ptt("start", "deck")
feed(pipe, SECOND)
SEEN.pop("stt", None)
told(recording=True, state="recording", scope="phone", id="meet-0003", started=NOW[0], elapsed_s=0.0, next=0)
check("somebody he is listening to is not cut off by a recording: it is refused, and says why",
      agent.may_record("phone"), "Douglas is listening to someone: try again in a moment.")
ears.follow()                                           # but if one begins all the same
check("what he was listening to is let go of, and no turn is made of it",
      (pipe.state, bytes(pipe._audio), SEEN.get("stt"), SENT[-1]), ("idle", b"", None, "voice-stopped"))

print("-- what the file is trusted for --")
told(recording=True, state="recording", scope="phone", id="meet-0004", started=NOW[0], elapsed_s=0.0, next=0)
check("said now, it is so", ears.mode(), "recording")
NOW[0] += 30
check("said half a minute ago by a service that has stopped saying, it is not", ears.mode(), "standby")
for junk in ("not json", "[1]", '{"recording": "yes", "ts": %r}' % NOW[0]):
    NOW[0] += 0.3
    with open(sec_state, "w") as f:
        f.write(junk)
    check(f"what cannot be read as it ({junk[:12]}) is no recording", ears.mode(), "standby")
os.remove(sec_state)
NOW[0] += 0.3
check("no such file: no douglas-secretary, and nothing changes", (ears.mode(), pipe.ptt("start", "deck")[0]), ("standby", True))
pipe.ptt("cancel")
ears.follow()

print("-- a meeting recorded with the house's microphones --")
ASKS, DOOR = [], {"shut": False, "answer": None}


def hand(ask, body):
    if DOOR["shut"]:
        raise OSError("the door is shut")
    ASKS.append((dict(ask), len(body)))
    if DOOR["answer"]:
        return DOOR["answer"].pop(0)
    return {"ok": True, "next": ask["n"] + 1}


pipe = rig(hand=hand)
ears = pipe.ears
told(recording=True, state="recording", scope="house", id="house-0001", started=NOW[0], elapsed_s=0.0, next=0)
ears.follow()
check("the meeting has the house's microphone", (ears.mode(), ears.shown()["mic"], ears.shown()["session"]),
      ("recording", "session", {"scope": "house", "state": "recording", "fed": True}))
check("which cannot be muted from under it", ears.mute(True)[0], False)
check("and DougVoice's face says so, at the microphone itself", at_the_microphone(), "recording")
feed(pipe, SECOND * 19)
ears.hand_over()
check("nineteen seconds: nothing handed over yet", ASKS, [])
NOW[0] += 20
feed(pipe, SECOND * 2)
ears.hand_over()
check("twenty: a piece, numbered from where douglas-secretary said, with where it begins",
      ASKS, [({"op": "piece", "id": "house-0001", "n": 0, "bytes": 640000, "t0": 0.2}, 640000)])
feed(pipe, tone(1000, 3000, 22050, 2), {"rate": 22050, "width": 2, "channels": 2}, 8820)
check("sound of another kind is brought to the kind a meeting is kept in", len(ears._cap["buf"]), 32000 * 2)
check("none of it is a turn's, and none is held for a wake word", (bytes(pipe._audio), ears.ring.held()), (b"", 0.0))
told(recording=True, state="paused", scope="house", id="house-0001", started=NOW[0] - 20.3, elapsed_s=20.3, next=1)
ears.follow()
ears.hand_over()
check("paused: the piece ends where the pause begins", (ASKS[-1][0]["n"], ASKS[-1][1], "last" in ASKS[-1][0]), (1, 64000, False))
feed(pipe, SECOND * 3)
check("and what the microphone hears while it is paused is dropped", (len(ears._cap["buf"]), len(ears._pieces)), (0, 0))
NOW[0] += 60
told(recording=True, state="recording", scope="house", id="house-0001", started=NOW[0] - 80.6, elapsed_s=80.6, next=2)
ears.follow()
feed(pipe, SECOND * 4)
told(recording=False)
ears.follow()
ears.hand_over()
check("stopped: what was left is the last of it, and says so, and where on the timeline it began",
      ASKS[-1], ({"op": "piece", "id": "house-0001", "n": 2, "bytes": 128000, "t0": 80.8, "last": True}, 128000))
check("and nothing of it stays here", (ears._cap, len(ears._pieces)), (None, 0))

told(recording=True, state="recording", scope="house", id="house-0002", started=NOW[0], elapsed_s=0.0, next=0)
ears.follow()
feed(pipe, SECOND * 20)
told(recording=True, state="paused", scope="house", id="house-0002", started=NOW[0] - 20, elapsed_s=20.0, next=1)
ears.follow()
told(recording=False)
ears.follow()
ears.hand_over()
check("stopped with nothing left to send: douglas-secretary is told there is no more",
      ASKS[-1], ({"op": "piece", "id": "house-0002", "n": 1, "bytes": 0, "last": True}, 0))

ASKS.clear()
DOOR["shut"] = True
told(recording=True, state="recording", scope="house", id="house-0003", started=NOW[0], elapsed_s=0.0, next=4)
ears.follow()
feed(pipe, SECOND * 60)
ears.hand_over()
check("a door that is shut: the pieces wait, in memory, and the screens say the meeting is not being fed",
      (len(ears._pieces), ears.shown()["session"]["fed"], ASKS), (3, False, []))
check("and it is said once in the journal, without a word of what is in them",
      [x for x in JOURNAL if "cannot be handed" in x],
      ["a meeting's sound cannot be handed to douglas-secretary (OSError): it waits here, in memory"])
DOOR["shut"] = False
ears.hand_over()
check("opened: all of them, oldest first, numbered on from where the meeting stood (the pipeline was restarted in it)",
      ([a["n"] for a, _ in ASKS], len(ears._pieces), ears.shown()["session"]["fed"]), ([4, 5, 6], 0, True))
ASKS.clear()
DOOR["answer"] = [{"ok": False, "why": "out of order", "next": 9}, {"ok": True, "next": 10},
                  {"ok": True, "again": True, "next": 12}, {"ok": True, "next": 13},
                  {"ok": False, "why": "no room", "next": 13}]
feed(pipe, SECOND * 60)
ears.hand_over()
check("its count is douglas-secretary's: a piece asked for at another number is sent again at that one, and one "
      "refused for good is not kept", ([a["n"] for a, _ in ASKS], len(ears._pieces), ears.lost), ([7, 9, 10, 12, 13], 0, 1))
DOOR.update(shut=True, answer=None)
feed(pipe, SECOND * 20 * 33)
check("shut for longer than is held: the oldest go, and are counted", (len(ears._pieces), ears.lost), (30, 4))
ears._pieces.clear()
DOOR["shut"] = False
told(recording=False)
ears.follow()
ears.hand_over()

print("-- and handed to the real douglas-secretary --")
run = os.path.join(tmp, "s")
os.makedirs(run)
env = {k: v for k, v in os.environ.items() if not k.startswith(("SECRETARY_", "COMPUTE_", "WAKE", "VOICE_"))}
env.update(SECRETARY_DIR=os.path.join(run, "var"), SECRETARY_RUN=run, SECRETARY_HOUSE="1", SECRETARY_COMPUTE="",
           SECRETARY_LLM_URL="", SECRETARY_TEND_S="0.1", SECRETARY_POLL_S="0.2", SECRETARY_SETTLE_S="600",
           PYTHONUNBUFFERED="1")
log = open(os.path.join(tmp, "secretary.log"), "ab")
real = subprocess.Popen([sys.executable, "-I", os.path.join(here, "douglas-secretary.py"), "serve"], env=env,
                        stdout=log, stderr=log)


def owner(msg):
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(20)
    s.connect(os.path.join(run, "owner.sock"))
    s.sendall(json.dumps(msg).encode() + b"\n")
    line = s.makefile("rb").readline()
    s.close()
    return json.loads(line)


def rows(sql):
    con = sqlite3.connect(f"file:{os.path.join(run, 'var', 'secretary.db')}?mode=ro", uri=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


try:
    check("it is up", bool(until(lambda: os.path.exists(os.path.join(run, "capture.sock")), 15)), True)
    pipe = rig(clock=time.time, state_path=os.path.join(run, "state.json"), door=os.path.join(run, "capture.sock"))
    ears = pipe.ears
    check("a meeting begun on the owner's screen, with the house's microphones",
          owner({"op": "start", "id": "house-real-1", "consent": True, "scope": "house", "by": "panel"})["ok"], True)
    time.sleep(0.3)
    ears.follow()
    check("is seen by the pipeline in the file", (ears.mode(), ears.shown()["mic"]), ("recording", "session"))
    feed(pipe, SECOND * 45)
    ears.hand_over()
    check("forty-five seconds: two pieces are with douglas-secretary and five seconds are still here",
          (rows("SELECT next, expects FROM sessions WHERE id = 'house-real-1'"), len(ears._cap["buf"])),
          ([(2, None)], 5 * 32000))
    owner({"op": "stop", "id": "house-real-1"})
    time.sleep(0.3)
    ears.follow()
    ears.hand_over()
    check("stopped from a screen: the rest is handed over as the last, and nothing more is waited for",
          rows("SELECT next, expects, audio_s FROM sessions WHERE id = 'house-real-1'"), [(3, 3, 45.0)])
    got = rows("SELECT n, t0, dur FROM pieces WHERE session = 'house-real-1' ORDER BY n")
    check("the pieces are end to end on its timeline, from the moment the first sound came",
          (got[0][1] < 1.5, [(n, round(t0 - got[0][1], 2), dur) for n, t0, dur in got]),
          (True, [(0, 0.0, 20.0), (1, 20.0, 20.0), (2, 40.0, 5.0)]))
    check("and the pipeline has none of it", (ears._cap, len(ears._pieces), ears.lost, ears.mode()), (None, 0, 0, "standby"))
    owner({"op": "start", "id": "house-real-2", "consent": True, "scope": "house"})
    time.sleep(0.3)
    ears.follow()
    feed(pipe, SECOND * 20)
    owner({"op": "pause", "id": "house-real-2"})
    time.sleep(0.3)
    ears.follow()
    owner({"op": "stop", "id": "house-real-2"})
    time.sleep(0.3)
    ears.follow()
    ears.hand_over()
    check("one stopped while it was paused, with nothing left: it is told so, and does not wait ten minutes for more",
          rows("SELECT next, expects FROM sessions WHERE id = 'house-real-2'"), [(1, 1)])
    ears.door = os.path.join(run, "owner.sock")
    check("the owner's door is not a door for sound: asked there, it is refused",
          ears._hand({"op": "piece", "id": "house-real-2", "n": 1, "bytes": 0, "last": True}, b"")["ok"], False)
finally:
    real.send_signal(signal.SIGTERM)
    real.wait(timeout=10)
with open(os.path.join(tmp, "secretary.log"), errors="replace") as f:
    journal = f.read()
check("its journal has the meetings by their ids and sizes, and it ended cleanly", ("house-real-1" in journal, real.returncode), (True, 0))

print("-- muted --")
pipe = rig()
ears = pipe.ears
check("muted", ears.mute(True), (True, "muted"))
check("it is kept in a file, so that a restart does not un-mute it", (os.path.exists(mute_file), rig().ears.muted), (True, True))
pipe = rig()
ears = pipe.ears
check("nobody has the microphone", (ears.mode(), ears.shown()["mic"], on_disk()["audio"]["muted"]), ("muted", "", True))
check("and DougVoice's face says muted", at_the_microphone(), "muted")
check("a press is refused, and says why", pipe.ptt("start", "deck"), (False, "the microphone is muted"))
check("a phone's microphone is its own: a turn spoken into one is taken", pipe.hear(SECOND, RATE, "phone", "ask-2")[0], True)
until(lambda: pipe.state == "idle")
check("a typed turn is answered", pipe.say("What time is it in Lisbon?", "deck")[0], True)
until(lambda: pipe.state == "idle")
pipe.st.update(satellite=True)
check("a recording with the house's microphones is not begun while it is muted; one on a phone is",
      (agent.may_record("house"), agent.may_record("phone")), ("The house's microphone is muted. Un-mute it first.", ""))
check("un-muted", (ears.mute(False), os.path.exists(mute_file), ears.mode()), ((True, "not muted"), False, "standby"))
pipe.ptt("start", "deck")
feed(pipe, SECOND)
SEEN.pop("stt", None)
ears.mute(True)
check("muted while he is listening: what he was listening to is let go of, and no turn is made of it",
      (pipe.state, bytes(pipe._audio), SEEN.get("stt")), ("idle", b"", None))
ears.mute(False)
hs = ThreadingHTTPServer(("127.0.0.1", 0), voice.Handler)
threading.Thread(target=hs.serve_forever, daemon=True).start()
agent.VOICE_PTT_URL = f"http://127.0.0.1:{hs.server_address[1]}/ptt"
check("the owner's switch, as douglas-agent relays it", agent.relay_mute({"on": True}), (200, {"ok": True, "message": "muted"}))
check("reaches the pipeline", (ears.muted, agent.voice_state()["audio"]["mode"]), (True, "muted"))
check("and back", (agent.relay_mute({"on": False}), ears.muted), ((200, {"ok": True, "message": "not muted"}), False))
check("true or false, and nothing that only looks like one",
      [agent.relay_mute({"on": x})[0] for x in ("true", 1, None)], [400, 400, 400])
pipe.st.update(satellite=True)
check("with DougVoice there and nothing muted, the house's microphones may record", agent.may_record("house"), "")
pipe.st.update(satellite=False)
check("without it they would record nothing, so it is not begun",
      agent.may_record("house"), "The house's microphones cannot be heard: DougVoice is not connected.")
voice.PIPE.ears = None
voice.PIPE.st.heartbeat()
check("nor with a pipeline that does not keep track of the microphone",
      (agent.voice_state()["audio"], "cannot be recorded from" in agent.may_record("house"), agent.relay_mute({"on": True})[1]["ok"]),
      (None, True, False))
hs.shutdown()

print("-- the wake word --")
check("off unless it is switched on", voice.wake_link(None), (None, ""))
voice.WAKE_ON, voice.WAKE_HOST = True, "192.168.1.20"
check("the room's sound goes to a detector on this machine and to no other",
      (voice.wake_link(None)[0], "to no other" in voice.wake_link(None)[1]), (None, True))
port = socket.socket()
port.bind(("127.0.0.1", 0))
voice.WAKE_HOST, voice.WAKE_PORT = "127.0.0.1", port.getsockname()[1]
port.close()
wenv = dict(os.environ, WAKE_HOST="127.0.0.1", WAKE_PORT=str(voice.WAKE_PORT), PYTHONUNBUFFERED="1")


def detector():
    out = open(os.path.join(tmp, "wake.log"), "ab")
    return subprocess.Popen([sys.executable, "-I", os.path.join(here, "douglas-wake.py")], env=wenv, stdout=out, stderr=out)


det = detector()
# The stand-in says "the word" at its first loud frame, before the word is
# over, which openWakeWord does not: so the rest of it is given the time
# the pipeline has a setting for, and is not weighed as somebody speaking.
voice.WAKE_SETTLE_S = 0.3
try:
    link, why = voice.wake_link(lambda name, at: voice.PIPE.ears.detected(name, at))
    pipe = rig(link=link)
    ears = pipe.ears
    threading.Thread(target=link.run_forever, daemon=True).start()
    check("the real douglas-wake, with its stand-in for a model, is found", (why, bool(until(lambda: link.ready, 15))), ("", True))
    check("the detector has the microphone when nothing else does",
          ears.shown(), {"mode": "standby", "mic": "wake", "muted": False, "wake": True, "word": "on",
                         "counts": {k: 0 for k in ("heard",) + ears.wake.REASONS}})
    feed(pipe, QUIET * 30)
    check("standby holds the last two seconds, in memory, and no more", (ears.ring.held(), link.sent_ms), (2.0, 3000.0))
    SEEN.clear()
    SENT.clear()
    feed(pipe, WORD)
    feed(pipe, VOICE * 5)                               # said straight after the word, before he is known to be listening
    # The callback updates the state, sends the face event and then ends standby.
    check("the word: he listens", bool(until(lambda: pipe.state == "listening" and
                                             "voice-started" in SENT and not link.streaming)), True)
    check("as on a press, and the face is told", (on_disk()["line"], SENT[:1], ears.shown()["mic"]), ("voice", ["voice-started"], "turn"))
    check("standby is over: nothing is held, and the detector's stream has ended", (ears.ring.held(), link.streaming), (0.0, False))
    feed(pipe, VOICE * 10)
    feed(pipe, QUIET * 7)
    check("a pause shorter than ends it does not", pipe.state, "listening")
    feed(pipe, QUIET)
    check("eight tenths of quiet after speech: the turn ends by itself", pipe.state in ("thinking", "speaking", "idle"), True)
    check("and is answered aloud", bool(until(lambda: pipe.state == "idle" and "audio-stop" in SENT)), True)
    # The detector named a moment 3.12 s into the stream; 0.18 s of the word and half a second of speech followed
    # before he listened. He has all of that, and three tenths of a second from before the moment it named.
    check("what he heard begins a moment before the detector said the word was over, with nothing lost after it",
          SEEN["stt"], (int((0.3 + 0.18 + 0.5 + 1.0 + 0.8) * 32000 + 0.5), (RATE, 2, 1)))
    check("counted, under what became of it", (ears.wake.counts["heard"], ears.wake.counts["accepted"]), (1, 1))

    feed(pipe, QUIET * 5)
    feed(pipe, WORD)
    check("his own voice is still in the room: the word, heard then, is counted and not acted on",
          (bool(until(lambda: ears.wake.counts["speaking"] == 1)), pipe.state), (True, "idle"))
    NOW[0] += 10
    feed(pipe, QUIET * 22)
    SEEN.clear()
    SENT.clear()
    feed(pipe, WORD)
    check("later, it is acted on", bool(until(lambda: pipe.state == "listening")), True)
    feed(pipe, QUIET * 47)
    check("the word and then nothing: he waits", pipe.state, "listening")
    feed(pipe, QUIET * 2)
    check("five seconds of nothing: he stops listening, and no turn is made of it",
          (pipe.state, SEEN.get("stt"), SENT[-1], bytes(pipe._audio)), ("idle", None, "voice-stopped", b""))
    feed(pipe, QUIET * 5)
    feed(pipe, WORD)
    check("straight after that the room is not listened to again at once",
          (bool(until(lambda: ears.wake.counts["cooldown"] == 1)), pipe.state), (True, "idle"))

    NOW[0] += 10
    ears.mute(True)
    sent = link.sent_ms
    feed(pipe, QUIET * 22)
    feed(pipe, WORD)
    time.sleep(0.3)
    check("muted: nothing is sent to the detector, nothing is held, and the word is not heard at all",
          (link.streaming, link.sent_ms == sent, ears.ring.held(), ears.wake.counts["heard"], pipe.state),
          (False, True, 0.0, 4, "idle"))
    ears.mute(False)

    feed(pipe, QUIET * 5)
    SEEN.clear()
    feed(pipe, WORD)
    until(lambda: pipe.state == "listening")
    feed(pipe, VOICE * 230)
    check("somebody who does not stop is heard for twenty seconds and then answered",
          (bool(until(lambda: "stt" in SEEN)), 19.9 <= SEEN["stt"][0] / 32000 <= 20.5), (True, True))
    until(lambda: pipe.state == "idle" and "audio-stop" in SENT)
    NOW[0] += 10

    feed(pipe, QUIET * 22)
    SEEN.clear()
    SENT.clear()
    feed(pipe, WORD)
    until(lambda: pipe.state == "listening")
    feed(pipe, VOICE * 4)                               # "stop", say: two tenths of it weighed, after the stand-in's settling
    feed(pipe, QUIET * 12)
    check("one short word after it does not end the turn at the first pause: more may be coming",
          (pipe.state, SEEN.get("stt")), ("listening", None))
    feed(pipe, QUIET * 36)
    check("and when nothing does, it is answered: it is not thrown away with the silence",
          (bool(until(lambda: "stt" in SEEN)), 5.0 <= SEEN["stt"][0] / 32000 <= 5.6), (True, True))
    until(lambda: pipe.state == "idle" and "audio-stop" in SENT)
    NOW[0] += 10

    # A detector that names the moment the word ended, as openWakeWord does: no settling, and the moment
    # before it is weighed with the rest, since the first of what followed the word is in it.
    voice.WAKE_SETTLE_S = 0
    feed(pipe, QUIET * 22)
    SEEN.clear()
    SENT.clear()
    feed(pipe, WORD)                                    # to this stand-in the rest of the tone is "what followed"
    until(lambda: pipe.state == "listening")
    feed(pipe, QUIET * 12)
    check("something said in the same breath as the word, and nothing after: it is a turn, ended by the quiet",
          (bool(until(lambda: "stt" in SEEN)), 1.2 <= SEEN["stt"][0] / 32000 <= 1.5), (True, True))
    until(lambda: pipe.state == "idle" and "audio-stop" in SENT)
    NOW[0] += 10
    voice.WAKE_SETTLE_S = 0.3

    feed(pipe, QUIET * 5)
    sent = link.sent_ms
    check("a press still works", pipe.ptt("start", "deck"), (True, "listening"))
    feed(pipe, VOICE * 10)
    feed(pipe, QUIET * 30)
    check("and is not ended by a pause: the turn is the button's", pipe.state, "listening")
    check("nor is any of it sent to the detector", (link.streaming, link.sent_ms == sent), (False, True))
    pipe.ptt("cancel")

    feed(pipe, QUIET * 5)
    told(recording=True, state="recording", scope="phone", id="meet-0009", started=NOW[0], elapsed_s=0.0, next=0)
    ears.follow()
    sent = link.sent_ms
    feed(pipe, QUIET * 5)
    feed(pipe, WORD)
    time.sleep(0.3)
    check("a meeting: nothing of the house's sound goes to the detector, and nothing is held",
          (link.streaming, link.sent_ms == sent, ears.ring.held(), pipe.state), (False, True, 0.0, "idle"))
    told(recording=False)
    ears.follow()

    det.kill()
    det.wait()
    check("the detector gone: it is said to be away, and standby keeps nothing for it",
          (bool(until(lambda: not link.ready)), ears.shown()["word"], ears.shown()["mic"]), (True, "away", ""))
    feed(pipe, QUIET * 30)
    check("no sound is held while there is nobody to listen for the word", ears.ring.held(), 0.0)
    check("a press works as it always did", (pipe.ptt("start", "deck"), pipe.ptt("cancel")[0]), ((True, "listening"), True))
    det = detector()
    check("back, it is found again without anybody's help", bool(until(lambda: link.ready, 20)), True)
    NOW[0] += 10
    feed(pipe, QUIET * 5)
    feed(pipe, WORD)
    check("and the word is the word again", bool(until(lambda: pipe.state == "listening")), True)
    pipe.ptt("cancel")
finally:
    det.kill()
    det.wait()

print("-- what is kept, and what the journal has --")
left = sorted(os.path.relpath(os.path.join(d, f), tmp) for d, _dirs, files in os.walk(tmp) for f in files
              if not d.startswith(run))
check("nothing of the room's sound was written anywhere: what is here is his state, the record of what was said to "
      "him, and two journals", left, ["lib/transcript.jsonl", "run/voice.json", "secretary.log", "wake.log"])
with open(os.path.join(tmp, "wake.log"), errors="replace") as f:
    wlog = f.read()
check("the detector's journal says it keeps no sound, and has no moment of a detection in it",
      ("it keeps no sound" in wlog, "3120" in wlog), (True, False))
words = ("Lisbon", "ten past", "What time")
check("and the pipeline's has counts and seconds, never a word that was said",
      ([x for x in JOURNAL if any(w in x for w in words)], any("a meeting is being recorded" in x for x in JOURNAL),
       any("the recording is over" in x for x in JOURNAL)), ([], True, True))

print("douglas ears tests passed" if not FAILS else f"{FAILS} FAILED")
sys.exit(1 if FAILS else 0)
