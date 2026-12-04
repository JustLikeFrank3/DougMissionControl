#!/usr/bin/env python3
"""frames - the same speech drawn twice, and the two compared picture for picture.

His face is drawn by engines built for one card under one system. Before it
is offered under another (Linux, where Windows is what has been measured),
the same speech is drawn under both and the pictures are laid beside each
other. This keeps what a running douglas-avatar draws, and says how far
apart two such drawings are.

  save      posts a WAV to douglas-avatar the way deck-api does and keeps
            what comes back, as it came: the frame stream, in a file
  compare   two such files: how many pictures each has, and for each pair
            how alike they are (PSNR, in dB, of the decoded pictures)

  python frames.py save --url http://127.0.0.1:9112 --wav hello.wav --seed 7 --out hello.windows.frames
  python frames.py save --url http://127.0.0.1:9112 --wav hello.wav --seed 7 --out hello.windows-2.frames
  python frames.py compare hello.windows.frames hello.windows-2.frames
  python frames.py compare hello.windows.frames hello.linux.frames --sheet windows-above-linux.jpg

The seed. The movement is sampled from noise, and without a seed no two
drawings of the same speech are the same, on one system or two. --seed has
the service begin that noise from a known place for this one drawing, so
that what is left between two drawings is the engines' arithmetic. The first
comparison to make is therefore of one system with itself, seed and all:
that is how far apart "the same" is. Two systems are then as alike as they
can be when they are no further apart than that.

What compare says, and nothing more: it measures, it does not pass
anything. --at-least makes it fail (exit 1) when the pictures differ in
number or any pair is below that many dB, for when a bar has been chosen
from measurements.

save needs only the standard library. compare needs numpy and OpenCV, which
the environment the face runs in has.
"""
import argparse
import http.client
import json
import math
import os
import struct
import sys
import time
from urllib.parse import urlparse

CLOCK = 0xFFFFFFFF                      # a record that carries the house's clock, not a picture
MOST_PICTURE = 8_000_000               # bytes: a record longer than this is not a picture


def read_exact(r, n: int) -> bytes:
    out = b""
    while len(out) < n:
        part = r.read(n - len(out))
        if not part:
            raise EOFError
        out += part
    return out


def read_stream(r):
    """(what the first line says, the pictures as JPEG bytes, how many the
    stream says there were, or None if it ended before it said)."""
    line = b""
    while not line.endswith(b"\n"):
        line += read_exact(r, 1)
        if len(line) > 4000:
            raise ValueError("this is not a frame stream: it has no first line")
    try:
        meta = json.loads(line)
    except ValueError:
        raise ValueError("this is not a frame stream: its first line is not JSON") from None
    if not isinstance(meta, dict):
        raise ValueError("this is not a frame stream: its first line is not an object")
    pictures, total = [], None
    try:
        while True:
            index, _pts, length = struct.unpack(">III", read_exact(r, 12))
            if index == CLOCK and length == 0:
                continue
            if length == 0:
                total = index
                break
            if length > MOST_PICTURE:
                raise ValueError("this is not a frame stream: a record is too long to be a picture")
            pictures.append(read_exact(r, length))
    except EOFError:
        pass
    return meta, pictures, total


def save(url: str, token: str, wav: bytes, out: str, seed=None, turn: str = "frames") -> dict:
    """Draw this speech and keep the stream. What it returns is for a person
    to read; the file is what compare reads."""
    u = urlparse(url)
    conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=120)
    headers = {"Content-Type": "audio/wav", "X-Turn": turn}
    if token:
        headers["Authorization"] = "Bearer " + token
    if seed is not None:
        headers["X-Seed"] = str(int(seed))
    t0 = time.perf_counter()
    conn.request("POST", "/render", body=wav, headers=headers)
    r = conn.getresponse()
    if r.status != 200:
        said = r.read(300)
        conn.close()
        raise RuntimeError(f"HTTP {r.status} {said!r}")
    first, size = None, 0
    part = out + ".part"
    with open(part, "wb") as f:
        while True:
            piece = r.read(65536)
            if not piece:
                break
            if first is None:
                first = time.perf_counter() - t0
            f.write(piece)
            size += len(piece)
    took = time.perf_counter() - t0
    conn.close()
    with open(part, "rb") as f:
        meta, pictures, total = read_stream(f)
    if total is None or total != len(pictures):
        os.remove(part)
        raise RuntimeError(f"the stream ended early: {len(pictures)} pictures, and it "
                           + ("never said how many" if total is None else f"said {total}"))
    os.replace(part, out)
    return {"file": out, "pictures": len(pictures), "seconds": meta.get("seconds"), "bytes": size,
            "seed": seed, "first_ms": round((first or 0) * 1000), "took_s": round(took, 2)}


