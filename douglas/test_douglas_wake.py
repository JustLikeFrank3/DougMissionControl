#!/usr/bin/env python3
"""douglas-wake, the wake word's detector, with its stand-in for a model:
the wire, the framing, what is said after a detection and what is not, and
that it keeps nothing; and the two things done by hand, check and score.
The model itself (openWakeWord) is not here: what it hears, and how often it
is wrong, is measured on Douglas with a real voice (douglas-wake.py score).

    python3 douglas/test_douglas_wake.py
"""

import array
import importlib.util
import json
import math
import os
import socket
import subprocess
import sys
import tempfile
import threading

FAILS = 0


def check(name, got, want):
    global FAILS
    ok = got == want
    FAILS += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: got {got!r}" + ("" if ok else f", want {want!r}"))


here = os.path.dirname(os.path.abspath(__file__))
tmp = tempfile.mkdtemp(prefix="douglas-wake-")
os.environ.update({"WAKE_BACKEND": "stand-in", "WAKE_WORD": "hey_jarvis", "WAKE_REFRACTORY_S": "2", "WAKE_PORT": "0"})
spec = importlib.util.spec_from_file_location("wake", os.path.join(here, "douglas-wake.py"))
wake = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wake)


def tone(ms: int, amp: int = 30000, rate: int = 16000, channels: int = 1) -> bytes:
    n = rate * ms // 1000
    one = [int(amp * math.sin(2 * math.pi * 440 * i / rate)) for i in range(n)]
    return array.array("h", [s for s in one for _ in range(channels)]).tobytes()


QUIET = array.array("h", [3, -3] * 8000).tobytes()          # a second of a quiet room
A16 = {"rate": 16000, "width": 2, "channels": 1}

print("-- the sound it is given --")
check("16 kHz, 16-bit, one channel is taken as it is", len(wake.mono16(QUIET, 16000, 2, 1)), 16000)
check("two channels: the first", list(wake.mono16(array.array("h", [1, 9, 2, 9, 3, 9]).tobytes(), 16000, 2, 2)), [1, 2, 3])
check("another rate is brought to 16 kHz", len(wake.mono16(tone(1000, rate=48000), 48000, 2, 1)), 16000)
check("half a sample at the end is dropped, not guessed", len(wake.mono16(QUIET + b"\x01", 16000, 2, 1)), 16000)
check("sound that is not 16-bit is not scored", len(wake.mono16(QUIET, 16000, 1, 1)), 0)

print("-- a stream, in frames --")
det = wake.StandIn(["hey_jarvis"])
ls = wake.Listener(det, [], threshold=0.5, refractory_s=2.0)
ls.start()
check("a quiet room is not the word", ls.feed(wake.mono16(QUIET, 16000, 2, 1)), [])
got = ls.feed(wake.mono16(tone(200), 16000, 2, 1))
check("the word is said once, with how far into the stream it was", got, [("hey_jarvis", 1120)])
check("and not again straight after, however long it goes on", ls.feed(wake.mono16(tone(1500), 16000, 2, 1)), [])
check("after two seconds it can be again", len(ls.feed(wake.mono16(tone(1000), 16000, 2, 1))), 1)
ls.start()
check("a new stream begins from nothing", (ls.heard, len(ls.rest)), (0, 0))
ls.feed(array.array("h", [0] * 1000))
check("less than a frame waits for the rest of it", (ls.heard, len(ls.rest)), (0, 1000))
check("a word that is not one of its own is not listened for; with none named, all are",
      (wake.Listener(det, ["alexa"]).names, wake.Listener(det, []).names), (["hey_jarvis"], ["hey_jarvis"]))
check("the word is named for its model, whatever folder that is in", wake.name_of("/opt/x/hey_douglas.onnx"), "hey_douglas")

print("-- over the wire --")
srv = wake.Server(("127.0.0.1", 0), wake.Handler)
srv.names, srv.make = det.names, lambda: wake.StandIn(["hey_jarvis"])
threading.Thread(target=srv.serve_forever, daemon=True).start()


def send(s, etype, data=None, payload=b""):
    head = {"type": etype, "data": data or {}}
    if payload:
        head["payload_length"] = len(payload)
    s.sendall(json.dumps(head).encode() + b"\n" + payload)


c = socket.create_connection(srv.server_address, timeout=5)
f = c.makefile("rb")
send(c, "describe")
etype, data, _ = wake.read_event(f)
check("asked what it is, it says: a detector, and the words it knows",
      (etype, [m["name"] for m in data["wake"][0]["models"]]), ("info", ["hey_jarvis"]))
send(c, "audio-chunk", A16, tone(300))
send(c, "detect", {"names": ["hey_jarvis"]})
send(c, "audio-start", A16)
send(c, "audio-chunk", A16, QUIET)
send(c, "audio-chunk", A16, tone(300))
etype, data, _ = wake.read_event(f)
check("sound before a stream is begun is not scored; in one, the word is told, by name",
      (etype, data["name"], data["timestamp"]), ("detection", "hey_jarvis", 1120))
send(c, "audio-stop")
send(c, "audio-start", A16)
send(c, "audio-chunk", {"rate": 22050, "width": 2, "channels": 2}, tone(300, rate=22050, channels=2))
etype, data, _ = wake.read_event(f)
check("a stream begun again is a new one, and sound of another kind is still heard",
      (etype, data["timestamp"] < 400), ("detection", True))
