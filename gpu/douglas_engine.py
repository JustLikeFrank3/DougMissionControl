#!/usr/bin/env python3
"""douglas_engine - one kind of work, held as a process of its own.

Loaded from beside whoever runs engines: the GPU worker on the workstation
(douglas-gpu.py) and the CPU lane on Douglas (douglas-compute.py). It is the
same code in both places, so that the fallback is not a second
implementation.

An engine is a program that does one kind of model work (transcribing, say)
and is spoken to over its standard input and output. It is a process of its
own for three reasons: the Python it needs is its own; when it crashes or
hangs it takes nothing else with it; and the only sure way to have a card's
memory back is for the process that held it to end.

    to the engine    {"op":"job","job":id,"kind":k,"params":{..},"bytes":N}
                     then N bytes: the input
                     {"op":"go"} | {"op":"stop"}      the answer to a boundary
                     {"op":"quit"}
    from the engine  {"t":"hello","engine":..,"kinds":[..]}      once, at start
                     {"t":"loading"} ... {"t":"loaded","model":..,"device":..}
                     {"t":"boundary","at":seconds}     may I go on?
                     {"t":"segment",...}               a result, as it is made
                     {"t":"done",...} | {"t":"failed","why":..} | {"t":"stopped"}

The boundary is how the card is shared. Before each piece of work the
engine asks, and waits for the answer for as long as it takes: whoever
holds the engine decides, and nothing has to be interrupted.

Nothing here writes a job's input or its results anywhere, and nothing here
logs them: the log has names, sizes and timings.
"""
import json
import os
import queue
import subprocess
import sys
import threading
import time

STATES = ("stopped", "starting", "ready", "busy", "failed")


class EngineDied(Exception):
    """The engine's process ended, or was ended, with a job in hand."""


class EngineDown(Exception):
    """The engine is not there to be asked: it would not start, or it is
    being left alone for a while after failing."""


