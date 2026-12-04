#!/usr/bin/env python3
"""bench/frames.py and the seed it asks douglas-avatar for: one speech drawn
twice is the same twice when a seed is given and not when none is, a saved
drawing is read back as it was sent, and two drawings are told apart by how
far apart they are, by a picture that came late, and by their number.

What this does not show is anything about Ditto: the renderer here draws
noise, which is what a seed is for. How far apart two real drawings are, on
one system or two, is the card's to say.

Needs numpy and OpenCV (the service does). Where they are not installed, as
on a machine that only runs the other tests, it says so and passes."""
import importlib.util, io, json, math, os, pathlib, struct, subprocess, sys, tempfile, threading, time, wave
import http.client

try:
    import numpy as np
    import cv2
except ImportError as e:
    print(f"SKIP: the tests of bench/frames.py need numpy and OpenCV ({e.name} is not installed here)")
    sys.exit(0)

here = pathlib.Path(__file__).resolve().parent
tmp = tempfile.mkdtemp()
os.environ.update(AVATAR_RENDERER="fake", AVATAR_TOKEN="FACE-TOKEN", AVATAR_CACHE=os.path.join(tmp, "cache"),
                  AVATAR_SIZE="128", AVATAR_MAX_SECONDS="20", AVATAR_PORTRAIT="")

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

av = load("douglas_avatar", here / "douglas-avatar.py")
frames = load("frames", here / "bench" / "frames.py")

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

