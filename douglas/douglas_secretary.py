#!/usr/bin/env python3
"""douglas_secretary - the rules of a recorded meeting, by themselves.

Nothing here opens a file, a socket or a clock. douglas-secretary.py loads
this from beside itself and does what it says; the tests ask it directly.

A session's times are seconds from its start, by the clock on the wall: a
pause, or sound that never arrived, is a hole, and nothing after a hole is
moved up to close it. A piece of sound is 16 kHz, 16-bit, mono, and its
length is its bytes: nobody is asked how long it was.
"""
import array
import re
import struct
import sys

RATE = 16000                       # samples a second, of everything kept
SESSION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{5,39}$")
SCOPES = ("phone", "house")        # whose microphone: the device that asked, or DougVoice's
LIVE = ("recording", "paused")     # a meeting is still a meeting while it is paused
JOIN_S = 0.25                      # a piece that begins this close to the last one's end follows it
SLACK_S = 3.0                      # a hole this much longer than its pause is sound that went missing


def seconds(nbytes: int, rate: int = RATE) -> float:
    return nbytes / (2 * rate)


def piece_fault(nbytes: int, most_s: float, rate: int = RATE) -> str:
    """Why a piece is not one, or ''."""
    if nbytes <= 0:
        return "empty"
    if nbytes % 2:
        return "odd"                               # half a sample: it was cut short
    if seconds(nbytes, rate) > most_s:
        return "too long"
    return ""


def place(ends, t0, elapsed: float) -> float:
    """Where on the timeline a piece begins. `ends` is where the last one
    ended (None: this is the first), `t0` what the sender says, `elapsed`
    how long the session has been going by the service's own clock. A piece
    never overlaps the one before it and never begins in the future."""
    try:
        t0 = None if t0 is None else float(t0)
    except (TypeError, ValueError):
        t0 = None
    if t0 is None or t0 != t0 or t0 < 0:           # not said, or not a number
        t0 = 0.0 if ends is None else ends
    t0 = min(t0, max(elapsed, 0.0))
    if ends is not None and t0 - ends <= JOIN_S:
        return ends
    return t0


def point(at, elapsed: float) -> float:
    """When something was pressed: as the device says, if that is a time
    the session has had, else by the service's clock."""
    try:
        at = float(at)
    except (TypeError, ValueError):
        return round(max(elapsed, 0.0), 2)
    if at != at or at < 0 or at > elapsed + 1:
        return round(max(elapsed, 0.0), 2)
    return round(at, 2)


def paused(events: list, end: float) -> list:
    """The stretches a session was paused for, as (from, to)."""
    out, since = [], None
    for e in sorted(events, key=lambda e: e["at"]):
        if e["kind"] == "pause" and since is None:
            since = e["at"]
        elif e["kind"] == "resume" and since is not None:
            out.append((since, max(since, e["at"])))
            since = None
    if since is not None:
        out.append((since, max(since, end)))
    return out


def gaps(pieces: list, events: list, end: float) -> list:
    """Sound that should be there and is not: holes between pieces that no
    pause accounts for. Before the first piece and after the last is not a
    hole: nothing is known to be missing there."""
    stretches, out, last = paused(events, end), [], None
    for p in pieces:
        if last is not None and p["t0"] - last > JOIN_S:
            a, b = last, p["t0"]
            covered = sum(max(0.0, min(b, y) - max(a, x)) for x, y in stretches)
            if b - a - covered > SLACK_S:
                out.append({"at": round(a, 2), "len": round(b - a - covered, 2)})
        last = p["t0"] + p["dur"]
    return out


def timeline(pieces: list, events: list, end: float) -> list:
    """What happened, in order: pauses with their lengths, bookmarks, gaps."""
    out = [{"at": round(a, 2), "kind": "pause", "len": round(b - a, 2)} for a, b in paused(events, end)]
    out += [{"at": round(e["at"], 2), "kind": "bookmark", "note": e.get("note") or ""}
            for e in events if e["kind"] == "bookmark"]
    out += [dict(g, kind="gap") for g in gaps(pieces, events, end)]
    return sorted(out, key=lambda e: (e["at"], e["kind"]))


