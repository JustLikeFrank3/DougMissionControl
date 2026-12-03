#!/usr/bin/env python3
"""gpu-bench - measure, on the workstation's own card, what the GPU worker's
thresholds are set from. Nothing here is guessed: until this has been run
under a system, the worker there has no thresholds and says so.

Run ON THE WORKSTATION, with the worker (douglas-gpu) running, once under
each system. Standard library only.

    sudo python3 tools/gpu-bench.py --env /opt/douglas-gpu/gpu.env --wav speech.wav
    python tools\\gpu-bench.py --env C:\\ProgramData\\douglas-gpu\\gpu.env --wav speech.wav --face --game

(gpu.env has the worker's token in it and is closed to ordinary users:
sudo under Linux, an elevated prompt under Windows.)

What it does, in order, asking before each step that needs something
started by hand:

    idle     the card with nothing of ours on it: the memory the desktop
             holds, and how busy the card is doing nothing
    engine   one transcription of the WAV on the card: the memory it takes,
             how long the model takes to load, how many times faster than
             real time it goes
    face     (--face) his face up and not speaking: the memory it holds
    game     (--game) the simulator or a game in play: the memory it holds
             and how busy it keeps the card

and then prints what it measured and the gpu.env lines that follow, each
marked as measured or as a margin somebody chose. It changes no setting
itself. The report is also written as JSON (--out), to keep with the
repository's record of what this card does.

The WAV should be a few minutes of ordinary speech, 16-bit PCM: speed on
silence or noise says nothing. It is sent to the worker on this machine and
nowhere else, and what is said in it is not kept, printed or written.

It reads only the worker's own door (/health for the card, /jobs for the
one transcription), so what it measures is what the worker sees.
"""
import argparse
import json
import math
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

RESERVE_MIB = 512            # chosen: left free on the card when an engine starts
BUSY_FOR_S = 5               # chosen: how long the card must be busy before it is called somebody else's
QUIET_FOR_S = 30             # chosen: how long it must be quiet before it is ours again
LISTEN_S = 2                 # chosen: the pause after a job in which the card is listened to
TARGET_SPEED = 15.0          # the plan's figure for the card: times real time


# ── arithmetic ───────────────────────────────────────────────────────────

def pct(values: list, p: float):
    """The p-th percentile (0-100), by the nearest rank. None of nothing."""
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    return vals[min(len(vals) - 1, max(0, int(math.ceil(p / 100.0 * len(vals))) - 1))]


def stats(samples: list) -> dict:
    """What a run of card readings comes to."""
    mem = [s.get("mem_used_mib") for s in samples if s.get("present")]
    util = [s.get("util_pct") for s in samples if s.get("present")]
    temp = [s.get("temp_c") for s in samples if s.get("present")]
    return {"n": len([m for m in mem if m is not None]), "mem_med": pct(mem, 50), "mem_max": pct(mem, 100),
            "util_med": pct(util, 50), "util_p10": pct(util, 10), "util_p95": pct(util, 95),
            "temp_max": pct(temp, 100)}


def up_to(value: float, step: int) -> int:
    return int(math.ceil(value / step) * step)


def suggest(idle: dict, engine=None, face=None, game=None) -> list:
    """The gpu.env lines that follow from what was measured, as
    (line, where it comes from). A line that cannot be justified by the
    measurements is left out, and the reason is given in its place as a
    comment."""
    out = []
    base = idle.get("mem_med")
    if base is None:
        return [("# nothing was measured: the card gave no readings", "")]
    out.append((f"GPU_BASELINE_MIB={int(base)}", "measured: the card's memory in use with nothing of ours on it"))
    if engine and engine.get("mem_max") is not None:
        took = max(0.0, engine["mem_max"] - base)
        out.append((f"GPU_ENGINE_TRANSCRIBE_NEEDS_MIB={up_to(took * 1.1, 50)}",
                    f"measured: {int(took)} MiB at its peak, and a tenth more"))
        out.append((f"GPU_RESERVE_MIB={RESERVE_MIB}", "chosen: what is left free when an engine starts"))
    if face and face.get("mem_med") is not None:
        out.append((f"GPU_FACE_MIB={up_to(max(0.0, face['mem_med'] - base), 50)}",
                    "measured: what his face holds, up and not speaking"))
    if game and game.get("mem_med") is not None:
        holds = game["mem_med"] - base
        if holds >= 512:
            out.append((f"GPU_FOREIGN_MIB={up_to(holds / 2, 50)}",
                        f"measured: the game held {int(holds)} MiB; half of that is called somebody else's"))
        else:
            out.append(("# GPU_FOREIGN_MIB is left unset", f"the game held only {int(holds)} MiB above the desktop: "
                        "memory does not tell it from nothing. GPU_YIELD_TO, by its name, does"))
        lo, hi = idle.get("util_p95"), game.get("util_p10")
        if lo is not None and hi is not None and hi >= lo + 15:
            out.append((f"GPU_BUSY_UTIL_PCT={int(round((lo + hi) / 2))}",
                        f"measured: idle is under {int(lo)} % nearly always, the game over {int(hi)} % nearly always"))
            out.append((f"GPU_BUSY_FOR_S={BUSY_FOR_S}", "chosen"))
            out.append((f"GPU_QUIET_FOR_S={QUIET_FOR_S}", "chosen"))
            out.append((f"GPU_LISTEN_S={LISTEN_S}", "chosen"))
        else:
            out.append(("# GPU_BUSY_UTIL_PCT is left unset", f"load does not tell the game ({hi} % at its quietest) "
                        f"from idle ({lo} % at its busiest): the load rule stays off"))
    return out


