#!/usr/bin/env python3
"""ditto_bench - how fast Ditto animates Douglas's portrait on this GPU.

Ditto (github.com/antgroup/ditto-talkinghead) is not vendored: this runs
against a checkout of it, with its checkpoints, in its own virtualenv. It
measures what the avatar spec asks for and nothing is assumed:

  load        seconds to build the pipeline (cold: models onto the GPU)
  register    seconds to register the portrait (once per portrait)
  first       seconds from "the WAV is ready" to the first rendered frame
  onset       the pre-roll a player needs so that playback never stalls:
              max over frames of (arrival - index / fps)
  fps         frames per second sustained over the utterance
  rtf         render time / audio time (below 1 is faster than real time)
  vram        peak GPU memory, torch's own and the whole card's

The audio is fed the way Douglas's pipeline delivers it today: a completed
WAV, so every chunk is available at once and the renderer is the only
thing being waited for.

  python ditto_bench.py --ditto C:/DougAvatar/ditto-talkinghead \
      --portrait douglas-portrait.png --wav a.wav b.wav --runs 5 \
      --json out.json [--save-dir out/] [--backend pytorch|trt]
"""
import argparse
import json
import os
import statistics
import subprocess
import sys
import threading
import time
import wave

import numpy as np

FPS = 25
CHUNK = (3, 5, 2)                       # Ditto's online chunking: 5 new frames a call


def read_wav_16k(path: str) -> tuple[np.ndarray, float]:
    """A 16-bit WAV as float32 mono at 16 kHz, and its length in seconds."""
    import librosa
    with wave.open(path, "rb") as w:
        rate, width, ch, n = w.getframerate(), w.getsampwidth(), w.getnchannels(), w.getnframes()
        raw = w.readframes(n)
    if width != 2:
        raise SystemExit(f"{path}: 16-bit PCM wanted, got {width * 8}-bit")
    pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        pcm = pcm.reshape(-1, ch).mean(1)
    if rate != 16000:
        pcm = librosa.resample(pcm, orig_sr=rate, target_sr=16000)
    return pcm, n / rate


class GpuWatch(threading.Thread):
    """The whole card's memory, power and temperature, sampled while a run goes."""

    def __init__(self, every: float = 0.25):
        super().__init__(daemon=True)
        self.every, self.rows, self._halt = every, [], threading.Event()

    def run(self):
        q = "memory.used,utilization.gpu,power.draw,temperature.gpu"
        while not self._halt.is_set():
            try:
                out = subprocess.run(["nvidia-smi", f"--query-gpu={q}", "--format=csv,noheader,nounits"],
                                     capture_output=True, text=True, timeout=5).stdout.strip().split(",")
                self.rows.append([float(x) for x in out])
            except Exception:                      # noqa: BLE001 - a sample missed is not a failure
                pass
            self._halt.wait(self.every)

    def done(self) -> dict:
        self._halt.set()
        self.join(timeout=3)
        if not self.rows:
            return {}
        a = np.array(self.rows)
        return {"card_mem_peak_mib": float(a[:, 0].max()), "util_mean_pct": float(a[:, 1].mean()),
                "power_peak_w": float(a[:, 2].max()), "temp_peak_c": float(a[:, 3].max())}


class Timed:
    """Wraps one pipeline stage and keeps how long each call took."""

    def __init__(self, fn):
        self.fn, self.t = fn, []

    def __call__(self, *a, **k):
        t0 = time.perf_counter()
        try:
            return self.fn(*a, **k)
        finally:
            self.t.append(time.perf_counter() - t0)

    def __getattr__(self, name):                   # setup(), seq_frames, d0 and the rest
        return getattr(self.fn, name)

    def __setattr__(self, name, value):
        if name in ("fn", "t"):
            object.__setattr__(self, name, value)
        else:
            setattr(self.fn, name, value)


class Frames:
    """Stands in for Ditto's video writer: when each frame arrived, and
    optionally the frames themselves into an mp4."""

    def __init__(self, save: str = ""):
        self.at, self.writer, self.shape = [], None, None
        if save:
            import imageio
            self.writer = imageio.get_writer(save, fps=FPS, codec="libx264", pixelformat="yuv420p",
                                             macro_block_size=2, ffmpeg_params=["-crf", "18"])

    def __call__(self, img, fmt="rgb"):
        self.at.append(time.perf_counter())
        self.shape = img.shape
        if self.writer is not None:
            self.writer.append_data(img if fmt == "rgb" else img[..., ::-1])

    def close(self):
        if self.writer is not None:
            self.writer.close()


