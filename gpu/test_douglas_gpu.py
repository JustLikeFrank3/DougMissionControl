#!/usr/bin/env python3
"""douglas-gpu with a stand-in engine and a scripted card: no graphics card,
no model, no nvidia-smi. What is tested is everything round the card: who
may ask and from where, what it says of itself, one job at a time, work
that stops for the face, for a conversation and for the owner's own
programs, an engine that dies, a caller that goes away, and that nothing of
a job is left behind.

Standard library only, like the worker itself."""
import array
import hashlib
import hmac
import http.client
import importlib.util
import io
import json
import os
import pathlib
import random
import socket
import sys
import tempfile
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

here = pathlib.Path(__file__).resolve().parent
scratch = tempfile.mkdtemp()

# ── a stand-in for his face: says whether it is drawing ──────────────────
FACE = {"busy": False, "asked": 0, "renderer": "fake"}


class FaceStub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):                              # noqa: N802
        FACE["asked"] += 1
        data = json.dumps({"ok": True, "busy": FACE["busy"], "renderer": FACE["renderer"], "backend": "cpu"}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


face_srv = ThreadingHTTPServer(("127.0.0.1", 0), FaceStub)
face_srv.daemon_threads = True
threading.Thread(target=face_srv.serve_forever, daemon=True).start()

os.environ.update(
    GPU_TOKEN="WORK-TOKEN", GPU_MACHINE="", GPU_CARD="", GPU_TRANSCRIBE_BACKEND="fake",
    GPU_TRANSCRIBE_DEVICE="cpu", GPU_STATE=os.path.join(scratch, "state.json"),
    GPU_FACE_URL=f"http://127.0.0.1:{face_srv.server_address[1]}", GPU_FACE_EVERY_S="0.05",
    GPU_APPS_EVERY_S="0.05", GPU_CARD_EVERY_S="0.05", GPU_TEND_EVERY_S="0.1",
    GPU_YIELD_TO="FlightSimulator2024.exe", GPU_MAX_HOLD_S="30", GPU_CANCEL_GRACE_S="3")
for k in ("GPU_RESERVE_MIB", "GPU_LISTEN_S", "GPU_BUSY_UTIL_PCT", "GPU_BASELINE_MIB", "GPU_FOREIGN_MIB",
          "GPU_ENGINE_TRANSCRIBE_NEEDS_MIB"):
    os.environ.pop(k, None)

spec = importlib.util.spec_from_file_location("douglas_gpu", here / "douglas-gpu.py")
gpu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gpu)

fails = []
LOGS = []
gpu.log = LOGS.append


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f" want {want!r}"))
    if not ok:
        fails.append(label)


def until(fn, secs=8.0):
    end = time.time() + secs
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.02)
    return False


def wav_of(seconds, seed=1, rate=16000):
    rnd = random.Random(seed)
    pcm = array.array("h", (rnd.randint(-9000, 9000) for _ in range(int(seconds * rate))))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


# ── the scripted card and the scripted machine ───────────────────────────
CARD = {"line": "GPU-abc123, NVIDIA GeForce RTX 5060 Ti, 621.40, 16311, 4950, 11361, 3, 47"}
APPS = {"running": set()}


def card_read():
    if CARD["line"] is None:
        return {"present": False, "why": "nvidia-smi is not installed"}
    got = gpu.parse_card(CARD["line"])
    got["at"] = time.time()
    return got


gpu.running_programs = lambda: set(APPS["running"])

print("what the card says")
c = gpu.parse_card(CARD["line"])
check("a reading", (c["present"], c["uuid"], c["name"], c["driver"], c["mem_total_mib"], c["mem_free_mib"],
                    c["util_pct"], c["temp_c"]),
      (True, "GPU-abc123", "NVIDIA GeForce RTX 5060 Ti", "621.40", 16311.0, 11361.0, 3.0, 47.0))
c = gpu.parse_card("GPU-x, card, 1, 16311, 100, [N/A], [N/A], 40\n")
check("a field the card will not report is None", (c["mem_free_mib"], c["util_pct"], c["temp_c"]), (None, None, 40.0))
check("a line that is not a reading", gpu.parse_card("No devices were found")["present"], False)

print("who may ask")
check("this machine", gpu.may_ask("127.0.0.1"), True)
check("the tailnet", (gpu.may_ask("100.101.102.103"), gpu.may_ask("fd7a:115c:a1e0::1")), (True, True))
check("the tailnet, as IPv6 sees an IPv4 caller", gpu.may_ask("::ffff:100.64.0.9"), True)
check("the home network is not the tailnet", (gpu.may_ask("192.168.1.50"), gpu.may_ask("10.0.0.2")), (False, False))
check("the internet", (gpu.may_ask("8.8.8.8"), gpu.may_ask("not an address")), (False, False))

