# Douglas's face

His portrait, moved by the sound of his own voice. Optional, off by default,
and nothing of Douglas's depends on it: with the workstation off, gaming or
not set up, every screen is exactly what it was and the voice goes on.

It is not a second Douglas. There is no language model, speech recognition,
voice, memory, tool or approval in here, and no cloud. The renderer is handed
sound that has already been synthesized and hands back silent pictures.

| Piece | Where it runs | What it does |
|---|---|---|
| `avatar/douglas-avatar.py` | the workstation with the RTX 5060 Ti | draws the portrait saying a WAV; keeps loops of him idle, listening, thinking |
| `pi/deck-api` `/api/avatar/*` | node1 (Doug Prime) | passes it on, behind the deck's own token; off until `AVATAR_URL` is set |
| `pi/deck-ui/js/avatar.js` | the browser | shows the frame the audio has reached; the voice owns the clock |
| phone page `/m` | the phone | a switch, **SHOW HIS FACE**, off by default |
| Flight Deck (`js/deckface.js`) | Doug Prime's panel | a silent mirror: off / for a turn / always |
| `douglas-voice.py` `Face` | Douglas (GEEKOM) | tells the workstation what the house is hearing; off until `AVATAR_URL` is set |
| `pi/deck-ui/avatar-test.html` | any browser | the fixture test: a WAV, one media element, no Douglas |

## What was chosen, and why

**Ditto** (antgroup/ditto-talkinghead, online mode) with **TensorRT** engines,
six diffusion steps, 512 px. **SoulX-FlashHead Lite** was the challenger and
is not used. Both were run on this card with the same portrait and the same
WAVs in Douglas's own voice (Kokoro `bm_lewis`, the model files and checksums
`douglas/provision.sh` pins).

| | Ditto, TensorRT | FlashHead Lite |
|---|---|---|
| Frames a second, sustained | 26.6 (6 steps) · 25.4 (8) · 24.4 (10) | 28.7 |
| Speech to first picture | 0.26–0.35 s | 0.84 s (a chunk of 24 frames has to finish) |
| Card memory above the desktop's own | about 2.7 GB | about 6.2 GB |
| Starts in | 4.5 s | 7 s, then 12 s to register the portrait |
| The face stays the portrait's | yes: detail and shape hold to the end of a clip | no: by 6 s the skin has softened, and by 12 s the eyes and lighting have changed |
| Cutting in | stops within a frame or two | in steps of a chunk (about 0.84 s) |
| Output | the portrait's own framing, up to 720 px | 512 px |

The identity result is from looking at stills (`bench/results/sheet-identity.jpg`:
the portrait, then Ditto at 6 s and 12.4 s, then FlashHead at 6 s and 12.4 s),
not from a face-recognition score. A pixel-similarity score was tried and
dropped: it measured head pose, not identity.

FlashHead ran without `torch.compile` (no C compiler on this Windows box);
upstream's figures are with it, on Linux. It was fast enough anyway. It lost
on the face changing, on memory and on the chunk delay.

## Measured on this workstation

RTX 5060 Ti 16 GB as an eGPU (PCIe Gen 4 x4), Ryzen 7 8845HS, native Windows 11,
driver 621.40, PyTorch 2.7.1+cu128, TensorRT 11.5.0.63. The same card was also
drawing the Windows desktop (about 2.1 GB and a few percent of it) throughout.
Run of 30 November 2026. Raw numbers: `bench/results/*.json`. The contact
sheets and two sample clips named below are in the same folder on this
workstation and are not committed: they are pictures of the portrait.

### The renderer by itself (`bench/ditto_bench.py`, from "the WAV is ready")

| Configuration | fps | first frame | pre-roll for no stall (p50 / p95) |
|---|---|---|---|
| PyTorch, float32, 720 px, 10 steps | 9.7 | 1.66 s | not real time |
| TensorRT, all float32, 720 px, 10 steps | 11.8 | 0.64 s | not real time |
| TensorRT, warp + decoder in half precision, 720 px, 10 steps | 25.5–27.9 | 0.57 s | 0.95 s / 1.06 s |
| the same, audio fed a second ahead of the drawing | 26.6 | 0.36 s | 0.40 s / 0.42 s |
| the same at 512 px | 27.0 | 0.34 s | 0.35 s / 0.37 s |
| the same at 512 px, 5 steps | 29.6 | 0.26 s | 0.26 s / 0.26 s |