send(c, "something-else", {"x": 1})
send(c, "describe")
check("an event it does not know is passed over", wake.read_event(f)[0], "info")
c.sendall(b'{"type": "audio-chunk", "payload_length": 99999999}\n')
check("one that claims more than is sane ends the conversation", f.read(1), b"")
c.close()
c = socket.create_connection(srv.server_address, timeout=5)
c.sendall(b"not json\n")
check("and so does one that is not an event", c.makefile("rb").read(1), b"")
c.close()
check("it has counted streams, frames and detections, and that is all it has",
      (sorted(wake.COUNTS), wake.COUNTS["streams"], wake.COUNTS["detections"]),
      (["detections", "frames", "streams"], 2, 2))
srv.shutdown()

print("-- what it keeps, and where it answers --")
src = open(os.path.join(here, "douglas-wake.py"), encoding="utf-8").read()
check("nothing in it opens a file to write, and nothing sets the detector's own folder for saving sound",
      [w in src.replace('wave.open(path, "rb")', "") for w in ('open(', "output_dir", "custom_verifier", ".write_bytes", '"wb"')],
      [False] * 5)
check("the one file it opens is a recording it was asked to score, to read",
      (src.count("open("), src.count('wave.open(path, "rb")')), (1, 1))
env = dict(os.environ, WAKE_HOST="0.0.0.0", WAKE_PORT="10499")
r = subprocess.run([sys.executable, "-I", os.path.join(here, "douglas-wake.py")], env=env, capture_output=True,
                   text=True, timeout=30)
check("it will not answer anywhere but on loopback", (r.returncode != 0, "loopback only" in r.stderr), (True, True))
env = dict(os.environ, WAKE_BACKEND="openwakeword", WAKE_PORT="10499", WAKE_WORD="no_such_word_at_all")
r = subprocess.run([sys.executable, "-I", os.path.join(here, "douglas-wake.py")], env=env, capture_output=True,
                   text=True, timeout=120)
check("with no detector to hand, or no such word, it says so and does not start",
      (r.returncode != 0, "could not be made ready" in r.stderr), (True, True))

print("-- by hand: is it ready, and what does it hear in a recording --")
import wave


def wav(name: str, pcm: bytes, rate: int = 16000, width: int = 2, channels: int = 1) -> str:
    path = os.path.join(tmp, name)
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(pcm)
    return path


def by_hand(*args, **env):
    r = subprocess.run([sys.executable, "-I", os.path.join(here, "douglas-wake.py"), *args], env=dict(os.environ, **env),
                       capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


check("check: the detector is made ready, and says for which word", by_hand("check"), (0, "ready: hey_jarvis (stand-in)", ""))
code, out, err = by_hand("check", WAKE_BACKEND="openwakeword", WAKE_WORD="no_such_word_at_all")
check("check: one that cannot be made ready is said, and is not a success",
      (code, out, "could not be made ready" in err), (1, "", True))
said = wav("said.wav", QUIET + tone(400) + QUIET * 3 + tone(400) + QUIET)
never = wav("never.wav", QUIET * 4)
end = wav("end.wav", QUIET + tone(400))
stereo = wav("stereo.wav", tone(1000, amp=3, rate=48000, channels=2) + tone(400, rate=48000, channels=2)
             + tone(1000, amp=3, rate=48000, channels=2), rate=48000, channels=2)
eight = wav("eight.wav", bytes(8000), width=1)
junk = os.path.join(tmp, "junk.wav")
with open(junk, "wb") as f:
    f.write(b"not a recording")
code, out, err = by_hand("score", said, never, end, stereo)
lines = out.splitlines()
check("score: a line for each recording, and a success", (code, len(lines), err), (0, 4, ""))
check("the word said twice, well apart: heard twice, and where",
      lines[0].split(": ", 1)[1], "5.8 s, heard 2 times at 1.1 s, 4.5 s; surest 1.00 (sure at 0.5)")
check("never said: not heard, and how far off it was", lines[1].split(": ", 1)[1], "4.0 s, heard 0 times; surest 0.00 (sure at 0.5)")
check("said at the very end of a recording: still heard", "heard 1 time at" in lines[2], True)
check("a recording at another rate and in two channels is heard as the microphone's would be",
      "heard 1 time at" in lines[3], True)
code, out, err = by_hand("score", never, eight, junk, os.path.join(tmp, "not-there.wav"))
check("what cannot be read is said, the rest is still scored, and it is not a success",
      (code, [line.split(": ", 1)[1] for line in out.splitlines()]),
      (1, ["4.0 s, heard 0 times; surest 0.00 (sure at 0.5)", "not 16-bit sound", "not read (Error)", "not read (FileNotFoundError)"]))
check("score with nothing to score, or a word it does not know, is refused",
      (by_hand("score")[0], by_hand("sideways")[0], "usage" in by_hand("sideways")[2]), (1, 1, True))
check("neither listens on anything: a host that is not loopback is never reached",
      by_hand("check", WAKE_HOST="0.0.0.0")[0], 0)

print("douglas wake tests passed" if not FAILS else f"{FAILS} FAILED")
sys.exit(1 if FAILS else 0)