print("the programs it gives way to")
yt = gpu.yielding_to
check("by its name", yt(["FlightSimulator2024.exe"], {"flightsimulator2024.exe", "explorer.exe"}),
      ["FlightSimulator2024.exe"])
check("without .exe, as Linux has it", yt(["steam.exe"], {"steam"}), ["steam.exe"])
check("by the fifteen letters Linux keeps", yt(["FlightSimulator2024"], {"flightsimulator"}), ["FlightSimulator2024"])
check("not running", yt(["FlightSimulator2024.exe"], {"explorer.exe"}), [])

print("why the lane is shut")
ls = gpu.lane_state
base = dict(switch="open", yielding=[], foreign=False, face_busy=False, hold_left=0.0)
check("open", ls(**base), (True, ""))
check("the owner's switch comes first", ls(**dict(base, switch="shut", face_busy=True, hold_left=5)), (False, "shut"))
check("then the owner's programs", ls(**dict(base, yielding=["x"], foreign=True, face_busy=True)), (False, "yield"))
check("then somebody else's load", ls(**dict(base, foreign=True, hold_left=5)), (False, "foreign"))
check("then the face", ls(**dict(base, face_busy=True, hold_left=5)), (False, "face"))
check("then a conversation", ls(**dict(base, hold_left=0.5)), (False, "hold"))
check("then the pause after a job", ls(**dict(base, listening=True)), (False, "listening"))

print("somebody else's load")
f = gpu.Foreign()
check("with nothing measured, no rule is on", (f.measured, f.feed(0, 99, True, 16000, 0), f.foreign), (False, False, False))
f = gpu.Foreign(busy_util=40, busy_for=6, quiet_for=10)
check("busy, but not for long enough", [f.feed(t, 80, True) for t in (0, 2, 4)], [False, False, False])
check("busy for long enough", f.feed(6, 80, True), True)
check("it stays while a job of ours runs, whatever the load", [f.feed(t, 5, False) for t in (7, 8)], [True, True])
check("quiet, but not for long enough", [f.feed(t, 5, True) for t in (9, 14)], [True, True])
check("quiet for long enough", f.feed(19, 5, True), False)
check("our own load is not somebody else's", [gpu.Foreign(40, 2).feed(t, 99, False) for t in (0, 5, 9)],
      [False, False, False])
f = gpu.Foreign(baseline_mib=2100, foreign_mib=1500)
check("memory: the desktop, the face and our engine account for it",
      (f.feed(0, 0, True, 2100 + 2800 + 4000 + 300, 6800), f.unaccounted_mib), (False, 300))
check("memory: more than that is somebody else's", (f.feed(1, 0, False, 2100 + 6800 + 5000, 6800), f.foreign_mib),
      (True, 1500))
check("memory: and it is gone when the memory is", f.feed(2, 0, True, 2100 + 6800, 6800), False)

print("proof of holding the token")
p1 = gpu.proof("WORK-TOKEN", "nonce0001", "GPU-abc123", "linux", "b00t")
check("it is an HMAC over the nonce and who this is",
      p1, hmac.new(b"WORK-TOKEN", b"douglas-gpu|1|nonce0001|GPU-abc123|linux|b00t", hashlib.sha256).hexdigest())
check("another nonce, another proof", gpu.proof("WORK-TOKEN", "nonce0002", "GPU-abc123", "linux", "b00t") == p1, False)
check("another token, another proof", gpu.proof("OTHER", "nonce0001", "GPU-abc123", "linux", "b00t") == p1, False)

# ── the worker, on a port of its own ─────────────────────────────────────
w = gpu.WORKER = gpu.Worker.__new__(gpu.Worker)
gpu.Card.read = lambda self: card_read()
gpu.Worker.__init__(w)
w.start()
srv = ThreadingHTTPServer(("127.0.0.1", 0), gpu.Handler)
srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]
ENGINE = w.engines["transcribe"]