def pct(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    return xs[min(len(xs) - 1, max(0, int(round(p / 100 * (len(xs) - 1)))))]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ditto", required=True, help="a checkout of ditto-talkinghead")
    ap.add_argument("--backend", default="pytorch", choices=["pytorch", "trt"])
    ap.add_argument("--data-root", default="")
    ap.add_argument("--cfg", default="")
    ap.add_argument("--portrait", required=True)
    ap.add_argument("--wav", nargs="+", required=True)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--steps", type=int, default=10, help="LMDM sampling steps (online default 10)")
    ap.add_argument("--max-size", type=int, default=720, help="longest side of the output")
    ap.add_argument("--lead", type=float, default=0.0,
                    help="feed audio at most this many seconds ahead of the frames drawn (0: all at once)")
    ap.add_argument("--save-dir", default="")
    ap.add_argument("--json", default="")
    a = ap.parse_args()

    ditto = os.path.abspath(a.ditto)
    sys.path.insert(0, ditto)
    ck = os.path.join(ditto, "checkpoints")
    if a.backend == "pytorch":
        data_root = a.data_root or os.path.join(ck, "ditto_pytorch")
        cfg = a.cfg or os.path.join(ck, "ditto_cfg", "v0.4_hubert_cfg_pytorch.pkl")
    else:
        data_root = a.data_root or os.path.join(ck, "ditto_trt_custom")
        cfg = a.cfg or os.path.join(ck, "ditto_cfg", "v0.4_hubert_cfg_trt_online.pkl")

    import torch
    from stream_pipeline_online import StreamSDK

    t0 = time.perf_counter()
    sdk = StreamSDK(cfg, data_root)
    load_s = time.perf_counter() - t0

    stages = {}
    for name in ("audio2motion", "motion_stitch", "warp_f3d", "decode_f3d", "putback"):
        stages[name] = Timed(getattr(sdk, name))
        setattr(sdk, name, stages[name])
    stages["hubert"] = Timed(sdk.wav2feat.w2f.hubert)
    sdk.wav2feat.w2f.hubert = stages["hubert"]

    tmp = os.path.join(a.save_dir or os.environ.get("TEMP", "."), "ditto-bench-discard.mp4")
    os.makedirs(os.path.dirname(tmp), exist_ok=True)
    online = dict(online_mode=True, overlap_v2=70, sampling_timesteps=a.steps, max_size=a.max_size)

    results, register_s = [], []
    for path in a.wav:
        audio, secs = read_wav_16k(path)
        n_frames = int(np.ceil(len(audio) / 16000 * FPS))
        for run in range(a.runs):
            for s in stages.values():
                s.t.clear()
            torch.cuda.reset_peak_memory_stats()
            watch = GpuWatch()
            watch.start()

            t0 = time.perf_counter()
            sdk.setup(a.portrait, tmp, **online)
            register_s.append(time.perf_counter() - t0)
            sdk.writer.close()                                     # Ditto's own: not wanted
            save = ""
            if a.save_dir and run == a.runs - 1:
                save = os.path.join(a.save_dir, f"ditto-{a.backend}-{os.path.splitext(os.path.basename(path))[0]}.silent.mp4")
            frames = Frames(save)
            sdk.writer = frames
            sdk.setup_Nd(N_d=n_frames)

            padded = np.concatenate([np.zeros((CHUNK[0] * 640,), dtype=np.float32), audio], 0)
            split = int(sum(CHUNK) * 0.04 * 16000) + 80
            ready = time.perf_counter()                            # "the WAV is ready"
            for k, i in enumerate(range(0, len(padded), CHUNK[1] * 640)):
                # The feature extractor shares the card with the drawing: fed
                # all at once it takes the first seconds' frames' time.
                while a.lead > 0 and k * CHUNK[1] - len(frames.at) > a.lead * FPS + 20:
                    time.sleep(0.004)
                chunk = padded[i:i + split]
                if len(chunk) < split:
                    chunk = np.pad(chunk, (0, split - len(chunk)))
                sdk.run_chunk(chunk, CHUNK)
            fed = time.perf_counter()
            sdk.close()
            done = time.perf_counter()
            frames.close()
            gpu = watch.done()

            at = np.array(frames.at) - ready
            if len(at) == 0:
                results.append({"wav": os.path.basename(path), "run": run, "failed": "no frames"})
                continue
            idx = np.arange(len(at)) / FPS
            gaps = np.diff(at)
            r = {
                "wav": os.path.basename(path), "run": run, "audio_s": round(secs, 2),
                "frames": int(len(at)), "frames_wanted": n_frames, "size": list(frames.shape[:2]),
                "first_frame_s": round(float(at[0]), 3),
                "onset_stall_free_s": round(float((at - idx).max()), 3),
                "fps": round(float(len(at) / (at[-1] - at[0])) if len(at) > 1 else 0.0, 1),
                "rtf": round(float((done - ready) / secs), 3),
                "feed_s": round(fed - ready, 3),
                "worst_gap_ms": round(float(gaps.max() * 1000), 1) if len(gaps) else 0.0,
                "torch_peak_mib": round(torch.cuda.max_memory_allocated() / 2**20),
                "torch_reserved_mib": round(torch.cuda.max_memory_reserved() / 2**20),
                "stage_ms": {k: round(1000 * statistics.mean(s.t), 2) for k, s in stages.items() if s.t},
                "stage_calls": {k: len(s.t) for k, s in stages.items() if s.t},
                **gpu,
            }
            results.append(r)
            print(json.dumps(r), flush=True)

    ok = [r for r in results if "failed" not in r]
    warm = [r for r in ok if r["run"] > 0] or ok
    summary = {
        "renderer": "ditto", "backend": a.backend, "steps": a.steps, "max_size": a.max_size, "lead_s": a.lead,
        "gpu": torch.cuda.get_device_name(0), "torch": torch.__version__,
        "load_s": round(load_s, 2),
        "register_s_first": round(register_s[0], 2), "register_s_warm_p50": round(pct(register_s[1:] or register_s, 50), 2),
        "runs": len(ok), "failed": len(results) - len(ok),
    }
    for key in ("first_frame_s", "onset_stall_free_s", "fps", "rtf", "worst_gap_ms",
                "torch_peak_mib", "card_mem_peak_mib"):
        vals = [r[key] for r in warm if r.get(key) is not None]
        if vals:
            summary[key] = {"p50": pct(vals, 50), "p95": pct(vals, 95), "min": min(vals), "max": max(vals)}
    print("SUMMARY " + json.dumps(summary), flush=True)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"summary": summary, "runs": results}, f, indent=1)


if __name__ == "__main__":
    main()