# ── the worker ───────────────────────────────────────────────────────────

def read_env(path: str) -> dict:
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                out[k.strip()] = v.strip().strip('"')
    return out


class Worker:
    def __init__(self, url: str, token: str):
        self.url, self.token = url.rstrip("/"), token
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def get(self, path: str) -> dict:
        req = urllib.request.Request(self.url + path, headers={"Authorization": "Bearer " + self.token})
        with self.opener.open(req, timeout=5) as r:
            return json.loads(r.read())

    def sample(self, seconds: float, every: float = 1.0, stop=None) -> list:
        """The card's readings for so long, or until told to stop."""
        got, end = [], time.monotonic() + seconds
        while time.monotonic() < end and not (stop is not None and stop.is_set()):
            try:
                got.append(self.get("/health")["card"])
            except (OSError, ValueError, KeyError, urllib.error.URLError):
                pass
            time.sleep(every)
        return got

    def transcribe(self, wav: bytes) -> dict:
        """One job, to its end. What it said is counted and thrown away."""
        u = urlparse(self.url)
        head = (f"POST /jobs HTTP/1.1\r\nHost: {u.netloc}\r\nAuthorization: Bearer {self.token}\r\n"
                f"X-Job: bench-{int(time.time())}\r\nX-Kind: transcribe\r\nX-Priority: background\r\n"
                f"X-Max-Hold: 5\r\nContent-Length: {len(wav)}\r\nConnection: close\r\n\r\n").encode()
        t0 = time.monotonic()
        with socket.create_connection((u.hostname, u.port or 80), timeout=15) as s:
            s.settimeout(900)                      # a model's first load can be long
            s.sendall(head + wav)
            f = s.makefile("rb")
            status = f.readline().split()
            code = int(status[1]) if len(status) > 1 else 0
            length = 0
            while True:
                line = f.readline().strip()
                if not line:
                    break
                if line.lower().startswith(b"content-length:"):
                    length = int(line.split(b":")[1])
            if code != 200:
                try:
                    why = json.loads(f.read(length) or b"{}").get("why", "")
                except ValueError:
                    why = ""
                return {"t": "refused", "why": why or f"the worker answered {code}"}
            pieces, first, last = 0, None, {"t": "lost"}
            for line in f:
                msg = json.loads(line)
                if msg.get("t") == "segment":
                    pieces += 1
                    first = first if first is not None else round(time.monotonic() - t0, 2)
                elif msg.get("t") in ("done", "failed", "gave_up", "cancelled"):
                    last = {k: v for k, v in msg.items() if k != "text"}
            last.update(pieces=pieces, first_piece_s=first, wall_s=round(time.monotonic() - t0, 2))
            return last


