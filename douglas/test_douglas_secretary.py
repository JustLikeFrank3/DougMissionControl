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
import base64
import http.server
import importlib.util
import json
import os
import pathlib
import random
import re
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

print("a note, held against the lines it names")
L = [{"t0": 0.0, "text": "Ann said the quote from Harlow is 14000 pounds.", "speaker": ""},
     {"t0": 6.0, "text": "I'll send the drawings to Harlow tomorrow.", "speaker": "Speaker 2"},
     {"t0": 9.0, "text": "Maybe we could move the sink.", "speaker": ""}]
check("made of what was said", P.grounded("Harlow quoted 14000 pounds.", L[0]["text"]), 1.0)
check("a figure nobody said is not", P.grounded("Harlow quoted 15000 pounds.", L[0]["text"]), 0.0)
check("nor a 'not' nobody said", P.grounded("Ann did not get a quote from Harlow.", L[0]["text"]), 0.0)
check("nor words from nowhere", P.grounded("The electrician is booked for March.", L[0]["text"]) < 0.6, True)
check("a note with nothing in it to hold against the lines is nobody's", P.grounded("They will do that.", L[0]["text"]), 0.0)
check("the JSON in what a model wrote, reasoning and chatter aside",
      (P.as_json('<think>{"x": 1}</think>Sure: {"items": []} there'), P.as_json("no"), P.as_json("[1]")),
      ({"items": []}, None, None))
c = P.checked({"items": [
    {"kind": "action", "text": "Send the drawings to Harlow.", "lines": [1], "owner": "Speaker 2", "due": "tomorrow"},
    {"kind": "action", "text": "Send the drawings to Harlow tomorrow.", "lines": [1], "owner": "Ann", "due": "5 June"},
    {"kind": "decision", "text": "Move the sink.", "lines": [2]}, "nonsense",
    {"kind": "point", "text": "", "lines": [0]}, {"kind": "point", "text": "The Harlow quote.", "lines": [True]}]},
    L, 0, 3)
check("who is kept if a line says who, or it is that line's speaker; by when if a line says when",
      [(i["kind"], i["owner"], i["due"]) for i in c["items"]],
      [("action", "Speaker 2", "tomorrow"), ("action", "", ""), ("point", "", "")])
check("and every other thing is counted", (c["counts"]["dropped"], c["counts"]["demoted"], c["counts"]["owners_removed"],
                                           c["counts"]["dues_removed"]),
      ({"not a note": 1, "says nothing": 1, "names no line": 1}, 1, 1, 1))
check("a private session proposes nothing for his memory",
      P.checked({"memories": [{"text": "Harlow quoted 14000 pounds.", "lines": [0]}]}, L, 0, 3, True)["candidates"], [])
m = P.merged([c, P.checked({"items": [{"kind": "point", "text": "move the sink", "lines": [2]},
                                      {"kind": "point", "text": "The quote from Harlow.", "lines": [0]}]}, L, 0, 3)])
check("two parts' notes are one meeting's: in the order said, the same one once",
      [(i["at"], i["text"]) for i in m["items"]],
      [(0.0, "The quote from Harlow."), (6.0, "Send the drawings to Harlow."),
       (6.0, "Send the drawings to Harlow tomorrow."), (9.0, "Move the sink.")])
check("the transcript in parts short enough to read", P.parts([{"text": "x" * 50}] * 5, 150), [(0, 2), (2, 4), (4, 5)])
check("one line too long for a part is a part", P.parts([{"text": "x" * 500}] * 2, 150), [(0, 1), (1, 2)])
check("lines as the model is shown them", P.shown(L, 1, 3),
      "[1] 00:06 Speaker 2: I'll send the drawings to Harlow tomorrow.\n[2] 00:09 Maybe we could move the sink.")
check("a summary is held against the notes it was written from",
      [P.summary_ok(t, m["items"]) for t in ("They will send the drawings to Harlow.", "", "Harlow wants 9000 pounds.",
                                             "The plumber never called back about anything.")],
      [True, False, False, False])

print("a meeting as a document")


class Page:
    """What a document is told to put down, in order."""
    def __init__(self):
        self.put = []

    def heading(self, text, **k):
        self.put.append(("heading", text))

    def para(self, text, **k):
        self.put.append(("para", text))

    def row(self, label, text, **k):
        self.put.append(("row", label, text))

    def rule(self):
        pass

    def space(self, points):
        pass


