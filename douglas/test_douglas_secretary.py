#!/usr/bin/env python3
"""douglas-secretary: no microphone, no model, no graphics card. First what
it decides (douglas_secretary.py), by itself. Then the service, run as it
is run: once beside the real douglas-compute with its stand-in recogniser
(a session from its first piece to its last line, with the service and the
ledger each killed on the way), and again beside a scripted stand-in for
douglas-compute, for what the real one will not do on demand: refuse,
fail, lose a job.

Standard library only, like the service itself.

    python3 douglas/test_douglas_secretary.py
"""
import array
import importlib.util
import json
import os
import pathlib
import random
import shutil
import signal
import socket
import socketserver
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import zlib

here = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("douglas_secretary", here / "douglas_secretary.py")
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)

fails = []
RATE = P.RATE


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f" want {want!r}"))
    if not ok:
        fails.append(label)


def until(fn, timeout=20.0, every=0.05):
    """What fn answers, once it answers something; None if it never does."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            got = fn()
        except (OSError, ValueError, KeyError, TypeError):
            got = None
        if got:
            return got
        time.sleep(every)
    return None


def speech(seconds: float, seed: int) -> bytes:
    """Three and a half seconds of noise, half a second of near silence,
    and again: sound with places to cut it."""
    rnd = random.Random(seed)
    pcm = array.array("h", ((rnd.randint(-6000, 6000) if (i % (4 * RATE)) < 3.5 * RATE else rnd.randint(-20, 20))
                            for i in range(int(seconds * RATE))))
    if sys.byteorder == "big":
        pcm.byteswap()
    return pcm.tobytes()


def crc(pcm: bytes) -> str:
    return f"{zlib.crc32(pcm) & 0xFFFFFFFF:08x}"


# ── what it decides ──────────────────────────────────────────────────────

print("a piece")
check("its length is its bytes", P.seconds(640000), 20.0)
check("none, odd and too long are not pieces",
      [P.piece_fault(n, 40) for n in (0, 3, 40 * 2 * RATE + 2, 640000)], ["empty", "odd", "too long", ""])
check("the first begins where it says", P.place(None, 0.4, 30.0), 0.4)
check("one that begins where the last ended follows it", P.place(20.0, 20.1, 60.0), 20.0)
check("one that says nothing follows it", P.place(20.0, None, 60.0), 20.0)
check("one that overlaps is put after it", P.place(20.0, 12.0, 60.0), 20.0)
check("a later one leaves a hole", P.place(20.0, 80.0, 100.0), 80.0)
check("none begins in the future", P.place(20.0, 500.0, 60.0), 60.0)
check("and nonsense is the same as nothing", [P.place(20.0, v, 60.0) for v in ("x", float("nan"), -3)],
      [20.0, 20.0, 20.0])
check("a press is when the device says, if the session has had that time",
      [P.point(12.5, 30.0), P.point(99, 30.0), P.point(None, 30.04), P.point(-1, 30.0)], [12.5, 30.0, 30.04, 30.0])

print("the timeline")
pieces = [{"n": 0, "t0": 0.0, "dur": 20.0, "bytes": 640000}, {"n": 1, "t0": 20.0, "dur": 20.0, "bytes": 640000},
          {"n": 2, "t0": 100.0, "dur": 20.0, "bytes": 640000}, {"n": 3, "t0": 150.0, "dur": 10.0, "bytes": 320000}]
events = [{"at": 40.0, "kind": "pause"}, {"at": 99.0, "kind": "resume"}, {"at": 12.0, "kind": "bookmark", "note": "x"}]
check("a pause is from when to when", P.paused(events, 160.0), [(40.0, 99.0)])
check("one never resumed lasts to the end", P.paused(events[:1], 160.0), [(40.0, 160.0)])
check("a hole a pause accounts for is no gap; one it does not is",
      P.gaps(pieces, events, 160.0), [{"at": 120.0, "len": 30.0}])
check("with no pause both are", [g["at"] for g in P.gaps(pieces, [], 160.0)], [40.0, 120.0])
check("a second of slack is not a gap", P.gaps([pieces[0], dict(pieces[1], t0=22.0)], [], 60.0), [])
check("what happened, in order", [(e["at"], e["kind"]) for e in P.timeline(pieces, events, 160.0)],
      [(12.0, "bookmark"), (40.0, "pause"), (120.0, "gap")])
check("stretches with no hole in them",
      P.runs(pieces), [{"t0": 0.0, "first": 0, "pieces": 2, "samples": 640000},
                       {"t0": 100.0, "first": 2, "pieces": 1, "samples": 320000},
                       {"t0": 150.0, "first": 3, "pieces": 1, "samples": 160000}])

print("where to cut")
s8 = speech(8, 1)
q = P.quietest(s8)
check("the quietest place is in a quiet half second", 3.5 <= (q / RATE) % 4 <= 4.0, True)
check("of two as quiet, the later", P.quietest(bytes(4 * RATE)) > 1.8 * RATE, True)
check("too little to choose from is cut at its end", P.quietest(bytes(1000)), 500)
cut = P.spans(50 * RATE, 20, 6, lambda lo, hi: lo + P.quietest(speech(50, 2)[lo * 2:hi * 2]))
check("spans cover it all, in order", (cut[0][0], cut[-1][1], all(a[1] == b[0] for a, b in zip(cut, cut[1:]))),
      (0, 50 * RATE, True))
check("none longer than allowed", max(b - a for a, b in cut) <= 20 * RATE, True)
check("each cut where it is quiet", [3.5 <= (b / RATE) % 4 <= 4.0 for _a, b in cut[:-1]], [True] * (len(cut) - 1))
check("a short one is one span", P.spans(5 * RATE, 20, 6, None), [(0, 5 * RATE)])
check("a cut is only ever in the stretch it was looked for in, and always moves on",
      P.spans(3 * RATE, 1, 0.5, lambda lo, hi: 0),
      [(0, 8001), (8001, 16002), (16002, 24003), (24003, 32004), (32004, 48000)])
w = P.wav(b"\x01\x00" * 100)
check("a span is handed over as a WAV", (w[:4], w[8:12], len(w), int.from_bytes(w[24:28], "little")),
      (b"RIFF", b"WAVE", 244, RATE))
check("a segment is put where its span was",
      P.lifted({"start": 1.5, "end": 3.0, "text": " so then ", "words": [{"s": 1.5, "e": 2.0, "w": "so"}, {"x": 1}]},
               100.0),
      {"t0": 101.5, "t1": 103.0, "text": "so then", "words": [{"s": 101.5, "e": 102.0, "w": "so"}]})
check("times as they are shown", [P.stamp(t) for t in (7, 727, 3727)], ["00:07", "12:07", "1:02:07"])

print("when its sound is all here, and how long it is kept")
st = {"state": "stopped", "expects": 5, "next": 5, "last": 100.0, "stopped": 100.0}
check("every piece the device made has come", P.settled(st, 100.5, 600, 86400), True)
check("one is still on a phone that cannot reach the house: it is waited for",
      P.settled(dict(st, next=4), 100.0 + 3600, 600, 86400), False)
check("but not for ever", P.settled(dict(st, next=4), 100.0 + 86400, 600, 86400), True)
check("if nobody said how many there were, until none has come for a while",
      [P.settled(dict(st, expects=None), t, 600, 86400) for t in (650.0, 701.0)], [False, True])
check("a recording is not closed", P.settled(dict(st, state="paused"), 1e9, 600, 86400), False)
D = 86400.0
cfg = {"keep_audio_d": 7, "keep_d": 90, "drop_audio": False}
s = {"state": "stopped", "stopped": 0.0, "private": 0, "audio_gone": None, "transcribed": 10.0, "holes": 0}
check("nothing goes before its time", P.due(s, 6 * D, cfg), "")
check("the sound goes a week after the transcript", P.due(s, 7 * D + 11, cfg), "audio")
check("the session after ninety days", P.due(dict(s, audio_gone=1.0), 90 * D, cfg), "all")
check("a private one at the shorter", P.due(dict(s, private=1), 7 * D, cfg), "all")
check("sound not yet written down is not dropped for its age", P.due(dict(s, transcribed=None), 30 * D, cfg), "")
check("dropped at once, if that is the setting", P.due(s, 11.0, dict(cfg, drop_audio=True)), "audio")
check("but not while some of it is still to be tried again",
      P.due(dict(s, holes=1), 11.0, dict(cfg, drop_audio=True)), "")
check("0 days is for ever", P.due(s, 9999 * D, {"keep_audio_d": 0, "keep_d": 0, "drop_audio": False}), "")
check("a recording under way is never due", P.due(dict(s, state="recording"), 999 * D, cfg), "")

# ── the service, as it is run ────────────────────────────────────────────

scratch = tempfile.mkdtemp(prefix="sec-")
PROCS, LOGS = {}, {}


def answering(path: str) -> bool:
    s = socket.socket(socket.AF_UNIX)
    try:
        s.connect(path)
        return True
    except OSError:
        return False
    finally:
        s.close()


def secretary(name: str, **more):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SECRETARY_", "COMPUTE_"))}
    env.update(SECRETARY_DIR=os.path.join(scratch, name, "var"), SECRETARY_RUN=os.path.join(scratch, name),
               SECRETARY_TEND_S="0.1", SECRETARY_POLL_S="0.2", PYTHONUNBUFFERED="1")
    env.update({k: str(v) for k, v in more.items()})
    os.makedirs(os.path.join(scratch, name), exist_ok=True)
    LOGS[name] = os.path.join(scratch, name + ".log")
    log = open(LOGS[name], "ab")
    PROCS[name] = subprocess.Popen([sys.executable, "-I", str(here / "douglas-secretary.py"), "serve"],
                                   env=env, stdout=log, stderr=log)
    until(lambda: answering(os.path.join(scratch, name, "capture.sock")))
    return env


def ask(name: str, msg: dict, body: bytes = b"", door: str = "owner", short: int = 0, timeout: float = 30.0) -> dict:
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(timeout)
    s.connect(os.path.join(scratch, name, door + ".sock"))
    if body:
        msg = dict(msg, bytes=len(body))
    try:
        s.sendall(json.dumps(msg).encode() + b"\n" + (body[:-short] if short else body))
        s.shutdown(socket.SHUT_WR)
    except OSError:                                # it answered before it had read it all
        pass
    line = s.makefile("rb").readline()
    s.close()
    return json.loads(line)


def piece(name: str, ident: str, n: int, pcm: bytes, t0=None, **more) -> dict:
    return ask(name, dict({"op": "piece", "id": ident, "n": n}, **({} if t0 is None else {"t0": t0})), pcm, **more)


def sess(name: str, ident: str) -> dict:
    return ask(name, {"op": "session", "id": ident})["session"]


def db(name: str, sql: str, *args) -> list:
    con = sqlite3.connect(f"file:{os.path.join(scratch, name, 'var', 'secretary.db')}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(sql, args).fetchall()]
    finally:
        con.close()


def state_file(name: str) -> dict:
    with open(os.path.join(scratch, name, "state.json")) as f:
        return json.load(f)


def compute_real():
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GPU_", "COMPUTE_", "SECRETARY_"))}
    env.update(COMPUTE_DIR=os.path.join(scratch, "cvar"), COMPUTE_RUN=os.path.join(scratch, "crun"),
               COMPUTE_TAILSCALE="none", COMPUTE_POLL_S="0.2", COMPUTE_RETRY_S="0.2", COMPUTE_WAIT_S="0.2",
               COMPUTE_CPU_BACKEND="fake", COMPUTE_CPU_PYTHON=sys.executable, COMPUTE_CPU_ARGS="--fake-delay 0.04",
               COMPUTE_VOICE_STATE=os.path.join(scratch, "voice.json"), PYTHONUNBUFFERED="1")
    log = open(os.path.join(scratch, "compute.log"), "ab")
    PROCS["compute"] = subprocess.Popen([sys.executable, "-I", str(here / "douglas-compute.py"), "serve"],
                                        env=env, stdout=log, stderr=log)
    until(lambda: answering(os.path.join(scratch, "crun", "consumer.sock")))


def ask_compute(door: str, msg: dict) -> dict:
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(20)
    s.connect(os.path.join(scratch, "crun", door + ".sock"))
    s.sendall(json.dumps(msg).encode() + b"\n")
    line = s.makefile("rb").readline()
    s.close()
    return json.loads(line)


def kill(name: str, sig=signal.SIGKILL) -> None:
    PROCS[name].send_signal(sig)
    PROCS[name].wait()


def expected(name: str, ident: str, sound: list) -> list:
    """The lines the stand-in recogniser must have given for a session:
    a line for every two seconds of each span, whose text is a checksum of
    exactly those samples. `sound` is what the test sent, piece by piece."""
    out, step = [], 2 * RATE
    for sp in db(name, "SELECT * FROM spans WHERE session = ? ORDER BY k", ident):
        run = b"".join(sound[sp["first"]:])
        for i, at in enumerate(range(sp["a"], sp["b"], step)):
            end = min(sp["b"], at + step)
            out.append((round(round((at - sp["a"]) / RATE, 3) + sp["t0"], 2),
                        round(round((end - sp["a"]) / RATE, 3) + sp["t0"], 2), crc(run[at * 2:end * 2])))
    return sorted(out)


def lines(name: str, ident: str) -> list:
    out, start = [], 0
    while True:
        r = ask(name, {"op": "transcript", "id": ident, "from": start, "limit": 7})
        out += [(ln["t0"], ln["t1"], ln["text"]) for ln in r["lines"]]
        if not r["more"]:
            return out
        start += len(r["lines"])


try:
    compute_real()
    A = secretary("a", SECRETARY_COMPUTE=os.path.join(scratch, "crun", "consumer.sock"), SECRETARY_SETTLE_S="1.0",
                  SECRETARY_SPAN_S="20", SECRETARY_LOOK_S="6")

    print("starting")
    check("not without everyone's agreement", ask("a", {"op": "start", "id": "meet-0001"})["why"], "consent")
    check("which is said outright or not at all",
          ask("a", {"op": "start", "id": "meet-0001", "consent": "yes"})["why"], "consent")
    check("an id is letters, digits and dashes", ask("a", {"op": "start", "id": "../x", "consent": True})["why"], "id")
    check("the house's microphones are not on offer until they are switched on",
          ask("a", {"op": "start", "id": "meet-0001", "consent": True, "scope": "house"})["why"], "house")
    check("refused, nothing was made", ask("a", {"op": "overview"})["kept"], 0)
    r = ask("a", {"op": "start", "id": "meet-0001", "consent": True, "by": "phone", "title": "Kitchen planning"})
    check("with it, a recording begins", (r["ok"], r["session"]["state"], r["session"]["scope"]),
          (True, "recording", "phone"))
    r = ask("a", {"op": "start", "id": "meet-0001", "consent": True})
    check("asked twice is one session", (r.get("again"), ask("a", {"op": "overview"})["kept"]), (True, 1))
    r = ask("a", {"op": "start", "id": "meet-0002", "consent": True})
    check("one at a time, the whole house over", (r["ok"], r["why"], r["session"]["id"]), (False, "busy", "meet-0001"))
    sf = state_file("a")
    check("any program here can see that a recording is under way",
          (sf["recording"], sf["state"], sf["scope"], sf["id"]), (True, "recording", "phone", "meet-0001"))
    check("and nothing of what it is about", "Kitchen" in json.dumps(sf), False)
    check("the file is for all to read; the sound is not",
          (stat.S_IMODE(os.stat(os.path.join(scratch, "a", "state.json")).st_mode),
           stat.S_IMODE(os.stat(os.path.join(scratch, "a", "var")).st_mode),
           stat.S_IMODE(os.stat(os.path.join(scratch, "a", "var", "secretary.db")).st_mode)), (0o644, 0o700, 0o600))
    check("who agreed, and when, is kept with it",
          [ask("a", {"op": "session", "id": "meet-0001"})["consent"][k] for k in ("confirmed", "by")], [True, "phone"])

    print("the two doors")
    check("the pipeline's door starts nothing",
          ask("a", {"op": "start", "id": "meet-0009", "consent": True}, door="capture")["ok"], False)
    check("and reads nothing back", [ask("a", {"op": op, "id": "meet-0001"}, door="capture")["ok"]
                                     for op in ("overview", "transcript", "session", "stop", "delete")], [False] * 5)
    check("it is told whether there is a session to feed",
          [ask("a", {"op": "state"}, door="capture")[k] for k in ("recording", "scope", "next")], [True, "phone", 0])
    check("and cannot feed one that is the phone's",
          piece("a", "meet-0001", 0, speech(1, 9), door="capture")["why"], "door")

    print("pieces")
    sound = [speech(5, 100 + n) for n in range(10)]            # fifty seconds, in ten pieces
    r = piece("a", "meet-0001", 0, sound[0])
    check("a piece is taken at the number expected, and the next is named", (r["ok"], r["next"], r["at"]), (True, 1, 0.0))
    r = piece("a", "meet-0001", 0, sound[0])
    check("the same again is kept once", (r["ok"], r.get("again"), r["next"]), (True, True, 1))
    r = piece("a", "meet-0001", 2, sound[2])
    check("one sent early is asked for in its turn", (r["ok"], r["why"], r["next"]), (False, "out of order", 1))
    check("a piece cut short on the way is not kept",
          (piece("a", "meet-0001", 1, sound[1], short=4000)["ok"], sess("a", "meet-0001")["pieces"]), (False, 1))
    check("nor one with half a sample", piece("a", "meet-0001", 1, sound[1][:-1])["why"], "odd")
    check("nor an empty one", piece("a", "meet-0001", 1, b"")["why"], "empty")
    check("nor one longer than a piece is", piece("a", "meet-0001", 1, bytes(41 * 2 * RATE))["why"], "too long")
    check("nor one for a session there is not", piece("a", "meet-9999", 0, sound[0])["why"], "unknown")
    for n in (1, 2, 3):
        piece("a", "meet-0001", n, sound[n])
    s = sess("a", "meet-0001")
    check("what is here is counted by its bytes", (s["pieces"], s["recorded_s"], s["bytes"]), (4, 20.0, 640000))
    check("each is a file only the service can read",
          sorted((f, stat.S_IMODE(os.stat(os.path.join(scratch, "a", "var", "audio", "meet-0001", f)).st_mode))
                 for f in os.listdir(os.path.join(scratch, "a", "var", "audio", "meet-0001")))[:2],
          [("000000.pcm", 0o600), ("000001.pcm", 0o600)])

    print("the service killed and started again, in the middle of a recording")
    open(os.path.join(scratch, "a", "var", "audio", "meet-0001", "000004.pcm.part"), "wb").write(b"half")
    kill("a")
    secretary("a", **{k: v for k, v in A.items() if k.startswith("SECRETARY_")})
    s = sess("a", "meet-0001")
    check("the session is still under way, and wants the piece it wanted", (s["state"], s["pieces"]), ("recording", 4))
    check("a piece half written is gone: it was never answered",
          os.path.exists(os.path.join(scratch, "a", "var", "audio", "meet-0001", "000004.pcm.part")), False)
    check("the file says so again", state_file("a")["recording"], True)
    for n in range(4, 9):
        piece("a", "meet-0001", n, sound[n])

    print("stopping, with a piece still on its way")
    r = ask("a", {"op": "stop", "id": "meet-0001", "pieces": 10})
    check("stopped, and one piece awaited", (r["session"]["state"], r["session"]["awaited"]), ("stopped", 1))
    check("nothing is recording now", state_file("a")["recording"], False)
    check("another may begin", ask("a", {"op": "start", "id": "meet-0002", "consent": True, "private": True})["ok"],
          True)
    time.sleep(1.5)                                            # longer than a session with no count is waited for
    check("it is waited for, since the device said how many there were", sess("a", "meet-0001")["stage"], "")
    check("the owner's door can say not to wait; the pipeline's cannot",
          ask("a", {"op": "finish", "id": "meet-0001"}, door="capture")["ok"], False)
    check("and taken when it comes", piece("a", "meet-0001", 9, sound[9])["next"], 10)
    s = until(lambda: (lambda v: v if v["stage"] else None)(sess("a", "meet-0001")))
    check("then it is closed and handed over to be written down", s["stage"] in ("preparing", "transcribing", "ready"),
          True)
    check("a piece that comes after that is told so", piece("a", "meet-0001", 10, sound[0])["why"], "over")

    print("the ledger killed and started again, with the session half written down")
    until(lambda: db("a", "SELECT COUNT(*) AS n FROM spans WHERE session = 'meet-0001' AND state = 'asked'")[0]["n"])
    kill("compute")
    why = until(lambda: sess("a", "meet-0001")["why"])
    check("it says what it is waiting for", why, "douglas-compute did not answer")
    compute_real()
    s = until(lambda: (lambda v: v if v["stage"] == "ready" else None)(sess("a", "meet-0001")), timeout=60)
    check("and then goes on to the end", (s["stage"], s["why"], s["holes"], s["spans_done"] == s["spans"]),
          ("ready", "", 0, True))

    print("what was said, and when")
    spans = db("a", "SELECT * FROM spans WHERE session = 'meet-0001' ORDER BY k")
    check("fifty seconds in spans of twenty at most", (len(spans) >= 3, max(sp["dur"] for sp in spans) <= 20.0), (True, True))
    check("each cut in a quiet place", [3.5 <= (sp["b"] / RATE) % 5 <= 4.0 for sp in spans[:-1]], [True] * (len(spans) - 1))
    got, want = lines("a", "meet-0001"), expected("a", "meet-0001", sound)
    check("every line is the sound of its own two seconds, at its own time", got == want and len(got) >= 25, True)
    check("in order, from the beginning to the end", (got[0][0], got[-1][1], got == sorted(got)), (0.0, 50.0, True))
    r = ask("a", {"op": "transcript", "id": "meet-0001", "limit": 2, "words": True})
    check("a line has its time as it is shown, which lane made it, and its words if asked",
          (r["lines"][1]["at"], r["lines"][0]["lane"], r["lines"][0]["words"][0]["w"] == got[0][2], r["total"], r["more"]),
          ("00:02", "cpu", True, len(got), True))
    check("the ledger has kept nothing of it", ask_compute("consumer", {"op": "status", "group": "sec.meet-0001"})["ok"],
          False)

    print("a pause, a place marked and a gap, by the clock")
    t = time.monotonic()                                       # meet-0002 began about a second ago, and is private
    half = [speech(0.5, 200 + n) for n in range(4)]
    time.sleep(max(0.0, 1.2 - (time.monotonic() - t)))
    began = time.time() - sess("a", "meet-0002")["elapsed_s"]
    piece("a", "meet-0002", 0, half[0], t0=0.0)
    piece("a", "meet-0002", 1, half[1], t0=0.5)
    check("a place is marked with a word or two",
          ask("a", {"op": "bookmark", "id": "meet-0002", "at": 0.7, "note": "the  budget\nfigure"})["at"], 0.7)
    check("paused", ask("a", {"op": "pause", "id": "meet-0002", "at": 1.0})["session"]["state"], "paused")
    check("paused twice is paused", ask("a", {"op": "pause", "id": "meet-0002"}).get("again"), True)
    check("a paused meeting is still a meeting", (state_file("a")["recording"], state_file("a")["state"]),
          (True, "paused"))
    time.sleep(max(0.0, began + 5.1 - time.time()))
    check("resumed", ask("a", {"op": "resume", "id": "meet-0002", "at": 5.0})["session"]["state"], "recording")
    time.sleep(max(0.0, began + 5.6 - time.time()))
    check("the next piece is put where it was recorded, not where the last one ended",
          piece("a", "meet-0002", 2, half[2], t0=5.0)["at"], 5.0)
    time.sleep(max(0.0, began + 10.6 - time.time()))
    check("and so is one after sound that never came", piece("a", "meet-0002", 3, half[3], t0=10.0)["at"], 10.0)
    r = ask("a", {"op": "session", "id": "meet-0002"})
    check("the timeline has the place, the pause with its length, and the gap with its own",
          [(e["at"], e["kind"], e.get("len"), e.get("note")) for e in r["timeline"]],
          [(0.7, "bookmark", None, "the budget figure"), (1.0, "pause", 4.0, None), (5.5, "gap", 4.5, None)])
    check("how much is missing is said", (r["gaps"], r["gaps_s"]), (1, 4.5))
    check("resuming a recording that is not paused is refused, not ignored",
          ask("a", {"op": "pause", "id": "meet-0001"})["why"], "state")
    check("a place is not marked in a session that is over", ask("a", {"op": "bookmark", "id": "meet-0001"})["why"],
          "state")

    print("a private session")
    ask("a", {"op": "stop", "id": "meet-0002", "pieces": 4})
    seen = until(lambda: [j for j in ask_compute("owner", {"op": "jobs"}).get("jobs", [])
                          if j["group"] == "sec.meet-0002"], every=0.01)
    check("its spans are marked private where they are written down: they never leave Douglas",
          bool(seen) and all(j["private"] for j in seen), True)
    s = until(lambda: (lambda v: v if v["stage"] == "ready" else None)(sess("a", "meet-0002")), timeout=60)
    got = lines("a", "meet-0002")
    check("its words are where the sound was: nothing is moved up to close a hole",
          (got == expected("a", "meet-0002", half), [ln[0] for ln in got]), (True, [0.0, 5.0, 10.0]))
    r = ask("a", {"op": "private", "id": "meet-0001", "on": True})
    check("marking one private afterwards says what that cannot undo", "already been handed over" in r["text"], True)
    check("private is on or off", ask("a", {"op": "private", "id": "meet-0001", "on": "yes"})["ok"], False)

    print("the overview")
    o = ask("a", {"op": "overview"})
    check("what is kept, newest first", [(s["id"], s["stage"], s["private"]) for s in o["sessions"]],
          [("meet-0002", "ready", True), ("meet-0001", "ready", True)])
    check("in a sentence", o["text"], "Nothing is being recorded. 2 sessions kept.")
    check("how much room is used", (o["disk"]["used"], o["disk"]["full"]), (1600000 + 64000, False))
    check("a title can be given later",
          ask("a", {"op": "title", "id": "meet-0002", "title": "Budget\x00 review " + "x" * 200})["session"]["title"],
          ("Budget review " + "x" * 200)[:80])

    print("deleting")
    check("a session written down is deleted, not cancelled", ask("a", {"op": "cancel", "id": "meet-0001"})["why"],
          "state")
    check("deleted", ask("a", {"op": "delete", "id": "meet-0001"})["gone"], True)
    check("its sound, its words and its rows are gone",
          (os.path.exists(os.path.join(scratch, "a", "var", "audio", "meet-0001")),
           [db("a", f"SELECT COUNT(*) AS n FROM {t} WHERE session = 'meet-0001'")[0]["n"]
            for t in ("pieces", "events", "spans", "lines", "notes")],
           db("a", "SELECT COUNT(*) AS n FROM sessions WHERE id = 'meet-0001'")[0]["n"]), (False, [0] * 5, 0))
    g = ask("a", {"op": "overview"})["gone"]
    check("one line stays: the day, and that a session was deleted",
          (len(g), g[0]["what"], g[0]["day"] == time.strftime("%Y-%m-%d"), sorted(g[0])), (1, "deleted", True,
                                                                                         ["at", "day", "what"]))
    check("asked for again, it is not there", ask("a", {"op": "transcript", "id": "meet-0001"})["why"], "unknown")
    ask("a", {"op": "start", "id": "meet-0003", "consent": True})
    piece("a", "meet-0003", 0, sound[0])
    check("a recording under way can be thrown away whole", ask("a", {"op": "cancel", "id": "meet-0003"})["gone"], True)
    check("and then nothing is recording, and nothing of it is kept",
          (state_file("a")["recording"], os.path.exists(os.path.join(scratch, "a", "var", "audio", "meet-0003")),
           ask("a", {"op": "overview"})["gone"][0]["what"]), (False, False, "cancelled"))

    print("what the journal has")
    kill("a", signal.SIGTERM)
    journal = open(LOGS["a"]).read()
    check("ids, counts and sizes", ("started meet-0001: phone" in journal, "written down meet-0002" in journal), (True, True))
    check("and no title, no note and nothing that was said",
          [w in journal for w in ("Kitchen", "Budget", "budget", want[0][2], got[0][2])], [False] * 5)
    check("stopped by systemd, it ends cleanly", PROCS["a"].returncode, 0)

    # ── beside a scripted stand-in for douglas-compute ───────────────────
    class Stand(socketserver.StreamRequestHandler):
        """douglas-compute's door for work, saying what it is told to say."""
        jobs, forgot, refuse, room = {}, [], set(), True

        def handle(self):
            a = json.loads(self.rfile.readline())
            if a["op"] == "submit":
                self.rfile.read(a["bytes"])
                if not Stand.room:
                    out = {"ok": False, "why": "no room"}
                elif a["id"] in Stand.refuse:
                    out = {"ok": False, "why": "bad input"}
                else:
                    Stand.jobs[a["id"]] = {"id": a["id"], "group": a["group"], "state": "running", "progress": 0.5,
                                           "private": a["private"], "why": ""}
                    out = {"ok": True}
            elif a["op"] == "status":
                jobs = [j for j in Stand.jobs.values() if j["group"] == a["group"]]
                out = {"ok": bool(jobs), "jobs": jobs}
            elif a["op"] == "result":
                out = {"ok": True, "complete": True, "segments": [
                    {"n": 0, "start": 0.0, "end": 1.0, "text": "said in " + a["id"], "lane": "gpu",
                     "words": [{"s": 0.0, "e": 1.0, "w": "said"}]}]}
            else:                                              # forget
                Stand.forgot.append(a.get("id") or a.get("group"))
                for k in [k for k, j in Stand.jobs.items() if k == a.get("id") or j["group"] == a.get("group")]:
                    del Stand.jobs[k]
                out = {"ok": True}
            self.wfile.write(json.dumps(out).encode() + b"\n")

    class Unix(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
        daemon_threads = True

    stand = Unix(os.path.join(scratch, "stand.sock"), Stand)
    threading.Thread(target=stand.serve_forever, daemon=True).start()

    def over(job: str, state: str = "done", why: str = "") -> None:
        Stand.jobs[job].update(state=state, why=why)

    secretary("b", SECRETARY_COMPUTE=os.path.join(scratch, "stand.sock"), SECRETARY_SETTLE_S="0.3",
              SECRETARY_SPAN_S="2", SECRETARY_LOOK_S="0.5", SECRETARY_SPAN_TRIES="2", SECRETARY_HOUSE="1",
              SECRETARY_QUIET_S="1.0")

    print("the house's microphones, once they are switched on")
    check("a session of the house's", ask("b", {"op": "start", "id": "house-001", "consent": True, "scope": "house",
                                                "by": "panel"})["session"]["scope"], "house")
    check("is fed by the pipeline's door", piece("b", "house-001", 0, speech(1, 1), door="capture")["next"], 1)
    check("and by no other", piece("b", "house-001", 1, speech(1, 2))["why"], "door")
    check("the pipeline is told where it stands",
          [ask("b", {"op": "state"}, door="capture")[k] for k in ("recording", "scope", "id", "next")],
          [True, "house", "house-001", 1])
    time.sleep(1.2)
    o = ask("b", {"op": "overview"})
    check("no sound for longer than it should take is shown as interrupted",
          (o["current"]["interrupted"], "No sound has arrived" in o["text"]), (True, True))
    ask("b", {"op": "pause", "id": "house-001"})
    time.sleep(1.2)
    check("which a pause is not", ask("b", {"op": "overview"})["current"]["interrupted"], False)
    ask("b", {"op": "cancel", "id": "house-001"})

    print("parts that fail, are lost, or have to wait")
    six = [speech(1, 300 + n) for n in range(5)]
    ask("b", {"op": "start", "id": "trouble-01", "consent": True})
    for n, pcm in enumerate(six):
        piece("b", "trouble-01", n, pcm)
    Stand.room = False
    ask("b", {"op": "stop", "id": "trouble-01", "pieces": 5})
    why = until(lambda: (lambda v: v["why"] if v["stage"] == "transcribing" else None)(sess("b", "trouble-01")))
    check("no room in the queue is waited out, and said", why, "waiting for room in the queue")
    Stand.room = True
    until(lambda: len(Stand.jobs) == 3)
    check("five seconds in three parts, each a job under the session's name",
          sorted(Stand.jobs), ["sec.trouble-01.0", "sec.trouble-01.1", "sec.trouble-01.2"])
    check("how far along is said while it goes", until(lambda: sess("b", "trouble-01")["progress"]), 0.5)
    over("sec.trouble-01.0")
    over("sec.trouble-01.1", "failed", "the engine failed, 2 times")
    del Stand.jobs["sec.trouble-01.2"]                         # the ledger lost it: handed over again
    until(lambda: "sec.trouble-01.2" in Stand.jobs and "sec.trouble-01.0" not in Stand.jobs)
    del Stand.jobs["sec.trouble-01.2"]                         # and lost again: that is as often as it is tried
    s = until(lambda: (lambda v: v if v["stage"] == "ready" else None)(sess("b", "trouble-01")))
    check("what could be written down is; what could not is counted",
          (s["stage"], s["holes"], s["spans_done"], s["why"]),
          ("ready", 2, 1, "2 of its 3 parts could not be written down"))
    r = ask("b", {"op": "transcript", "id": "trouble-01"})
    check("the transcript says what is missing, where, and why",
          ([ln["text"] for ln in r["lines"]], [(m["t0"], m["why"]) for m in r["missing"]]),
          (["said in sec.trouble-01.0"], [(sp["t0"], w) for sp, w in zip(
              db("b", "SELECT t0 FROM spans WHERE session = 'trouble-01' AND k > 0 ORDER BY k"),
              ("the engine failed, 2 times", "lost"))]))
    check("what came back was taken out of the ledger", "sec.trouble-01.0" in Stand.forgot, True)
    Stand.forgot.clear()
    check("the rest is tried again when asked", ask("b", {"op": "again", "id": "trouble-01"})["session"]["stage"],
          "transcribing")
    until(lambda: len(Stand.jobs) == 2)
    check("an old try is cleared out of the ledger first", sorted(Stand.forgot),
          ["sec.trouble-01.1", "sec.trouble-01.2"])
    over("sec.trouble-01.1")
    over("sec.trouble-01.2")
    s = until(lambda: (lambda v: v if v["stage"] == "ready" else None)(sess("b", "trouble-01")))
    check("and then it is whole", (s["holes"], s["lines"], s["why"]), (0, 3, ""))
    check("its lines in the order they were said", [ln[2][-1] for ln in lines("b", "trouble-01")], ["0", "1", "2"])
    check("there is nothing to try again now", ask("b", {"op": "again", "id": "trouble-01"})["why"], "state")
    Stand.refuse.add("sec.refused-01.0")
    ask("b", {"op": "start", "id": "refused-01", "consent": True})
    piece("b", "refused-01", 0, six[0])
    ask("b", {"op": "stop", "id": "refused-01", "pieces": 1})
    s = until(lambda: (lambda v: v if v["stage"] == "failed" else None)(sess("b", "refused-01")))
    check("a session of which nothing could be written down says so",
          (s["stage"], s["why"]), ("failed", "none of it could be written down"))
    ask("b", {"op": "start", "id": "silent-001", "consent": True})
    ask("b", {"op": "stop", "id": "silent-001", "pieces": 0})
    s = until(lambda: (lambda v: v if v["stage"] == "ready" else None)(sess("b", "silent-001")))
    check("and one with no sound at all", (s["stage"], s["why"]), ("ready", "nothing was recorded"))
    ask("b", {"op": "start", "id": "other-0001", "consent": True})
    piece("b", "other-0001", 0, six[0])
    check("stopped from another screen, nobody has said how many pieces there were",
          ask("b", {"op": "stop", "id": "other-0001"})["session"]["awaited"], None)
    r = ask("b", dict({"op": "piece", "id": "other-0001", "n": 1, "last": True}), six[1])
    check("the device's last piece says it is the last, and nothing more is waited for",
          (r["next"], bool(until(lambda: sess("b", "other-0001")["stage"]))), (2, True))
    ask("b", {"op": "start", "id": "other-0002", "consent": True})
    piece("b", "other-0002", 0, six[0])
    ask("b", {"op": "stop", "id": "other-0002", "pieces": 3})
    check("pieces that will never come are given up when the owner says so",
          (sess("b", "other-0002")["awaited"], ask("b", {"op": "finish", "id": "other-0002"})["session"]["awaited"],
           bool(until(lambda: sess("b", "other-0002")["stage"]))), (2, 0, True))
    ask("b", {"op": "start", "id": "doomed-001", "consent": True})
    piece("b", "doomed-001", 0, six[0])
    ask("b", {"op": "stop", "id": "doomed-001", "pieces": 1})
    until(lambda: "sec.doomed-001.0" in Stand.jobs)
    ask("b", {"op": "delete", "id": "doomed-001"})
    check("deleting a session that is being written down takes its jobs out of the ledger",
          ("sec.doomed-001" in Stand.forgot, "sec.doomed-001.0" in Stand.jobs), (True, False))
    kill("b", signal.SIGTERM)

    # ── a small quota, short patience and short keeping ──────────────────
    secretary("c", SECRETARY_COMPUTE=os.path.join(scratch, "stand.sock"), SECRETARY_SETTLE_S="0.2",
              SECRETARY_QUOTA_MB=str(100000 / (1 << 20)), SECRETARY_ASK_H=str(1.0 / 3600),
              SECRETARY_MOST_H=str(2.5 / 3600), SECRETARY_KEEP_AUDIO_D=str(1.5 / 86400),
              SECRETARY_KEEP_D=str(4.0 / 86400), SECRETARY_SWEEP_S="0.2")

    print("a recording nobody stops")
    ask("c", {"op": "start", "id": "long-0001", "consent": True})
    check("three seconds fit", piece("c", "long-0001", 0, speech(3, 1))["ok"], True)
    r = piece("c", "long-0001", 1, speech(1, 2))
    check("more than there is room for is refused, and stays on the device", (r["ok"], r["why"], r["next"]),
          (False, "no room", 1))
    check("what does fit is taken, to the last byte", piece("c", "long-0001", 1, bytes(4000))["ok"], True)
    o = ask("c", {"op": "overview"})
    check("the disk is said to be full, and it is not yet asked after", (o["disk"]["full"], o["current"]["asked"]),
          (True, False))
    check("after the time set, it is asked whether it is still wanted",
          until(lambda: ask("c", {"op": "overview"})["current"]["asked"]), True)
    s = until(lambda: (lambda v: v if v["state"] == "stopped" else None)(sess("c", "long-0001")))
    check("and later it stops by itself, and says so", (s["state"], s["why"][:17]), ("stopped", "stopped by itself"))
    check("a full disk refuses a new recording", ask("c", {"op": "start", "id": "long-0002", "consent": True})["why"],
          "no room")

    print("what has had its time")
    until(lambda: "sec.long-0001.0" in Stand.jobs)
    for k in [k for k in Stand.jobs if k.startswith("sec.long-0001.")]:
        over(k)
    s = until(lambda: (lambda v: v if v["stage"] == "ready" else None)(sess("c", "long-0001")))
    check("written down, its sound is still kept", (s["audio"], os.path.isdir(os.path.join(scratch, "c", "var", "audio",
                                                                                            "long-0001"))), (True, True))
    s = until(lambda: (lambda v: v if not v["audio"] else None)(sess("c", "long-0001")))
    check("then the sound goes, and the words stay",
          (s["audio"], os.path.exists(os.path.join(scratch, "c", "var", "audio", "long-0001")), s["lines"] > 0),
          (False, False, True))
    check("the room it took is free again", ask("c", {"op": "overview"})["disk"]["used"], 0)
    gone = until(lambda: [g for g in ask("c", {"op": "overview"})["gone"] if g["what"] == "kept its time"])
    check("and then the session, leaving its one line",
          (len(gone), ask("c", {"op": "session", "id": "long-0001"})["why"]), (1, "unknown"))
    kill("c", signal.SIGTERM)

    print("check")
    env = {k: v for k, v in os.environ.items() if not k.startswith("SECRETARY_")}
    env.update(SECRETARY_DIR=os.path.join(scratch, "never"), SECRETARY_RUN=os.path.join(scratch, "never-run"))
    out = subprocess.run([sys.executable, "-I", str(here / "douglas-secretary.py"), "check"], env=env,
                         capture_output=True, text=True, timeout=30)
    said = json.loads(out.stdout)
    check("says what it would run with", (said["span_s"], said["keeps"]["keep_d"], said["house"]), (300.0, 90.0, False))
    check("and touches nothing", os.path.exists(os.path.join(scratch, "never")), False)
finally:
    for p in PROCS.values():
        if p.poll() is None:
            p.kill()
            p.wait()
    shutil.rmtree(scratch, ignore_errors=True)

print()
if fails:
    print(f"{len(fails)} failed:")
    for f in fails:
        print("  " + f)
    sys.exit(1)
print("all passed")
