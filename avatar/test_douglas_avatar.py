#!/usr/bin/env python3
"""douglas-avatar with its stand-in renderer: no graphics card, no model, no
Ditto. What is tested is everything around the drawing: who may ask, what a
WAV has to be, the frame stream, one thing drawn at a time, cutting in, the
house mirror, and that nothing of a turn is kept once it is over.

Needs numpy and OpenCV (the service does). Where they are not installed, as
on a machine that only runs the other tests, it says so and passes."""
import importlib.util, io, json, os, pathlib, struct, sys, tempfile, threading, time, wave
import http.client

try:
    import numpy as np
    import cv2                                              # noqa: F401
except ImportError as e:
    print(f"SKIP: douglas-avatar's tests need numpy and OpenCV ({e.name} is not installed here)")
    sys.exit(0)

here = pathlib.Path(__file__).resolve().parent
cache = tempfile.mkdtemp()
os.environ.update(AVATAR_RENDERER="fake", AVATAR_TOKEN="FACE-TOKEN", AVATAR_CACHE=cache,
                  AVATAR_SIZE="128", AVATAR_FAKE_DELAY="0.01", AVATAR_MAX_SECONDS="20", AVATAR_PORTRAIT="")
spec = importlib.util.spec_from_file_location("douglas_avatar", here / "douglas-avatar.py")
av = importlib.util.module_from_spec(spec)
spec.loader.exec_module(av)

fails = []
def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f" want {want!r}"))
    if not ok: fails.append(label)

def until(fn, secs=5.0):
    end = time.time() + secs
    while time.time() < end:
        if fn(): return True
        time.sleep(0.02)
    return False

def wav_of(seconds, rate=24000, width=2, channels=1, loud=True):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels); w.setsampwidth(width); w.setframerate(rate)
        n = int(seconds * rate)
        t = np.arange(n) / rate
        pcm = (np.sin(2 * np.pi * 200 * t) * (9000 if loud else 0)).astype("<i2")
        data = pcm.tobytes() if width == 2 else (pcm >> 8).astype("i1").tobytes()
        w.writeframes(data * channels if channels == 1 else np.repeat(pcm, channels).tobytes())
    return buf.getvalue()

journal, real_err = io.StringIO(), sys.stderr
sys.stderr = journal
av.STAGE.start()
srv = av.ThreadingHTTPServer(("127.0.0.1", 0), av.Handler)
srv.daemon_threads = True
port = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
until(av.STAGE.ready.is_set)

def call(method, path, body=None, turn="", token="FACE-TOKEN", stream=False):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    h = {}
    if token: h["Authorization"] = "Bearer " + token
    if turn: h["X-Turn"] = turn
    if body is not None: h["Content-Type"] = "audio/wav"
    c.request(method, path, body=body, headers=h)
    r = c.getresponse()
    if stream:
        return c, r
    out = (r.status, r.getheader("Content-Type"), r.read())
    c.close()
    return out

def read_stream(r, stop_after=None, on_frame=None):
    """(meta, [(index, pts, length)], total or None, house clock or None)"""
    def rd(n):
        b = b""
        while len(b) < n:
            p = r.read(n - len(b))
            if not p: raise EOFError
            b += p
        return b
    line = b""
    while not line.endswith(b"\n"): line += rd(1)
    meta, frames, total, clock = json.loads(line), [], None, None
    try:
        while True:
            i, pts, n = struct.unpack(">III", rd(12))
            if i == 0xFFFFFFFF and n == 0: clock = pts; continue
            if n == 0: total = i; break
            data = rd(n)
            frames.append((i, pts, data[:2]))
            if on_frame: on_frame(len(frames))
            if stop_after and len(frames) >= stop_after: break
    except EOFError:
        pass
    return meta, frames, total, clock

print("-- who may ask --")
check("no token", call("GET", "/health", token="")[0], 403)
check("the wrong one", call("GET", "/health", token="nope")[0], 403)
check("a render without one is refused too", call("POST", "/render", wav_of(0.2), token="")[0], 403)
code, _, body = call("GET", "/health")
h = json.loads(body)
check("with it: what is drawing", (code, h["ok"], h["renderer"], h["size"], h["fps"], h["busy"]), (200, True, "fake", 128, 25, False))

print("-- what a WAV has to be --")
check("not a WAV", call("POST", "/render", b"hello there")[0], 400)
check("8-bit", call("POST", "/render", wav_of(0.2, width=1))[0], 400)
check("empty", call("POST", "/render", wav_of(0))[0], 400)
check("longer than it draws", call("POST", "/render", wav_of(21, rate=8000))[0], 400)
check("no body", call("POST", "/render", b"")[0], 400)
check("nothing was drawn for any of them", av.STAGE.drawn["frames"], 0)