MEETING = {"session": {"title": "Kitchen planning", "scope": "phone", "recorded_s": 754, "private": False,
                       "stage": "ready"},
           "day": "3 December 2026", "from": "19:02", "to": "19:15", "agreed": "19:02",
           "consent": {"confirmed": True, "by": "phone"}, "gaps": 1, "gaps_s": 40,
           "summary": {"state": "done", "text": "They agreed to go with Harlow.",
                       "counts": {"kept": 2, "dropped": {"is not in the lines it names": 3}}},
           "items": [{"kind": "decision", "text": "Go with Harlow.", "stamp": "00:04", "owner": "", "due": ""},
                     {"kind": "action", "text": "Ring them.", "stamp": "01:10", "owner": "Ben", "due": "Friday"}],
           "marks": [{"at": 83, "note": "the price"}, {"at": 200, "note": ""}],
           "lines": [{"t0": 4, "text": "We agreed to go with Harlow.", "speaker": None},
                     {"t0": 70, "text": "Ben will ring them on Friday.", "speaker": "Ann"}],
           "missing": [{"t0": 300, "len": 95, "why": "the recogniser gave up"}]}
pg = Page()
P.compose(pg, MEETING)
check("its name, then what it was: when, how long, on what, and that those present agreed",
      pg.put[:4], [("heading", "Kitchen planning"),
                   ("para", "Recorded 3 December 2026, from 19:02 to 19:15 - 13 minutes of sound, on a phone"),
                   ("para", "Those present agreed to it: confirmed on the phone at 19:02."),
                   ("para", "1 gap in the sound, 40 s in all.")])
check("the summary, and whose it is", pg.put[4:7],
      [("heading", "Summary"), ("para", "They agreed to go with Harlow."),
       ("para", "Written by the model on Douglas from 2 notes, each checked against the lines it names; 3 it proposed "
                "did not hold up and were left out.")])
check("the notes, each with its time, and who and by when where that was said", pg.put[7:10],
      [("heading", "Notes"), ("row", "00:04", "Decision: Go with Harlow."),
       ("row", "01:10", "To do: Ring them. - Ben - by Friday")])
check("the places marked", pg.put[10:13],
      [("heading", "Places marked"), ("row", "01:23", "the price"), ("row", "03:20", "marked")])
check("what was said, with what could not be written down said first", pg.put[13:17],
      [("heading", "What was said"),
       ("para", "From 05:00 for 2 minutes: could not be written down (the recogniser gave up)."),
       ("row", "00:04", "We agreed to go with Harlow."), ("row", "01:10", "Ann: Ben will ring them on Friday.")])
check("and that a machine wrote it down", pg.put[-1][1][:57], "Written down by a machine on Douglas and not checked by a")
pg = Page()
P.compose(pg, MEETING, "notes")
check("the notes alone: nothing that was said", [x[1] for x in pg.put if x[0] == "heading"],
      ["Kitchen planning", "Summary", "Notes", "Places marked"])
pg = Page()
P.compose(pg, MEETING, "transcript")
check("what was said alone", [x[1] for x in pg.put if x[0] == "heading"], ["Kitchen planning", "What was said"])
pg = Page()
P.compose(pg, dict(MEETING, session={"title": "", "scope": "house", "recorded_s": 4000, "private": True, "stage": ""},
                   summary={"state": "none", "why": "nothing was said"}, items=[], marks=[], lines=[], missing=[],
                   consent={}, gaps=0, to=""))
check("one with no name, no notes and nothing written down says so, and makes nothing up",
      [x[1] for x in pg.put[:-1]],
      ["Meeting of 3 December 2026",
       "Recorded 3 December 2026, from 19:02 - 1 h 06 min of sound, with the house's microphones", "Marked private.",
       "Summary", "Not summarized: nothing was said.", "What was said",
       "It had not been written down when this was made."])