Each engine alone, a frame: decoder 46.5 ms in float32 and 15.6 ms in half
precision; warp network 28.0 and 10.8 ms; the motion network 7.1 ms a step;
the audio features 10.8 ms for five frames. Half precision changed the
decoder's output by 0.0007 on a 0–1 scale on average. Builder optimisation
level 5 and a fully half-precision warp network were tried and gave nothing
more. The motion network would not convert to half precision; it stays
float32, as upstream has it.

Two things mattered more than expected. TensorRT 11 has no FP16 flag, so
"TensorRT" alone is float32 and half the speed needed: the ONNX has to be
converted. And handing the feature extractor the whole WAV at once takes the
card away from the first frames: holding it a second ahead of the drawing
cut the first frame from 570 ms to 345 ms.

### Through the service (`bench/service_bench.py`: HTTP, JPEG and all)

Final settings: 512 px, 6 steps, JPEG quality 80.

| Measured at the service's HTTP boundary, on this machine | p50 | p95 | worst |
|---|---|---|---|
| Request to first picture, 32 turns of 4–13 s | 304 ms | 331 ms | 621 ms (the first turn after starting) |
| Pre-roll a player needs for no stall, same turns | 306 ms | 343 ms | 627 ms |
| Frames a second, same turns | 27.0 | | 26.4 at the slowest |
| A 50 s reply, 3 runs: first picture / pre-roll / fps | 322 ms / 325 ms / 26.1 | 331 ms / 344 ms | |
| Cutting in: asked to stop, to the stream ending (12 turns) | 144 ms | 256 ms | 258 ms |
| Turns that failed | 0 of 47 | | |

Against what the spec asked of the workstation: onset 343 ms p95 against 500;
26.1 fps sustained against 25; about 2.8 GB of the card against 12 (4.95 GB
in use in all, of which the desktop had 2.1–2.2). Cancellation at 256 ms p95
is just over the 250 asked for. The final settings draw 512 px, not 720:
720 px was measured only at ten steps (26.6 fps, 0.40 s) in the harness.
These are the renderer's side of the budgets. What a browser adds on a phone
or the Pi is not in them.


Six steps rather than ten: ten is just under real time on this card through
the service (24.4 fps: a 50 s reply falls a second or two behind), six keeps
ahead (a 50 s reply drawn in 48.4–49.3 s). The lips at the same frames are
the same shapes either way (`bench/results/sheet-lips-steps.jpg`: 10 steps
above, 6 below). `AVATAR_DITTO_STEPS` changes it.

Frames are about 19.8 KB each: roughly 0.5 MB a second while he speaks. The
three loops are 210–270 KB each and are fetched once.

Peak power during a run was about 160 W and the card reached 70 °C.

### Not measured, and why

- **Anything on Doug Prime's Pi 4B**: decode rate, CPU, memory, how the
  panel looks at 2560×720. Not reachable from here. The Flight Deck layer
  has been syntax-checked and its logic unit-tested; it has not been seen on
  the panel.
- **Anything on Douglas (GEEKOM)**: added memory and CPU, and whether his
  reply latency or tokens a second move with the face on. The change there
  is one queue and one thread that posts a WAV; it has not been measured.
- **Lip sync in a browser, in milliseconds.** The page was driven end to end
  here (frames arrive, one audio element plays, the face is drawn, stop and
  fallback work), but in a browser pane that was not on screen, where
  animation runs at 2–3 frames a second. Timing from it would be noise.
  `avatar-test.html` shows pre-roll and lag live: open it on the phone and on
  the panel.
- **How it looks and sounds to a person.** Nobody has watched a clip with the
  sound on. Stills show the mouth closed in silence and on /b/, /m/, /p/.
  The ten-utterance judgement in the spec is still to do.
- **iOS Safari, a real phone, two clients at once, a 30-minute soak**, and
  the native app in `phone/` (it needs a Mac to build, and is unchanged).
- **A real house turn.** The house mirror was run against the real renderer
  with a stand-in for the voice pipeline: with 350 ms between the speech
  being handed over and playback starting, the first picture was in hand
  224 ms after playback began and the rest were in step. That is on one
  machine; over the LAN to a Pi it will be later, and it is best effort by
  design: the speaker never says "now".
- **Linux.** Everything here ran on Windows. The spec prefers Linux for the
  render service; nothing in the service is Windows-only, but it has not run
  there, and upstream's Linux-only pieces were patched out rather than used.

## Setting it up

Nothing below is done by a script, and nothing is switched on by default.

