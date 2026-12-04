"""Offline renderer verification; no GPU, speech service, or network required."""
import hashlib
import importlib.util
import pathlib
import threading
import time
try:
    import resource
except ImportError:
    resource = None
try:
    import numpy as np
    import cv2
except ImportError as e:
    print(f"SKIP: robot renderer requires NumPy and OpenCV ({e.name})")
    raise SystemExit(0)

root = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("avatar", root / "douglas-avatar.py")
av = importlib.util.module_from_spec(spec)
spec.loader.exec_module(av)
canonical = root / "assets/douglas-canonical.jpeg"
expected = "25dfb51219b3468f77ea022aad1b66bc11b5b9c2c8e9ec8e3d901158544119d7"
assert hashlib.sha256(canonical.read_bytes()).hexdigest() == expected
deck = root.parent / "pi/deck-ui/assets/douglas-robot.jpg"
phone = root.parent / "phone/assets/douglas-robot.jpg"
assert deck.read_bytes() == phone.read_bytes()
assert (root.parent / "dougvoice/douglas-robot.rgb565").stat().st_size == 240*234*2
robot = av.Robot(str(canonical), 512)
silent = np.zeros(16000, dtype=np.float32)
loud = .22*np.sin(np.arange(16000)*2*np.pi*200/16000).astype(np.float32)
stop = threading.Event()
still = next(robot.frames(silent, stop))
assert np.array_equal(still, robot.still)
speaking = next(robot.frames(loud, stop))
assert not np.array_equal(still, speaking)
# A soft resampling of a closed smile passed the original difference test.
# Make sure actual dark aperture opens under the photographed lip seam.
def dark_aperture(frame):
    h,w = frame.shape[:2]
    mouth = frame[int(.645*h):int(.76*h),int(.405*w):int(.60*w)]
    return int(np.all(mouth<55,axis=2).sum())
assert dark_aperture(speaking) > 1.9 * dark_aperture(still)
assert np.all(robot._jaw_map[2] > 0)
def pose(name, phase):
    return next(robot.frames(silent,stop,{0:{"robot_state":name,"phase":phase}}))
assert np.mean(abs(pose("thinking",1.).astype(float)-still)) > 3
assert np.mean(abs(pose("idle",19.3).astype(float)-still)) > 3
assert np.array_equal(pose("thinking",1.)[-15:],still[-15:])
assert dark_aperture(pose("completed",.6)) > dark_aperture(still) * 1.4
assert not np.array_equal(pose("error",.55),pose("idle",.55))

h,w = still.shape[:2]
assert np.array_equal(still[:int(h*.4)], speaking[:int(h*.4)])
assert abs(w/h-1206/1177)<.01
for state in av.STATES:
    ctrl = {0: {"robot_state": state}}
    frame = next(robot.frames(silent, stop, ctrl))
    assert frame.shape == still.shape
stop.set()
assert not list(robot.frames(loud, stop))
stop.clear()
pcm = np.tile(loud, 10)
t = time.perf_counter()
n=0
for frame in robot.frames(pcm, stop):
    assert av.Stage.jpeg(frame)[:2] == b'\xff\xd8'
    n+=1
elapsed = time.perf_counter()-t
assert n == 250
print(f"Robot renderer + JPEG: {n} frames in {elapsed:.3f}s ({n/elapsed:.1f} fps)")
if resource:
    print(f"Process peak RSS: {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.1f} MiB")
print("canonical SHA256:", hashlib.sha256((root / "assets/douglas-canonical.jpeg").read_bytes()).hexdigest())