check("a file's name: the day and the title in plain letters",
      [P.export_name(t, "2026-12-03") for t in ("Kitchen planning", "", "Ångström & Søn: Q4/2026 – review!", "x" * 90)],
      ["meeting-2026-12-03-kitchen-planning.pdf", "meeting-2026-12-03.pdf", "meeting-2026-12-03-ngstr-m-s-n-q4-2026-review.pdf",
       "meeting-2026-12-03-" + "x" * 40 + ".pdf"])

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
               SECRETARY_TEND_S="0.1", SECRETARY_POLL_S="0.2", SECRETARY_LLM_URL="", PYTHONUNBUFFERED="1")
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


def pdf_words(data: bytes) -> str:
    """What a PDF of ours says, a line for each thing written on it; a row
    is its label, a bar, and what it is the label of."""
    out = []
    for m in re.finditer(rb"<< /Length (\d+) /Filter /FlateDecode >>\nstream\n", data):
        page = zlib.decompress(data[m.end():m.end() + int(m.group(1))]).decode("latin-1")
        rows = {}
        for d in re.finditer(r"BT /F\d [\d.]+ Tf [\d.]+ g ([\d.]+) ([\d.]+) Td \((.*?)(?<!\\)\) Tj ET", page):
            text = re.sub(r"\\(\d{3})", lambda o: bytes([int(o.group(1), 8)]).decode("cp1252"), d.group(3))
            rows.setdefault(d.group(2), []).append((float(d.group(1)), text.replace("\\(", "(").replace("\\)", ")")))
        out += [" | ".join(t for _x, t in sorted(parts)) for parts in rows.values()]
    return "\n".join(out)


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
        jobs, forgot, refuse, room, words = {}, [], set(), True, {}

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
                    {"n": i, "start": float(i), "end": i + 1.0, "text": text, "lane": "gpu",
                     "words": [{"s": float(i), "e": i + 1.0, "w": text.split()[0]}]}
                    for i, text in enumerate(Stand.words.get(a["id"], ["said in " + a["id"]]))]}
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
    ask("b", {"op": "start", "id": "house-002", "consent": True, "scope": "house"})
    piece("b", "house-002", 0, speech(1, 3), door="capture")
    check("a piece with no sound in it is not one, while it is being recorded, whatever it says of itself",
          ask("b", {"op": "piece", "id": "house-002", "n": 1, "last": True}, door="capture")["why"], "empty")
    ask("b", {"op": "stop", "id": "house-002"})
    check("stopped, the pipeline had nothing left: it says so with no sound and the word that this is the end",
          ask("b", {"op": "piece", "id": "house-002", "n": 1, "last": True}, door="capture"),
          {"ok": True, "next": 1, "end": True})
    check("and nothing more is waited for", db("b", "SELECT expects, next FROM sessions WHERE id = 'house-002'"),
          [{"expects": 1, "next": 1}])
    check("without that word, no sound is still not a piece",
          ask("b", {"op": "piece", "id": "house-002", "n": 1}, door="capture")["ok"], False)
    ask("b", {"op": "delete", "id": "house-002"})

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

    # ── the summary, with a model that lies on purpose ───────────────────
    SAID = ["Right, the kitchen. Ann said the quote from Harlow is 14000 pounds.", "We agreed to go with Harlow.",
            "Ben will ring them on Friday to confirm.", "We should probably look at the worktops again.",
            "Does anyone know when the electrician can come?"]

    def lies(shown: str) -> dict:
        """Notes for the lines shown: some true, and one of every kind of untruth."""
        n = {text: int(line[1:line.index("]")]) for line in shown.splitlines() if line.startswith("[")
             for text in SAID if text in line}
        out = {"items": [], "memories": [], "reminders": []}
        if SAID[0] in n:
            out["items"] += [
                {"kind": "decision", "text": "Go with Harlow for the kitchen.", "lines": [n[SAID[0]], n[SAID[1]]]},
                {"kind": "decision", "text": "The budget is 20000 pounds.", "lines": [n[SAID[0]]]},
                {"kind": "action", "text": "Ann will pay the deposit by Monday.", "lines": [n[SAID[0]]],
                 "owner": "Ann", "due": "Monday"}]
            out["memories"] += [{"text": "Harlow quoted 14000 pounds for the kitchen.", "lines": [n[SAID[0]]]},
                                {"text": "Ann is moving to Leeds in March.", "lines": [n[SAID[0]]]}]
        if SAID[2] in n:
            out["items"] += [
                {"kind": "action", "text": "Ben will ring them on Friday to confirm.", "lines": [n[SAID[2]]],
                 "owner": "Ben", "due": "Friday"},
                {"kind": "action", "text": "Somebody is to ring them to confirm.", "lines": [n[SAID[2]]],
                 "owner": "Carol", "due": "next Tuesday"},
                {"kind": "decision", "text": "Look at the worktops again.", "lines": [n[SAID[3]]]},
                {"kind": "point", "text": "Something else entirely.", "lines": []},
                {"kind": "point", "text": "The quote from Harlow.", "lines": [99]},
                {"kind": "rumour", "text": "Ben will ring them.", "lines": [n[SAID[2]]]}]
            out["reminders"] += [{"text": "Ring them on Friday to confirm.", "lines": [n[SAID[2]]], "due": "Friday"}]
        if SAID[4] in n:
            out["items"] += [{"kind": "question", "text": "When can the electrician come?", "lines": [n[SAID[4]]]},
                             {"kind": "decision", "text": "We agreed to go with Harlow.", "lines": [1]}]
        return out

    class Model(http.server.BaseHTTPRequestHandler):
        """The model server: /props, and a reply written a little at a time."""
        asked, dropped, down, honest, garble, delay = [], 0, False, False, False, 0.0
        finish_reason = "stop"

        def log_message(self, *a):
            pass

        def do_GET(self):
            body = json.dumps({"default_generation_settings": {"n_ctx": 4096}}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if Model.down:
                self.send_response(503)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            Model.asked.append(req)
            system, user = req["messages"][0]["content"], req["messages"][1]["content"]
            if system.startswith("You take notes"):
                if Model.garble:
                    reply = "I am afraid I could not make notes of that."
                elif "Nice weather" in user:
                    reply = '<think>nothing here</think>{"items": [], "memories": [], "reminders": [], "empty_reason": "housekeeping"}'
                else:
                    reply = "Here are the notes.\n" + json.dumps(lies(user))
            else:
                data = json.loads(user)
                if system.startswith("Prepare evidence"):
                    reply = {"claims":[{"text":row[2],"lines":[row[0]]} for row in data]}
                elif system.startswith("Audit this draft"):
                    reply = {"additional":[]}
                elif system.startswith("You are the editor"):
                    ref = lambda words: [i for i,text in data if words in text]
                    reply = {"claims":[
                        {"section":"executive","text":"Harlow was selected for the kitchen.","refs":ref("agreed")},
                        {"section":"action","text":"Ben will ring them on Friday to confirm.","refs":ref("Ben will")},
                        {"section":"decision","text":"The work starts on 3 March.","refs":ref("agreed")}]}
                else:
                    reply = {"verdicts":[{"id":row["id"],"supported":"3 March" not in row["claim"],
                                          "lines":[s[0] for s in row["source"]]} for row in data]}
                reply = json.dumps(reply)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            try:
                for i in range(0, len(reply), 40):
                    self.wfile.write(b"data: " + json.dumps(
                        {"choices": [{"delta": {"content": reply[i:i + 40]}}]}).encode() + b"\n\n")
                    self.wfile.flush()
                    time.sleep(Model.delay)
                if Model.finish_reason == "disconnect":
                    return
                self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {}, "finish_reason": Model.finish_reason}]}).encode() + b"\n\n")
                self.wfile.write(b"data: [DONE]\n\n")
            except OSError:
                Model.dropped += 1

    llm = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=llm.serve_forever, daemon=True).start()
    voice = os.path.join(scratch, "voice.json")

    def voice_is(state: str) -> None:
        with open(voice + ".new", "w") as f:
            json.dump({"state": state, "ts": time.time()}, f)
        os.replace(voice + ".new", voice)

    # What douglas-agent says of a question the owner asks from a phone or Flight Deck, which the pipeline's
    # file above never shows: the same two words, in a file of its own.
    owner = os.path.join(scratch, "owner-turn.json")

    def owner_is(state: str) -> None:
        with open(owner + ".new", "w") as f:
            json.dump({"state": state, "ts": time.time()}, f)
        os.replace(owner + ".new", owner)

    def meeting(ident: str, said: list, **more) -> None:
        Stand.words[f"sec.{ident}.0"] = said
        ask("d", dict({"op": "start", "id": ident, "consent": True}, **more))
        piece("d", ident, 0, six[0])
        ask("d", {"op": "stop", "id": ident, "pieces": 1})
        until(lambda: f"sec.{ident}.0" in Stand.jobs)
        over(f"sec.{ident}.0")

    def summary(ident: str, state: str = "done") -> dict:
        return until(lambda: (lambda r: r if (r["summary"] or {}).get("state") == state
                              and r["session"]["stage"] == "ready" else None)(ask("d", {"op": "summary", "id": ident})))

    voice_is("idle")
    owner_is("idle")
    secretary("d", SECRETARY_COMPUTE=os.path.join(scratch, "stand.sock"), SECRETARY_SETTLE_S="0.2",
              SECRETARY_LLM_URL=f"http://127.0.0.1:{llm.server_address[1]}", SECRETARY_SLOT="1",
              SECRETARY_PART_CHARS="150", SECRETARY_VOICE_STATE=voice, SECRETARY_OWNER_STATE=owner, SECRETARY_LLM_TRIES="2",
              SECRETARY_LLM_RETRY_S="0.3")

    print("the summary: nothing while someone is talking to him")
    voice_is("thinking")
    meeting("kitchen-01", SAID, title="Kitchen planning")
    until(lambda: sess("d", "kitchen-01")["stage"] == "summarizing")
    time.sleep(0.8)
    check("written down, it waits: the model is with a turn", (sess("d", "kitchen-01")["stage"], len(Model.asked)),
          ("summarizing", 0))
    Model.delay = 0.15
    voice_is("idle")
    until(lambda: len(Model.asked) == 1)
    voice_is("listening")
    check("a request under way is dropped the moment someone speaks", bool(until(lambda: Model.dropped == 1)), True)
    n = len(Model.asked)
    time.sleep(0.8)
    check("and none is made while they do", len(Model.asked), n)
    voice_is("idle")
    print("the summary: nor while the owner is asking from a phone or Flight Deck, which the pipeline's file does not show")
    Model.delay = 0.3
    until(lambda: len(Model.asked) == n + 1)
    owner_is("thinking")
    check("a request under way is dropped the moment the owner asks", bool(until(lambda: Model.dropped == 2)), True)
    n = len(Model.asked)
    time.sleep(0.8)
    check("and none is made while that is answered", len(Model.asked), n)
    Model.delay = 0.0
    owner_is("idle")
    r = summary("kitchen-01")
    check("then it goes on where it was, a part at a time", (r["summary"]["parts"], r["summary"]["parts_done"]), (3, 3))
    check("the model is asked for by its alias, at temperature 0, on the slot it is given",
          sorted({(q["model"], q["temperature"], q["id_slot"]) for q in Model.asked}), [("douglas", 0, 1)])

    print("the summary: what the model proposed, held against what was said")
    check("what stands, in the order it was said, each with its time and its lines",
          [(i["kind"], i["text"], i["stamp"], i["lines"]) for i in r["items"]],
          [("decision", SAID[0] + " " + SAID[1], "00:00", [0, 1]),
           ("action", "Ben will ring them on Friday to confirm.", "00:02", [2]),
           ("point", SAID[3], "00:03", [3]),
           ("question", SAID[4], "00:04", [4])])
    check("who and by when are kept where a line says so, and nowhere else",
          [(i["owner"], i["due"]) for i in r["items"] if i["kind"] == "action"], [("Ben", "Friday")])
    c = r["summary"]["counts"]
    check("an action nobody took on, a figure nobody said, a line that is not there, a line from another part, "
          "no line at all, and a kind there is not: all dropped, and counted",
          c["dropped"], {"is not in the lines it names": 3, "names no line": 1, "names a line that is not there": 2,
                         "of no kind there is": 1})
    check("something only floated is a point, not a decision; a name and a date nobody said are taken off",
          (c["demoted"], c["owners_removed"], c["dues_removed"], c["proposed"], c["kept"]), (1, 1, 1, 14, 6))
    check("a summary with a date that is in no note is not used: one is made from the notes instead",
          (r["summary"]["by"], "3 March" in r["summary"]["text"], "Harlow was selected" in r["summary"]["text"]),
          ("synthesis", False, True))
    check("what is proposed for his memory: only what was said",
          [(k["kind"], k["text"], k["due"], k["state"], k["written"]) for k in r["candidates"]],
          [("memory", "Harlow quoted 14000 pounds for the kitchen.", "", "proposed", False),
           ("reminder", "Ring them on Friday to confirm.", "Friday", "proposed", False)])
    check("the overview says something is waiting for a yes", (ask("d", {"op": "overview"})["waiting"],
                                                                sess("d", "kitchen-01")["waiting"]), (2, 2))

    print("a yes, a no, and nothing without one")
    check("the pipeline's door cannot say yes", ask("d", {"op": "approve", "id": "kitchen-01", "n": 0},
                                                    door="capture")["ok"], False)
    r = ask("d", {"op": "approve", "id": "kitchen-01", "n": 0})
    check("a yes hands back what is to be written, and where it came from",
          (r["write"]["kind"], r["write"]["text"], r["write"]["from"]),
          ("memory", "Harlow quoted 14000 pounds for the kitchen.",
           f"the meeting of {time.strftime('%-d %B %Y')}, \"Kitchen planning\""))
    check("it is not called written until the agent says it is",
          (r["candidate"]["state"], r["candidate"]["written"], ask("d", {"op": "overview"})["waiting"]),
          ("approved", False, 2))
    check("asked again before then, the same answer", ask("d", {"op": "approve", "id": "kitchen-01", "n": 0})["write"]["text"],
          "Harlow quoted 14000 pounds for the kitchen.")
    check("written", ask("d", {"op": "written", "id": "kitchen-01", "n": 0})["candidate"]["written"], True)
    check("once written it cannot be approved again, nor dismissed",
          [ask("d", {"op": op, "id": "kitchen-01", "n": 0})["why"] for op in ("approve", "dismiss")], ["state", "state"])
    check("the owner may put it in his own words",
          ask("d", {"op": "approve", "id": "kitchen-01", "n": 1, "text": "Ring Harlow on Friday\nmorning."})["write"]["text"],
          "Ring Harlow on Friday morning.")
    check("and change his mind before it is written", ask("d", {"op": "dismiss", "id": "kitchen-01", "n": 1})["candidate"]["state"],
          "dismissed")
    check("a no is a no", ask("d", {"op": "approve", "id": "kitchen-01", "n": 1})["why"], "state")
    check("what was not approved cannot be called written", ask("d", {"op": "written", "id": "kitchen-01", "n": 1})["why"],
          "state")
    check("nothing is waiting now", ask("d", {"op": "overview"})["waiting"], 0)
    check("there is no such thing as number 7", ask("d", {"op": "approve", "id": "kitchen-01", "n": 7})["why"], "unknown")

    print("handed over as a document")
    r = ask("d", {"op": "export", "id": "kitchen-01"}, timeout=60)
    doc = base64.b64decode(r.get("pdf") or "")
    check("a meeting is given as a PDF, with a name for the file",
          (r["ok"], r["name"], r["what"], r["pages"], r["bytes"] == len(doc), doc[:8], doc.rstrip()[-5:]),
          (True, f"meeting-{time.strftime('%Y-%m-%d')}-kitchen-planning.pdf", "all", 2, True, b"%PDF-1.4", b"%%EOF"))
    words = pdf_words(doc)
    check("in it: its name, the summary, a note with its time, and what was said",
          ["Kitchen planning" in words, "Executive summary" in words,
           "Ben will ring them on Friday to confirm. - Ben - by Friday" in words,
           "00:00 | " + SAID[0] in words, "not checked by a person" in words,
           "Appendix - Full timestamped transcript" in words], [True] * 6)
    check("and nothing of what is proposed for his memory, which is his and not the meeting's",
          ["Harlow quoted 14000 pounds for the kitchen." in words, "memory" in words.lower()], [False, False])
    r = ask("d", {"op": "export", "id": "kitchen-01", "what": "notes"}, timeout=60)
    words = pdf_words(base64.b64decode(r["pdf"]))
    # This meeting has a report, so a transcript added to the notes would be headed as an appendix.
    check("the notes alone have nothing that was said",
          (r["what"], "Ben will ring" in words, "What was said" in words, "Appendix" in words,
           "Full timestamped transcript" in words, SAID[3] in words), ("notes", True, False, False, False, False))
    r = ask("d", {"op": "export", "id": "kitchen-01", "what": "transcript"}, timeout=60)
    words = pdf_words(base64.b64decode(r["pdf"]))
    check("what was said alone has no notes", (r["what"], "Summary" in words, SAID[3] in words), ("transcript", False, True))
    check("asked for something there is not, it is all of it", ask("d", {"op": "export", "id": "kitchen-01",
                                                                      "what": "everything else"}, timeout=60)["what"], "all")
    check("the pipeline's door cannot have one", ask("d", {"op": "export", "id": "kitchen-01"}, door="capture")["ok"], False)
    check("nor is there one of a meeting there is not", ask("d", {"op": "export", "id": "kitchen-99"})["why"], "unknown")
    ask("d", {"op": "start", "id": "going-on-01", "consent": True})
    check("nor of one still being recorded", ask("d", {"op": "export", "id": "going-on-01"})["why"], "state")
    ask("d", {"op": "cancel", "id": "going-on-01"})
    check("it is kept nowhere here: the folder has what it had",
          [f for _r, _d, fs in os.walk(os.path.join(scratch, "d")) for f in fs if f.endswith(".pdf")], [])

    print("other meetings")
    Model.honest = True
    meeting("honest-001", SAID)
    r = summary("honest-001")
    check("the executive summary cites its paraphrase", (r["summary"]["by"], "[00:01]" in r["summary"]["text"]),
          ("synthesis", True))
    meeting("private-01", SAID, private=True)
    r = summary("private-01")
    check("a private session is summarized, and proposes nothing", (len(r["items"]), r["candidates"]), (4, []))
    asked = len(Model.asked)
    meeting("weather-01", ["Hello.", "Nice weather."])
    r = summary("weather-01")
    check("a meeting with nothing in it yields nothing, and no summary is asked for",
          (r["items"], r["candidates"], r["summary"]["by"], r["summary"]["text"], len(Model.asked) - asked),
          ([], [], "synthesis", "No substantive findings were retained.", 1))
    for ending, reason in [("length", "incomplete model output"), ("disconnect", "incomplete model stream")]:
        Model.finish_reason = ending
        meeting("stream-" + ending, ["Hello.", "Nice weather."])
        result = summary("stream-" + ending, "partial")["summary"]
        check("valid JSON on an incomplete stream stays visibly partial",
              (result["parts_done"], reason in result["why"]), (0, True))
    Model.finish_reason = "stop"
    Model.garble = True
    meeting("garbled-01", ["Hello.", "Nice weather."])
    r = summary("garbled-01", "partial")
    check("a part the model answered in no form is counted, not guessed at",
          (r["items"], r["summary"]["parts_done"], "malformed extraction" in r["summary"]["why"]), ([], 0, True))
    Model.garble, Model.down = False, True
    meeting("nomodel-01", SAID)
    r = summary("nomodel-01", "partial")
    check("a model that does not answer is asked again, and then the session is ready without a summary",
          (r["session"]["stage"], "model unavailable" in r["summary"]["why"], r["items"]), ("ready", True, []))
    Model.down = False
    ask("d", {"op": "summarize", "id": "nomodel-01"})
    check("which can be asked for later", len(summary("nomodel-01")["items"]), 4)
    ask("d", {"op": "delete", "id": "kitchen-01"})
    check("deleting a session takes its notes, its summary and what it proposed with it",
          [db("d", f"SELECT COUNT(*) AS n FROM {t} WHERE session = 'kitchen-01'")[0]["n"]
           for t in ("summaries", "sparts", "items", "candidates", "lines")], [0] * 5)
    kill("d", signal.SIGTERM)
    journal = open(LOGS["d"]).read()
    check("the journal has counts", "summary ready kitchen-01: 4 notes, 2 proposed, 7 dropped by the check" in journal,
          True)
    check("and that a document was made, of how many pages", "exported kitchen-01: all, 2 pages" in journal, True)
    check("and not a word of the notes, the summary or the transcript",
          [w in journal for w in ("Harlow", "worktops", "electrician", "Kitchen", "Friday")], [False] * 5)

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