### The workstation

About 26 GB in all, kept outside the repository (here `C:\DougAvatar`).

1. Python 3.10 environment; `pip install -r avatar/requirements-ditto.lock.txt`
   (PyTorch from `https://download.pytorch.org/whl/cu128`, TensorRT from
   `https://pypi.nvidia.com`).
2. `git clone https://github.com/antgroup/ditto-talkinghead` (commit `c3e47ee`)
   and its checkpoints from Hugging Face `digital-avatar/ditto-talkinghead`
   (revision `e4a2f60328ee`; only `ditto_cfg`, `ditto_onnx`, `ditto_pytorch`
   are needed).
3. Three small changes to that checkout, all for Windows and a current
   toolchain (they are comments in the files they touch):
   - `core/utils/blend/__init__.py`: the Cython blend replaced with the same
     blend in numpy (no C compiler here);
   - `core/utils/tensorrt_utils.py`: `cuda-python` 13 moved its bindings, and
     `nvrtc` is made optional. Windows' Application Control policy refuses
     to load that one DLL; it is only used to name an error. The policy was
     left as it is.
4. `python avatar/bench/ditto_build_trt.py --ditto <checkout> --fp16 decoder warp_network`
   builds the twelve engines for this card (about five minutes) and writes
   the config that names them.
5. `avatar/avatar.env` (not in git):
   ```
   AVATAR_BIND=0.0.0.0
   AVATAR_PORT=9112
   AVATAR_TOKEN=<a long random string, this service's own>
   AVATAR_DITTO_ROOT=C:/DougAvatar/ditto-talkinghead
   AVATAR_PORTRAIT=C:/DougAvatar/fixtures/douglas-portrait.png
   AVATAR_CACHE=C:/DougAvatar/cache
   ```
6. `python avatar/douglas-avatar.py` (or `avatar/run-avatar.ps1`). It needs
   `ffmpeg` on the PATH once, to write the three loops. It refuses to listen
   anywhere but loopback without a token. The Windows firewall has to let
   node1 and Douglas reach port 9112, and nobody else.

Stopping it is the off switch for the whole feature. It holds about 2.7 GB of
the card while it runs, whether or not anybody is talking: stop it before a
flight.

It does not start by itself. `avatar/start-at-login.ps1` changes that, where
that is wanted: it puts one file, `douglas-face.cmd`, in the Startup folder of
whoever runs it, which opens `run-avatar.ps1` minimised at each login (no
service, no scheduled task, no administrator). Its window is still the off
switch, and `-Remove` takes the file away again. It then holds its share of
the card from every login, so the window is closed before a flight. Windows
does not run a `.ps1` unasked: both scripts are started as
`powershell -ExecutionPolicy Bypass -File avatar\<script>.ps1`, which lifts
that for the one run.

### node1

`/etc/flightsim/boot.env`: `AVATAR_URL=http://<workstation>:9112` and
`AVATAR_TOKEN=<the same string>`, then restart deck-api. The phone page then
offers **SHOW HIS FACE**, and the DOUGLAS surface a **FACE · OFF** button
(off → auto → always).

In auto the face comes up for a turn the house is part of: one spoken to
him, or asked at the panel, on the phone or in a chat window. A turn typed
on the chat page, in a code editor or through ChatGPT is somebody working
at a keyboard somewhere else, and the panel is left as it was while he
thinks about it; kept up always, the face stays relaxed through it. Which
lines the face is for is `DECK_FACE_LINES` in the same file, the lines'
names with spaces between (as installed: `voice deck phone chat`; the
others are `webui`, `editor`, `chatgpt` and `ops`). The pipeline says which
line the turn in hand came in on, deck-api says only whether a face keeps
out of it, and the faces on the phone page and in the app follow the same
word. What he says aloud in the house is still mouthed on the panel
whichever line it began on, and a pipeline too old to name the line is
followed as before.

### Douglas (only for the Flight Deck to mirror what the house hears)

The same two lines in the voice pipeline's environment. Without them
`douglas-voice` tells nobody anything. `douglas-agent` gains one small route,
`/voice`, that the face's state is read from.

