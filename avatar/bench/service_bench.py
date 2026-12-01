#!/usr/bin/env python3
"""service_bench - douglas-avatar measured from where a screen sits.

Posts WAVs to a running douglas-avatar the way deck-api does and reads the
frame stream back, so the numbers include the JPEG encoding and the HTTP hop,
not only the drawing:

  first    ms from the request to the first frame in hand
  onset    the pre-roll a player needs for playback never to stall
  fps      frames a second over the utterance
  cancel   ms from asking it to stop to the stream ending (--cancel)

  python service_bench.py --url http://127.0.0.1:9112 --wav a.wav b.wav --turns 30
  python service_bench.py --url ... --wav long.wav --turns 5 --cancel 1.5

Standard library only: it runs anywhere, the Pi included.
"""
import argparse
import http.client
import json
import os
import struct
import threading
import time
import wave
from urllib.parse import urlparse

FPS = 25


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, int(round(p / 100 * (len(xs) - 1)))))] if xs else None


def read_exact(r, n: int) -> bytes:
    out = b""
    while len(out) < n:
        part = r.read(n - len(out))
        if not part:
            raise EOFError
        out += part
    return out


def turn(url, token: str, wav: bytes, name: str, cancel_after: float = 0.0, save: str = "") -> dict:
    u = urlparse(url)
    conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=60)
    headers = {"Content-Type": "audio/wav", "X-Turn": name}
    if token:
        headers["Authorization"] = "Bearer " + token
    t0 = time.perf_counter()
    conn.request("POST", "/render", body=wav, headers=headers)
    r = conn.getresponse()
    if r.status != 200:
        return {"turn": name, "failed": f"HTTP {r.status} {r.read(300)!r}"}
    line = b""
    while not line.endswith(b"\n"):
        line += read_exact(r, 1)
    meta = json.loads(line)
    at, sizes, cancelled_at, ended = [], [], None, None
    if cancel_after > 0:
        def stop():
            nonlocal cancelled_at
            c = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=10)
            cancelled_at = time.perf_counter()
            c.request("POST", "/cancel", headers={k: v for k, v in headers.items() if k != "Content-Type"})
            c.getresponse().read()
        threading.Timer(cancel_after, stop).start()
    try:
        while True:
            index, pts, length = struct.unpack(">III", read_exact(r, 12))
            if length == 0:
                break
            data = read_exact(r, length)
            at.append(time.perf_counter() - t0)
            sizes.append(length)
            if save and index in (0, 25, 100):
                with open(os.path.join(save, f"{name}-{index}.jpg"), "wb") as f:
                    f.write(data)
    except EOFError:
        pass
    ended = time.perf_counter()
    conn.close()
    out = {"turn": name, "seconds": meta.get("seconds"), "frames": len(at)}
    if at:
        idx = [i / FPS for i in range(len(at))]
        out.update(first_ms=round(at[0] * 1000), onset_ms=round(max(a - i for a, i in zip(at, idx)) * 1000),
                   fps=round(len(at) / max(at[-1] - at[0], 1e-6), 1) if len(at) > 1 else 0.0,
                   kb_per_frame=round(sum(sizes) / len(sizes) / 1024, 1))
    if cancelled_at is not None:
        out["cancel_ms"] = round((ended - cancelled_at) * 1000)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:9112")
    ap.add_argument("--token", default=os.environ.get("AVATAR_TOKEN", ""))
    ap.add_argument("--wav", nargs="+", required=True)
    ap.add_argument("--turns", type=int, default=30)
    ap.add_argument("--cancel", type=float, default=0.0, help="cancel each turn after this many seconds")
    ap.add_argument("--save", default="")
    ap.add_argument("--json", default="")
    a = ap.parse_args()

    wavs = []
    for p in a.wav:
        with open(p, "rb") as f:
            wavs.append((os.path.splitext(os.path.basename(p))[0], f.read()))
        with wave.open(p) as w:
            print(f"{p}: {w.getnframes() / w.getframerate():.1f} s at {w.getframerate()} Hz")
    runs = []
    for i in range(a.turns):
        name, wav = wavs[i % len(wavs)]
        r = turn(a.url, a.token, wav, f"bench-{i:03d}-{name}"[:80], a.cancel, a.save)
        runs.append(r)
        print(json.dumps(r), flush=True)
    ok = [r for r in runs if "failed" not in r and r["frames"]]
    summary = {"turns": len(runs), "failed": len(runs) - len(ok)}
    for k in ("first_ms", "onset_ms", "fps", "cancel_ms", "kb_per_frame"):
        vals = [r[k] for r in ok if k in r]
        if vals:
            summary[k] = {"p50": pct(vals, 50), "p95": pct(vals, 95), "max": max(vals), "min": min(vals)}
    print("SUMMARY " + json.dumps(summary))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"summary": summary, "runs": runs}, f, indent=1)


if __name__ == "__main__":
    main()
