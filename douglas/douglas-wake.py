#!/usr/bin/env python3
"""douglas-wake - the wake word's detector: a small Wyoming server on
loopback. douglas-voice sends it the house's microphone while nothing else
has it, and it says when the word was said.

Runs ON DOUGLAS as douglas-wake.service, installed by douglas/wake-setup.sh
into a venv of its own: the detector (openWakeWord, on onnxruntime) is not
in the Python that ships with Ubuntu, and the pipeline stays on that.

    describe                    -> info: the words it knows
    detect {"names": [...]}     which of them to listen for (all, if none)
    audio-start, audio-chunk    16-bit sound; scored 80 ms at a time
    audio-stop                  nothing is listened for until the next start
                                -> detection {"name", "timestamp"}

It keeps nothing. What it is sent is scored and dropped: no sound is
written, logged or sent on, and openWakeWord's own switch for saving what it
hears is never set. The journal has counts and never a sound or a score's
moment. It answers on loopback only, so the only program that can send it
sound is one already on Douglas.

  WAKE_HOST, WAKE_PORT     where it listens              (127.0.0.1, 10400)
  WAKE_WORD                the word, or words with commas (hey_jarvis)
                           a name openWakeWord ships, or the path of a model
  WAKE_THRESHOLD           how sure it has to be, 0 to 1  (0.5)
  WAKE_REFRACTORY_S        after one, none for this long  (2)
  WAKE_BACKEND             openwakeword, or stand-in: the tests' own, which
                           knows no word and answers to a loud tone

Two things it does without listening on anything, both by hand:

    douglas-wake.py check              the detector is made ready and scores a
                                       second of silence: what wake-setup.sh
                                       asks before it switches anything on
    douglas-wake.py score FILE.wav..   how many times the word is heard in
                                       each recording (16-bit WAV), and how
                                       sure it was at its surest: for trying
                                       the word, and the threshold, with a
                                       voice and a room of your own
"""

from __future__ import annotations

import array
import json
import math
import os
import socket
import socketserver
import sys
import threading
import time
import wave

E = os.environ.get
HOST = E("WAKE_HOST", "127.0.0.1")
PORT = int(E("WAKE_PORT", "10400"))
WORDS = [w.strip() for w in E("WAKE_WORD", "hey_jarvis").split(",") if w.strip()]
THRESHOLD = float(E("WAKE_THRESHOLD", "0.5"))
REFRACTORY_S = float(E("WAKE_REFRACTORY_S", "2"))
BACKEND = E("WAKE_BACKEND", "openwakeword")
RATE = 16000
FRAME = 1280                        # samples scored at a time: 80 ms, what the model was made for
MOST_HEADER = 65536
MOST_PAYLOAD = 1 << 20

COUNTS = {"streams": 0, "frames": 0, "detections": 0}
COUNTS_LOCK = threading.Lock()


def log(msg: str) -> None:
    print(msg, flush=True)


def name_of(word: str) -> str:
    """What a word is called: a path's file name without its ending."""
    return os.path.splitext(os.path.basename(word))[0]


# -- the detectors --------------------------------------------------------

class StandIn:
    """For the tests, and for trying the path with no model: it knows no
    word. A frame that is nearly as loud as sound can be is "the word"."""

    def __init__(self, words: list) -> None:
        self.names = [name_of(w) for w in words] or ["stand-in"]

    def score(self, frame: array.array) -> dict:
        rms = math.sqrt(sum(s * s for s in frame) / max(len(frame), 1))
        return {self.names[0]: 1.0 if rms > 20000 else 0.0}

    def reset(self) -> None:
        pass


class OpenWakeWord:
    """openWakeWord, on onnxruntime. One of these for each stream: the model
    carries what it has just heard."""

    def __init__(self, words: list) -> None:
        import numpy                                    # noqa: PLC0415 - only where this detector is used
        from openwakeword.model import Model            # noqa: PLC0415
        self.np = numpy
        self.model = Model(wakeword_models=list(words), inference_framework="onnx")
        self.names = list(self.model.models)

    def score(self, frame: array.array) -> dict:
        got = self.model.predict(self.np.frombuffer(frame.tobytes(), dtype=self.np.int16))
        return {str(k): float(v) for k, v in got.items()}

    def reset(self) -> None:
        self.model.reset()


def detector(words: list):
    return StandIn(words) if BACKEND == "stand-in" else OpenWakeWord(words)