They are also how Douglas knows that he has a face. With them, it is in the
list of what he can do and in his instructions (what it is, that he has never
seen it, that the picture and the switches are the owner's), and a reading of
himself says whether the workstation is drawing it at that moment. Without
them the list says his face is not set up, which is all this program can say:
node1 can be given a face without Douglas being told.

### Rolling back

Stop `douglas-avatar`; or remove `AVATAR_URL` from either env file; or leave
both and keep the two switches off. Any one is enough.

## How it behaves

- **The voice owns the clock.** The phone plays his reply through the same
  media element as before (no Web Audio graph was added, so the iOS
  loudspeaker routing is untouched) and the face shows the frame that
  element's `currentTime` has reached. The phone starts audio as soon as
  its WAV is ready, before requesting frames. If the face is more than 250 ms
  behind it, the silent idle layer stands in until the pictures catch up.
  The fixture page still measures the old bounded pre-roll separately for
  renderer benchmarking.
- **Cutting in** stops the audio as before, hides the mouth in the same
  call, aborts the stream and tells the workstation, which stops drawing.
  New speech takes the card from old speech.
- **States**: this screen recording → listening; this screen playing →
  speaking; waiting for his reply, or the server thinking → thinking;
  otherwise idle. A typed turn answered in writing never moves the mouth.
  The three non-speaking states are loops drawn from silence, so the mouth
  is shut; listening nods a little, thinking looks slightly away.
- **Flight Deck**: a layer under the top strip, over whichever surface is
  up. A change of his waiting for a yes and a critical notice have the
  screen first. A touch puts the face away for that turn. It makes no sound
  and changes nothing about where sound goes.
- **Reduced motion** (the browser's setting, or `deck-avatar-still=1` in the
  panel's storage) shows the still portrait and nothing else.
- **What is kept**: nothing. Sound is held while it is drawn; a house turn's
  frames are dropped when it ends; the journal has sizes and timings.

## Diagnosing slow answers

The RTX benchmark starts **after** a WAV exists. It does not measure
conversation admission, speech recognition, model inference, retrieval, or
TTS. A 45-second answer cannot be attributed to 304 ms of renderer first-frame
latency from those numbers alone.

Douglas's voice journal now records numeric `latency` stages (no speech or
prompt content): STT, conversation-floor wait when nontrivial, individual
model HTTP calls (token counts and server timings when supplied), exchange,
TTS, WAV ready for phone collection, and house speaker probe. The mobile
browser console logs `Douglas latency` with the time from submitting the
recording until WAV receipt and until the media element reports playing.
The exchange time includes floor wait, model calls and other routing work;
do not add these nested durations together. WAV-ready time includes STT,
exchange and TTS.

To compare real devices, run the same short spoken question five times per
condition (face on/off, evaluations idle/running), alternating face modes.
Record the time from releasing the microphone to first audible syllable
and to first visible talking frame separately. Compare the stages in
`journalctl -u douglas-voice` on Douglas, browser console on the phone, and
the renderer journal on the RTX workstation. On node1 the deck-api logs
include bytes forwarded and total render duration. Use the renderer's
existing `bench/service_bench.py` only as a renderer-only comparison.
No production latency claim should be based on the fixture or text-only
connector alone.

## Where this differs from the spec

- **Frames over HTTP, not WebRTC.** Timestamped JPEGs on a canvas, matched
  to the audio clock, are exactly in step by construction and needed no
  signalling. At 0.5 MB a second it is fine on a LAN or Tailscale; WebRTC
  would be the thing to revisit if the Pi cannot decode 25 JPEGs a second.
- **The lightweight 3D head is not built.** The portrait made it
  unnecessary for now; the browser side (`avatar.js`) does not care what
  drew the frames.
- **Audio2Face, MuseTalk** were not evaluated.
- **The Flight Deck defaults to off**, not automatic, until it has been seen
  on the panel.

## Rights

- The portrait is the owner's. It is not in the repository; the copy used
  here was taken from a 104 KB WebP. The original would be sharper.
- Ditto's code is Apache-2.0. Its model card on Hugging Face states no
  licence for the weights. It uses InsightFace detection and landmark models
  (`det_10g`, `2d106det`), which InsightFace licenses for non-commercial
  research use.
- SoulX-FlashHead's code is Apache-2.0; its weights are marked "other". It
  is not used.
- TensorRT is under NVIDIA's own licence.

## Tests

```
python3 avatar/test_douglas_avatar.py     # the service with a stand-in renderer; skips without numpy and OpenCV
python3 pi/deck-api/test_avatar.py        # the routes, with a stand-in workstation
bash tests/test_deck_ui.sh                # the frame stream, which frame, what the face does, the Flight Deck's rules
python3 douglas/test_douglas_voice.py     # the house is told, never waited for; an overtaken reply keeps no sound
```
