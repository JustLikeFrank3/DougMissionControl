#!/usr/bin/env python3
"""transcribe - speech to text with times, as an engine (see douglas_engine.py).

One file for both places it runs: on the workstation's card for the GPU
worker, and on Douglas's CPU as the fallback. What differs is --device.

    --backend faster-whisper   the real one. Needs faster-whisper in this
                               Python; the model is read from disk and never
                               fetched while working (--download allows it,
                               for the one run that fetches it at setup)
    --backend fake             no model: a segment for every two seconds of
                               sound, named after the sound in it. For the
                               tests, and for a machine with nothing installed

The input is a WAV: 16-bit PCM, mono or stereo, 8 to 48 kHz. It is held in
memory for as long as it is being worked on and is written nowhere. The
answer is segments with their times in seconds from the start of that WAV,
with words and their times where asked for.

Before each piece of work it asks whoever holds it whether to go on (a
boundary), and waits for the answer. That is how the card is given up to
the face, and how a job is stopped, without anything being interrupted.

Nothing heard is logged: what goes to the journal is sizes and timings.
"""
import argparse
import array
import io
import json
import os
import sys
import time
import wave
import zlib


class Stop(Exception):
    """Told to stop at a boundary."""


def log(msg: str) -> None:
    print(f"transcribe: {msg}", file=sys.stderr, flush=True)


# ── the pipe ─────────────────────────────────────────────────────────────

class Pipe:
    """The line to whoever holds this engine. The real standard output is
    kept for it alone: anything a library prints goes to the journal instead
    of into the middle of an answer."""

    def __init__(self):
        self.out = os.fdopen(os.dup(1), "wb", buffering=0)
        os.dup2(2, 1)
        sys.stdout = sys.stderr
        self.inp = sys.stdin.buffer

    def say(self, msg: dict) -> None:
        self.out.write(json.dumps(msg).encode() + b"\n")

    def hear(self):
        line = self.inp.readline()
        if not line:
            return None
        try:
            msg = json.loads(line)
        except ValueError:
            return {}
        return msg if isinstance(msg, dict) else {}

    def take(self, n: int) -> bytes:
        got = bytearray()
        while len(got) < n:
            part = self.inp.read(n - len(got))
            if not part:
                raise EOFError("the input stopped short")
            got += part
        return bytes(got)

    def boundary(self, at: float) -> None:
        """May I go on? Waits for the answer."""
        self.say({"t": "boundary", "at": round(at, 2)})
        msg = self.hear()
        if msg is None or msg.get("op") != "go":
            raise Stop()


# ── sound ────────────────────────────────────────────────────────────────

