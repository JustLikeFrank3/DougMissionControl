#!/usr/bin/env python3
"""flashhead_bench - how fast SoulX-FlashHead Lite animates Douglas's portrait.

The challenger to Ditto. Run from a checkout of github.com/Soul-AILab/SoulX-FlashHead
(it reads its config by a relative path), in its own virtualenv, with the
Lite model, its LTX VAE and wav2vec2 under models/. The numbers are the same
ones ditto_bench.py reports, so the two can be put side by side:

  first    seconds from "the WAV is ready" to the first frames
  onset    the pre-roll a player needs so playback never stalls
  fps, rtf, vram

FlashHead makes frames in chunks (24 at a time for Lite, about a second of
speech), so a frame "arrives" when its chunk is finished.

  cd C:/DougAvatar/SoulX-FlashHead
  python C:/DougMissionControl/avatar/bench/flashhead_bench.py \
      --portrait douglas-portrait.png --wav a.wav --runs 3 --json out.json
"""
import argparse
import json
import os
import sys
import time
from collections import deque

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.getcwd())
from ditto_bench import GpuWatch, pct                     # noqa: E402 - the same sampling


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ckpt", default="models/SoulX-FlashHead-1_3B")
    ap.add_argument("--wav2vec", default="models/wav2vec2-base-960h")
    ap.add_argument("--portrait", required=True)
    ap.add_argument("--wav", nargs="+", required=True)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--save-dir", default="")
    ap.add_argument("--json", default="")
    a = ap.parse_args()

    import librosa
    import torch
    from flash_head.inference import (get_audio_embedding, get_base_data, get_infer_params,
                                      get_pipeline, run_pipeline)

    t0 = time.perf_counter()
    pipe = get_pipeline(world_size=1, ckpt_dir=a.ckpt, wav2vec_dir=a.wav2vec, model_type="lite")
    load_s = time.perf_counter() - t0
    t0 = time.perf_counter()
    get_base_data(pipe, cond_image_path_or_dir=a.portrait, base_seed=42, use_face_crop=False)
    register_s = time.perf_counter() - t0

    p = get_infer_params()
    rate, fps, cached = p["sample_rate"], p["tgt_fps"], p["cached_audio_duration"]
    frame_num, motion = p["frame_num"], p["motion_frames_num"]
    slice_len = frame_num - motion
    slice_samples = slice_len * rate // fps

    results = []
    for path in a.wav:
        speech, _ = librosa.load(path, sr=rate, mono=True)
        secs = len(speech) / rate
        n_frames = int(np.ceil(secs * fps))
        rem = len(speech) % slice_samples
        if rem:
            speech = np.concatenate([speech, np.zeros(slice_samples - rem, dtype=speech.dtype)])
        slices = speech.reshape(-1, slice_samples)
        for run in range(a.runs):
            pipe.reset_person_name()
            torch.cuda.reset_peak_memory_stats()
            watch = GpuWatch()
            watch.start()
            dq = deque([0.0] * (rate * cached), maxlen=rate * cached)
            end_idx = cached * fps
            start_idx = end_idx - frame_num
            at, chunk_s, videos = [], [], []
            ready = time.perf_counter()
            for chunk in slices:
                c0 = time.perf_counter()
                dq.extend(chunk.tolist())
                emb = get_audio_embedding(pipe, np.array(dq), start_idx, end_idx)
                video = run_pipeline(pipe, emb)[motion:]
                torch.cuda.synchronize()
                frames = video.cpu()
                now = time.perf_counter()
                chunk_s.append(now - c0)
                at.extend([now - ready] * frames.shape[0])
                videos.append(frames)
            done = time.perf_counter()
            gpu = watch.done()
            at = np.array(at[:n_frames])
            idx = np.arange(len(at)) / fps
            r = {
                "wav": os.path.basename(path), "run": run, "audio_s": round(secs, 2),
                "frames": int(len(at)), "frames_wanted": n_frames, "size": list(videos[0].shape[1:3]),
                "first_frame_s": round(float(at[0]), 3),
                "onset_stall_free_s": round(float((at - idx).max()), 3),
                "fps": round(float(sum(v.shape[0] for v in videos) / (done - ready)), 1),
                "rtf": round(float((done - ready) / secs), 3),
                "chunk_s_mean": round(float(np.mean(chunk_s)), 3), "chunk_s_max": round(float(np.max(chunk_s)), 3),
                "chunk_frames": slice_len,
                "torch_peak_mib": round(torch.cuda.max_memory_allocated() / 2**20),
                "torch_reserved_mib": round(torch.cuda.max_memory_reserved() / 2**20),
                **gpu,
            }
            results.append(r)
            print(json.dumps(r), flush=True)
            if a.save_dir and run == a.runs - 1:
                import imageio
                out = os.path.join(a.save_dir, f"flashhead-lite-{os.path.splitext(os.path.basename(path))[0]}.silent.mp4")
                with imageio.get_writer(out, fps=fps, codec="libx264", pixelformat="yuv420p",
                                        ffmpeg_params=["-crf", "18"]) as w:
                    n = 0
                    for v in videos:
                        for f in v.numpy().astype(np.uint8):
                            if n < n_frames:
                                w.append_data(f)
                            n += 1

    warm = [r for r in results if r["run"] > 0] or results
    summary = {"renderer": "flashhead-lite", "compiled": os.environ.get("FLASHHEAD_COMPILE", "1") == "1",
               "lossy_accel": os.environ.get("FLASHHEAD_LOSSY_ACCEL", "0") == "1",
               "gpu": torch.cuda.get_device_name(0), "torch": torch.__version__,
               "load_s": round(load_s, 2), "register_s_first": round(register_s, 2), "runs": len(results)}
    for key in ("first_frame_s", "onset_stall_free_s", "fps", "rtf", "chunk_s_mean",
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