def runs(pieces: list, rate: int = RATE) -> list:
    """Pieces that follow one another without a hole, as one stretch each:
    where it begins on the timeline, its first piece, how many, how long."""
    out = []
    for p in pieces:
        if out and abs(p["t0"] - (out[-1]["t0"] + out[-1]["samples"] / rate)) <= JOIN_S:
            out[-1]["pieces"] += 1
            out[-1]["samples"] += p["bytes"] // 2
        else:
            out.append({"t0": p["t0"], "first": p["n"], "pieces": 1, "samples": p["bytes"] // 2})
    return out


def quietest(pcm: bytes, rate: int = RATE, win_s: float = 0.3, hop_s: float = 0.02) -> int:
    """The sample, in this stretch, at the middle of its quietest third of a
    second: where to cut so that no word is cut. By energy and nothing
    cleverer. Of two as quiet, the later, so that what is cut off is as long
    as it may be."""
    a = array.array("h")
    a.frombytes(pcm[:len(pcm) & ~1])
    if sys.byteorder == "big":
        a.byteswap()
    hop = max(1, int(hop_s * rate))
    n, w = len(a) // hop, max(1, round(win_s / hop_s))
    if n <= w:
        return len(a)
    energy = [sum(x * x for x in a[i * hop:(i + 1) * hop]) for i in range(n)]
    run = sum(energy[:w])
    best, at = run, 0
    for i in range(1, n - w + 1):
        run += energy[i + w - 1] - energy[i - 1]
        if run <= best:
            best, at = run, i
    return at * hop + (w * hop) // 2


def spans(total: int, most_s: float, look_s: float, quiet, rate: int = RATE) -> list:
    """A stretch of `total` samples as spans of at most `most_s`, each cut
    where `quiet(lo, hi)` says the quietest sample between two is. Looked
    for in the last `look_s` of what a span may hold."""
    most = max(rate, int(most_s * rate))
    look = min(max(1, int(look_s * rate)), most - 1)
    out, at = [], 0
    while total - at > most:
        hi = at + most
        cut = min(max(int(quiet(hi - look, hi)), hi - look + 1), hi)
        out.append((at, cut))
        at = cut
    if total > at:
        out.append((at, total))
    return out


def wav(pcm: bytes, rate: int = RATE) -> bytes:
    """Mono 16-bit PCM with the header a recogniser wants in front of it."""
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt "
            + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) + b"data" + struct.pack("<I", len(pcm)) + pcm)


def lifted(seg: dict, base: float) -> dict:
    """A segment as the recogniser gave it, timed from the start of its
    span, put where it belongs on the session's timeline."""
    out = {"t0": round(float(seg.get("start") or 0) + base, 2), "t1": round(float(seg.get("end") or 0) + base, 2),
           "text": str(seg.get("text") or "").strip(), "words": []}
    for w in seg.get("words") or []:
        try:
            out["words"].append({"s": round(float(w["s"]) + base, 2), "e": round(float(w["e"]) + base, 2),
                                 "w": str(w["w"])})
        except (KeyError, TypeError, ValueError):
            pass
    return out


def stamp(t: float) -> str:
    """12:07, or 1:02:07 past the hour."""
    t = int(max(0, t))
    return f"{t // 3600}:{t % 3600 // 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60:02d}:{t % 60:02d}"


def settled(s: dict, now: float, settle_s: float, await_s: float) -> bool:
    """Is all of a stopped session's sound here? Yes when the device said
    how many pieces there were and they have come. If it said and they
    have not, they are on a device that cannot reach the house, and are
    waited for for `await_s` since the last one. If it never said, for
    `settle_s`: nothing is known to be missing."""
    if s["state"] != "stopped":
        return False
    quiet = now - max(s["last"] or 0, s["stopped"] or 0)
    if s["expects"] is None:
        return quiet >= settle_s
    return s["next"] >= s["expects"] or quiet >= await_s


def due(s: dict, now: float, cfg: dict) -> str:
    """What of a session has had its time: 'all', 'audio' or ''. `cfg`:
    keep_d (the session, from when it stopped), keep_audio_d (its sound,
    from when the transcript was made), drop_audio (its sound goes as soon
    as the whole of it is transcribed). 0 days is for ever. A private
    session goes at the shorter of the two. Sound of which some could not
    be transcribed is not dropped early: it is what trying again needs."""
    if s["state"] in LIVE or s["stopped"] is None:
        return ""
    keep = cfg["keep_d"]
    if s["private"] and cfg["keep_audio_d"] > 0:
        keep = min(keep, cfg["keep_audio_d"]) if keep > 0 else cfg["keep_audio_d"]
    if keep > 0 and now - s["stopped"] >= keep * 86400:
        return "all"
    if s["audio_gone"] or not s["transcribed"]:
        return ""
    if cfg["drop_audio"] and not s["holes"]:
        return "audio"
    if cfg["keep_audio_d"] > 0 and now - s["transcribed"] >= cfg["keep_audio_d"] * 86400:
        return "audio"
    return ""