def read_wav(data: bytes):
    """A WAV as (samples: array of int16, mono), its rate, and its length in
    seconds. ValueError for anything that is not 16-bit PCM."""
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            rate, width, ch, n = w.getframerate(), w.getsampwidth(), w.getnchannels(), w.getnframes()
            raw = w.readframes(n)
    except (wave.Error, EOFError) as e:
        raise ValueError(f"not a WAV ({e})") from None
    if width != 2 or ch not in (1, 2) or not 8000 <= rate <= 48000 or n == 0:
        raise ValueError("16-bit PCM, mono or stereo, 8-48 kHz, and not empty")
    pcm = array.array("h")
    pcm.frombytes(raw[: len(raw) // 2 * 2])
    if sys.byteorder == "big":
        pcm.byteswap()
    if ch == 2:
        try:                                       # quick where numpy is; right without it
            import numpy as np
            both = np.frombuffer(pcm.tobytes(), dtype=np.int16)
            mono = both[: len(both) // 2 * 2].reshape(-1, 2).mean(1).astype(np.int16)
            pcm = array.array("h")
            pcm.frombytes(mono.tobytes())
        except ImportError:
            pcm = array.array("h", ((pcm[i] + pcm[i + 1]) // 2 for i in range(0, len(pcm) - 1, 2)))
    return pcm, rate, len(pcm) / rate


# ── the stand-in ─────────────────────────────────────────────────────────

class Fake:
    """No model. A segment for each stretch of sound, whose text is a
    checksum of the samples in it: the same sound gives the same words
    wherever in a file it is met, which is what a test of picking a job up
    again needs."""
    name = "fake"

    def __init__(self, a):
        self.chunk_s, self.delay = a.fake_chunk, a.fake_delay
        self.loaded = {"model": "fake", "device": "cpu", "compute": "none", "backend": "fake"}

    def load(self) -> None:
        pass

    def segments(self, data: bytes, params: dict, pipe: Pipe):
        pcm, rate, secs = read_wav(data)
        step = max(1, int(self.chunk_s * rate))
        delay = float(params.get("fake_delay", self.delay))
        die_at, fail_at = params.get("fake_die_at"), params.get("fake_fail_at")
        for i, at in enumerate(range(0, len(pcm), step)):
            pipe.boundary(at / rate)
            if die_at is not None and i == int(die_at):
                os._exit(3)                        # the process gone, with a job in hand
            if fail_at is not None and i == int(fail_at):
                raise RuntimeError("the stand-in was told to fail here")
            if delay:
                time.sleep(delay)
            part = pcm[at:at + step]
            word = f"{zlib.crc32(part.tobytes()) & 0xFFFFFFFF:08x}"
            seg = {"t": "segment", "start": round(at / rate, 3), "end": round(min(secs, (at + step) / rate), 3),
                   "text": word}
            if params.get("words", True):
                seg["words"] = [{"s": seg["start"], "e": seg["end"], "w": word}]
            yield seg
        self.audio_s = secs


# ── the real one ─────────────────────────────────────────────────────────

class Whisper:
    name = "faster-whisper"

    def __init__(self, a):
        self.a = a
        self.model = None
        self.loaded = {}

    def load(self) -> None:
        a = self.a
        if not a.download:
            os.environ.setdefault("HF_HUB_OFFLINE", "1")   # a job fetches nothing
        import numpy as np                                 # noqa: F401 - fail here, not in a job
        from faster_whisper import WhisperModel
        t0 = time.time()
        device = a.device
        compute = a.compute_type or ("float16" if device == "cuda" else "int8" if device == "cpu" else "default")
        self.model = WhisperModel(a.model, device=device, compute_type=compute, cpu_threads=a.threads,
                                  download_root=a.model_dir or None, local_files_only=not a.download)
        used = getattr(getattr(self.model, "model", None), "device", device)
        self.loaded = {"model": a.model, "device": str(used), "compute": compute, "backend": self.name,
                       "load_s": round(time.time() - t0, 1)}

    def segments(self, data: bytes, params: dict, pipe: Pipe):
        import numpy as np
        pcm, rate, secs = read_wav(data)
        audio = np.frombuffer(pcm.tobytes(), dtype="<i2").astype(np.float32) / 32768.0
        if rate != 16000:
            n = int(round(len(audio) * 16000 / rate))
            audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
        words = bool(params.get("words", True))
        pipe.boundary(0.0)
        found, info = self.model.transcribe(
            audio, language=params.get("language") or None, beam_size=int(params.get("beam", 5)),
            word_timestamps=words, vad_filter=bool(params.get("vad", True)),
            condition_on_previous_text=bool(params.get("context", False)))
        self.language = getattr(info, "language", None)
        it = iter(found)
        at = 0.0
        while True:
            pipe.boundary(at)                      # the work is in the next(): ask before it
            try:
                s = next(it)
            except StopIteration:
                break
            at = float(s.end)
            seg = {"t": "segment", "start": round(float(s.start), 3), "end": round(float(s.end), 3),
                   "text": s.text.strip()}
            if words and s.words:
                seg["words"] = [{"s": round(float(w.start), 3), "e": round(float(w.end), 3), "w": w.word,
                                 "p": round(float(w.probability), 3)} for w in s.words]
            yield seg
        self.audio_s = secs


# ── the loop ─────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--backend", choices=("faster-whisper", "fake"), default="faster-whisper")
    ap.add_argument("--model", default="large-v3-turbo")
    ap.add_argument("--device", default="auto", help="cuda, cpu or auto")
    ap.add_argument("--compute-type", default="", help="float16, int8, ... (by device if not given)")
    ap.add_argument("--threads", type=int, default=0, help="CPU threads, 0 for the library's choice")
    ap.add_argument("--model-dir", default="", help="where the models are kept")
    ap.add_argument("--download", action="store_true", help="allow the model to be fetched (setup only)")
    ap.add_argument("--fake-chunk", type=float, default=2.0)
    ap.add_argument("--fake-delay", type=float, default=0.0)
    a = ap.parse_args()

    pipe = Pipe()
    backend = Fake(a) if a.backend == "fake" else Whisper(a)
    pipe.say({"t": "hello", "engine": "transcribe", "kinds": ["transcribe"], "backend": backend.name})
    ready = a.backend == "fake"
    while True:
        msg = pipe.hear()
        if msg is None or msg.get("op") == "quit":
            return
        if msg.get("op") != "job":
            continue
        try:
            data = pipe.take(int(msg.get("bytes") or 0))
        except (EOFError, ValueError):
            return
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        t0, n = time.time(), 0
        try:
            if not ready:
                pipe.say({"t": "loading"})
                backend.load()
                ready = True
            pipe.say({"t": "loaded", **backend.loaded})
            for seg in backend.segments(data, params, pipe):
                n += 1
                pipe.say(seg)
            took = time.time() - t0
            done = {"t": "done", "audio_s": round(backend.audio_s, 2), "took_s": round(took, 2), "segments": n,
                    **{k: backend.loaded[k] for k in ("model", "device", "compute", "backend") if k in backend.loaded}}
            if getattr(backend, "language", None):
                done["language"] = backend.language
            pipe.say(done)
            log(f"{len(data)} bytes, {backend.audio_s:.1f} s of sound, {n} segments in {took:.1f} s")
        except Stop:
            pipe.say({"t": "stopped", "segments": n})
            log(f"stopped after {n} segments")
        except Exception as e:                     # noqa: BLE001 - said, and the next job is still taken
            pipe.say({"t": "failed", "why": f"{type(e).__name__}: {str(e)[:200]}"})
            log(f"failed: {type(e).__name__}")
        finally:
            del data


if __name__ == "__main__":
    main()
