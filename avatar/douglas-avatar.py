#!/usr/bin/env python3
"""douglas-avatar - Douglas's face: his portrait, moved by the sound of his voice.

Runs on the workstation with the graphics card, beside nothing of Douglas's:
it has no model of language, no voice, no memory, no tools and none of his
tokens. It is handed speech that has already been synthesized (16-bit PCM in
a WAV) and hands back pictures of the portrait saying it. Nothing it is sent
is written down: the sound is held for as long as it is being drawn, and the
journal has sizes and timings, never words (it is never given any).

    GET  /health            what is drawing, whether it is ready, the card's memory
    GET  /portrait          the still portrait (JPEG): the fallback for everything
    GET  /loop?state=...    idle | listening | thinking: a few seconds of him not
                            speaking, as an MP4 made to be played round and round
    POST /render            body: a WAV. Answer: his face saying it, picture after
                            picture as they are drawn (the frame stream below).
                            X-Seed: a number, for the bench only (bench/frames.py):
                            the noise the movement is sampled from is begun from
                            there, so that one speech drawn twice can be compared
                            picture for picture. No screen sends it
    POST /house             body: a WAV; X-Turn: the turn it belongs to. Speech
                            that is being played in the house, kept for a screen
                            there to mirror, silently
    POST /house/started     X-Turn: playback of that turn began just now
    POST /house/ended       X-Turn: it ended, or was cut short
    GET  /house/watch       the house turn being drawn now, if there is one, as a
                            frame stream that says how long ago playback began
    POST /cancel            X-Turn: stop drawing that turn (or whatever is drawn)

The frame stream ("application/x-douglas-frames"): one line of JSON
({"v":1,"fps":25,"width":..,"height":..,"turn":..}), then records of
    uint32 index, uint32 pts_ms, uint32 length   (big-endian)   + a JPEG
and at the end a record of length 0 whose index is the number of frames.
There is no sound in it. Whoever plays the speech owns the clock, and shows
the picture whose pts its own playback has reached: the face follows the
voice, never the other way about, and a face that is late or missing costs
the voice nothing.

One thing is drawn at a time: there is one card. New speech takes it from
old speech, which is what a listener cutting in looks like from here.

Every request needs the token (Authorization: Bearer), except from loopback
when no token is set.

Environment (avatar.env beside this file, or the process's own):
  AVATAR_BIND, AVATAR_PORT     where to listen                    (127.0.0.1, 9112)
  AVATAR_TOKEN                 what a caller must present
  AVATAR_RENDERER              robot | ditto | fake               (robot)
  AVATAR_DITTO_ROOT            a checkout of ditto-talkinghead with checkpoints
  AVATAR_DITTO_BACKEND         trt | pytorch                      (trt)
  AVATAR_PORTRAIT              the portrait (PNG/JPEG/WebP)
  AVATAR_SIZE                  longest side of what is drawn      (512)
  AVATAR_JPEG_QUALITY          1-95                               (80)
  AVATAR_CACHE                 where the loops are kept           (./cache)
  AVATAR_MAX_SECONDS           the longest speech it will draw    (120)
"""
import hashlib
import hmac
import io
import json
import os
import queue
import struct
import subprocess
import sys
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
FPS = 25
STATES = ("idle", "listening", "thinking", "approval", "error", "sleeping", "completed")
LOOP_SECONDS = {"idle": 8, "listening": 6, "thinking": 6, "approval": 4, "error": 2, "sleeping": 6, "completed": 2}
LOOP_VERSION = 6                       # bump to redraw the loops
FRAMES_TYPE = "application/x-douglas-frames"
MAX_WAV = 12_000_000                   # bytes: two minutes of 48 kHz mono is under this
HOUSE_KEEP_S = 150                     # a house turn nobody ended is forgotten after this


def load_env() -> None:
    """avatar.env beside this file: KEY=value lines. The process's own win."""
    path = os.path.join(HERE, "avatar.env")
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                os.environ.setdefault(k.strip(), v.strip().strip('"'))


load_env()
E = os.environ.get
BIND, PORT = E("AVATAR_BIND", "127.0.0.1"), int(E("AVATAR_PORT", "9112"))
TOKEN = E("AVATAR_TOKEN", "")
RENDERER = E("AVATAR_RENDERER", "robot")
PORTRAIT = (os.path.join(HERE, "assets", "douglas-canonical.jpeg") if RENDERER == "robot"
            else E("AVATAR_PORTRAIT", ""))
SIZE = max(128, min(1080, int(E("AVATAR_SIZE", "512"))))
QUALITY = max(1, min(95, int(E("AVATAR_JPEG_QUALITY", "80"))))
CACHE = E("AVATAR_CACHE", os.path.join(HERE, "cache"))
MAX_SECONDS = float(E("AVATAR_MAX_SECONDS", "120"))


def log(msg: str) -> None:
    print(f"douglas-avatar: {msg}", file=sys.stderr, flush=True)


# ── sound ────────────────────────────────────────────────────────────────