def wav_of(seconds, rate=16000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        t = np.arange(int(seconds * rate)) / rate
        w.writeframes((np.sin(2 * np.pi * 200 * t) * 9000).astype("<i2").tobytes())
    return buf.getvalue()


class Sampled:
    """A renderer whose pictures come from noise, as Ditto's movement does:
    smooth blobs, so that a JPEG of one is still that one."""
    name, backend = "sampled", "cpu"

    def frames(self, pcm, cancel, ctrl=None):
        for _ in range(int(np.ceil(len(pcm) / 16000 * av.FPS))):
            if cancel.is_set():
                return
            small = np.random.randint(0, 255, (4, 4, 3)).astype(np.uint8)
            yield cv2.resize(small, (128, 128), interpolation=cv2.INTER_CUBIC)


journal, real_err = io.StringIO(), sys.stderr
sys.stderr = journal
av.STAGE.start()
srv = av.ThreadingHTTPServer(("127.0.0.1", 0), av.Handler)
srv.daemon_threads = True
url = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
until(av.STAGE.ready.is_set)
av.STAGE.renderer = Sampled()
speech = wav_of(1.0)
at = lambda name: os.path.join(tmp, name)

print("-- one speech, drawn and kept --")
got = frames.save(url, "FACE-TOKEN", speech, at("a.frames"), seed=7)
check("what was drawn is kept, and counted", (got["pictures"], got["seconds"], got["seed"]), (25, 1.0, 7))
with open(at("a.frames"), "rb") as f:
    meta, pictures, total = frames.read_stream(f)
check("the file is the stream as it was sent", (meta["fps"], len(pictures), total, pictures[0][:2]), (25, 25, 25, b"\xff\xd8"))
check("nothing half-written is left beside it", sorted(os.listdir(tmp)), ["a.frames", "cache"])
try:
    frames.save(url, "not-the-token", speech, at("no.frames"), seed=7)
    check("a wrong token", "saved", "refused")
except RuntimeError as e:
    check("a wrong token is said, and nothing is kept", ("403" in str(e), os.path.exists(at("no.frames"))), (True, False))

print("-- the seed --")
frames.save(url, "FACE-TOKEN", speech, at("a2.frames"), seed=7)
frames.save(url, "FACE-TOKEN", speech, at("b.frames"), seed=8)
frames.save(url, "FACE-TOKEN", speech, at("n1.frames"))
frames.save(url, "FACE-TOKEN", speech, at("n2.frames"))
same = frames.compare(at("a.frames"), at("a2.frames"))
check("the same seed, twice: every picture the same to the last bit",
      (same["compared"], same["identical"], same["shift"], "psnr_mean" in same), (25, 25, 0, False))
other = frames.compare(at("a.frames"), at("b.frames"))
check("another seed: another drawing", (other["compared"], other["identical"], other["psnr_middle"] < 20), (25, 0, True))
none = frames.compare(at("n1.frames"), at("n2.frames"))
check("no seed: no two drawings are the same", (none["identical"], none["psnr_middle"] < 20), (0, True))
check("and the sentence says so", "0 the same to the last bit" in frames.say({k: v for k, v in none.items() if not k.startswith("_")}), True)

def post(seed):
    c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
    c.request("POST", "/render", body=speech, headers={"Authorization": "Bearer FACE-TOKEN", "X-Seed": seed,
                                                      "Content-Type": "audio/wav"})
    r = c.getresponse()
    out = (r.status, r.read()[:200])
    c.close()
    return out

for bad in ("seven", "-1", "1.5", "4294967296", "99999999999999999999", "７"):
    check(f"a seed that is not one ({bad.encode('ascii', 'backslashreplace').decode()})", post(bad.encode().decode("latin-1"))[0], 400)
check("the largest seed there is", post("4294967295")[0], 200)
check("a screen, which sends none, is drawn for as before", post("")[0], 200)

print("-- two drawings, told apart --")
def rewrite(src, dst, change):
    """A saved stream with its pictures changed: a list of JPEGs in, one out."""
    with open(src, "rb") as f:
        meta, pictures, _ = frames.read_stream(f)
    pictures = change(pictures)
    with open(dst, "wb") as f:
        f.write(json.dumps(meta).encode() + b"\n")
        for i, p in enumerate(pictures):
            f.write(struct.pack(">III", i, i * 40, len(p)) + p)
        f.write(struct.pack(">III", len(pictures), 0, 0))

def nudged(pictures, by=3):
    out = []
    for p in pictures:
        img = frames.decode(p).astype(np.int16) + by
        out.append(cv2.imencode(".png", np.clip(img, 0, 255).astype(np.uint8))[1].tobytes())
    return out

# As PNG, so that what is measured is the nudge and not a second JPEG.
rewrite(at("a.frames"), at("a-png.frames"), lambda ps: nudged(ps, 0))
rewrite(at("a.frames"), at("a-near.frames"), nudged)
near = frames.compare(at("a-png.frames"), at("a-near.frames"))
check("every picture three levels off: about 38.6 dB, and none identical",
      (near["identical"], abs(near["psnr_middle"] - 38.59) < 0.3, near["below_35"], near["shift"]), (0, True, 0, 0))
rewrite(at("a.frames"), at("a-late.frames"), lambda ps: [ps[0]] + ps[:-1])
late = frames.compare(at("a.frames"), at("a-late.frames"))
check("a drawing that began a picture late is found, and said to be late",
      (late["shift"], late["identical"], late["compared"], late["psnr_plain_pairing"] < 20), (1, 24, 24, True))
check("in words", "1 picture(s) later" in frames.say({k: v for k, v in late.items() if not k.startswith("_")}), True)
rewrite(at("a.frames"), at("a-short.frames"), lambda ps: ps[:20])
short = frames.compare(at("a.frames"), at("a-short.frames"))
check("one that stopped early: the number differs, and the pairs there are are compared",
      (short["same_number"], short["compared"], short["identical"]), (False, 20, 20))
rewrite(at("a.frames"), at("a-big.frames"),
        lambda ps: [cv2.imencode(".jpg", cv2.resize(frames.decode(p), (160, 160)))[1].tobytes() for p in ps])
big = frames.compare(at("a.frames"), at("a-big.frames"))
check("another size is not compared, and why is said", (big["compared"], big["why_not"]), (0, "the pictures are not the same size"))
rewrite(at("a.frames"), at("a-none.frames"), lambda ps: [])
check("one with no pictures", frames.compare(at("a.frames"), at("a-none.frames"))["why_not"], "one of them has no pictures")
with open(at("junk.frames"), "wb") as f:
    f.write(b"not a stream at all\n" + b"\x00" * 40)
try:
    frames.compare(at("a.frames"), at("junk.frames"))
    check("a file that is no stream", "compared", "refused")
except ValueError as e:
    check("a file that is no stream is said to be none", "not a frame stream" in str(e), True)
check("psnr of a picture with itself", frames.psnr(frames.decode(pictures[0]), frames.decode(pictures[0])), math.inf)

print("-- as a command --")
def run(*args):
    r = subprocess.run([sys.executable, str(here / "bench" / "frames.py"), *args], capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr

wav_file = at("speech.wav")
with open(wav_file, "wb") as f:
    f.write(speech)
code, said = run("save", "--url", url, "--token", "FACE-TOKEN", "--wav", wav_file, "--seed", "7", "--out", at("c.frames"))
check("save", (code, "25 pictures for 1.0 s of speech" in said, "seed 7" in said), (0, True, True))
code, said = run("save", "--url", url, "--token", "FACE-TOKEN", "--wav", wav_file, "--out", at("d.frames"))
check("save with no seed says what that means", (code, "will not be the same" in said), (0, True))
code, said = run("compare", at("a.frames"), at("c.frames"), "--sheet", at("sheet.jpg"), "--json", at("out.json"), "--at-least", "40")
check("compare: the same seed from the command is the same drawing", (code, "25 the same to the last bit." in said), (0, True))
img = cv2.imread(at("sheet.jpg"))
check("the sheet: eight pairs, the first above the second", None if img is None else img.shape[:2], (256, 8 * 128))
with open(at("out.json")) as f:
    kept = json.load(f)
check("the numbers, kept", (kept["compared"], kept["identical"], len(kept["pairs"]), kept["pairs"][0]), (25, 25, 25, [0, None]))
code, said = run("compare", at("a.frames"), at("b.frames"), "--at-least", "30")
check("a bar that is not met fails, and says so", (code, "not within 30.0 dB" in said), (1, True))
code, said = run("compare", at("a.frames"), at("a-short.frames"), "--at-least", "30")
check("nor is a different number of pictures within any bar", code, 1)
code, said = run("compare", at("a.frames"), at("b.frames"))
check("with no bar it measures and passes nothing or everything", (code, "below 30" in said), (0, True))
code, said = run("compare", at("a.frames"), at("nowhere.frames"))
check("a file that is not there", (code, "not compared" in said), (1, True))
code, said = run("save", "--url", "http://127.0.0.1:9", "--wav", wav_file, "--out", at("e.frames"))
check("a service that is not there", (code, "not saved" in said, os.path.exists(at("e.frames"))), (1, True, False))

sys.stderr = real_err
srv.shutdown()
print(f"\n{'ALL PASS' if not fails else str(len(fails)) + ' FAILED: ' + ', '.join(fails)}")
sys.exit(1 if fails else 0)
