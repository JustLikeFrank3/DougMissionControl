#!/usr/bin/env python3
"""douglas-compute, with the real worker and a stand-in engine: no graphics
card, no model, no tailnet. First what it decides (douglas_compute.py), by
itself. Then the service, run as it is run, with gpu/douglas-gpu.py run
beside it twice over as the two systems of one workstation: a job to its
end, a job that never leaves this machine, the workstation restarting into
its other system with a job half done, work done here when the card is
away or given up to a game, someone waiting who is not kept waiting, a
conversation, bounded tries, the service itself restarting, and that
nothing said is in any journal or at the owner's door.

Standard library only, like the service itself.

    python3 douglas/test_douglas_compute.py
"""
import array
import hashlib
import hmac
import importlib.util
import io
import json
import os
import pathlib
import random
import signal
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

here = pathlib.Path(__file__).resolve().parent
gpu_dir = here.parent / "gpu"
scratch = tempfile.mkdtemp()
fails = []


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f" want {want!r}"))
    if not ok:
        fails.append(label)


def until(fn, timeout=15.0, every=0.05):
    """What fn answers, once it answers something; None if it never does."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            got = fn()
        except (OSError, ValueError, KeyError):
            got = None
        if got:
            return got
        time.sleep(every)
    return None


def wav_of(seconds: float, seed: int, rate: int = 16000) -> bytes:
    rnd = random.Random(seed)
    pcm = array.array("h", (rnd.randint(-9000, 9000) for _ in range(int(seconds * rate))))
    if sys.byteorder == "big":
        pcm.byteswap()
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return out.getvalue()


spec = importlib.util.spec_from_file_location("douglas_compute", here / "douglas_compute.py")
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)

# ═════════════════════════════════════════════════════════════════════════
print("what it decides")
# ═════════════════════════════════════════════════════════════════════════

print("proof")
hello = {"v": 1, "worker": "douglas-gpu", "machine": "GPU-1", "os": "windows", "boot": "b1", "name": "ws"}
good = dict(hello, proof=P.proof("T-WIN", "nonce123", "GPU-1", "windows", "b1"))
check("an answer made with the token is believed", P.prove(good, "nonce123", ["T-LIN", "T-WIN"]), ("T-WIN", ""))
check("it is the one hmac the worker makes", good["proof"], hmac.new(
    b"T-WIN", b"douglas-gpu|1|nonce123|GPU-1|windows|b1", hashlib.sha256).hexdigest())
check("made for another question it is not", P.prove(good, "nonce999", ["T-WIN"]), ("", "did not prove the token"))
check("nor with another token", P.prove(good, "nonce123", ["T-LIN"]), ("", "did not prove the token"))
check("nor said to be another system", P.prove(dict(good, os="linux"), "nonce123", ["T-WIN"])[0], "")
check("no proof at all", P.prove(hello, "nonce123", ["T-WIN"]), ("", "did not prove the token"))
check("no token here", P.prove(good, "nonce123", []), ("", "did not prove the token"))
check("something else at that port", P.prove({"hello": "world"}, "n", ["T"]), ("", "not a worker"))
check("another version", P.prove(dict(good, v=2), "nonce123", ["T-WIN"]), ("", "speaks version 2, not 1"))
check("one that does not say which machine", P.prove(dict(good, machine=""), "nonce123", ["T-WIN"])[1],
      "did not say which machine it is")
health = {k: {} for k in P.HEALTH_KEYS}
health.update(v=1, worker="douglas-gpu")
check("a whole /health", P.contract(health), "")
check("one with a part missing", P.contract({k: v for k, v in health.items() if k != "lane"}), "missing lane")
check("one from another version", P.contract(dict(health, v=3)), "another version")

print("the tailnet")
status = {"Self": {"HostName": "douglas", "Online": True, "OS": "linux", "TailscaleIPs": ["100.64.0.1"]},
          "Peer": {
              "k1": {"HostName": "ws-win", "OS": "windows", "Online": True,
                     "TailscaleIPs": ["fd7a:115c:a1e0::2", "100.101.102.103"]},
              "k2": {"HostName": "ws-linux", "OS": "linux", "Online": False, "TailscaleIPs": ["100.101.102.104"]},
              "k3": {"HostName": "phone", "OS": "iOS", "Online": True, "TailscaleIPs": ["100.101.102.105"]},
              "k4": {"HostName": "node1", "OS": "linux", "Online": True, "TailscaleIPs": ["fd7a:115c:a1e0::9"]},
              "k5": {"HostName": "odd", "OS": "linux", "Online": True, "TailscaleIPs": ["192.168.1.9"]},
              "k6": "nonsense"}}
found = P.peers(status)
check("machines that are online and run Windows or Linux", [(p["name"], p["os"], p["addr"]) for p in found],
      [("node1", "linux", "fd7a:115c:a1e0::9"), ("ws-win", "windows", "100.101.102.103")])
check("their addresses", [P.url_for(p["addr"], 9113) for p in found],
      ["http://[fd7a:115c:a1e0::9]:9113", "http://100.101.102.103:9113"])
check("nothing, from nothing", (P.peers(None), P.peers({"Peer": None})), ([], []))

print("one machine, two systems")
reg = P.Registry()
check("found", reg.heard("http://100.1.1.1:9113", hello, "T-WIN", 100.0), [("found", "ws (windows)")])
check("heard again: nothing new", reg.heard("http://100.1.1.1:9113", hello, "T-WIN", 105.0), [])
check("it stops answering", (reg.lost("GPU-1", 110.0), reg.lost("GPU-1", 111.0)), (True, False))
lin = {"v": 1, "worker": "douglas-gpu", "machine": "GPU-1", "os": "linux", "boot": "b2", "name": "ws-linux"}
check("and answers at its other address, in its other system",
      reg.heard("http://100.1.1.2:9113", lin, "T-LIN", 170.0), [("os_change", "windows to linux")])
w = reg.one()
check("it is one worker", (len(reg.workers), w["os"], w["url"], w["token"], w["present"]),
      (1, "linux", "http://100.1.1.2:9113", "T-LIN", True))
check("with both addresses, each with its system", w["urls"],
      {"http://100.1.1.1:9113": "windows", "http://100.1.1.2:9113": "linux"})
check("the change is kept, with how long it was away", (w["changes"], w["last_change"]),
      (1, {"at": 170.0, "from": "windows", "to": "linux", "away_s": 60.0}))
check("both addresses are asked from now on", sorted(reg.known_urls()),
      ["http://100.1.1.1:9113", "http://100.1.1.2:9113"])
check("the worker itself restarting is not a change of system",
      reg.heard("http://100.1.1.2:9113", dict(lin, boot="b3"), "T-LIN", 180.0), [("restart", "linux")])
check("two addresses answering as one machine at once is said",
      reg.heard("http://100.1.1.9:9113", dict(lin, boot="b3"), "T-LIN", 181.0),
      [("moved", "another address answers as the same machine")])
other = dict(lin, machine="GPU-2", name="spare")
reg.heard("http://100.1.1.7:9113", other, "T-LIN", 150.0)
check("another card is another worker", sorted(reg.workers), ["GPU-1", "GPU-2"])
check("the one that answered last is used", reg.one()["machine"], "GPU-1")
reg.lost("GPU-1", 190.0)
check("or the one that is there", reg.one()["machine"], "GPU-2")

print("how long the card has not been usable")
CAPS = {"kinds": {"transcribe": {"available": True, "why": ""}}}
SHUT = {"kinds": {"transcribe": {"available": False, "why": "yield"}}}
card = P.CardView(1000.0)
check("never seen: away since the beginning", (card.usable("transcribe", "background"), card.bad_for("transcribe", 1030.0)),
      ((False, "away"), 30.0))
card.feed(1040.0, True, CAPS)
check("there, and free", (card.usable("transcribe", "background"), card.bad_for("transcribe", 1050.0)), ((True, ""), 0.0))
check("a kind it does not have", card.usable("paint", "background"), (False, "no engine"))
card.feed(1060.0, True, SHUT)
card.feed(1070.0, True, SHUT)
check("given up to a game: from when it first said so", (card.usable("transcribe", "interactive"),
                                                         card.bad_for("transcribe", 1090.0)), ((False, "yield"), 30.0))
card.feed(1100.0, False)
check("then away: the same stretch", (card.reason("transcribe"), card.bad_for("transcribe", 1110.0)), ("away", 50.0))
card.feed(1120.0, True, CAPS)
check("back: the clock is at nought", card.bad_for("transcribe", 1130.0), 0.0)
card.feed(1130.0, True, {"kinds": {"transcribe": {"available": False, "why": "listening"}}})
check("the pause after a job keeps background work out", card.usable("transcribe", "background"), (False, "listening"))
check("and not work someone is waiting for", card.usable("transcribe", "interactive"), (True, ""))
card.feed(1140.0, True, CAPS)
card.busy = "background"
check("our own background job on it: another waits", card.usable("transcribe", "background"), (False, "busy"))
check("work someone is waiting for goes in front", card.usable("transcribe", "interactive"), (True, ""))
card.busy = "interactive"
check("but not in front of its own kind", card.usable("transcribe", "interactive"), (False, "busy"))
card.busy = ""
card.turned_away("transcribe", 1200.0, "no room")
card.feed(1205.0, True, CAPS)
card.turned_away("transcribe", 1210.0, "no room")
check("it says yes and turns our work away: counted from the first time",
      (card.usable("transcribe", "background")[0], card.bad_for("transcribe", 1230.0), card.reason("transcribe")),
      (True, 30.0, "no room"))
card.got_somewhere("transcribe")
check("until a job gets somewhere", card.bad_for("transcribe", 1231.0), 0.0)
card.turned_away("transcribe", 1300.0, "hold")
card.turned_away("transcribe", 1500.0, "hold")
check("one long after the last begins a new stretch", card.bad_for("transcribe", 1510.0), 10.0)

print("where a job goes")
CFG = {"cpu_kinds": ("transcribe",), "gpu_kinds": ("transcribe",), "gpu_tries": 3, "cpu_tries": 2, "wait_s": 180.0,
       "give_up_s": 3600.0, "retry_s": 5.0, "probe_s": 20.0, "card_on": True}


def a_job(**over):
    j = {"id": "j", "kind": "transcribe", "priority": "background", "local_only": 0, "gpu_tries": 0, "cpu_tries": 0,
         "handbacks": 0, "submitted": 5000.0}
    j.update(over)
    return j


def a_card(now=5000.0, caps=CAPS, present=True, since=None):
    c = P.CardView(now if since is None else since)
    if since is None or present:
        c.feed(now if since is None else since, present, caps)
    return c


free = a_card()
check("the card is free: background work goes to it", P.choose(a_job(), free, 5000.0, CFG), ("gpu", ""))
check("and work someone is waiting for", P.choose(a_job(priority="interactive"), free, 5000.0, CFG), ("gpu", ""))
check("a private job never does", P.choose(a_job(local_only=1), free, 5000.0, CFG), ("cpu", "private"))
check("nor when someone is waiting for it", P.choose(a_job(local_only=1, priority="interactive"), free, 5000.0, CFG),
      ("cpu", "private"))
away = a_card(present=False, since=5000.0)
check("the card away: background work waits", P.choose(a_job(), away, 5100.0, CFG), ("wait", "away"))
check("for so long", P.choose(a_job(), away, 5179.0, CFG), ("wait", "away"))
check("and then is done here", P.choose(a_job(), away, 5180.0, CFG), ("cpu", "away"))
check("someone waiting is not kept waiting at all", P.choose(a_job(priority="interactive"), away, 5000.5, CFG),
      ("cpu", "away"))
game = a_card(caps=SHUT)
check("given up to a game: the same, with its reason", (P.choose(a_job(), game, 5010.0, CFG),
                                                        P.choose(a_job(), game, 5200.0, CFG),
                                                        P.choose(a_job(priority="interactive"), game, 5010.0, CFG)),
      (("wait", "yield"), ("cpu", "yield"), ("cpu", "yield")))
busy = a_card()
busy.busy = "background"
check("the card busy with our own work: it waits for it, however long",
      P.choose(a_job(), busy, 9000.0, CFG), ("wait", "behind another job"))
check("someone waiting goes in front of it", P.choose(a_job(priority="interactive"), busy, 5000.0, CFG), ("gpu", ""))
busy.busy = "interactive"
check("two waiting at once: the second is done here", P.choose(a_job(priority="interactive"), busy, 5000.0, CFG),
      ("cpu", "busy"))
check("the card failed it three times: here", P.choose(a_job(gpu_tries=3), free, 5000.0, CFG),
      ("cpu", "the card failed it 3 times"))
check("and failed here twice as well: that is the end of it",
      P.choose(a_job(gpu_tries=3, cpu_tries=2), free, 5000.0, CFG),
      ("fail", "the card failed it 3 times; failed here 2 times"))
check("failed here twice, the card not tried out: the card", P.choose(a_job(cpu_tries=2), free, 5000.0, CFG), ("gpu", ""))
check("a private job that failed here twice ends", P.choose(a_job(local_only=1, cpu_tries=2), free, 5000.0, CFG)[0],
      "fail")
off = dict(CFG, card_on=False)
check("the card switched off here: at once, and said", P.choose(a_job(), free, 5000.0, off),
      ("cpu", "the card is switched off here"))
no_cpu = dict(CFG, cpu_kinds=())
check("no engine here: it waits for the card", P.choose(a_job(), away, 5500.0, no_cpu), ("wait", "away"))
check("but not for ever", P.choose(a_job(), away, 8601.0, no_cpu)[0], "fail")
check("a private job with no engine here cannot be done", P.choose(a_job(local_only=1), free, 5000.0, no_cpu)[0], "fail")
check("a kind nothing has", P.choose(a_job(kind="paint"), free, 5000.0, CFG),
      ("fail", "no engine on the card; no engine for it here"))
turned = a_card()
turned.turned_away("transcribe", 5000.0, "no room")
check("turned away a moment ago: not asked again yet", P.choose(a_job(), turned, 5005.0, CFG), ("wait", "no room"))
check("someone waiting: here", P.choose(a_job(priority="interactive"), turned, 5005.0, CFG), ("cpu", "no room"))
check("asked again after a while", P.choose(a_job(), turned, 5021.0, CFG), ("gpu", ""))
turned.turned_away("transcribe", 5175.0, "no room", gap_s=600.0)
check("still turned away after the wait: here", P.choose(a_job(), turned, 5181.0, CFG), ("cpu", "no room"))
check("work someone waits for first, then the oldest",
      [j["id"] for j in P.order([a_job(id="b2", submitted=2.0), a_job(id="i", priority="interactive", submitted=9.0),
                                 a_job(id="b1", submitted=1.0)])], ["i", "b1", "b2"])

print("what an attempt changes")
J = a_job(handbacks=1)
check("done", P.settle(J, "gpu", {"t": "done"}, 10.0, CFG), {"state": "done", "finished": 10.0, "why": ""})
check("stopped because it was cancelled", P.settle(dict(J, cancel="cancelled"), "gpu", {"t": "cancelled"}, 10.0, CFG)["state"],
      "cancelled")
got = P.settle(J, "gpu", {"t": "refused", "why": "hold", "retry_after": 7.5}, 10.0, CFG)
check("refused: waiting again, and not a try", got, {"state": "queued", "why": "hold", "not_before": 17.5})
check("refused, with someone waiting: looked at again at once",
      P.settle(dict(J, priority="interactive"), "gpu", {"t": "refused", "why": "busy"}, 10.0, CFG)["not_before"], 10.0)
got = P.settle(J, "gpu", {"t": "gave_up", "why": "yield"}, 10.0, CFG)
check("given back: not a try either, and counted", got,
      {"state": "queued", "why": "yield", "not_before": 12.0, "handbacks": 2})
got = P.settle(J, "gpu", {"t": "lost", "why": ""}, 10.0, CFG)
check("the worker gone: a try", got, {"state": "queued", "why": "the worker went away", "gpu_tries": 1, "not_before": 15.0})
got = P.settle(J, "gpu", {"t": "failed", "why": "engine: its process ended", "retry": True}, 10.0, CFG)
check("its engine died: a try", (got["gpu_tries"], got["state"]), (1, "queued"))
got = P.settle(J, "gpu", {"t": "failed", "why": "ValueError: not a WAV"}, 10.0, CFG)
check("the engine said no to the work: not sent there again", (got["gpu_tries"], got["not_before"]), (3, 10.0))
got = P.settle(dict(J, gpu_tries=3), "cpu", {"t": "failed", "why": "ValueError: not a WAV"}, 10.0, CFG)
check("and said no here too: not asked again", got["cpu_tries"], 2)
got = P.settle(J, "cpu", {"t": "failed", "why": "engine: its process ended", "retry": True}, 10.0, CFG)
check("the engine here died: a try", (got["cpu_tries"], got["not_before"]), (1, 15.0))
got = P.settle(J, "cpu", {"t": "gave_up", "why": "preempted"}, 10.0, CFG)
check("put aside for someone waiting: not a try", (got.get("cpu_tries"), got["handbacks"]), (None, 2))

print("picking a job up where it left off")
W = wav_of(10.0, 7)
check("a WAV's length", P.wav_info(W), (10.0, 16000))
rest, at = P.wav_from(W, 4.0)
check("the rest of it from a point", (P.wav_info(rest), at), ((6.0, 16000), 4.0))
with wave.open(io.BytesIO(W)) as a, wave.open(io.BytesIO(rest)) as b:
    a.setpos(64000)
    check("is the same sound", a.readframes(96000) == b.readframes(96000), True)
check("from the beginning: the same bytes", P.wav_from(W, 0.0)[0] is W, True)
check("from the end: nothing", P.wav_from(W, 10.0), (b"", 10.0))
check("from past the end: nothing", P.wav_from(W, 99.0), (b"", 10.0))
try:
    P.wav_info(b"RIFFnothing")
    check("something that is not a WAV", "taken", "refused")
except ValueError:
    check("something that is not a WAV", "refused", "refused")
seg = {"t": "segment", "start": 1.0, "end": 2.5, "text": "x", "words": [{"s": 1.0, "e": 1.4, "w": "x", "p": 0.9}]}
check("a piece's times moved to where they are in the whole", P.shifted(seg, 4.0),
      {"t": "segment", "start": 5.0, "end": 6.5, "text": "x", "words": [{"s": 5.0, "e": 5.4, "w": "x", "p": 0.9}]})
check("not moved, it is itself", P.shifted(seg, 0.0) is seg, True)
check("how far through", (P.progress({"state": "running", "audio_s": 60.0, "done_s": 15.0}),
                          P.progress({"state": "done", "audio_s": None}),
                          P.progress({"state": "queued", "audio_s": None, "done_s": 0})), (0.25, 1.0, None))

# ═════════════════════════════════════════════════════════════════════════
print("the service, with the worker beside it")
# ═════════════════════════════════════════════════════════════════════════


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


PORT = {"windows": free_port(), "linux": free_port()}
TOKEN = {"windows": "TOKEN-WIN-" + "w" * 20, "linux": "TOKEN-LIN-" + "l" * 20}
card_file, apps_file = os.path.join(scratch, "card.csv"), os.path.join(scratch, "apps.txt")
voice_file = os.path.join(scratch, "voice.json")
with open(card_file, "w") as f:                    # what nvidia-smi says: the card names the machine
    f.write("GPU-5060-abcdef, NVIDIA GeForce RTX 5060 Ti, 576.02, 16311, 2100, 14211, 3, 41\n")
open(apps_file, "w").close()

# The worker as it is, saying it is the system it is told it is: here it
# would always say linux, and there is one of it for each system.
wrap = os.path.join(scratch, "worker.py")
with open(wrap, "w") as f:
    f.write("import importlib.util, sys\n"
            "spec = importlib.util.spec_from_file_location('douglas_gpu', sys.argv[1])\n"
            "gpu = importlib.util.module_from_spec(spec)\nspec.loader.exec_module(gpu)\n"
            "gpu.OS_NAME = sys.argv[2]\nsys.argv = sys.argv[:1]\ngpu.main()\n")
PROCS = {}


def worker(os_name: str):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GPU_", "COMPUTE_"))}
    env.update(GPU_BIND="127.0.0.1", GPU_PORT=str(PORT[os_name]), GPU_TOKEN=TOKEN[os_name],
               GPU_TRANSCRIBE_BACKEND="fake", GPU_TRANSCRIBE_DEVICE="cpu", GPU_CARD_CMD=f"cat {card_file}",
               GPU_CARD_EVERY_S="0.3", GPU_APPS_CMD=f"cat {apps_file}", GPU_APPS_EVERY_S="0.2",
               GPU_YIELD_TO="FlightSimulator2024.exe", GPU_TEND_EVERY_S="0.3", GPU_MAX_HOLD_S="30",
               GPU_STATE=os.path.join(scratch, f"gpu-{os_name}.json"), PYTHONUNBUFFERED="1")
    log = open(os.path.join(scratch, f"worker-{os_name}.log"), "ab")
    PROCS[os_name] = subprocess.Popen([sys.executable, wrap, str(gpu_dir / "douglas-gpu.py"), os_name],
                                      env=env, stdout=log, stderr=log)
    return PROCS[os_name]


def kill(name: str) -> None:
    p = PROCS.pop(name, None)
    if p is not None:
        p.kill()
        p.wait()


def worker_says(os_name: str, path: str = "/health"):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT[os_name]}{path}",
                                 headers={"Authorization": "Bearer " + TOKEN[os_name]})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=3) as r:
        return json.loads(r.read())


# Something at a third address that answers /hello and cannot prove the
# token. Everything it is ever sent is kept, to see what it was shown.
SHOWN = []


class Impostor(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):                              # noqa: N802
        SHOWN.append((self.path, dict(self.headers)))
        data = json.dumps({"v": 1, "worker": "douglas-gpu", "machine": "GPU-5060-abcdef", "os": "windows",
                           "boot": "zz", "name": "impostor", "proof": "0" * 64}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_POST = do_GET                               # noqa: N815


imp = ThreadingHTTPServer(("127.0.0.1", 0), Impostor)
imp.daemon_threads = True
threading.Thread(target=imp.serve_forever, daemon=True).start()

DIR, RUN = os.path.join(scratch, "var"), os.path.join(scratch, "run")
WAIT_S = 5.0
compute_log = os.path.join(scratch, "compute.log")


def compute():
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GPU_", "COMPUTE_"))}
    env.update(COMPUTE_DIR=DIR, COMPUTE_RUN=RUN, COMPUTE_GPU_TOKEN=f"{TOKEN['linux']} {TOKEN['windows']}",
               COMPUTE_WORKERS=f"http://127.0.0.1:{PORT['windows']} http://127.0.0.1:{PORT['linux']} "
                               f"http://127.0.0.1:{imp.server_address[1]}",
               COMPUTE_TAILSCALE="none", COMPUTE_WAIT_S=str(WAIT_S), COMPUTE_POLL_S="0.3", COMPUTE_LOOK_S="0.4",
               COMPUTE_LOOK_IDLE_S="2", COMPUTE_RETRY_S="0.3", COMPUTE_PROBE_S="1", COMPUTE_STREAM_S="5",
               COMPUTE_CPU_BACKEND="fake", COMPUTE_CPU_PYTHON=sys.executable, COMPUTE_VOICE_STATE=voice_file,
               PYTHONUNBUFFERED="1")
    log = open(compute_log, "ab")
    PROCS["compute"] = subprocess.Popen([sys.executable, "-I", str(here / "douglas-compute.py"), "serve"],
                                        env=env, stdout=log, stderr=log)
    return PROCS["compute"]


def ask(door: str, msg: dict, body: bytes = b"", timeout: float = 60.0) -> dict:
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(timeout)
    s.connect(os.path.join(RUN, door + ".sock"))
    if body:
        msg = dict(msg, bytes=len(body))
    s.sendall(json.dumps(msg).encode() + b"\n" + body)
    line = s.makefile("rb").readline()
    s.close()
    return json.loads(line)


def submit(ident: str, body: bytes, **more) -> dict:
    return ask("consumer", dict({"op": "submit", "id": ident, "kind": "transcribe"}, **more), body)


def state(ident: str) -> dict:
    return ask("consumer", {"op": "status", "id": ident}).get("job") or {}


def wait(ident: str, timeout: float = 40.0) -> dict:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        r = ask("consumer", {"op": "wait", "id": ident, "timeout": 5})
        if r.get("over") or not r.get("ok"):
            return r.get("job") or {}
    return state(ident)


def said(ident: str) -> list:
    return [(s["n"], s["start"], s["end"], s["text"]) for s in ask("consumer", {"op": "result", "id": ident})["segments"]]


def lanes(ident: str) -> list:
    return [s["lane"] for s in ask("consumer", {"op": "result", "id": ident})["segments"]]


def overview() -> dict:
    return ask("owner", {"op": "overview"})


def talking(on: bool) -> None:
    with open(voice_file + ".part", "w") as f:
        json.dump({"state": "speaking" if on else "idle", "ts": time.time()}, f)
    os.replace(voice_file + ".part", voice_file)
    time.sleep(1.1)                                # the file is read once a second


def ledger(sql: str, *args) -> list:
    db = sqlite3.connect(f"file:{os.path.join(DIR, 'compute.db')}?mode=ro", uri=True, timeout=10)
    try:
        return db.execute(sql, args).fetchall()
    finally:
        db.close()


X, Y = wav_of(40.0, 1), wav_of(60.0, 2)            # twenty pieces, and thirty
SLOW = {"fake_delay": 0.15}
talking(False)
worker("windows")
compute()

try:
    print("finding the workstation")
    o = until(lambda: (lambda v: v if v["worker"]["present"] and v["lane"] else None)(overview()))
    check("it is found, and is in Windows", (o["worker"]["known"], o["worker"]["present"], o["worker"]["os"]),
          (True, True, "windows"))
    check("it is known by its card", o["worker"]["machine"], "GPU-5060-abcdef")
    check("the card", (o["card"]["present"], o["card"]["name"], o["card"]["mem_total_mib"], o["card"]["util_pct"]),
          (True, "NVIDIA GeForce RTX 5060 Ti", 16311, 3))
    check("its lane, its engine, and that nobody has measured its thresholds",
          (o["lane"]["open"], sorted(o["engines"]), o["thresholds_measured"]), (True, ["transcribe"], False))
    check("in a sentence", o["text"], "The workstation is in Windows and its card is free for work. Nothing is waiting.")
    until(lambda: any(e["what"] == "not believed" for e in overview()["events"]))
    ev = [e for e in overview()["events"] if e["what"] == "not believed"]
    check("something else that says it is the workstation is not believed", [e["detail"] for e in ev],
          ["127.0.0.1: did not prove the token"])
    check("and Mission Control is told who was not, and why", overview()["unproven"],
          [{"host": "127.0.0.1", "why": "did not prove the token"}])
    check("and was asked who it is", bool(SHOWN) and all(p.startswith("/hello?nonce=") for p, _ in SHOWN), True)
    check("and was never shown a token", [h for _, h in SHOWN if "Authorization" in h or "authorization" in h], [])
    check("one address so far", o["worker"]["addresses"], 1)
    check("what a caller may ask for", ask("consumer", {"op": "capabilities"})["kinds"],
          {"transcribe": {"card": True, "why": "", "here": True, "resumable": True}})

    print("a job that never leaves this machine")
    r = submit("ref-x", X, private=True)
    check("taken", (r["ok"], r["job"]["state"], r["job"]["private"], r["job"]["audio_s"]), (True, "queued", True, 40.0))
    j = wait("ref-x")
    check("done here, and said to be private", (j["state"], j["lane"], j["fallback"], j["segments"], j["progress"]),
          ("done", "cpu", "private", 20, 1.0))
    check("the worker never heard of it", worker_says("windows")["counts"]["jobs"], 0)
    REF_X = said("ref-x")
    check("twenty pieces, in order, with their times", ([s[0] for s in REF_X], REF_X[0][1:3], REF_X[-1][1:3]),
          (list(range(20)), (0.0, 2.0), (38.0, 40.0)))
    submit("ref-y", Y, private=True)
    wait("ref-y")
    REF_Y = said("ref-y")
    check("and thirty of the other", len(REF_Y), 30)
    WORDS = {s[3] for s in REF_X + REF_Y}

    print("a job on the card")
    r = submit("job-1", X, group="rec-1")
    check("queued", r["job"]["state"], "queued")
    j = wait("job-1")
    check("done on the card, under Windows", (j["state"], j["lane"], j["os"], j["fallback"], j["tries"]),
          ("done", "gpu", "windows", "", {"gpu": 0, "cpu": 0, "handed_back": 0}))
    check("the same words as were made here", said("job-1"), REF_X)
    check("how fast it went is kept", j["speed"] is not None and j["speed"] > 1, True)
    check("its input is gone", os.listdir(os.path.join(DIR, "spool")), [])
    g = ask("consumer", {"op": "status", "group": "rec-1"})
    check("asked for by its group", (g["total"], g["done"], g["over"], g["progress"]), (1, 1, True, 1.0))
    r = submit("job-1", X, group="rec-1")
    check("the same id again is the same job", (r["ok"], r.get("again"), r["job"]["state"]), (True, True, "done"))
    time.sleep(0.5)
    check("and is not done twice", (worker_says("windows")["counts"]["jobs"], len(said("job-1"))), (1, 20))
    r = submit("job-1", Y)
    check("the same id for other sound is refused", (r["ok"], r["why"]), (False, "taken"))

    print("the two doors")
    check("the owner's questions are not answered at the callers' door",
          ask("consumer", {"op": "overview"})["ok"], False)
    check("and what was said is not to be had at the owner's", ask("owner", {"op": "result", "id": "job-1"})["ok"], False)
    check("nor can work be handed in there", ask("owner", {"op": "submit", "id": "x", "kind": "transcribe"})["ok"], False)
    check("an id with a slash in it", submit("../x", X)["ok"], False)
    check("a rank there is not", submit("r", X, priority="urgent")["ok"], False)
    check("no input", ask("consumer", {"op": "submit", "id": "e", "kind": "transcribe"})["why"], "empty")
    check("too much input, refused before it is read",
          ask("consumer", {"op": "submit", "id": "big", "kind": "transcribe", "bytes": 12_000_001})["ok"], False)
    check("something that is not sound", submit("noise", b"not a wav at all")["why"], "bad input")
    check("a kind nothing does", submit("paint-1", X, kind="paint")["why"], "no engine")
    check("a job there is not", ask("consumer", {"op": "status", "id": "nobody"})["why"], "unknown")
    check("none of that was kept", ledger("SELECT COUNT(*) FROM jobs")[0][0], 3)

    print("the workstation restarts into its other system with a job half done")
    submit("job-2", Y, params=SLOW)
    until(lambda: state("job-2")["segments"] >= 8)
    kill("windows")
    worker("linux")
    j = wait("job-2")
    check("the job is finished, under Linux", (j["state"], j["lane"], j["os"]), ("done", "gpu", "linux"))
    check("that was one try", j["tries"]["gpu"], 1)
    check("every piece once, none missing, and the same words", said("job-2"), REF_Y)
    sizes = [int(ln.split(b" bytes")[0].rsplit(b" ", 1)[1]) for ln in open(
        os.path.join(scratch, "worker-linux.log"), "rb") if b"transcribe background" in ln]
    check("the second system was sent only what was left", (len(sizes), 0 < sizes[0] < len(Y) * 0.8), (1, True))
    o = overview()
    check("one worker, now in Linux", (o["worker"]["os"], o["worker"]["machine"], o["worker"]["present"]),
          ("linux", "GPU-5060-abcdef", True))
    check("with two addresses and both systems", (o["worker"]["addresses"], o["worker"]["systems"]),
          (2, ["linux", "windows"]))
    check("the change is counted and said", (o["worker"]["changes"], o["worker"]["last_change"]["from"],
                                             o["worker"]["last_change"]["to"]), (1, "windows", "linux"))
    check("and is in the history", [e["detail"] for e in o["events"] if e["what"] == "system changed"],
          ["windows to linux"])
    check("it is one row in the ledger", ledger("SELECT COUNT(*) FROM workers")[0][0], 1)
    check("no token is kept there", [r for r in ledger("SELECT row FROM workers") if "TOKEN" in r[0]], [])

    print("the workstation away")
    kill("linux")
    t0 = time.monotonic()
    submit("job-3", X)
    w3 = until(lambda: state("job-3")["waiting"] == "away" and state("job-3"), timeout=4)
    check("background work waits for it", (w3 or {}).get("state"), "queued")
    r = submit("job-4", X, priority="interactive")
    j4 = wait("job-4")
    took4 = time.monotonic() - t0
    check("someone waiting is not kept waiting: done here", (j4["state"], j4["lane"], j4["fallback"]),
          ("done", "cpu", "away"))
    check("well inside the time background work waits", took4 < WAIT_S - 1.5, True)
    check("the background job is still waiting", state("job-3")["state"], "queued")
    j3 = wait("job-3")
    took3 = time.monotonic() - t0
    check("and after its wait is done here too", (j3["state"], j3["lane"], j3["fallback"]), ("done", "cpu", "away"))
    check("not before", took3 >= WAIT_S - 1.0, True)
    check("the same words either way", (said("job-3"), said("job-4")), (REF_X, REF_X))
    o = overview()
    check("Mission Control is told it is away", (o["worker"]["present"], o["worker"]["away_s"] > 0, o["card"], o["lane"]),
          (False, True, None, None))
    check("and that work was done here instead", (o["fallback"]["jobs_24h"], o["fallback"]["last"]["why"]), (2, "away"))
    check("in a sentence", o["text"].startswith("The workstation, last in Linux, has not answered for "), True)
    check("a caller is told the same", ask("consumer", {"op": "capabilities"})["kinds"]["transcribe"],
          {"card": False, "why": "away", "here": True, "resumable": True})

    print("back, in Windows again")
    worker("windows")
    o = until(lambda: (lambda v: v if v["worker"]["present"] and v["lane"] else None)(overview()))
    check("found again, the second change", (o["worker"]["os"], o["worker"]["changes"]), ("windows", 2))
    submit("job-5", X, priority="interactive")
    j = wait("job-5")
    check("someone waiting gets the card when it is free", (j["state"], j["lane"], j["os"]), ("done", "gpu", "windows"))
    submit("job-6", Y, params=SLOW)
    until(lambda: state("job-6")["segments"] >= 3)
    submit("job-7", X, priority="interactive")
    j7 = wait("job-7")
    check("and goes in front of background work on it", (j7["state"], j7["lane"]), ("done", "gpu"))
    check("which had not finished", state("job-6")["state"] != "done", True)
    j6 = wait("job-6")
    check("and is finished afterwards from where it was", (j6["state"], j6["tries"]["handed_back"] >= 1,
                                                          j6["tries"]["gpu"], said("job-6") == REF_Y), ("done", True, 0, True))

    print("the card given up to a game")
    submit("job-8", Y, params=SLOW)
    until(lambda: state("job-8")["segments"] >= 5)
    with open(apps_file, "w") as f:
        f.write("explorer.exe\nFlightSimulator2024.exe\n")
    o = until(lambda: (lambda v: v if v["lane"] and v["lane"]["why"] == "yield" else None)(overview()))
    check("Mission Control is told why the card is not to be had",
          (o["lane"]["open"], o["lane"]["yielding_to"]), (False, ["FlightSimulator2024.exe"]))
    w8 = until(lambda: state("job-8")["state"] == "queued" and state("job-8"), timeout=5)
    check("the job is given back, with what it had done", ((w8 or {}).get("waiting"), (w8 or {}).get("segments", 0) >= 5),
          ("yield", True))
    check("a caller is told", ask("consumer", {"op": "capabilities"})["kinds"]["transcribe"]["why"], "yield")
    o = until(lambda: (lambda v: v if v["fallback"]["now"] else None)(overview()), timeout=WAIT_S + 5)
    check("after the wait it is being done here, and that is said", ((o or {}).get("fallback") or {}).get("why"), "yield")
    j8 = wait("job-8")
    check("finished here, not a try lost", (j8["state"], j8["lane"], j8["fallback"], j8["tries"]["gpu"]),
          ("done", "cpu", "yield", 0))
    check("the same words, each once", said("job-8"), REF_Y)
    ls = lanes("job-8")
    check("the first of them from the card, the rest from here",
          (ls[0], ls[-1], ls == sorted(ls, reverse=True), ls.count("gpu") >= 5), ("gpu", "cpu", True, True))
    open(apps_file, "w").close()
    until(lambda: (overview()["lane"] or {}).get("open"))
    time.sleep(1.2)
    submit("job-9", X)
    j = wait("job-9")
    check("the game over, work goes to the card again", (j["state"], j["lane"]), ("done", "gpu"))

    print("someone talking to Douglas")
    talking(True)
    submit("job-10", X)
    time.sleep(1.5)
    q = state("job-10")
    check("background work is not started", (q["state"], q["waiting"]), ("queued", "hold"))
    mode = stat.S_IMODE(os.stat(os.path.join(DIR, "spool", "job-10.in")).st_mode)
    check("its input waits where only the service can read it",
          (oct(mode), oct(stat.S_IMODE(os.stat(os.path.join(DIR, "spool")).st_mode)),
           oct(stat.S_IMODE(os.stat(os.path.join(DIR, "compute.db")).st_mode))), ("0o600", "0o700", "0o600"))
    submit("job-11", X, priority="interactive")
    check("work someone is waiting for is", wait("job-11")["state"], "done")
    talking(False)
    check("the talking over, it is done", (wait("job-10")["state"], said("job-10") == REF_X), ("done", True))
    submit("job-12", Y, params=SLOW)
    until(lambda: state("job-12")["segments"] >= 3)
    talking(True)
    held = until(lambda: worker_says("windows")["lane"]["hold_s"] > 0 and state("job-12")["held"] == "hold", timeout=6)
    check("with a job on the card, the worker is told to hold it", held, True)
    n1 = state("job-12")["segments"]
    time.sleep(1.0)
    talking(True)                                  # still talking: the file is fresh
    n2 = state("job-12")["segments"]
    check("and it stands still", (n2 - n1 <= 1, n2 < 30), (True, True))
    talking(False)
    j = wait("job-12")
    check("and goes on afterwards, nothing lost", (j["state"], j["lane"], said("job-12") == REF_Y), ("done", "gpu", True))

    print("stopping and forgetting")
    submit("job-13", Y, params={"fake_delay": 0.3}, group="rec-13")
    until(lambda: state("job-13")["segments"] >= 2)
    r = ask("consumer", {"op": "cancel", "id": "job-13"})
    j = until(lambda: state("job-13")["state"] == "cancelled" and state("job-13"), timeout=6)
    check("a job under way is stopped", (r["cancelled"], (j or {}).get("state")), (1, "cancelled"))
    check("the worker has let go of it", until(lambda: worker_says("windows")["job"] is None, timeout=6), True)
    check("its input is gone", os.listdir(os.path.join(DIR, "spool")), [])
    r = ask("consumer", {"op": "result", "id": "job-13"})
    check("what it had made is still there, and said not to be all of it",
          (r["complete"], 2 <= len(r["segments"]) < 30), (False, True))
    check("forgotten by its group", ask("consumer", {"op": "forget", "group": "rec-13"})["forgotten"], 1)
    check("and then there is nothing of it", (state("job-13"), ledger("SELECT COUNT(*) FROM segments WHERE job = 'job-13'")[0][0]),
          ({}, 0))
    talking(True)
    submit("job-14", X)
    r = ask("owner", {"op": "cancel", "id": "job-14"})
    check("a job that is waiting is stopped, by the owner", (r["ok"], state("job-14")["state"]), (True, "cancelled"))
    talking(False)
    submit("job-15", Y, params={"fake_delay": 0.3})
    until(lambda: state("job-15")["segments"] >= 2)
    ask("consumer", {"op": "forget", "id": "job-15"})
    check("a job under way can be forgotten outright",
          until(lambda: not state("job-15") and not ledger("SELECT COUNT(*) FROM segments WHERE job = 'job-15'")[0][0]
                and not os.listdir(os.path.join(DIR, "spool")), timeout=6), True)
    until(lambda: worker_says("windows")["job"] is None, timeout=6)

    print("work that cannot be done")
    submit("job-16", X, params={"fake_fail_at": 0})
    j = wait("job-16")
    check("the engine says no on the card, and is asked once here", (j["state"], j["tries"]["gpu"], j["tries"]["cpu"]),
          ("failed", 3, 2))
    check("and the job says why", "the card failed it" in j["why"], True)
    f = overview()["failed"]
    check("Mission Control is told which job failed and why, for as long as it is kept",
          ([(x["id"], x["kind"], x["group"]) for x in f], "the card failed it" in f[0]["why"], f[0]["finished"] > 0),
          ([("job-16", "transcribe", "")], True, True))
    check("its input is gone", os.listdir(os.path.join(DIR, "spool")), [])
    check("the worker was sent it once", [ln for ln in open(os.path.join(scratch, "worker-windows.log"), "rb")
                                          if b"failed (RuntimeError" in ln].__len__(), 1)

    print("the owner's switches")
    r = ask("owner", {"op": "card", "on": False})
    t0 = time.monotonic()
    submit("job-17", X)
    j = wait("job-17")
    check("the card switched off here: everything is done here, at once",
          (r["ok"], j["lane"], j["fallback"], time.monotonic() - t0 < 2.5), (True, "cpu", "the card is switched off here", True))
    o = overview()
    check("and Mission Control says so", (o["card_on"], o["text"].startswith("The card is switched off here")), (False, True))
    ask("owner", {"op": "card", "on": True})
    r = ask("owner", {"op": "lane", "batch": "shut"})
    check("the worker's own switch is passed on", (r["ok"], worker_says("windows")["lane"]["switch"]), (True, "shut"))
    check("and a caller sees it", until(lambda: ask("consumer", {"op": "capabilities"})["kinds"]["transcribe"]["why"] == "shut"),
          True)
    ask("owner", {"op": "lane", "batch": "open"})
    until(lambda: (overview()["lane"] or {}).get("open"))
    check("a switch that is neither", ask("owner", {"op": "lane", "batch": "ajar"})["ok"], False)

    print("the service itself restarting with a job half done")
    submit("job-18", Y, params=SLOW)
    until(lambda: state("job-18")["segments"] >= 6)
    kept = state("job-18")["segments"]
    kill("compute")
    compute()
    until(lambda: overview()["ok"])
    j = wait("job-18")
    check("it is picked up and finished", (j["state"], j["lane"]), ("done", "gpu"))
    check("from what had been kept: every piece once", (kept >= 6, said("job-18") == REF_Y), (True, True))
    o = overview()
    check("it says that it was", [e["what"] for e in o["events"] if e["job"] == "job-18" and e["what"] == "picked up"],
          ["picked up"])
    check("what it knew of the workstation was kept too", (o["worker"]["changes"], o["worker"]["systems"],
                                                           o["worker"]["addresses"]), (2, ["linux", "windows"], 2))
    check("and nothing was left of the old asking", os.listdir(os.path.join(DIR, "spool")), [])

    print("an engine that dies every time")
    submit("job-19", X, params={"fake_die_at": 0})
    j = wait("job-19", timeout=90)
    check("is tried so many times, and no more", (j["state"], 1 <= j["tries"]["gpu"] <= 3, j["tries"]["cpu"]),
          ("failed", True, 2))
    check("and the job says what happened", bool(j["why"]), True)
    check("its input is gone", os.listdir(os.path.join(DIR, "spool")), [])

    print("nothing that was said, anywhere it should not be")
    seen = json.dumps([overview(), ask("owner", {"op": "jobs", "limit": 200})])
    check("not at the owner's door", [w for w in WORDS if w in seen], [])
    check("the owner's list is every job, without its words",
          len(ask("owner", {"op": "jobs", "limit": 200})["jobs"]) >= 15, True)
    logs = b"".join(open(os.path.join(scratch, n), "rb").read() for n in os.listdir(scratch) if n.endswith(".log"))
    check("the journals have something in them", logs.count(b"douglas-compute: done") >= 10, True)
    check("and not a word", [w for w in WORDS if w.encode() in logs], [])
    check("nor a token", [t for t in TOKEN.values() if t.encode() in logs], [])
    r = ask("owner", {"op": "forget", "finished": True})
    check("everything finished can be forgotten at once", (r["forgotten"] >= 15, ledger("SELECT COUNT(*) FROM segments")[0][0],
                                                           ledger("SELECT COUNT(*) FROM jobs")[0][0]), (True, 0, 0))

    print("stopping")
    p = PROCS["compute"]
    p.send_signal(signal.SIGTERM)
    check("it stops when told to", p.wait(timeout=10), 0)
    PROCS.pop("compute")
    env = {k: v for k, v in os.environ.items() if not k.startswith("COMPUTE_")}
    stub = os.path.join(scratch, "tailscale")
    with open(stub, "w") as f:
        f.write(f"#!{sys.executable}\nimport json, sys\nassert sys.argv[1:] == ['status', '--json']\n"
                f"print(json.dumps({status!r}))\n")
    os.chmod(stub, 0o755)
    env.update(COMPUTE_DIR=DIR, COMPUTE_TAILSCALE=stub, COMPUTE_CPU_BACKEND="fake", COMPUTE_WORKERS="http://ws:9113")
    out = json.loads(subprocess.run([sys.executable, "-I", str(here / "douglas-compute.py"), "check"], env=env,
                                    capture_output=True, timeout=30).stdout)
    check("asked what it would do: the addresses named and those the tailnet lists", out["would_ask"],
          ["http://ws:9113", "http://[fd7a:115c:a1e0::9]:9113", "http://100.101.102.103:9113"])
    check("and that the engine here starts", out["engine_here"]["starts"], True)
finally:
    for name in list(PROCS):
        kill(name)

print()
if fails:
    print(f"{len(fails)} failed:")
    for f in fails:
        print("  " + f)
    sys.exit(1)
print("all passed")
