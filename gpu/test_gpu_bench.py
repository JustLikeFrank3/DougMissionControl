#!/usr/bin/env python3
"""tools/gpu-bench.py with a scripted card: what it makes of readings, and
one run of every step against the real worker with a stand-in engine, a
stand-in face and a card whose numbers the test sets. What the numbers ARE
on the real card is what the tool is for, and is not here.

Standard library only."""
import argparse
import array
import importlib.util
import io
import json
import os
import pathlib
import random
import socket
import subprocess
import sys
import tempfile
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

here = pathlib.Path(__file__).resolve().parent
scratch = tempfile.mkdtemp()
spec = importlib.util.spec_from_file_location("gpu_bench", here.parent / "tools" / "gpu-bench.py")
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)
fails = []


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


def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f" want {want!r}"))
    if not ok:
        fails.append(label)


print("what it makes of readings")
check("percentiles", (bench.pct([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 50), bench.pct([5, 1, 9], 100),
                      bench.pct([5, 1, 9], 10), bench.pct([None], 50), bench.pct([], 50)), (5, 9, 1, None, None))
rd = [{"present": True, "mem_used_mib": m, "util_pct": u, "temp_c": 40} for m, u in ((2100, 2), (2110, 4), (2090, 30))]
check("a run of readings", bench.stats(rd + [{"present": False}]),
      {"n": 3, "mem_med": 2100, "mem_max": 2110, "util_med": 4, "util_p10": 2, "util_p95": 30, "temp_max": 40})
idle = {"mem_med": 2100.0, "util_p95": 6.0}
check("nothing measured, nothing suggested", bench.suggest({"mem_med": None})[0][0].startswith("#"), True)
check("the desktop's own memory", bench.suggest(idle), [
    ("GPU_BASELINE_MIB=2100", "measured: the card's memory in use with nothing of ours on it")])
got = dict(bench.suggest(idle, engine={"mem_max": 3890.0}))
check("the engine: what it took and a tenth more, and the margin somebody chose",
      (got["GPU_ENGINE_TRANSCRIBE_NEEDS_MIB=2000"], got["GPU_RESERVE_MIB=512"]),
      ("measured: 1790 MiB at its peak, and a tenth more", "chosen: what is left free when an engine starts"))
check("his face", [ln for ln, _ in bench.suggest(idle, face={"mem_med": 4830.0})][-1], "GPU_FACE_MIB=2750")
lines = [ln for ln, _ in bench.suggest(idle, game={"mem_med": 9100.0, "util_p10": 71.0})]
check("a game that fills the card and keeps it busy", lines[1:],
      ["GPU_FOREIGN_MIB=3500", "GPU_BUSY_UTIL_PCT=38", "GPU_BUSY_FOR_S=5", "GPU_QUIET_FOR_S=30", "GPU_LISTEN_S=2"])
lines = [ln for ln, _ in bench.suggest(idle, game={"mem_med": 2300.0, "util_p10": 9.0})]
check("a game that cannot be told from nothing sets no threshold", lines[1:],
      ["# GPU_FOREIGN_MIB is left unset", "# GPU_BUSY_UTIL_PCT is left unset"])
envf = os.path.join(scratch, "gpu.env")
with open(envf, "w") as f:
    f.write('# a comment\nGPU_PORT=9113\nGPU_TOKEN="T"\n\nnot a setting\n')
check("the worker's own settings are read for its port and token", bench.read_env(envf),
      {"GPU_PORT": "9113", "GPU_TOKEN": "T"})

print("every step, against the worker")


class Face(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):                              # noqa: N802
        data = json.dumps({"ok": True, "busy": False}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


face = ThreadingHTTPServer(("127.0.0.1", 0), Face)
face.daemon_threads = True
threading.Thread(target=face.serve_forever, daemon=True).start()
s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
card_file, apps_file = os.path.join(scratch, "card.csv"), os.path.join(scratch, "apps.txt")


def card(mem: int, util: int) -> None:
    with open(card_file + ".part", "w") as f:
        f.write(f"GPU-bench, NVIDIA GeForce RTX 5060 Ti, 576.02, 16311, {mem}, {16311 - mem}, {util}, 44\n")
    os.replace(card_file + ".part", card_file)
    time.sleep(0.35)


card(2100, 3)
open(apps_file, "w").close()
env = {k: v for k, v in os.environ.items() if not k.startswith("GPU_")}
env.update(GPU_PORT=str(port), GPU_TOKEN="BENCH-TOKEN", GPU_TRANSCRIBE_BACKEND="fake", GPU_TRANSCRIBE_DEVICE="cpu",
           GPU_CARD_CMD=f"cat {card_file}", GPU_CARD_EVERY_S="0.1", GPU_APPS_CMD=f"cat {apps_file}",
           GPU_APPS_EVERY_S="0.1", GPU_YIELD_TO="FlightSimulator2024.exe",
           GPU_FACE_URL=f"http://127.0.0.1:{face.server_address[1]}", GPU_FACE_EVERY_S="0.1",
           GPU_STATE=os.path.join(scratch, "state.json"))
log = open(os.path.join(scratch, "worker.log"), "wb")
proc = subprocess.Popen([sys.executable, str(here / "douglas-gpu.py")], env=env, stdout=log, stderr=log)
try:
    w = bench.Worker(f"http://127.0.0.1:{port}", "BENCH-TOKEN")
    end = time.monotonic() + 10
    while time.monotonic() < end:
        try:
            if w.get("/health")["card"].get("present") and w.get("/health")["face"].get("present"):
                break
        except OSError:
            pass
        time.sleep(0.1)
    wav = os.path.join(scratch, "speech.wav")
    with open(wav, "wb") as f:
        f.write(wav_of(20))
    asked = []

    def ask(prompt: str) -> str:                   # the person starting what the step needs
        asked.append(prompt.split(".")[0])
        if prompt.startswith("Start his face"):
            card(4850, 5)
        elif prompt.startswith("Start the simulator"):
            with open(apps_file, "w") as f:
                f.write("FlightSimulator2024.exe\n")
            card(9100, 88)
        return ""

    real = w.transcribe

    def transcribe(data: bytes) -> dict:           # the engine's memory shows on the card while it works
        card(3890, 64)
        try:
            return real(data)
        finally:
            card(2100, 3)

    w.transcribe = transcribe
    a = argparse.Namespace(yes=False, seconds=1.0, game_seconds=1.0, every=0.2, wav=wav, face=True, game=True)
    r = bench.measure(w, a, ask)
    check("which machine, which system, which card", (r["machine"], r["os"], r["card"], r["mem_total_mib"]),
          ("GPU-bench", "linux", "NVIDIA GeForce RTX 5060 Ti", 16311.0))
    check("that nobody had set thresholds", r["thresholds_already_set"], False)
    check("the person was asked before each step that needs one", len(asked), 3)
    check("idle", (r["idle"]["mem_med"], r["idle"]["util_med"], r["idle"]["n"] >= 3), (2100.0, 3.0, True))
    e = r["engine"]
    check("the engine ran twice, the first with its load", (e["cold"]["t"], e["warm"]["t"], e["cold"]["pieces"]),
          ("done", "done", 10))
    check("its memory at the peak, and its speed", (e["mem_max"], e["speed"] is not None and e["speed"] > 1), (3890.0, True))
    check("nothing that was said is in the report", "text" in json.dumps(r), False)
    check("his face", r["face"]["mem_med"], 4850.0)
    check("the game: its memory, its load, and that the worker knew it by name",
          (r["game"]["mem_med"], r["game"]["util_p10"], r["yielding_to"]), (9100.0, 88.0, ["FlightSimulator2024.exe"]))
    lines = [ln for ln, _ in bench.suggest(r["idle"], r.get("engine"), r.get("face"), r.get("game"))]
    check("what follows for gpu.env", lines, [
        "GPU_BASELINE_MIB=2100", "GPU_ENGINE_TRANSCRIBE_NEEDS_MIB=2000", "GPU_RESERVE_MIB=512", "GPU_FACE_MIB=2750",
        "GPU_FOREIGN_MIB=3500", "GPU_BUSY_UTIL_PCT=46", "GPU_BUSY_FOR_S=5", "GPU_QUIET_FOR_S=30", "GPU_LISTEN_S=2"])

    print("as it is run")
    open(apps_file, "w").close()
    card(2100, 3)
    with open(envf, "w") as f:
        f.write(f"GPU_PORT={port}\nGPU_TOKEN=BENCH-TOKEN\n")
    out = os.path.join(scratch, "report.json")
    run = subprocess.run([sys.executable, str(here.parent / "tools" / "gpu-bench.py"), "--env", envf, "--wav", wav,
                          "--yes", "--seconds", "1", "--every", "0.2", "--out", out],
                         capture_output=True, text=True, timeout=120, env=env)
    check("it runs to its end", run.returncode, 0)
    check("says what to put in gpu.env, and that it changed nothing",
          ("GPU_BASELINE_MIB=2100" in run.stdout, "nothing has been changed" in run.stdout), (True, True))
    check("and how the speed compares with the plan's figure", "times real time, which" in run.stdout, True)
    check("the report is kept", sorted(json.load(open(out)))[:4], ["at", "card", "driver", "engine"])
    bad = subprocess.run([sys.executable, str(here.parent / "tools" / "gpu-bench.py"), "--url", f"http://127.0.0.1:{port}",
                          "--token", "WRONG", "--yes", "--seconds", "1"], capture_output=True, text=True, timeout=60, env=env)
    check("with the wrong token it says so and stops", (bad.returncode != 0, "is the token right" in bad.stderr), (True, True))
    check("the token is not in what it printed", "BENCH-TOKEN" in run.stdout + run.stderr, False)
    gone = subprocess.run([sys.executable, str(here.parent / "tools" / "gpu-bench.py"), "--env",
                           os.path.join(scratch, "no-such.env"), "--yes"], capture_output=True, text=True, timeout=60, env=env)
    check("settings it cannot read are said in a line, not thrown",
          (gone.returncode != 0, "cannot be read" in gone.stderr, "Traceback" in gone.stderr), (True, True, False))
finally:
    proc.kill()
    proc.wait()

print()
if fails:
    print(f"{len(fails)} failed:")
    for f in fails:
        print("  " + f)
    sys.exit(1)
print("all passed")