def decode(jpeg: bytes):
    import cv2
    import numpy as np
    img = cv2.imdecode(np.frombuffer(jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("a picture in the stream is not a JPEG")
    return img


def psnr(a, b) -> float:
    """How alike two pictures of one size are, in dB. The same picture: inf."""
    import numpy as np
    mse = float(np.mean((a.astype(np.float32) - b.astype(np.float32)) ** 2))
    return math.inf if mse == 0 else 10 * math.log10(255.0 ** 2 / mse)


def middle(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if len(xs) % 2 else (xs[len(xs) // 2 - 1] + xs[len(xs) // 2]) / 2


def compare(path_a: str, path_b: str, most_shift: int = 3) -> dict:
    """Two saved streams, pair by pair. A drawing that began a picture late
    would make every pair look wrong, so the pairing is also tried a few
    pictures to either side and the best is said, with what it was."""
    with open(path_a, "rb") as f:
        meta_a, a, _ = read_stream(f)
    with open(path_b, "rb") as f:
        meta_b, b, _ = read_stream(f)
    out = {"a": {"file": path_a, "pictures": len(a), "seconds": meta_a.get("seconds")},
           "b": {"file": path_b, "pictures": len(b), "seconds": meta_b.get("seconds")},
           "same_number": len(a) == len(b)}
    if not a or not b:
        out["compared"] = 0
        out["why_not"] = "one of them has no pictures"
        return out
    da, db = [decode(x) for x in a], [decode(x) for x in b]
    out["a"]["size"], out["b"]["size"] = list(da[0].shape[1::-1]), list(db[0].shape[1::-1])
    if da[0].shape != db[0].shape:
        out["compared"] = 0
        out["why_not"] = "the pictures are not the same size"
        return out

    def pairs(shift: int):
        # a[i] beside b[i + shift]
        lo, hi = max(0, -shift), min(len(da), len(db) - shift)
        return [(i, psnr(da[i], db[i + shift])) for i in range(lo, hi)]

    def score(ps):
        # The middle one: a few bad pairs do not choose the pairing.
        return middle([min(p, 99.0) for _, p in ps]) if ps else -1.0

    tried = {s: pairs(s) for s in range(-most_shift, most_shift + 1)}
    # The plain pairing unless another is clearly better.
    best = max(tried, key=lambda s: (score(tried[s]) - (0 if s == 0 else 0.5), -abs(s)))
    ps = tried[best]
    finite = [p for _, p in ps if p != math.inf]
    worst = min(ps, key=lambda ip: ip[1])
    out.update(compared=len(ps), shift=best, identical=len(ps) - len(finite),
               psnr_plain_pairing=round(score(tried[0]), 2))
    if finite:
        out.update(psnr_mean=round(sum(finite) / len(finite), 2), psnr_middle=round(middle(finite), 2),
                   psnr_lowest=round(worst[1], 2), lowest_at=worst[0],
                   below_30=sum(p < 30 for p in finite), below_35=sum(p < 35 for p in finite))
    out["_pairs"] = ps
    out["_decoded"] = (da, db)
    return out


def sheet(da, db, shift: int, path: str, n: int = 8, side: int = 256) -> None:
    """A row of the first drawing above the same moments of the second."""
    import cv2
    lo, hi = max(0, -shift), min(len(da), len(db) - shift)
    if hi <= lo:
        raise ValueError("nothing to lay side by side")
    picks = sorted({lo + round(k * (hi - 1 - lo) / max(1, n - 1)) for k in range(n)})

    def small(img):
        h, w = img.shape[:2]
        k = min(1.0, side / max(h, w))      # made smaller, never larger
        return cv2.resize(img, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA)
    top = cv2.hconcat([small(da[i]) for i in picks])
    bottom = cv2.hconcat([small(db[i + shift]) for i in picks])
    if not cv2.imwrite(path, cv2.vconcat([top, bottom])):
        raise ValueError(f"the sheet could not be written to {path}")


def say(got: dict) -> str:
    a, b = got["a"], got["b"]
    lines = [f"{a['file']}: {a['pictures']} pictures" + (f", {a['size'][0]}x{a['size'][1]}" if "size" in a else ""),
             f"{b['file']}: {b['pictures']} pictures" + (f", {b['size'][0]}x{b['size'][1]}" if "size" in b else "")]
    if not got["same_number"]:
        lines.append("They do not have the same number of pictures.")
    if not got["compared"]:
        lines.append(f"Not compared: {got['why_not']}.")
        return "\n".join(lines)
    if got["shift"]:
        lines.append(f"They agree best with the second {abs(got['shift'])} picture(s) "
                     f"{'later' if got['shift'] > 0 else 'earlier'} than the first "
                     f"(paired plainly, the middle pair is at {got['psnr_plain_pairing']} dB).")
    lines.append(f"{got['compared']} pairs: {got['identical']} the same to the last bit" +
                 ("." if "psnr_mean" not in got else
                  f"; the others {got['psnr_mean']} dB on average, {got['psnr_middle']} in the middle, "
                  f"{got['psnr_lowest']} at the lowest (picture {got['lowest_at']}); "
                  f"{got['below_35']} below 35 dB, {got['below_30']} below 30."))
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="The same speech drawn twice, compared picture for picture.")
    sub = ap.add_subparsers(dest="what", required=True)
    s = sub.add_parser("save", help="draw a WAV and keep the frame stream")
    s.add_argument("--url", default="http://127.0.0.1:9112")
    s.add_argument("--token", default=os.environ.get("AVATAR_TOKEN", ""))
    s.add_argument("--wav", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--seed", type=int, default=None, help="begin the movement's noise from here (0 to 4294967295)")
    c = sub.add_parser("compare", help="two saved streams, pair by pair")
    c.add_argument("a")
    c.add_argument("b")
    c.add_argument("--sheet", default="", help="write some pairs side by side: the first above, the second below")
    c.add_argument("--json", default="", help="write the numbers here as well")
    c.add_argument("--at-least", type=float, default=None,
                   help="fail unless both have the same number of pictures and every pair is at least this many dB")
    a = ap.parse_args()

    if a.what == "save":
        with open(a.wav, "rb") as f:
            wav = f.read()
        try:
            got = save(a.url, a.token, wav, a.out, seed=a.seed)
        except (OSError, RuntimeError, ValueError) as e:
            print(f"not saved: {e}", file=sys.stderr)
            return 1
        print(f"{got['file']}: {got['pictures']} pictures for {got['seconds']} s of speech, drawn in {got['took_s']} s"
              f" (first byte after {got['first_ms']} ms)" + ("" if a.seed is None else f", seed {a.seed}"))
        if a.seed is None:
            print("No seed was given: another drawing of this speech will not be the same, here or anywhere.")
        return 0

    try:
        got = compare(a.a, a.b)
    except (OSError, ValueError) as e:
        print(f"not compared: {e}", file=sys.stderr)
        return 1
    ps, decoded = got.pop("_pairs", []), got.pop("_decoded", None)
    print(say(got))
    if a.sheet and decoded:
        sheet(decoded[0], decoded[1], got["shift"], a.sheet)
        print(f"sheet: {a.sheet} (the first above, the second below)")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({**got, "pairs": [[i, None if p == math.inf else round(p, 2)] for i, p in ps]}, f, indent=1)
    if a.at_least is not None:
        low = got.get("psnr_lowest")
        if not got["same_number"] or not got["compared"] or (low is not None and low < a.at_least):
            print(f"That is not within {a.at_least} dB, picture for picture.")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