print("-- speech drawn --")
c, r = call("POST", "/render", wav_of(1.0), turn="q-phone-0001", stream=True)
meta, frames, total, _ = read_stream(r); c.close()
check("it is a frame stream", (r.status, r.getheader("Content-Type")), (200, "application/x-douglas-frames"))
check("that says whose turn and how long", (meta["v"], meta["fps"], meta["turn"], meta["seconds"]), (1, 25, "q-phone-0001", 1.0))
check("25 pictures for a second, in order, each with its time", [(i, p) for i, p, _ in frames], [(i, i * 40) for i in range(25)])
check("each a JPEG", {f[2] for f in frames}, {b"\xff\xd8"})
check("and the end says how many", total, 25)
c, r = call("POST", "/render", wav_of(0.5, rate=44100, channels=2), stream=True)
check("stereo at another rate is taken as it comes", len(read_stream(r)[1]), 13); c.close()

print("-- cutting in --")
c, r = call("POST", "/render", wav_of(6.0), turn="q-long", stream=True)
def cut(n):
    if n == 5: call("POST", "/cancel", turn="q-long")
t0 = time.time()
meta, frames, total, _ = read_stream(r, on_frame=cut); c.close()
check("cancelled, it stops well short", len(frames) < 40, True)
check("and still ends cleanly, saying how many it sent", total, len(frames))
check("quickly", time.time() - t0 < 1.5, True)
check("a cancel for some other turn stops nothing", json.loads(call("POST", "/cancel", turn="not-this-one")[2])["cancelled"], False)

c1, r1 = call("POST", "/render", wav_of(6.0), turn="old", stream=True)
got_old = {}
t = threading.Thread(target=lambda: got_old.update(n=len(read_stream(r1)[1])), daemon=True)
t.start()
time.sleep(0.15)
c2, r2 = call("POST", "/render", wav_of(0.4), turn="new", stream=True)
new = read_stream(r2); c2.close()
t.join(5); c1.close()
check("new speech takes the stage from old", (len(new[1]), new[2], got_old.get("n", 999) < 60), (10, 10, True))

c, r = call("POST", "/render", wav_of(6.0), turn="gone", stream=True)
read_stream(r, stop_after=3); c.close()             # the screen goes away mid-speech
check("a screen that leaves stops the drawing", until(lambda: not av.STAGE.health()["busy"], 3), True)

print("-- the house mirror --")
check("nothing is being said: nothing to show", call("GET", "/house/watch")[0], 204)
check("speech handed over is taken at once", json.loads(call("POST", "/house", wav_of(2.0), turn="house-1")[2]),
      {"ok": True, "turn": "house-1"})
time.sleep(0.1)
check("playback began", json.loads(call("POST", "/house/started", turn="house-1")[2])["ok"], True)
check("of some other turn: not this one's", json.loads(call("POST", "/house/started", turn="house-0")[2])["ok"], False)
c, r = call("GET", "/house/watch", stream=True)
meta, frames, total, clock = read_stream(r); c.close()
check("a screen gets it from the start, marked as the house's", (meta["house"], meta["turn"], len(frames), total), (True, "house-1", 50, 50))
check("and is told how long ago the room began to hear it", clock is not None and 0 <= clock < 2000, True)
c, r = call("GET", "/house/watch", stream=True)
late = read_stream(r); c.close()
check("a screen that reconnects gets the turn that is on, not an old one", (late[0]["turn"], len(late[1])), ("house-1", 50))
check("it ended", json.loads(call("POST", "/house/ended", turn="house-1")[2])["ok"], True)
check("and nothing of it is kept", (call("GET", "/house/watch")[0], av.STAGE.house.frames), (204, []))
call("POST", "/house", wav_of(6.0), turn="house-2")
time.sleep(0.2)
call("POST", "/house/ended", turn="house-2")
check("cut short in the house, the drawing stops", until(lambda: not av.STAGE.health()["busy"], 3), True)

call("POST", "/house", wav_of(4.0), turn="house-cut")
call("POST", "/house/started", turn="house-cut")
c, r = call("GET", "/house/watch", stream=True)
t0 = time.monotonic()
meta, frames, total, _ = read_stream(r, on_frame=lambda n: call("POST", "/house/ended", turn="house-cut") if n==3 else None)
c.close()
check("the playback-ended record cuts the mirror short", (meta.get("playback_end"), total == len(frames),
      time.monotonic()-t0 < 2), (True, True, True))

print("-- what it keeps and says --")
sys.stderr = real_err
log = journal.getvalue()
check("the journal has sizes and timings", "frames for 1.0 s of speech" in log, True)
check("and never a token", "FACE-TOKEN" in log, False)
check("nothing was written beside the loops", [p for p in os.listdir(cache) if not p.startswith("loop-")], [])
check("no route to anything else", call("GET", "/status")[0], 404)

srv.shutdown()
print(f"\n{'ALL PASS' if not fails else str(len(fails)) + ' FAILED: ' + ', '.join(fails)}")
sys.exit(1 if fails else 0)