class Engine:
    def __init__(self, name: str, argv: list, kinds=None, needs_mib=None, idle_s: float = 600.0,
                 env=None, cwd=None, log=None, stall_s: float = 180.0, load_s: float = 900.0,
                 hello_s: float = 30.0, stop_s: float = 8.0):
        self.name, self.argv = name, list(argv)
        self.kinds = tuple(kinds or (name,))
        self.needs_mib = needs_mib                 # None: nobody has measured it
        self.idle_s, self.stall_s, self.load_s = idle_s, stall_s, load_s
        self.hello_s, self.stop_s = hello_s, stop_s
        self.env, self.cwd = env, cwd
        self._log = log or (lambda m: print(m, file=sys.stderr, flush=True))
        self.state = "stopped"
        self.why = ""
        self.loaded = {}                           # what it said it loaded: model, device, compute
        self.jobs = self.failed = self.deaths = 0
        self.last_used = 0.0
        self.last_speed = None                     # seconds of input per second of work, last job
        self._proc = None
        self._q: "queue.Queue" = queue.Queue()
        self._lock = threading.Lock()              # one job at a time
        self._life = threading.Lock()              # starting and stopping
        self._not_before = 0.0
        self._off = False                          # the owner said no
        self._killed = ""                          # ended on purpose, and why

    # -- what it is ---------------------------------------------------------

    def info(self) -> dict:
        out = {"state": self.state, "kinds": list(self.kinds), "needs_mib": self.needs_mib,
               "loaded": bool(self.loaded), "jobs": self.jobs, "failed": self.failed,
               "deaths": self.deaths, "off": self._off}
        out.update({k: self.loaded[k] for k in ("model", "device", "compute", "backend") if k in self.loaded})
        if self.last_speed is not None:
            out["speed"] = self.last_speed
        if self.why:
            out["why"] = self.why
        return out

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def down(self) -> str:
        """Why it cannot be asked just now, or nothing if it can."""
        if self._off:
            return "switched off"
        if not self.running and self._not_before > time.monotonic():
            return "failed"
        return ""

    # -- its life -----------------------------------------------------------

    def switch(self, on: bool) -> None:
        """The owner's switch. Off ends the process now; a job in hand ends
        with it (and is the caller's to send again)."""
        self._off = not on
        if not on:
            self.stop("switched off")
        elif self.state == "failed":
            self.state, self.why, self._not_before = "stopped", "", 0.0

    def ensure(self) -> None:
        """Running, or EngineDown saying why not."""
        with self._life:
            if self._off:
                raise EngineDown("switched off")
            if self.running:
                return
            wait = self._not_before - time.monotonic()
            if wait > 0:
                raise EngineDown(f"failed; left alone for {wait:.0f} s more")
            self._start()

    def _start(self) -> None:
        self.state, self.why, self.loaded = "starting", "", {}
        self._q = queue.Queue()
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._proc = subprocess.Popen(self.argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                          env=self.env, cwd=self.cwd, creationflags=flags)
        except OSError as e:
            self._fell(f"would not start: {type(e).__name__}")
            raise EngineDown(self.why) from None
        threading.Thread(target=self._read, args=(self._proc, self._q), daemon=True).start()
        try:
            msg = self._q.get(timeout=self.hello_s)
        except queue.Empty:
            msg = None
        if not msg or msg.get("t") != "hello":
            self._end()
            self._fell("did not say hello")
            raise EngineDown(self.why)
        self.state = "ready"
        self._log(f"engine {self.name}: started (pid {self._proc.pid})")

    @staticmethod
    def _read(proc, q) -> None:
        try:
            for line in proc.stdout:
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue                       # not ours: an engine's library talking
                if isinstance(msg, dict):
                    q.put(msg)
        except (OSError, ValueError):
            pass
        q.put(None)

    def _send(self, msg: dict, body: bytes = b"") -> None:
        data = json.dumps(msg).encode() + b"\n" + body
        try:
            self._proc.stdin.write(data)
            self._proc.stdin.flush()
        except (OSError, ValueError, AttributeError):
            raise EngineDied("its pipe is shut") from None

    def _end(self) -> None:
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            proc.stdin.close()
        except OSError:
            pass
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=self.stop_s)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=self.stop_s)
        try:
            proc.stdout.close()
        except OSError:
            pass

    def _fell(self, why: str) -> None:
        """It failed. It is left alone for longer each time in a row."""
        self.deaths += 1
        self.state, self.why, self.loaded = "failed", why, {}
        self._not_before = time.monotonic() + min(60.0, 2.0 ** min(self.deaths, 6))
        self._log(f"engine {self.name}: {why}")

    def stop(self, why: str = "stopped") -> None:
        """End the process. What it held of the card goes with it."""
        with self._life:
            was = self.running
            self._end()
            if self.state != "failed":
                self.state, self.why = "stopped", ""
            self.loaded = {}
            if was:
                self._log(f"engine {self.name}: ended ({why})")

    def kill(self, why: str, fault: bool = True) -> None:
        """End it with a job in hand: run() then raises EngineDied. Not a
        fault when it was ended for somebody's sake (a job that was told to
        stop and could not be reached): then it is simply started again
        when next wanted."""
        proc = self._proc
        if proc is not None and proc.poll() is None:
            self._killed = "" if fault else why
            self._log(f"engine {self.name}: killed ({why})")
            proc.kill()

    def reap(self, now: float = None) -> bool:
        """End it if it has been idle long enough. True if it was ended."""
        now = time.monotonic() if now is None else now
        if (self.running and self.state == "ready" and self.idle_s > 0
                and now - self.last_used > self.idle_s and self._lock.acquire(blocking=False)):
            try:
                self.stop("idle")
            finally:
                self._lock.release()
            return True
        return False

    # -- a job --------------------------------------------------------------

    def run(self, job: str, kind: str, params: dict, body: bytes, permit, on_line, tick=None) -> dict:
        """One job, to its end. permit() is asked at every boundary and may
        take as long as it likes: True to go on, False to stop. on_line(msg)
        is given each result as it is made. tick() is called about once a
        second while the engine is quiet. Returns the engine's last word:
        done, failed or stopped. EngineDied if its process ended first,
        EngineDown if it could not be started."""
        with self._lock:
            self.ensure()
            self.state = "busy"
            self.jobs += 1
            t0 = last = time.monotonic()
            waited = 0.0                           # spent waiting for leave to go on: not work
            loading = not self.loaded
            try:
                self._send({"op": "job", "job": job, "kind": kind, "params": params or {}, "bytes": len(body)}, body)
                while True:
                    try:
                        msg = self._q.get(timeout=1.0)
                    except queue.Empty:
                        if tick:
                            tick()
                        if time.monotonic() - last > (self.load_s if loading else self.stall_s):
                            self.kill("said nothing for too long")
                        continue
                    if msg is None:
                        raise EngineDied("its process ended")
                    last = time.monotonic()
                    t = msg.get("t")
                    if t == "boundary":
                        go = bool(permit())
                        waited += time.monotonic() - last
                        last = time.monotonic()
                        self._send({"op": "go" if go else "stop"})
                    elif t == "loading":
                        loading = True
                    elif t == "loaded":
                        loading = False
                        self.loaded = {k: msg[k] for k in ("model", "device", "compute", "backend", "load_s") if k in msg}
                    elif t in ("done", "failed", "stopped"):
                        self.state, self.last_used = "ready", time.monotonic()
                        if t == "failed":
                            self.failed += 1
                        elif t == "done":
                            self.deaths = 0
                            work = max(0.001, time.monotonic() - t0 - waited)
                            msg["work_s"] = round(work, 2)
                            if msg.get("audio_s"):
                                self.last_speed = round(float(msg["audio_s"]) / work, 2)
                        return msg
                    else:
                        on_line(msg)
            except EngineDied as e:
                with self._life:
                    self._end()
                    if self._killed:               # ended on purpose: no fault of its own
                        self.state, self.why, self.loaded, self._killed = "stopped", "", {}, ""
                    else:
                        self._fell(str(e))
                        self.failed += 1
                raise