def measure(w: Worker, a, ask=input) -> dict:
    """Every step that was asked for. `ask` is how the person is told to
    start something and waited for."""
    def step(what: str, prompt: str = "") -> None:
        print(f"\n== {what}", flush=True)
        if prompt and not a.yes:
            ask(prompt + "  Then press Enter. ")

    h = w.get("/health")
    report = {"at": round(time.time()), "os": h["os"], "machine": h["machine"], "card": h["card"].get("name"),
              "driver": h["card"].get("driver"), "mem_total_mib": h["card"].get("mem_total_mib"),
              "thresholds_already_set": bool(h["thresholds"]["measured"])}
    if not h["card"].get("present"):
        report["error"] = "the worker has no card: " + str(h["card"].get("why"))
        return report
    if h.get("job") or h["face"].get("busy"):
        report["error"] = "the card is in use (a job, or his face is speaking): run this when it is not"
        return report

    step("idle", "Close the simulator and any game; leave his face as it normally is when not speaking, or off.")
    report["idle"] = stats(w.sample(a.seconds, a.every))
    print(f"   memory in use {report['idle']['mem_med']} MiB, load {report['idle']['util_med']} % "
          f"(95th percentile {report['idle']['util_p95']} %)")

    if a.wav:
        step("engine")
        with open(a.wav, "rb") as f:
            wav = f.read()
        stop, seen = threading.Event(), []
        t = threading.Thread(target=lambda: seen.extend(w.sample(3600, min(0.5, a.every), stop)), daemon=True)
        t.start()
        cold = w.transcribe(wav)                   # the first: the model is loaded
        warm = w.transcribe(wav) if cold.get("t") == "done" else {}
        stop.set()
        t.join(timeout=5)
        engine = stats(seen)
        engine.update({"cold": cold, "warm": warm, "speed": warm.get("speed") or cold.get("speed"),
                       "model": cold.get("model"), "device": cold.get("device"), "compute": cold.get("compute")})
        report["engine"] = engine
        if cold.get("t") != "done":
            print(f"   the transcription did not finish: {cold.get('t')} ({cold.get('why', '')})")
        else:
            print(f"   {cold.get('audio_s')} s of sound; first time {cold.get('wall_s')} s with the model's load, "
                  f"then {warm.get('wall_s')} s: {engine['speed']} times real time on {cold.get('device')}")
            print(f"   memory at its peak {engine['mem_max']} MiB, load {engine['util_med']} %")

    if a.face:
        step("face", "Start his face (douglas-avatar) and wait until it is up; do not make him speak.")
        if not w.get("/health")["face"].get("present"):
            print("   the worker does not see his face (GPU_FACE_URL in gpu.env): step left out")
        else:
            report["face"] = stats(w.sample(a.seconds, a.every))
            print(f"   memory in use {report['face']['mem_med']} MiB")

    if a.game:
        step("game", "Start the simulator or the game and get to where it is drawing in earnest.")
        report["yielding_to"] = w.get("/health")["lane"]["yielding_to"]
        report["game"] = stats(w.sample(a.game_seconds, a.every))
        print(f"   memory in use {report['game']['mem_med']} MiB, load {report['game']['util_med']} % "
              f"(10th percentile {report['game']['util_p10']} %)")
        print("   the worker " + (f"knew it by name: {', '.join(report['yielding_to'])}" if report["yielding_to"]
                                  else "did NOT know it by name: add its program to GPU_YIELD_TO"))
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--env", help="the worker's gpu.env, for its port and token")
    ap.add_argument("--url", help="the worker, if not from --env (http://127.0.0.1:9113)")
    ap.add_argument("--token", default=os.environ.get("GPU_TOKEN", ""))
    ap.add_argument("--wav", help="a few minutes of ordinary speech, 16-bit PCM")
    ap.add_argument("--face", action="store_true", help="measure his face as well")
    ap.add_argument("--game", action="store_true", help="measure a simulator or a game as well")
    ap.add_argument("--seconds", type=float, default=30.0, help="how long each still measurement lasts")
    ap.add_argument("--game-seconds", type=float, default=60.0, help="how long the game is measured for")
    ap.add_argument("--every", type=float, default=1.0, help="seconds between two readings")
    ap.add_argument("--out", default="", help="where the report goes (gpu-bench-<system>.json)")
    ap.add_argument("--yes", action="store_true", help="do not stop to ask before a step")
    a = ap.parse_args()

    try:
        env = read_env(a.env) if a.env else {}
    except OSError as e:
        sys.exit(f"gpu-bench: {a.env} cannot be read ({type(e).__name__}). The worker's token is in it, so it is "
                 "closed to ordinary users: run this with sudo, or from an elevated prompt under Windows.")
    url = a.url or f"http://127.0.0.1:{env.get('GPU_PORT', '9113')}"
    token = a.token or env.get("GPU_TOKEN", "")
    w = Worker(url, token)
    try:
        report = measure(w, a)
    except (OSError, urllib.error.URLError, ValueError) as e:
        sys.exit(f"gpu-bench: the worker at {url} did not answer ({type(e).__name__}): is it running, and is the token right?")
    if report.get("error"):
        sys.exit("gpu-bench: " + report["error"])

    lines = suggest(report["idle"], report.get("engine"), report.get("face"), report.get("game"))
    report["suggested"] = [{"line": ln, "from": why} for ln, why in lines]
    out = a.out or f"gpu-bench-{report['os']}.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(f"\n== for gpu.env under {report['os']} (nothing has been changed)")
    for ln, why in lines:
        print(f"{ln:<44} # {why}" if why else ln)
    speed = (report.get("engine") or {}).get("speed")
    if speed is not None:
        verdict = "meets" if speed >= TARGET_SPEED else "is short of"
        print(f"\nTranscription on the card: {speed} times real time, which {verdict} the plan's {TARGET_SPEED:g}.")
    if report["thresholds_already_set"]:
        print("Thresholds were already set in gpu.env when this ran: compare before replacing them.")
    print(f"The report is in {out}. Restart the worker after editing gpu.env.")


if __name__ == "__main__":
    main()