def ask(method, path, body=None, token="WORK-TOKEN", headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    h = dict(headers or {})
    if token:
        h["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if isinstance(body, dict) else body
    conn.request(method, path, body=data, headers=h)
    r = conn.getresponse()
    raw = r.read()
    conn.close()
    try:
        return r.status, json.loads(raw)
    except ValueError:
        return r.status, raw.decode()


class Job:
    """One asking of /jobs, over a socket of its own, read on a thread: the
    lines as they come. A socket and not http.client, so that the caller
    can go away in the middle."""

    def __init__(self, job, wav, priority="background", params=None, max_hold=None, kind="transcribe"):
        self.lines, self.status, self.refused, self.over = [], None, None, threading.Event()
        h = {"Host": "worker", "Authorization": "Bearer WORK-TOKEN", "X-Job": job, "X-Kind": kind,
             "X-Priority": priority, "X-Params": json.dumps(params or {}), "Content-Length": str(len(wav))}
        if max_hold is not None:
            h["X-Max-Hold"] = str(max_hold)
        self.sock = socket.create_connection(("127.0.0.1", PORT), timeout=30)
        self.sock.sendall(("POST /jobs HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in h.items())
                           + "\r\n").encode() + wav)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            f = self.sock.makefile("rb")
            self.status = int(f.readline().split()[1])
            head = {}
            while True:
                line = f.readline().strip()
                if not line:
                    break
                k, _, v = line.decode().partition(":")
                head[k.lower()] = v.strip()
            if self.status != 200:
                self.refused = json.loads(f.read(int(head.get("content-length", "0"))))
            else:
                while True:
                    line = f.readline()
                    if not line:
                        break
                    self.lines.append(json.loads(line))
        except (OSError, ValueError, IndexError):
            pass
        self.over.set()

    def wait(self, secs=20):
        self.over.wait(secs)
        return self

    def kinds(self):
        return [ln["t"] for ln in self.lines]

    def last(self):
        return self.lines[-1] if self.lines else {}

    def seen(self, t, n=1):
        return until(lambda: self.kinds().count(t) >= n)

    def drop(self):
        """The caller goes away."""
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


def idle():
    return until(lambda: w.current is None)


print("the door")
check("no token", ask("GET", "/health", token="")[0], 403)
check("the wrong token", ask("GET", "/health", token="NOPE")[0], 403)
check("the wrong token, to do something", ask("POST", "/hold", {"ttl_s": 5}, token="NOPE")[0], 403)
st, hello = ask("GET", "/hello?nonce=abcdefgh1234", token="")
check("hello needs no token", st, 200)
check("and says who this is", (hello["worker"], hello["v"], hello["machine"], hello["os"] in ("linux", "windows", "macos")),
      ("douglas-gpu", 1, "GPU-abc123", True))
check("with proof that it holds the token",
      hello["proof"], gpu.proof("WORK-TOKEN", "abcdefgh1234", hello["machine"], hello["os"], hello["boot"]))
check("and nothing else", sorted(hello), ["boot", "machine", "name", "os", "proof", "v", "worker"])
check("a nonce that is not one gets no proof", "proof" in ask("GET", "/hello?nonce=x", token="")[1], False)
check("a road that is not there", ask("GET", "/nowhere")[0], 404)

print("what it says of itself")
st, h = ask("GET", "/health")
check("health", st, 200)
check("its shape is the contract", sorted(h),
      ["boot", "card", "counts", "engines", "face", "job", "lane", "machine", "name", "now", "os", "started",
       "thresholds", "v", "worker"])
check("the card, without its id said twice", (h["card"]["present"], h["card"]["mem_free_mib"], "uuid" in h["card"]),
      (True, 11361.0, False))
check("the lane", (h["lane"]["open"], h["lane"]["why"], h["lane"]["switch"]), (True, "", "open"))
check("the lane's shape", sorted(h["lane"]),
      ["foreign", "foreign_by", "hold_s", "open", "switch", "unaccounted_mib", "why", "yielding_to"])
check("nothing measured yet, and it says so", (h["thresholds"]["measured"], h["thresholds"]["reserve_mib"]), (False, None))
check("the engine has not been started for nothing", h["engines"]["transcribe"]["state"], "stopped")
check("his face is watched", until(lambda: ask("GET", "/health")[1]["face"].get("present") is True), True)
st, caps = ask("GET", "/capabilities")
check("capabilities", (st, sorted(caps["kinds"])), (200, ["transcribe"]))
k = caps["kinds"]["transcribe"]
check("the kind", (k["engine"], k["available"], k["why"], k["max_bytes"], k["needs_mib"]),
      ("transcribe", True, "", 12_000_000, None))
st, m = ask("GET", "/metrics")
check("the four names the panel reads", [ln.split()[0] for ln in m.splitlines() if ln and not ln.startswith("#")],
      ["gpu_temperature_celsius", "gpu_utilization_percent", "gpu_memory_used_bytes", "gpu_memory_total_bytes"])
check("memory in bytes", [ln for ln in m.splitlines() if ln.startswith("gpu_memory_total_bytes")],
      [f"gpu_memory_total_bytes {16311 * 1048576}"])

print("a job, to its end")
WAV10 = wav_of(10)
j = Job("job-1", WAV10).wait()
check("taken", j.status, 200)
check("accepted first, done last", (j.kinds()[0], j.kinds()[-1]), ("accepted", "done"))
check("accepted says which system and which start", (j.lines[0]["os"], j.lines[0]["boot"]), (h["os"], h["boot"]))
segs = [ln for ln in j.lines if ln["t"] == "segment"]
check("a segment for every two seconds", [(s["start"], s["end"]) for s in segs],
      [(0.0, 2.0), (2.0, 4.0), (4.0, 6.0), (6.0, 8.0), (8.0, 10.0)])
check("with words and their times", segs[0]["words"], [{"s": 0.0, "e": 2.0, "w": segs[0]["text"]}])
check("done says how much and how fast", (j.last()["audio_s"], j.last()["segments"], j.last()["speed"] > 0), (10.0, 5, True))
check("the place is free again", idle(), True)
WORDS = [s["text"] for s in segs]
check("no word of it is in the journal", [ln for ln in LOGS if any(wd in ln for wd in WORDS)], [])
check("the journal has the size and the outcome",
      any(f"{len(WAV10)} bytes, done" in ln for ln in LOGS), True)
check("nothing is left in the engine's folder", os.listdir(w.tmp), [])
check("the engine was not given the token", ("GPU_TOKEN" in ENGINE.env, "GPU_FACE_TOKEN" in ENGINE.env), (False, False))
check("counted", (w.counts["jobs"], w.counts["done"]), (1, 1))
st, caps = ask("GET", "/capabilities")
check("the kind now says what it runs on, and how fast it went",
      (caps["kinds"]["transcribe"]["model"], caps["kinds"]["transcribe"]["device"],
       caps["kinds"]["transcribe"]["speed"] > 0), ("fake", "cpu", True))

print("what is refused")
conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
conn.putrequest("POST", "/jobs")
for hk, hv in (("Authorization", "Bearer WORK-TOKEN"), ("X-Job", "big"), ("X-Kind", "transcribe"),
               ("Content-Length", "12000001")):
    conn.putheader(hk, hv)
conn.endheaders()                                  # it is told the size, and answers before any of it is sent
r = conn.getresponse()
check("too large", (r.status, json.loads(r.read())["why"]), (413, "too large"))
conn.close()
check("a job id that is not one", ask("POST", "/jobs", b"x", headers={"X-Job": "../x", "X-Kind": "transcribe"})[0], 400)
check("a priority that is not one",
      ask("POST", "/jobs", b"x", headers={"X-Job": "p", "X-Kind": "transcribe", "X-Priority": "urgent"})[0], 400)
st, r = ask("POST", "/jobs", b"x", headers={"X-Job": "k", "X-Kind": "paint"})
check("a kind it has no engine for", (st, r["why"]), (409, "no engine"))
j = Job("not-a-wav", b"this is not a wav").wait()
check("something that is not a WAV fails, and says so", (j.last()["t"], "WAV" in j.last()["why"]), ("failed", True))
check("and the engine is still there for the next", (idle(), ENGINE.state), (True, "ready"))

print("one thing at a time")
slow = {"fake_delay": 0.15}
a = Job("slow-a", WAV10, params=slow)
check("the first is at work", a.seen("segment"), True)
b = Job("slow-b", WAV10).wait()
check("a second background job is not taken", (b.status, b.refused["why"]), (409, "busy"))
check("the first is not disturbed", (a.wait().last()["t"], len([x for x in a.kinds() if x == "segment"])), ("done", 5))
idle()

print("someone waiting comes before the background")
a = Job("back", WAV10, params=slow)
a.seen("segment")
b = Job("now", wav_of(4, seed=2), priority="interactive").wait()
check("the interactive job is done", (b.status, b.last()["t"], b.kinds().count("segment")), (200, "done", 2))
check("the background one gave the card up", (a.wait().last()["t"], a.last()["why"]), ("gave_up", "preempted"))
check("with what it had done already handed over", 1 <= a.kinds().count("segment") < 5, True)
idle()
a = Job("first-now", WAV10, priority="interactive", params=slow)
a.seen("segment")
b = Job("second-now", WAV10, priority="interactive").wait()
check("someone waiting does not put aside someone waiting", (b.status, b.refused["why"]), (409, "busy"))
a.wait()
idle()

print("a conversation")
a = Job("held", WAV10, params=slow)
a.seen("segment")
n0 = a.kinds().count("segment")
st, r = ask("POST", "/hold", {"ttl_s": 1.2, "why": "conversation"})
check("the hold is taken", (st, r["ttl_s"]), (200, 1.2))
check("the job says it is held", a.seen("held"), True)
check("and why", [ln["why"] for ln in a.lines if ln["t"] == "held"][0], "hold")
time.sleep(0.5)
check("nothing is done while it is held", a.kinds().count("segment") - n0 <= 1, True)
check("health says so", (ask("GET", "/health")[1]["lane"]["why"], ask("GET", "/health")[1]["job"]["held"]), ("hold", "hold"))
st, r = ask("POST", "/jobs", wav_of(2), headers={"X-Job": "new", "X-Kind": "transcribe"})
check("no new work is taken during it: another job has the place", (st, r["why"]), (409, "busy"))
check("it goes on when the hold runs out, and finishes", (a.wait().last()["t"], a.kinds().count("segment")), ("done", 5))
check("from where it was: every segment once", [s["start"] for s in a.lines if s["t"] == "segment"],
      [0.0, 2.0, 4.0, 6.0, 8.0])
check("the time it was held is counted", w.counts["held_s"] > 0.5, True)
check("and is not counted as work", a.last()["took_s"] - a.last()["work_s"] > 0.5, True)
idle()
ask("POST", "/hold", {"ttl_s": 1, "why": "conversation"})
st, r = ask("POST", "/jobs", wav_of(2), headers={"X-Job": "new2", "X-Kind": "transcribe"})
check("during a hold, new background work is refused, with how long", (st, r["why"], 0 < r["retry_after"] <= 1.1),
      (409, "hold", True))
st, r = ask("POST", "/jobs", wav_of(2), headers={"X-Job": "new3", "X-Kind": "transcribe", "X-Priority": "interactive"})
check("and so is work someone is waiting for: it goes to the CPU instead", (st, r["why"]), (409, "hold"))
until(lambda: w.lane()[0])
a = Job("too-long", WAV10, params=slow, max_hold=0.4)
a.seen("segment")
ask("POST", "/hold", {"ttl_s": 5})
check("held for longer than it will wait, it gives the job back", (a.wait().last()["t"], a.last()["why"]), ("gave_up", "hold"))
w.hold_until = 0.0
idle()
a = Job("now-held", WAV10, priority="interactive", params=slow)
a.seen("segment")
ask("POST", "/hold", {"ttl_s": 5})
check("work someone is waiting for does not wait here at all", (a.wait(5).last()["t"], a.last()["why"]), ("gave_up", "hold"))
w.hold_until = 0.0
idle()

print("his face")
a = Job("face", WAV10, params=slow)
a.seen("segment")
n0 = a.kinds().count("segment")
FACE["busy"] = True
check("while he is being drawn, the job is held", (a.seen("held"), [x["why"] for x in a.lines if x["t"] == "held"][0]),
      (True, "face"))
time.sleep(0.4)
check("and does nothing", a.kinds().count("segment") - n0 <= 1, True)
st, r = ask("POST", "/jobs", wav_of(2), headers={"X-Job": "f2", "X-Kind": "transcribe"})
check("the face is never asked to wait: it was only watched", FACE["asked"] > 3, True)
FACE["busy"] = False
check("it goes on when he is done", (a.wait().last()["t"], a.kinds().count("segment")), ("done", 5))
idle()
FACE["busy"] = True
until(lambda: w.face.busy)
st, r = ask("POST", "/jobs", wav_of(2), headers={"X-Job": "f3", "X-Kind": "transcribe"})
check("no new work while he is drawn", (st, r["why"]), (409, "face"))
FACE["busy"] = False
until(lambda: not w.face.busy)

# The CPU robot is not a card owner, even while drawing.
FACE.update(busy=True, renderer="robot")
until(lambda: w.face.now().get("renderer") == "robot")
check("robot does not take the GPU lane or reserve avatar VRAM", (w.face.busy, w.face.uses_card), (False, False))
FACE.update(busy=False, renderer="fake")
until(lambda: w.face.now().get("renderer") == "fake")

print("the owner's own use of the machine")
check("the engine is still loaded from the last job", ENGINE.running, True)
a = Job("game", WAV10, params=slow)
a.seen("segment")
APPS["running"] = {"flightsimulator2024.exe"}
check("the simulator starts: the job is given back at once, not kept waiting",
      (a.wait(6).last()["t"], a.last()["why"]), ("gave_up", "yield"))
idle()
st, hh = ask("GET", "/health")
check("health says what it gives way to", (hh["lane"]["open"], hh["lane"]["why"], hh["lane"]["yielding_to"]),
      (False, "yield", ["FlightSimulator2024.exe"]))
st, r = ask("POST", "/jobs", wav_of(2), headers={"X-Job": "g2", "X-Kind": "transcribe"})
check("no background work", (st, r["why"]), (409, "yield"))
st, r = ask("POST", "/jobs", wav_of(2), headers={"X-Job": "g3", "X-Kind": "transcribe", "X-Priority": "interactive"})
check("and none for someone waiting either: the CPU does it", (st, r["why"]), (409, "yield"))
check("the engine gives its memory back", until(lambda: not ENGINE.running), True)
check("the kind says it cannot be had, and why",
      (ask("GET", "/capabilities")[1]["kinds"]["transcribe"]["available"],
       ask("GET", "/capabilities")[1]["kinds"]["transcribe"]["why"]), (False, "yield"))
APPS["running"] = set()
check("the simulator ends: the lane opens", until(lambda: w.lane()[0]), True)
j = Job("after-game", wav_of(4)).wait()
check("and the engine is started again for the next job", (j.last()["t"], ENGINE.running), ("done", True))
idle()

print("somebody else's load, once it has been measured")
w.foreign = gpu.Foreign(busy_util=40, busy_for=0.2, quiet_for=0.3)
CARD["line"] = "GPU-abc123, NVIDIA GeForce RTX 5060 Ti, 621.40, 16311, 9000, 7311, 95, 60"
check("a busy card that is not ours shuts the lane", until(lambda: w.lane() == (False, "foreign")), True)
check("health says by what", ask("GET", "/health")[1]["lane"]["foreign_by"], ["load"])
check("and that the numbers are set", ask("GET", "/health")[1]["thresholds"]["measured"], True)
CARD["line"] = "GPU-abc123, NVIDIA GeForce RTX 5060 Ti, 621.40, 16311, 4950, 11361, 3, 47"
check("quiet again, it opens", until(lambda: w.lane()[0]), True)
w.foreign = gpu.Foreign()

print("room on the card")
ENGINE.stop("test")
ENGINE.needs_mib, w.reserve_mib = 4500.0, 1500.0
CARD["line"] = "GPU-abc123, NVIDIA GeForce RTX 5060 Ti, 621.40, 16311, 11000, 5311, 3, 47"
until(lambda: w.card.now().get("mem_free_mib") == 5311.0)
st, r = ask("POST", "/jobs", wav_of(2), headers={"X-Job": "room", "X-Kind": "transcribe"})
check("not enough free for the engine and the reserve", (st, r["why"]), (409, "no room"))
CARD["line"] = "GPU-abc123, NVIDIA GeForce RTX 5060 Ti, 621.40, 16311, 4950, 11361, 3, 47"
until(lambda: w.card.now().get("mem_free_mib") == 11361.0)
j = Job("room2", wav_of(2)).wait()
check("enough", j.last()["t"], "done")
idle()
CARD["line"] = "GPU-abc123, NVIDIA GeForce RTX 5060 Ti, 621.40, 16311, 11000, 5311, 3, 47"
until(lambda: w.card.now().get("mem_free_mib") == 5311.0)
j = Job("room3", wav_of(2)).wait()
check("an engine that is already loaded is not measured again", j.last()["t"], "done")
idle()
ENGINE.needs_mib, w.reserve_mib = None, None

print("room in the machine's own memory")
ENGINE.stop("test")
ENGINE.needs_ram_mib, w.ram = 13500.0, lambda: 9000
st, r = ask("POST", "/jobs", wav_of(2), headers={"X-Job": "ram", "X-Kind": "transcribe"})
check("an engine is not started where the machine has not the memory for it",
      (st, r["why"], ENGINE.running), (409, "no room", False))
w.ram = lambda: 16000
j = Job("ram2", wav_of(2)).wait()
check("with the memory to be had, it is", j.last()["t"], "done")
idle()
w.ram = lambda: 9000
j = Job("ram3", wav_of(2)).wait()
check("an engine already in memory is not measured again", j.last()["t"], "done")
idle()
ENGINE.stop("test")
w.ram = lambda: None
j = Job("ram4", wav_of(2)).wait()
check("where the memory cannot be read, nothing is refused for it", j.last()["t"], "done")
idle()
ENGINE.needs_ram_mib, w.ram = None, gpu.ram_available_mib
check("the kernel's own figure is a number here, or nothing", isinstance(gpu.ram_available_mib(), (int, type(None))), True)
import ctypes as _ctypes
check("what Windows fills in is laid out as Windows lays it out (64 bytes, the free memory at 16)",
      (_ctypes.sizeof(gpu.MemoryStatus), gpu.MemoryStatus.avail_phys.offset), (64, 16))

print("two engines that stand apart are never in memory together")
SECOND = gpu.Engine("second", ENGINE.argv, kinds=("second",), env=ENGINE.env, log=lambda m: None)
w.engines["second"], w.kinds["second"] = SECOND, SECOND
ENGINE.apart = SECOND.apart = True
j = Job("apart1", wav_of(2)).wait()
idle()
check("the first is in memory after its job", (j.last()["t"], ENGINE.running, SECOND.running), ("done", True, False))
j = Job("apart2", wav_of(2), kind="second").wait()
idle()
check("asked for the second, the first is ended before it starts",
      (j.last()["t"], ENGINE.running, SECOND.running), ("done", False, True))
j = Job("apart3", wav_of(2)).wait()
idle()
check("and the other way about", (j.last()["t"], ENGINE.running, SECOND.running), ("done", True, False))
SECOND.apart = False
j = Job("apart4", wav_of(2), kind="second").wait()
idle()
check("an engine that does not stand apart ends nobody", (j.last()["t"], ENGINE.running, SECOND.running),
      ("done", True, True))
SECOND.stop("test")
del w.engines["second"], w.kinds["second"]
ENGINE.apart = False
CARD["line"] = "GPU-abc123, NVIDIA GeForce RTX 5060 Ti, 621.40, 16311, 4950, 11361, 3, 47"
check("refusals are counted by reason", {k: w.counts["refused"].get(k, 0) > 0 for k in
                                         ("busy", "hold", "face", "yield", "no room", "no engine", "too large")},
      {k: True for k in ("busy", "hold", "face", "yield", "no room", "no engine", "too large")})

print("an engine that dies")
j = Job("dies", WAV10, params={"fake_die_at": 2}).wait()
check("the job fails, and says it can be tried again", (j.last()["t"], j.last().get("retry")), ("failed", True))
check("with what it had done first", j.kinds().count("segment"), 2)
check("the engine is marked failed", (ENGINE.state, ENGINE.deaths), ("failed", 1))
idle()
st, r = ask("POST", "/jobs", wav_of(2), headers={"X-Job": "soon", "X-Kind": "transcribe"})
check("and is left alone for a moment", (st, r["why"]), (409, "engine"))
k = ask("GET", "/capabilities")[1]["kinds"]["transcribe"]
check("the kind is not offered meanwhile", (k["available"], k["why"]), (False, "engine"))
first_wait = ENGINE._not_before - time.monotonic()
ENGINE._not_before = 0.0
k = ask("GET", "/capabilities")[1]["kinds"]["transcribe"]
check("and is offered again once it has been left alone, before anything is sent",
      (k["available"], k["state"]), (True, "failed"))
j = Job("dies-again", WAV10, params={"fake_die_at": 1}).wait()
check("for longer each time in a row", (ENGINE.deaths, ENGINE._not_before - time.monotonic() > first_wait), (2, True))
idle()
ENGINE._not_before = 0.0
j = Job("lives", wav_of(4)).wait()
check("then it is started again and works", (j.last()["t"], ENGINE.state, ENGINE.deaths), ("done", "ready", 0))
idle()
j = Job("fails", WAV10, params={"fake_fail_at": 1}).wait()
check("a job that fails inside the engine does not end the engine", (j.last()["t"], ENGINE.state, ENGINE.running),
      ("failed", "ready", True))
idle()

print("a caller that goes away")
n0 = w.counts["cancelled"]
a = Job("gone", wav_of(40), params=slow)
a.seen("segment")
with open(os.path.join(w.tmp, "scratch.tmp"), "wb") as fh:
    fh.write(b"something an engine left")
a.drop()
check("the job is stopped", idle(), True)
check("and counted as cancelled", w.counts["cancelled"] - n0, 1)
check("what was temporary is gone with it", os.listdir(w.tmp), [])
a = Job("cancel-me", wav_of(40), params=slow)
a.seen("segment")
st, r = ask("POST", "/jobs/cancel", b"", headers={"X-Job": "cancel-me"})
check("cancelled by its id", (st, r["cancelled"]), (200, True))
check("the stream says so and ends", (a.wait().last()["t"], a.last()["why"]), ("cancelled", "cancelled"))
check("another id cancels nothing", ask("POST", "/jobs/cancel", b"", headers={"X-Job": "other"})[1]["cancelled"], False)
idle()
a = Job("same-id", wav_of(40), params=slow)
a.seen("segment")
b = Job("same-id", wav_of(4, seed=3)).wait()
check("the same job asked for again: the new asking is the one that counts", (b.status, b.last()["t"]), (200, "done"))
check("and the old one is over", (a.wait().last()["t"], a.last()["why"]), ("cancelled", "replaced"))
idle()

print("an engine that will not stop")
a = Job("stuck", wav_of(6), params={"fake_delay": 8})
a.seen("accepted")
time.sleep(0.3)
ask("POST", "/jobs/cancel", b"", headers={"X-Job": "stuck"})
check("it is ended for it", (a.wait(15).last()["t"], idle()), ("cancelled", True))
check("and is started again when next wanted", Job("after-stuck", wav_of(2)).wait().last()["t"], "done")
idle()

print("the owner's switch")
st, r = ask("POST", "/engines", {"batch": "shut"})
check("shut", (st, r["lane"]["switch"], r["lane"]["why"]), (200, "shut", "shut"))
st, r = ask("POST", "/jobs", wav_of(2), headers={"X-Job": "sw", "X-Kind": "transcribe"})
check("nothing is taken", (st, r["why"]), (409, "shut"))
check("it is kept", json.load(open(os.environ["GPU_STATE"])), {"batch": "shut"})
w2 = gpu.Worker()
check("and holds across a restart of the worker", w2.switch, "shut")
check("which is a new start", w2.ident()["boot"], w.ident()["boot"])
w2.close()
ask("POST", "/engines", {"batch": "open"})
check("opened", w.lane()[0], True)
st, r = ask("POST", "/engines", {"engine": "transcribe", "on": False})
check("one engine off", (st, r["engines"]["transcribe"]["off"], ENGINE.running), (200, True, False))
st, r = ask("POST", "/jobs", wav_of(2), headers={"X-Job": "off", "X-Kind": "transcribe"})
check("its work is not taken", (st, r["why"]), (409, "engine"))
k = ask("GET", "/capabilities")[1]["kinds"]["transcribe"]
check("and the kind says why", (k["available"], k["why"]), (False, "switched off"))
ask("POST", "/engines", {"engine": "transcribe", "on": True})
check("on again", Job("on", wav_of(2)).wait().last()["t"], "done")
check("an engine that is not there", ask("POST", "/engines", {"engine": "paint", "on": True})[0], 404)
idle()

print("the pause after a background job, once it is set")
w.listen_s = 0.6
Job("listen-1", wav_of(2)).wait()
idle()
st, r = ask("POST", "/jobs", wav_of(2), headers={"X-Job": "listen-2", "X-Kind": "transcribe"})
check("the next background job waits for it", (st, r["why"]), (409, "listening"))
j = Job("listen-3", wav_of(2), priority="interactive").wait()
check("someone waiting does not", j.last().get("t"), "done")
idle()
check("and then the lane is open", until(lambda: w.lane()[0], 3), True)
w.listen_s = None

print("idle engines end")
check("it is running", ENGINE.running, True)
check("not while it was used a moment ago", ENGINE.reap(), False)
check("after long enough", (ENGINE.reap(time.monotonic() + 601), ENGINE.running, ENGINE.state), (True, False, "stopped"))
check("and it comes back for the next job", Job("back-again", wav_of(2)).wait().last()["t"], "done")
idle()

print("a machine with no card")
CARD["line"] = None
until(lambda: not w.card.now().get("present"))
st, hh = ask("GET", "/health")
check("health says so", (hh["card"]["present"], hh["card"]["why"]), (False, "nvidia-smi is not installed"))
check("metrics say so, as a comment", ask("GET", "/metrics")[1], "# no GPU reading: nvidia-smi is not installed\n")
check("and work is still done: this is how the CPU's lane is the same program",
      Job("no-card", wav_of(2)).wait().last()["t"], "done")
idle()
os.environ["GPU_MACHINE"] = "the-desk"
w3 = gpu.Worker()
check("a machine can be named, the same under both systems", w3.ident()["machine"], "the-desk")
w3.close()
os.environ["GPU_MACHINE"] = ""
w4 = gpu.Worker()
check("with no card and no name it is still someone", w4.ident()["machine"].startswith("host-"), True)
w4.close()

print("at the end")
check("no word of any job is in the journal",
      [ln for ln in LOGS if any(wd in ln for wd in WORDS)], [])
tmp = w.tmp
w.close()
check("the engine is ended with the worker", ENGINE.running, False)
check("and its folder is gone", os.path.exists(tmp), False)
check("nothing else was written beside the switch", sorted(os.listdir(scratch)), ["state.json"])

print()
if fails:
    print(f"{len(fails)} FAILED: " + "; ".join(fails))
    sys.exit(1)
print("all passed")