def mono16(pcm: bytes, rate: int, width: int, channels: int) -> array.array:
    """What arrived as the 16 kHz, 16-bit, one-channel sound the model
    takes. Anything else that is 16-bit is brought to it plainly: the first
    channel, and the nearest sample. Sound that is not 16-bit is not scored."""
    if width != 2 or rate <= 0 or channels <= 0:
        return array.array("h")
    a = array.array("h")
    a.frombytes(pcm[:len(pcm) - len(pcm) % (2 * channels)])
    if sys.byteorder == "big":
        a.byteswap()
    if channels > 1:
        a = a[::channels]
    if rate != RATE:
        n = len(a) * RATE // rate
        a = array.array("h", (a[min(len(a) - 1, i * rate // RATE)] for i in range(n)))
    return a


class Listener:
    """One stream of sound: cut into frames, each scored and dropped."""

    def __init__(self, det, names: list, threshold: float = THRESHOLD, refractory_s: float = REFRACTORY_S) -> None:
        self.det, self.threshold, self.refractory_s = det, threshold, refractory_s
        self.names = [n for n in (names or det.names) if n in det.names] or list(det.names)
        self.rest = array.array("h")
        self.heard = 0                  # samples scored since the stream began
        self.quiet_until = 0            # no detection before this many samples

    def start(self) -> None:
        self.rest = array.array("h")
        self.heard = self.quiet_until = 0
        self.det.reset()

    def feed(self, samples: array.array) -> list:
        """The words heard in this much more sound: [(name, ms into the stream)]."""
        out = []
        self.rest.extend(samples)
        while len(self.rest) >= FRAME:
            frame, self.rest = self.rest[:FRAME], self.rest[FRAME:]
            self.heard += FRAME
            scores = self.det.score(frame)
            with COUNTS_LOCK:
                COUNTS["frames"] += 1
            if self.heard < self.quiet_until:
                continue
            best = max((n for n in self.names if n in scores), key=lambda n: scores[n], default=None)
            if best is not None and scores[best] >= self.threshold:
                out.append((best, self.heard * 1000 // RATE))
                self.quiet_until = self.heard + int(self.refractory_s * RATE)
                self.det.reset()        # what led up to it is not to be heard a second time
        return out


# -- the wire: Wyoming ------------------------------------------------------

def write_event(w, etype: str, data: dict | None = None) -> None:
    body = json.dumps(data or {}).encode()
    w.write(json.dumps({"type": etype, "data_length": len(body)}).encode() + b"\n" + body)
    w.flush()


def read_event(r):
    """(type, data, payload) or None at the end. A header says how much
    follows it, and more than is sane is the end of the conversation."""
    line = r.readline(MOST_HEADER + 1)
    if not line or len(line) > MOST_HEADER:
        return None
    head = json.loads(line)
    data = head.get("data") or {}
    dl, pl = int(head.get("data_length") or 0), int(head.get("payload_length") or 0)
    if not 0 <= dl <= MOST_HEADER or not 0 <= pl <= MOST_PAYLOAD:
        return None
    if dl:
        data = {**data, **json.loads(r.read(dl))}
    payload = r.read(pl) if pl else b""
    if len(payload) != pl:
        return None
    return str(head.get("type") or ""), data, payload


def info(names: list) -> dict:
    return {"wake": [{"name": "douglas-wake", "description": "the wake word's detector, on Douglas",
                      "attribution": {"name": "openWakeWord", "url": "https://github.com/dscripka/openWakeWord"},
                      "installed": True, "version": "1",
                      "models": [{"name": n, "description": n, "phrase": n.replace("_", " "),
                                  "attribution": {"name": "openWakeWord",
                                                  "url": "https://github.com/dscripka/openWakeWord"},
                                  "installed": True, "languages": ["en"], "version": "1"} for n in names]}]}


class Handler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        det = listener = None
        names: list = []
        fmt = (RATE, 2, 1)
        try:
            while (ev := read_event(self.rfile)) is not None:
                etype, data, payload = ev
                if etype == "describe":
                    write_event(self.wfile, "info", info(self.server.names))
                elif etype == "detect":
                    names = [str(n) for n in (data.get("names") or []) if isinstance(n, str)][:8]
                    listener = None
                elif etype == "audio-start":
                    fmt = (int(data.get("rate") or RATE), int(data.get("width") or 2), int(data.get("channels") or 1))
                    if listener is None:
                        det = det or self.server.take()
                        listener = Listener(det, names)
                    listener.start()
                    with COUNTS_LOCK:
                        COUNTS["streams"] += 1
                elif etype == "audio-chunk" and listener is not None and payload:
                    if data.get("rate"):
                        fmt = (int(data["rate"]), int(data.get("width") or 2), int(data.get("channels") or 1))
                    for name, ms in listener.feed(mono16(payload, *fmt)):
                        with COUNTS_LOCK:
                            COUNTS["detections"] += 1
                        write_event(self.wfile, "detection", {"name": name, "timestamp": ms})
                elif etype == "audio-stop" and listener is not None:
                    listener.start()            # what was left of it is dropped, not kept for the next
        except (OSError, ValueError) as e:
            log(f"a stream ended badly: {type(e).__name__}")


class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True
    names: list = []
    spare = None                        # the detector made at the start, for whoever comes first
    make = None

    def take(self):
        with COUNTS_LOCK:
            det, self.spare = self.spare, None
        return det or self.make()


def counts_loop(every: float = 600.0) -> None:
    last = dict(COUNTS)
    while True:
        time.sleep(every)
        with COUNTS_LOCK:
            now = dict(COUNTS)
        if now != last:                 # how much, never what or exactly when
            log(f"streams {now['streams']}, {now['frames'] * FRAME / RATE / 60:.0f} minutes scored, "
                f"detections {now['detections']}")
            last = now


def check() -> None:
    """The detector made ready, and a second of silence scored with it."""
    try:
        det = detector(WORDS)
        listener = Listener(det, [])
        listener.start()
        heard = listener.feed(array.array("h", bytes(2 * RATE)))
    except Exception as e:              # noqa: BLE001 - not installed, no such word, a model that does not load
        sys.exit(f"the detector could not be made ready ({type(e).__name__}: {e})")
    if heard:
        sys.exit(f"the detector heard {', '.join(det.names)} in silence: not right")
    print(f"ready: {', '.join(det.names)} ({BACKEND})")


def score(paths: list) -> None:
    """Each recording, heard as the house's microphone would be: how many
    times the word, and the surest it was. Printed, and kept nowhere."""
    try:
        det = detector(WORDS)
    except Exception as e:              # noqa: BLE001
        sys.exit(f"the detector could not be made ready ({type(e).__name__}: {e})")
    bad = 0
    for path in paths:
        try:
            with wave.open(path, "rb") as w:
                fmt = (w.getframerate(), w.getsampwidth(), w.getnchannels())
                samples = mono16(w.readframes(w.getnframes()), *fmt)
        except (OSError, EOFError, wave.Error) as e:
            print(f"{path}: not read ({type(e).__name__})")
            bad += 1
            continue
        if fmt[1] != 2:
            print(f"{path}: not 16-bit sound")
            bad += 1
            continue
        best = [0.0]

        class Watched:                  # the same detector, with the surest score kept
            names = det.names
            reset = staticmethod(det.reset)

            @staticmethod
            def score(frame):
                got = det.score(frame)
                best[0] = max([best[0], *got.values()])
                return got

        listener = Listener(Watched, [])
        listener.start()
        # A second of silence after it: the word at the very end is still heard.
        times = listener.feed(samples) + listener.feed(array.array("h", bytes(2 * RATE)))
        n = len(times)
        print(f"{path}: {len(samples) / RATE:.1f} s, heard {n} time{'' if n == 1 else 's'}"
              f"{' at ' + ', '.join(f'{ms / 1000:.1f} s' for _, ms in times) if times else ''}; "
              f"surest {best[0]:.2f} (sure at {THRESHOLD:g})")
    if bad:
        sys.exit(1)


def main() -> None:
    if sys.argv[1:2] == ["check"]:
        return check()
    if sys.argv[1:2] == ["score"] and len(sys.argv) > 2:
        return score(sys.argv[2:])
    if len(sys.argv) > 1:
        sys.exit("usage: douglas-wake.py [check | score FILE.wav ...]")
    if HOST not in ("127.0.0.1", "::1", "localhost"):
        sys.exit(f"WAKE_HOST is {HOST}: this answers on loopback only, since whoever reaches it can send it sound")
    try:
        first = detector(WORDS)
    except Exception as e:              # noqa: BLE001 - not installed, or no such word: said, and it does not start
        sys.exit(f"the detector could not be made ready ({type(e).__name__}: {e})")
    srv = Server((HOST, PORT), Handler)
    srv.names, srv.spare, srv.make = list(first.names), first, lambda: detector(WORDS)
    threading.Thread(target=counts_loop, daemon=True).start()
    log(f"listening on {HOST}:{PORT} for {', '.join(first.names)} ({BACKEND}), sure at {THRESHOLD:g}; "
        "it keeps no sound")
    srv.serve_forever()


if __name__ == "__main__":
    main()