def pcm_of(wav: bytes):
    """A WAV as float32 mono at 16 kHz, and how long it is. ValueError if it
    is not 16-bit PCM, or longer than this will draw."""
    import numpy as np
    try:
        with wave.open(io.BytesIO(wav), "rb") as w:
            rate, width, ch, n = w.getframerate(), w.getsampwidth(), w.getnchannels(), w.getnframes()
            raw = w.readframes(n)
    except (wave.Error, EOFError) as e:
        raise ValueError(f"not a WAV ({e})") from None
    if width != 2 or ch not in (1, 2) or not 8000 <= rate <= 48000 or n == 0:
        raise ValueError("16-bit PCM, mono or stereo, 8-48 kHz, and not empty")
    secs = n / rate
    if secs > MAX_SECONDS:
        raise ValueError(f"{secs:.0f} s is longer than the {MAX_SECONDS:.0f} s this draws")
    pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if ch == 2:
        pcm = pcm.reshape(-1, 2).mean(1)
    if rate != 16000:
        pcm = resample(pcm, rate, 16000)
    return pcm, secs


def resample(pcm, src: int, dst: int):
    """Good enough for a feature extractor: linear, after a mean over the
    samples each new one replaces when going down."""
    import numpy as np
    n = int(round(len(pcm) * dst / src))
    if src > dst and src % dst == 0:
        k = src // dst
        return pcm[: len(pcm) // k * k].reshape(-1, k).mean(1).astype(np.float32)
    x = np.linspace(0, len(pcm) - 1, n)
    return np.interp(x, np.arange(len(pcm)), pcm).astype(np.float32)


# ── renderers ────────────────────────────────────────────────────────────

class Fake:
    """Draws nothing clever: the portrait, with a bar under it as tall as the
    sound is loud. For the tests, and for a machine with no graphics card."""
    name, backend = "fake", "cpu"

    def __init__(self, portrait: str, size: int):
        import numpy as np
        self.size = size
        self.delay = float(E("AVATAR_FAKE_DELAY", "0"))      # seconds a frame, to stand in for a card at work
        self.still = np.full((size, size, 3), 96, dtype=np.uint8)
        if portrait and os.path.isfile(portrait):
            try:
                import cv2
                img = cv2.imread(portrait)
                self.still = cv2.cvtColor(cv2.resize(img, (size, size)), cv2.COLOR_BGR2RGB)
            except Exception:                    # noqa: BLE001 - a grey square will do
                pass

    def frames(self, pcm, cancel: threading.Event, ctrl=None):
        import numpy as np
        n = int(np.ceil(len(pcm) / 16000 * FPS))
        for i in range(n):
            if cancel.is_set():
                return
            if self.delay:
                time.sleep(self.delay)
            part = pcm[i * 640:(i + 1) * 640]
            loud = float(np.sqrt(np.mean(part ** 2))) if len(part) else 0.0
            img = self.still.copy()
            h = int(min(1.0, loud * 6) * self.size * 0.2)
            if h:
                img[self.size - h:, self.size // 3: 2 * self.size // 3] = (30, 30, 30)
            yield img


class Robot:
    """Portrait-space, CPU-only animation; no recognition or human landmarks."""
    name, backend = "robot", "cpu"

    def __init__(self, portrait, size):
        import cv2
        img = cv2.imread(portrait)
        if img is None:
            raise RuntimeError("canonical robot portrait missing")
        h, w = img.shape[:2]
        # Even dimensions for the existing MP4 encoder.
        k = size / max(h, w)
        self.still = cv2.cvtColor(cv2.resize(img, (round(w*k/2)*2, round(h*k/2)*2)), cv2.COLOR_BGR2RGB)

    def open_jaw(self, img, amount):
        """Separate the metal plates along the photographed smile seam."""
        import cv2
        import numpy as np
        h, w = img.shape[:2]
        x0, x1, y0, y1 = int(.38*w), int(.63*w), int(.638*h), int(.786*h)
        patch = img[y0:y1, x0:x1]
        if not hasattr(self, "_jaw_map"):
            yy, xx = np.indices(patch.shape[:2], dtype=np.float32)
            u = np.clip(((xx[0]+x0)/w-.387)/.234, 0, 1)
            # Find the dark lip line near the traced arc, one column at a time.
            arc = (.659-.007*u+.033*4*u*(1-u))*h-y0
            grey = cv2.cvtColor(patch, cv2.COLOR_RGB2GRAY)
            seam = np.where(abs(yy-arc)<.009*h, grey.astype(np.float32), 256.).argmin(axis=0).astype(np.float32)
            seam = cv2.GaussianBlur(seam[None,:], (5,1), 1)
            self._jaw_map = xx, yy, seam, np.maximum(0., np.sin(np.pi*u))**.85
        xx, yy, seam, hinge = self._jaw_map
        gap = .041*h*amount*hinge
        distance = yy-seam
        # Preserve the lower rim and taper displacement into the fixed neck.
        lower = np.clip((yy.shape[0]-1-yy) / np.maximum(1,yy.shape[0]-1-seam-gap),0,1)
        source = np.where(distance<0, yy, np.where(distance<gap,seam,yy-gap*lower))
        patch[:] = cv2.remap(patch, xx, source.astype(np.float32), cv2.INTER_LINEAR)
        depth = np.clip(np.minimum(distance,gap-distance),0,1)[...,None]
        patch[:] = (patch*(1-.63*depth)).astype(np.uint8)

    @staticmethod
    def gesture(t, start, hold):
        """Ease in, hold the thought, then settle."""
        import math
        u = min(1.,max(0.,(t-start)/.55),max(0.,(start+hold+1.1-t)/.55))
        return .5-.5*math.cos(math.pi*u)

    def frames(self, pcm, cancel, ctrl=None):
        import cv2
        import numpy as np
        import math
        h, w = self.still.shape[:2]
        n = math.ceil(len(pcm) / 640)
        smooth = 0.
        for i in range(n):
            if cancel.is_set():
                return
            t = i / FPS
            state = (ctrl or {}).get(i, {}).get("robot_state", "speaking")
            part = pcm[i*640:(i+1)*640]
            loud = float(np.sqrt(np.mean(part**2))) if len(part) else 0.
            target = min(1., max(0., loud-.004)*8)**.75
            smooth = 0.30*smooth + 0.70*target
            img = self.still.copy()
            if smooth > .015:
                self.open_jaw(img, smooth)
            # Eyes lead, the neck follows, and both settle independently.
            sample_t = (ctrl or {}).get(i, {}).get("phase", t)
            t = sample_t
            def attention(at):
                if state == "thinking":
                    return self.gesture(at,.05,1.0)-.62*self.gesture(at,3.0,.6)
                if state == "idle":
                    return -.85*self.gesture(at,18.5,.65)+self.gesture(at,26.,1.35)
                return 0.
            gaze = attention(t)
            pose = attention(t-.22)
            if gaze:
                for cx in (.392,.605):
                    x0,x1 = int(w*(cx-.078)),int(w*(cx+.078))
                    y0,y1 = int(h*.424),int(h*.575)
                    eye = img[y0:y1,x0:x1]
                    yy,xx = np.indices(eye.shape[:2],dtype=np.float32)
                    radius = ((xx+x0-w*cx)/(.071*w))**2+((yy+y0-.5*h)/(.072*h))**2
                    glass = np.clip((1-radius)*2,0,1)
                    eye[:] = cv2.remap(eye,xx-w*.014*gaze*glass,yy+h*.011*abs(gaze)*glass,cv2.INTER_LINEAR)
            # Raise a brow without stretching the adjoining socket. The smile
            # corners use the same soft-edged metal displacement as the brow.
            def lift(cx, cy, rx, ry, distance):
                if abs(distance)*h < .08:
                    return
                x0,x1 = int(w*(cx-rx)),int(w*(cx+rx))
                y0,y1 = int(h*(cy-ry)),int(h*(cy+ry))
                patch = img[y0:y1,x0:x1]
                yy,xx = np.indices(patch.shape[:2],dtype=np.float32)
                radius = ((xx+x0-cx*w)/(rx*w))**2 + ((yy+y0-cy*h)/(ry*h))**2
                weight = np.maximum(0,1-radius)**2
                patch[:] = cv2.remap(patch,xx,yy+h*distance*weight,cv2.INTER_LINEAR)
            if state in ("thinking", "error"):
                lift(.603,.400,.105,.065,.011*gaze if state == "thinking" else .022*self.gesture(t,-.25,.55))
            if state == "completed":
                smile = self.gesture(t,-.12,.58)
                self.open_jaw(img, .34*smile)
                for corner in (.390,.618):
                    lift(corner,.658,.060,.055,.017*smile)
            # Mechanical shutter: feather inside the eye sockets instead
            # of warping the faceplate or exposing a rectangular ROI.
            blink = max(0., 1.-abs(t%5.7-3.1)/.11)
            if state == "sleeping":
                blink = .96
                img = cv2.convertScaleAbs(img, alpha=.62)
            def light(cx, cy, rx, ry, gain):
                x0,x1 = int(w*(cx-rx)),int(w*(cx+rx))
                y0,y1 = int(h*(cy-ry)),int(h*(cy+ry))
                roi = img[y0:y1,x0:x1]
                yy,xx = np.mgrid[:roi.shape[0],:roi.shape[1]].astype(np.float32)
                X = (xx - (roi.shape[1]-1)/2) / max(1,roi.shape[1]/2)
                Y = (yy - (roi.shape[0]-1)/2) / max(1,roi.shape[0]/2)
                mask = np.maximum(0, 1-X*X-Y*Y)**2
                img[y0:y1,x0:x1] = np.clip(roi*(1+gain*mask[...,None]),0,255).astype(np.uint8)
            for j,cx in enumerate((.392,.605)):
                if blink:
                    # Dark metal shutter covers only the round glass area,
                    # leaving the original iris visible through a narrow slit.
                    cy,rx,ry = .5,.066,.073
                    x0,x1 = int(w*(cx-rx)),int(w*(cx+rx))
                    y0,y1 = int(h*(cy-ry)),int(h*(cy+ry))
                    roi = img[y0:y1,x0:x1]
                    yy,xx = np.mgrid[:roi.shape[0],:roi.shape[1]].astype(np.float32)
                    X = (xx-(roi.shape[1]-1)/2)/max(1,roi.shape[1]/2)
                    Y = (yy-(roi.shape[0]-1)/2)/max(1,roi.shape[0]/2)
                    edge = np.clip((1-X*X-Y*Y)*5,0,1)
                    cover = np.clip((np.abs(Y)-(1-blink)*.96)*12,0,1)*edge
                    metal = (np.array([58.,54.,50.]) + 14*(1-np.abs(Y))[...,None])
                    if state == "sleeping":
                        metal *= .7
                    img[y0:y1,x0:x1] = (roi*(1-cover[...,None])+metal*cover[...,None]).astype(np.uint8)
                boost = .14 if state == "listening" else (.06*(1+math.sin(t*2.2+j*1.8)) if state == "thinking" else 0)
                if state == "approval":
                    boost = .035 + .055*(1+math.sin(t*2))
                if boost:
                    light(cx,.5,.071,.075,boost)
            # The teal forehead plate is already part of the canonical design.
            if state == "thinking":
                light(.49,.233,.060,.023,.04+.08*(1+math.sin(t*2.2+2)))
            elif state == "error":
                light(.49,.233,.06,.023,-.18*max(0,1-t))
            # An occasional almost imperceptible antenna sway. Taper to zero
            # around the base and the edges of the local portrait patch.
            if state in ("idle", "thinking"):
                sway = max(0.,1.-abs(t%8-4.2)/.65)*math.sin((t-4.2)*7)
                if state == "thinking":
                    sway = self.gesture(t,.35,.12)*math.sin(t*11)*1.45
                if sway:
                    for j,(left,right) in enumerate(((.27,.43),(.58,.72))):
                        x0,x1,y1 = int(w*left),int(w*right),int(h*.238)
                        roi=img[:y1,x0:x1]
                        yy,xx=np.mgrid[:y1,:roi.shape[1]].astype(np.float32)
                        taper=np.sin(np.pi*xx/max(1,roi.shape[1]-1))**2*(1-yy/max(1,y1-1))**2
                        xx += (1 if j else -1)*sway*w*.004*taper
                        img[:y1,x0:x1]=cv2.remap(roi,xx,yy,cv2.INTER_LINEAR)
            if state != "speaking":
                dy = math.sin(t*1.2)*h*.0015
                angle = math.sin(t*.75)*.25 + pose*3.4
                dy += abs(pose)*h*.004
                lean = .012*(.7+.3*math.cos(t*1.05)) if state == "listening" else 0.
                mat = cv2.getRotationMatrix2D((w/2,h*.78),angle,1+lean)
                mat[1,2] += dy
                if not hasattr(self, "_pose_map"):
                    yy,xx = np.indices((h,w),dtype=np.float32)
                    neck = np.clip((.883-yy/h)/.107,0,1)
                    self._pose_map = xx,yy,neck
                xx,yy,neck = self._pose_map
                inv = cv2.invertAffineTransform(mat).astype(np.float32)
                mx = xx + neck*((inv[0,0]-1)*xx+inv[0,1]*yy+inv[0,2])
                my = yy + neck*(inv[1,0]*xx+(inv[1,1]-1)*yy+inv[1,2])
                img = cv2.remap(img,mx,my,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
            yield img


class Ditto:
    """github.com/antgroup/ditto-talkinghead, in its online mode. The portrait
    is registered once; each utterance reuses it."""
    name = "ditto"

    def __init__(self, portrait: str, size: int):
        import numpy as np
        root = os.path.abspath(E("AVATAR_DITTO_ROOT", ""))
        if not os.path.isdir(os.path.join(root, "core")):
            raise RuntimeError("AVATAR_DITTO_ROOT is not a checkout of ditto-talkinghead")
        if not os.path.isfile(portrait):
            raise RuntimeError("AVATAR_PORTRAIT is not a file")
        self.backend = E("AVATAR_DITTO_BACKEND", "trt")
        ck = os.path.join(root, "checkpoints")
        if self.backend == "trt":
            data, cfg = os.path.join(ck, "ditto_trt_custom"), os.path.join(ck, "ditto_cfg", "v0.4_hubert_cfg_trt_online_local.pkl")
        else:
            data, cfg = os.path.join(ck, "ditto_pytorch"), os.path.join(ck, "ditto_cfg", "v0.4_hubert_cfg_pytorch.pkl")
        sys.path.insert(0, root)
        from stream_pipeline_online import StreamSDK
        self.np, self.portrait, self.size = np, portrait, size
        self.sdk = StreamSDK(cfg, data)
        self.steps = int(E("AVATAR_DITTO_STEPS", "6"))      # measured: 10 is just under real time here
        self._registered = None
        self._warm = None                        # features of the silence every turn starts from
        self._discard = os.path.join(CACHE, "discard.mp4")

    def _setup(self, n_frames: int, ctrl) -> "queue.Queue":
        sdk, np = self.sdk, self.np
        # Two things every turn would otherwise do again: register the
        # portrait (it does not change) and run the feature extractor over
        # 2.8 s of silence to warm its buffer (it is the same silence).
        real, real_w2f = sdk.avatar_registrar, sdk.wav2feat.wav2feat
        if self._registered is not None:
            sdk.avatar_registrar = lambda *a, **k: self._registered

        def warm(audio, *a, **k):
            if self._warm is None:
                self._warm = real_w2f(audio, *a, **k)
            return self._warm.copy()
        sdk.wav2feat.wav2feat = warm
        try:
            sdk.setup(self.portrait, self._discard, online_mode=True, overlap_v2=70,
                      sampling_timesteps=self.steps, max_size=self.size)
        finally:
            sdk.avatar_registrar, sdk.wav2feat.wav2feat = real, real_w2f
        self._registered = sdk.source_info
        try:
            sdk.writer.close()                   # Ditto's own video file: not wanted
        except Exception:                        # noqa: BLE001
            pass
        out: queue.Queue = queue.Queue(maxsize=FPS * 4)

        def take(img, fmt="rgb"):
            frame = img if fmt == "rgb" else img[..., ::-1]
            while not sdk.stop_event.is_set():
                try:
                    out.put(np.ascontiguousarray(frame), timeout=0.5)
                    return
                except queue.Full:
                    continue
        take.close = lambda: None
        sdk.writer = take
        sdk.setup_Nd(N_d=n_frames, ctrl_info=dict(ctrl or {}))
        return out

    def frames(self, pcm, cancel: threading.Event, ctrl=None):
        sdk, np = self.sdk, self.np
        n_frames = int(np.ceil(len(pcm) / 16000 * FPS))
        out = self._setup(n_frames, ctrl)
        chunk = (3, 5, 2)
        padded = np.concatenate([np.zeros((chunk[0] * 640,), dtype=np.float32), pcm], 0)
        split = int(sum(chunk) * 0.04 * 16000) + 80

        drawn = [0]                              # frames handed on so far
        lead = float(E("AVATAR_DITTO_LEAD", "1.0")) * FPS + 20

        def feed():
            try:
                for k, i in enumerate(range(0, len(padded), chunk[1] * 640)):
                    # The feature extractor shares the card with the drawing.
                    # Fed the whole WAV at once it takes the first frames'
                    # time (measured: first frame 570 ms; held to a second
                    # ahead of the drawing, 345 ms).
                    while (k * chunk[1] - drawn[0] > lead and not cancel.is_set()
                           and not sdk.stop_event.is_set()):
                        time.sleep(0.004)
                    if cancel.is_set() or sdk.stop_event.is_set():
                        break
                    part = padded[i:i + split]
                    if len(part) < split:
                        part = np.pad(part, (0, split - len(part)))
                    sdk.run_chunk(part, chunk)
                if cancel.is_set():
                    sdk.stop_event.set()
                sdk.close()
            except Exception as e:               # noqa: BLE001 - said once, and the stream ends
                log(f"ditto failed while drawing: {type(e).__name__}: {e}")
                sdk.stop_event.set()
            finally:
                out_done.set()

        out_done = threading.Event()
        feeder = threading.Thread(target=feed, daemon=True)
        feeder.start()
        sent = 0
        try:
            while sent < n_frames:
                if cancel.is_set():
                    sdk.stop_event.set()
                    return
                try:
                    frame = out.get(timeout=0.25)
                except queue.Empty:
                    if out_done.is_set() and out.empty():
                        return
                    continue
                sent += 1
                drawn[0] = sent
                yield frame
        finally:
            if sent < n_frames or cancel.is_set():
                sdk.stop_event.set()
            while feeder.is_alive():             # frames past the end of the speech: let them go
                try:
                    out.get(timeout=0.1)
                except queue.Empty:
                    pass
            feeder.join(timeout=10)


def make_renderer():
    if RENDERER == "robot":
        return Robot(PORTRAIT, SIZE)
    if RENDERER == "fake":
        return Fake(PORTRAIT, SIZE)
    if RENDERER == "ditto":
        return Ditto(PORTRAIT, SIZE)
    raise RuntimeError(f"AVATAR_RENDERER={RENDERER!r}: robot, ditto or fake")


# ── the stage: one thing drawn at a time ─────────────────────────────────

class Stage:
    def __init__(self):
        self.renderer = None
        self.error = ""
        self.ready = threading.Event()
        self._gpu = threading.Lock()
        self._now = None                         # (turn, cancel event) being drawn
        self._now_lock = threading.Lock()
        self.loops: dict[str, bytes] = {}
        self.portrait_jpeg = b""
        self.look = ""                           # which portrait this is: changes when the picture does
        self.house = None                        # the house turn: see House
        self.drawn = {"turns": 0, "frames": 0, "cancelled": 0, "failed": 0}

    def start(self) -> None:
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self) -> None:
        t0 = time.time()
        try:
            os.makedirs(CACHE, exist_ok=True)
            self.renderer = make_renderer()
            self.portrait_jpeg = self._still()
            # Screens keep the portrait and the loops for an hour. They are
            # told which look this is and ask by it, so a new portrait is
            # seen at once and not when the hour is up.
            self.look = self._loop_key() if PORTRAIT and os.path.isfile(PORTRAIT) else ""
            log(f"{self.renderer.name} ({self.renderer.backend}) ready in {time.time() - t0:.1f} s")
            self.ready.set()
            self._make_loops()
        except Exception as e:                   # noqa: BLE001 - said, and /health says it too
            self.error = f"{type(e).__name__}: {e}"[:300]
            log(f"could not start the renderer: {self.error}")

    def _still(self) -> bytes:
        import cv2
        img = cv2.imread(PORTRAIT) if PORTRAIT and os.path.isfile(PORTRAIT) else None
        if img is None:
            return b""
        h, w = img.shape[:2]
        k = SIZE / max(h, w)
        if k < 1:
            img = cv2.resize(img, (int(round(w * k)), int(round(h * k))), interpolation=cv2.INTER_AREA)
        return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()

    # -- drawing ------------------------------------------------------------

    def cancel(self, turn: str = "") -> bool:
        with self._now_lock:
            if self._now and (not turn or self._now[0] == turn):
                self._now[1].set()
                return True
        return False

    @staticmethod
    def reseed(seed: int) -> None:
        """The noise the movement is sampled from, begun from a known place.
        For the bench: two drawings of one speech are otherwise never the
        same, and there would be nothing to compare two systems by."""
        import numpy as np
        np.random.seed(seed)
        torch = sys.modules.get("torch")         # the PyTorch backend draws its noise there
        if torch is not None:
            torch.manual_seed(seed)

    def draw(self, pcm, turn: str, ctrl=None, seed=None):
        """Frames (RGB arrays) for this speech. Takes the card from whatever
        had it. Ends early, without complaint, if this turn is cancelled."""
        cancel = threading.Event()
        with self._now_lock:
            if self._now:
                self._now[1].set()               # new speech takes the card from old
            mine = self._now = (turn, cancel)
        got = self._gpu.acquire(timeout=15)
        if not got:
            raise RuntimeError("the card was not let go of")
        n = 0
        try:
            if cancel.is_set():
                return
            if seed is not None:                 # with the card in hand: nothing else is drawing
                self.reseed(seed)
            for frame in self.renderer.frames(pcm, cancel, ctrl):
                n += 1
                yield frame
        finally:
            self._gpu.release()
            with self._now_lock:
                if self._now is mine:
                    self._now = None
            self.drawn["turns"] += 1
            self.drawn["frames"] += n
            if cancel.is_set():
                self.drawn["cancelled"] += 1

    @staticmethod
    def jpeg(frame) -> bytes:
        import cv2
        return cv2.imencode(".jpg", frame[..., ::-1], [cv2.IMWRITE_JPEG_QUALITY, QUALITY])[1].tobytes()

    # -- loops: him not speaking --------------------------------------------

    def _loop_key(self) -> str:
        h = hashlib.sha256()
        with open(PORTRAIT, "rb") as f:
            h.update(f.read())
        h.update(f"{self.renderer.name}/{self.renderer.backend}/{SIZE}/{LOOP_VERSION}".encode())
        return h.hexdigest()[:16]

    def _make_loops(self) -> None:
        if not PORTRAIT or not os.path.isfile(PORTRAIT):
            return
        key = self._loop_key()
        for state in (STATES if self.renderer.name == "robot" else STATES[:3]):
            path = os.path.join(CACHE, f"loop-{state}-{key}.mp4")
            try:
                if not os.path.isfile(path):
                    t0 = time.time()
                    self._draw_loop(state, path)
                    log(f"drew the {state} loop in {time.time() - t0:.1f} s")
                with open(path, "rb") as f:
                    self.loops[state] = f.read()
            except Exception as e:               # noqa: BLE001 - the still portrait stands in
                log(f"no {state} loop: {type(e).__name__}: {e}")

    def _draw_loop(self, state: str, path: str) -> None:
        """Silence in, so the mouth stays shut; what moves is breath, eyes
        and a little of the head. The last half second is blended into the
        first, so that the end meets the beginning."""
        import numpy as np
        seconds = 34 if state == "idle" and self.renderer.name == "robot" else LOOP_SECONDS[state]
        n, k = seconds * FPS, FPS // 2
        pcm = np.zeros(((n + k) * 640,), dtype=np.float32)
        if self.renderer.name == "robot":
            # Background loops are independent of speech and streamed, not retained.
            ctrl = {i: {"robot_state": state} for i in range(n)}
            write_mp4(self.renderer.frames(pcm[:n*640], threading.Event(), ctrl), path)
            return
        frames = [f for f in self.draw(pcm, f"loop-{state}", loop_ctrl(state, n+k))]
        if len(frames) < n + k:
            raise RuntimeError(f"{len(frames)} of {n + k} frames")
        for i in range(k):
            a = i / k
            frames[i] = (frames[n + i].astype(np.float32) * (1 - a) + frames[i].astype(np.float32) * a).astype(np.uint8)
        write_mp4(frames[:n], path)

    def health(self) -> dict:
        out = {"ok": self.ready.is_set(), "renderer": getattr(self.renderer, "name", RENDERER),
               "backend": getattr(self.renderer, "backend", ""), "size": SIZE, "fps": FPS,
               "busy": self._now is not None, "loops": sorted(self.loops), "drawn": dict(self.drawn),
               "look": self.look}
        if self.error:
            out["error"] = self.error
        if RENDERER != "robot":
            out.update(card())
        return out


def loop_ctrl(state: str, n: int) -> dict:
    """Per-frame head movement for a loop, in degrees, small. Listening nods
    now and then; thinking looks a little away and comes back for the seam."""
    import math
    ctrl = {}
    for i in range(n):
        t = i / FPS
        if state == "listening":
            beat = (t % 3.0) / 0.9                # a nod in the first 0.9 s of every 3 s
            nod = math.sin(math.pi * beat) ** 2 * 2.2 if beat < 1 else 0.0
            ctrl[i] = {"delta_pitch": nod}
        elif state == "thinking":
            away = math.sin(math.pi * min(1.0, i / max(1, n - FPS // 2))) ** 2
            ctrl[i] = {"delta_yaw": -5.0 * away, "delta_pitch": -2.0 * away}
    return ctrl


def write_mp4(frames, path: str) -> None:
    import imageio
    tmp = path + ".part.mp4"
    with imageio.get_writer(tmp, fps=FPS, codec="libx264", pixelformat="yuv420p", macro_block_size=2,
                            ffmpeg_params=["-crf", "20", "-movflags", "+faststart", "-bf", "0"]) as w:
        for f in frames:
            w.append_data(f)
    os.replace(tmp, path)


_card = {"at": 0.0, "got": {}}


def card() -> dict:
    """The card's memory and load, asked of nvidia-smi at most every 2 s."""
    if time.time() - _card["at"] < 2:
        return _card["got"]
    got = {}
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=4)
        used, total, util = (float(x) for x in out.stdout.strip().split(","))
        got = {"card_mem_mib": used, "card_total_mib": total, "card_util_pct": util}
    except Exception:                            # noqa: BLE001 - no card, or no nvidia-smi
        pass
    _card.update(at=time.time(), got=got)
    return got


# ── the house turn: speech played somewhere else, mirrored without sound ──

class House:
    """One at a time. Drawn as soon as the speech arrives; a screen that
    asks is given the frames and told how long ago playback began, so it can
    show the one the room is hearing now."""

    def __init__(self, stage: Stage, turn: str, pcm, secs: float):
        self.turn, self.secs, self.made = turn, secs, time.monotonic()
        self.frames: list[bytes] = []
        self.total = None                        # set when drawing is over
        self.started = None                      # monotonic, when playback began
        self.ended = False
        self.more = threading.Condition()
        self.size = (0, 0)
        threading.Thread(target=self._draw, args=(stage, pcm), daemon=True).start()

    def _draw(self, stage: Stage, pcm) -> None:
        try:
            for frame in stage.draw(pcm, self.turn):
                data = Stage.jpeg(frame)
                with self.more:
                    if self.ended:
                        break
                    self.size = (frame.shape[1], frame.shape[0])
                    self.frames.append(data)
                    self.more.notify_all()
        except Exception as e:                   # noqa: BLE001
            log(f"house turn not drawn: {type(e).__name__}: {e}")
            stage.drawn["failed"] += 1
        finally:
            with self.more:
                self.total = len(self.frames)
                self.more.notify_all()

    def end(self) -> None:
        with self.more:
            self.ended = True
            self.frames = []                     # nothing of it is kept
            self.more.notify_all()

    def stale(self) -> bool:
        return self.ended or time.monotonic() - self.made > HOUSE_KEEP_S


# ── http ─────────────────────────────────────────────────────────────────

STAGE = Stage()


class Handler(BaseHTTPRequestHandler):
    server_version = "douglas-avatar"
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):                   # sizes and timings are logged where they happen
        pass

    def _ok(self) -> bool:
        if not TOKEN:
            return self.client_address[0] in ("127.0.0.1", "::1")
        scheme, _, value = (self.headers.get("Authorization") or "").partition(" ")
        return scheme.lower() == "bearer" and hmac.compare_digest(value.strip().encode(), TOKEN.encode())

    def _json(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _bytes(self, data: bytes, ctype: str, cache: str = "no-store") -> None:
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(data)

    def _wav(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n <= 0 or n > MAX_WAV:
            self.close_connection = True
            return None
        raw = self.rfile.read(n)
        return raw if len(raw) == n else None

    def _turn(self) -> str:
        t = self.headers.get("X-Turn") or ""
        return t if t and len(t) <= 80 and all(c.isalnum() or c in "-_." for c in t) else ""

    def _stream_head(self, meta: dict) -> None:
        self.send_response(200)
        self.send_header("Content-Type", FRAMES_TYPE)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        self.connection.settimeout(15)           # a screen that has stopped taking it is let go of
        self.wfile.write(json.dumps(meta).encode() + b"\n")
        self.wfile.flush()

    def _record(self, index: int, data: bytes) -> None:
        self.wfile.write(struct.pack(">III", index, index * 1000 // FPS, len(data)) + data)
        self.wfile.flush()

    def do_GET(self):                            # noqa: N802
        url = urlparse(self.path)
        if not self._ok():
            return self._json(403, {"error": "forbidden"})
        if url.path == "/health":
            return self._json(200, STAGE.health())
        if url.path == "/portrait":
            if not STAGE.portrait_jpeg:
                return self._json(404, {"ok": False})
            return self._bytes(STAGE.portrait_jpeg, "image/jpeg", "private, max-age=3600")
        if url.path == "/loop":
            state = (parse_qs(url.query).get("state") or [""])[0]
            data = STAGE.loops.get(state)
            if not data:
                return self._json(404, {"ok": False, "message": "no such loop yet"})
            return self._bytes(data, "video/mp4", "private, max-age=3600")
        if url.path == "/house/watch":
            return self._watch()
        return self._json(404, {"error": "not found"})

    def do_POST(self):                           # noqa: N802
        url = urlparse(self.path)
        if not self._ok():
            self.close_connection = True
            return self._json(403, {"error": "forbidden"})
        if url.path == "/cancel":
            return self._json(200, {"ok": True, "cancelled": STAGE.cancel(self._turn())})
        if url.path in ("/house/started", "/house/ended"):
            h, turn = STAGE.house, self._turn()
            if h and h.turn == turn:
                if url.path.endswith("started"):
                    with h.more:
                        h.started = time.monotonic()
                        h.more.notify_all()
                else:
                    h.end()
                    STAGE.cancel(turn)
                return self._json(200, {"ok": True})
            return self._json(200, {"ok": False})
        if url.path not in ("/render", "/house"):
            return self._json(404, {"error": "not found"})
        if not STAGE.ready.is_set():
            self.close_connection = True
            return self._json(503, {"ok": False, "message": STAGE.error or "the renderer is still starting"})
        wav = self._wav()
        if wav is None:
            return self._json(400, {"ok": False, "message": "a WAV, whole, and not too large"})
        try:
            pcm, secs = pcm_of(wav)
        except ValueError as e:
            return self._json(400, {"ok": False, "message": str(e)})
        del wav
        turn = self._turn() or f"t{time.monotonic_ns()}"
        if url.path == "/house":
            old = STAGE.house
            if old:
                old.end()
            STAGE.house = House(STAGE, turn, pcm, secs)
            return self._json(200, {"ok": True, "turn": turn})
        seed = (self.headers.get("X-Seed") or "").strip()
        if seed and not (seed.isascii() and seed.isdigit() and len(seed) <= 10 and int(seed) < 2 ** 32):
            return self._json(400, {"ok": False, "message": "X-Seed is a whole number from 0 to 4294967295"})
        return self._render(pcm, secs, turn, int(seed) if seed else None)

    def _render(self, pcm, secs: float, turn: str, seed=None) -> None:
        t0, n, first = time.monotonic(), 0, None
        gen = STAGE.draw(pcm, turn, seed=seed)
        try:
            self._stream_head({"v": 1, "fps": FPS, "turn": turn, "seconds": round(secs, 2)})
            for frame in gen:
                if first is None:
                    first = time.monotonic() - t0
                self._record(n, STAGE.jpeg(frame))
                n += 1
            self._record(n, b"")
        except (OSError, RuntimeError) as e:     # the caller went away: stop drawing for it
            STAGE.cancel(turn)
            if not isinstance(e, OSError):
                STAGE.drawn["failed"] += 1
                log(f"render failed: {e}")
        finally:
            gen.close()
            took = time.monotonic() - t0
            log(f"drew {n} frames for {secs:.1f} s of speech in {took:.1f} s"
                + (f", first after {first * 1000:.0f} ms" if first is not None else ", none sent"))

    def _watch(self) -> None:
        """The house turn, from wherever it has got to. Ends when the turn
        does. 204 when there is none: the screen keeps its own picture."""
        h = STAGE.house
        if not h or h.stale():
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        try:
            self._stream_head({"v": 1, "fps": FPS, "turn": h.turn, "seconds": round(h.secs, 2), "house": True, "playback_end": True})
            sent = 0
            told = False
            last_clock = 0.
            while True:
                with h.more:
                    while (sent >= len(h.frames) and h.total is None and not h.ended
                           and (told or h.started is None)):
                        h.more.wait(timeout=0.2)
                        if h.stale():
                            break
                    batch = h.frames[sent:sent + 8]
                    finished = h.total is not None and sent >= h.total
                    # A fast renderer can finish before the speaker starts.
                    # Keep the viewer's clock channel alive for the start event.
                    if finished and h.started is None and not h.ended and time.monotonic()-h.made < 8:
                        h.more.wait(timeout=.1)
                        continue
                    started = h.started
                    now = time.monotonic()
                    over = h.ended or h.stale() or (finished and
                            (started is None or now >= started + h.secs))
                    if finished and not over and now-last_clock < 1:
                        h.more.wait(timeout=min(.15, max(.01, started+h.secs-now)))
                        continue
                if started is not None and (not told or (finished and now-last_clock >= 1)) and not h.ended:
                    # how long ago the room began to hear it, by this machine's clock
                    age = int((time.monotonic() - started) * 1000)
                    self.wfile.write(struct.pack(">III", 0xFFFFFFFF, age, 0))
                    self.wfile.flush()
                    told = True
                    last_clock = now
                for data in batch:
                    self._record(sent, data)
                    sent += 1
                if over and not batch:
                    break
            self._record(sent, b"")
        except OSError:
            pass


def main() -> None:
    if BIND not in ("127.0.0.1", "::1", "localhost") and not TOKEN:
        sys.exit("douglas-avatar: AVATAR_TOKEN is needed to listen anywhere but loopback")
    STAGE.start()
    srv = ThreadingHTTPServer((BIND, PORT), Handler)
    srv.daemon_threads = True
    log(f"listening on {BIND}:{PORT}, renderer {RENDERER}, {SIZE}px")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
