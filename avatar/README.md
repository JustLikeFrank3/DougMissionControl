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

### Windows service benchmarks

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

### Linux service benchmarks

The same RTX 5060 Ti ran Ditto under Linux with the installed systemd unit. These measurements cover the HTTP service boundary. Phone playback, panel lip sync and the integrated secretary workload have separate acceptance tests.

| Workload | Linux | Windows, 30 November | Raw runs |
|---|---|---|---|
| Short replies, median first frame / fps | 149 ms / 34.9 (30 turns) | 304 ms / 27.0 (32 turns) | [Linux](bench/results/final-30turn.linux.json) · [Windows](bench/results/final-30turn.json) |
| 50-second reply, median first frame / fps | 167 ms / 34.6 (3 turns) | 322 ms / 26.1 (3 turns) | [Linux](bench/results/final-long.linux.json) · [Windows](bench/results/final-long.json) |
| Interruption, median / p95 / worst | 240 / 248 / 250 ms (12 turns) | 144 / 256 / 258 ms (12 turns) | [Linux](bench/results/final-cancel.linux.json) · [Windows](bench/results/final-cancel.json) |

All 45 Linux turns and 47 Windows turns succeeded. The Linux short-turn JPEG median was 23.3 KiB and the interruption median was 23.4 KiB. Both corresponding Windows medians were 19.8 KiB. The cause is unknown. The operator also reports that repeating one seeded Linux render produced 105 identical frames out of 105.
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
- **Windows visual parity.** Repeat the real seeded render on Windows under the current policy, then compare it with Linux on the same WAV and portrait.

## Setting it up

The Linux installer runs the face as a systemd service. Enable it for the approved workstation boot order after checking GPU ownership. Windows animation stays off pending a policy-compatible renderer.

### Windows Application Control

On 3 December 2026, Code Integrity event 3077 recorded a block on `cuda\bindings\_internal\driver.cp310-win_amd64.pyd` under policy `{0283ac0f-fff1-49ae-ada1-8a933130cad6}`. The earlier optional `nvrtc` import was a separate failure. Historical Windows timings above predate this driver-binding block.

The available paths to evaluate are:

1. Keep Windows animation off and use voice with the static portrait. This is the approved fallback.
2. Test Ditto’s existing `AVATAR_DITTO_BACKEND=pytorch` CUDA path under the active policy. Verify a real frame, timings and interruption before enabling it.
3. Evaluate a vendor-signed compatible build of the required bindings if one becomes available. Validate it under the same policy and rerun the service benchmarks.
4. Run animation on the Linux boot of this workstation. Clients can discover either boot. Windows visual parity remains open while the Windows renderer is unavailable.
### The workstation

About 26 GB in all, kept outside the repository (here `C:\DougAvatar`).

1. Python 3.10 environment; `pip install -r avatar/requirements-ditto.lock.txt`
   (PyTorch from `https://download.pytorch.org/whl/cu128`, TensorRT from
   `https://pypi.nvidia.com`).
2. `git clone https://github.com/antgroup/ditto-talkinghead` (commit `c3e47ee`)
   and its checkpoints from Hugging Face `digital-avatar/ditto-talkinghead`
   (revision `e4a2f60328ee`; only `ditto_cfg`, `ditto_onnx`, `ditto_pytorch`
   are needed).
3. Three small changes to that checkout, in two files, all for Windows and
   a current toolchain (they are comments in the files they touch):
   - `core/utils/blend/__init__.py`: the Cython blend replaced with the same
     blend in numpy (no C compiler here);
   - `core/utils/tensorrt_utils.py`: `cuda-python` 13 moved its bindings, and
     `nvrtc` is optional because Ditto only uses it to name an error. See the Windows Application Control finding above for the later driver-binding block.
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

### Under Linux

Ditto ran on `linuxmachine` under Ubuntu 26.04, kernel 7.0, NVIDIA driver 595.99.02 and Secure Boot. The system Python was 3.14. The installer fetched its pinned Python 3.10, installed the Linux packages, downloaded the checkpoints and built the twelve local TensorRT engines in about 90 seconds, according to the workstation operator. The service rendered with CUDA inside its systemd unit. [Linux service benchmarks](#linux-service-benchmarks)

**The changes to Ditto come from Windows.** They were made there by hand
(step 3 above) and were on that disk and nowhere else. They have been
written out with `avatar/export-ditto-patch.ps1` and are in `patches/`, so
that Linux applies those and no others. Should Ditto be changed again
under Windows, the export is run again there and its two files committed
again:

```
powershell -ExecutionPolicy Bypass -File avatar\export-ditto-patch.ps1
```

**On the workstation, in Linux**, from a checkout, with NVIDIA's driver
installed (`nvidia-smi` answers; the script
installs none):

```
sudo AVATAR_TOKEN=<AVATAR_TOKEN from Windows' avatar.env> \
     AVATAR_PORTRAIT_FROM=/path/to/douglas-portrait.png ./avatar/setup-linux.sh
```

About 26 GB and some time, most of both once: run again, it does only what
is missing. What it does, in this order, and what it leaves:

1. **The card.** `nvidia-smi` is asked. If it does not answer, that is
   said, and nothing that needs the card is begun.
2. **A user of its own**, `douglas-avatar` (in `video` and `render` where
   the system has those groups). The code goes in `/opt/douglas-avatar`
   (`douglas-avatar.py`, `bench/`), which is root's; `/var/lib/douglas-avatar`
   is the service's own and the only place it can write.
3. **The token**, in `/etc/dualboot/avatar.token`. node1 and Douglas each
   hold one token for his face, so the two systems want the same one:
   `AVATAR_TOKEN=` in front of the command gives this system the one
   Windows has. Given none, it keeps the one it made before, or makes one,
   prints it once and says where else it then has to go.
4. **Python 3.10**, which is what Windows runs it with: `AVATAR_PYTHON=` if
   that is given, else the system's `python3.10` where there is one, else a
   build of it (python-build-standalone's `cpython-3.10.20+20260718`)
   fetched from its release on github.com and unpacked into
   `/opt/douglas-avatar/python` only if its sha256 is the one the script
   carries. No package source is added to the system. Python 3.10 passed
   the end of its life in October 2026. It is kept because it is what
   Windows runs and the two are meant to be the same; moving both to a
   newer one is a later change, made to both.
5. **Packages.** The installer uses the [Linux lock](requirements-ditto-linux.lock.txt) in `/opt/douglas-avatar/venv`. Shared packages have the same pins as the [Windows lock](requirements-ditto.lock.txt). Linux omits `pyreadline3` and `colorama` and adds the NVIDIA runtime wheels and Triton. The installer checks that PyTorch sees the GPU and that TensorRT imports.
6. **Ditto**, cloned into `/opt/douglas-avatar/ditto-talkinghead` and put
   at the commit `patches/ditto-upstream.txt` names (`c3e47ee` if there is
   no such file). Then the changes: where nothing differs from that commit,
   the patch is applied; where what differs is exactly the patch (by git's
   own measure of a change, `git patch-id`, which is blind to line
   endings), it is left; anything else is somebody's own change, and the
   checkout is left as it is and nothing is built on it.
7. **Its checkpoints**, from Hugging Face `digital-avatar/ditto-talkinghead`
   at revision `e4a2f60328ee`, the three folders Windows uses, fetched as
   the service's user. The tool that fetches them (`huggingface_hub`) goes
   in `/opt/douglas-avatar/fetch` and not in the environment the face runs
   in, which stays what the list says.
8. **The engines**, built there with `bench/ditto_build_trt.py --fp16
   decoder warp_network`, as the service's user. None is copied from
   Windows. What they were built with (the TensorRT and the card) is
   written beside them; when that is no longer what is there (a new
   TensorRT, another card), the script says so and builds nothing unasked:
   `sudo AVATAR_REBUILD=1 ./avatar/setup-linux.sh` builds them again.
9. **The portrait**, copied from `AVATAR_PORTRAIT_FROM` (a PNG, a JPEG or a
   WebP) to `/var/lib/douglas-avatar/portrait.<kind>`. It is not in git.
10. **`/opt/douglas-avatar/avatar.env`**, written only if it is not there:
    the settings Windows has, with this system's paths, readable by root
    and the service. The token's line, and the portrait's when one was just
    given, are kept in step by later runs; every other line is the owner's
    and is left.
11. **The unit**, `douglas-avatar.service` (below).
12. **The GPU worker is told**, where it is installed on this system and
    its `gpu.env` has no `GPU_FACE_URL`: two lines under one of the
    script's own, `GPU_FACE_URL=http://127.0.0.1:9112` and `GPU_FACE_TOKEN`,
    so that the worker sees when he is being drawn and gives the card up.
    A `GPU_FACE_URL` already there is the owner's and is not touched.
13. **Started, to see that it draws**, if it has its Python, its engines
    and its portrait: the script waits up to three minutes for `/health`
    to say it is ready (the first start draws the three loops first) and
    says what it answered. If something is lacking, it says what, and
    starts nothing.

`AVATAR_SKIP_ENGINE=1` leaves steps 4 to 8 as they are: for a change to the
code alone.

#### Linux GPU startup and recovery

On `linuxmachine`, the operator measured roughly 14.6 GB of VRAM for the workstation model managed by `llamactl` and 3.5 GB for the avatar on a 16 GB card. The Linux avatar has boot priority. The workstation model is on demand. Run these checks on the RTX workstation. Douglas’s AMD inference service is separate.

1. Inspect the active profile, enabled units, current GPU processes and free VRAM. Record the initial unit states for rollback.

   ```sh
   hostname
   systemctl status llama-server@balanced.service douglas-avatar.service --no-pager
   systemctl is-enabled llama-server@balanced.service douglas-avatar.service
   nvidia-smi
   ```

2. Once the workstation model is idle, stop its instance. Verify its GPU allocation has been released before starting the face. If `llamactl` immediately brings it back, resolve that autostart first.

   ```sh
   sudo systemctl disable --now llama-server@balanced.service
   nvidia-smi
   sudo systemctl start douglas-avatar.service
   ```

3. Use the existing service token to check readiness without printing the token. Confirm `ok` is true and the renderer is Ditto. Also check the authenticated endpoint from a client on the tailnet.

   ```sh
   sudo sh -c 'printf "Authorization: Bearer %s\n" "$(cat /etc/dualboot/avatar.token)" | curl -fsS -H @- http://127.0.0.1:9112/health'
   sudo systemctl enable douglas-avatar.service
   ```

4. After a restart, verify the face is ready, the workstation LLM is idle, and the worker reports the expected card and workload. To use the model on demand, finish active GPU jobs, stop the face, verify free VRAM, then start `llama-server@balanced.service`. Stop the model and verify memory release before restoring the face. For rollback restore the enablement recorded in step 1. Secretary transcription needs its own measured admission and restoration tests before sharing this configuration.

Stopped, it holds none of the card; running, its share, whether or not
anybody is talking: stop it before a flight, as under Windows. A crash is
started again; a stop stays stopped. It runs as its own user and may not
become another; the disk is read-only to it but for its own folder, where
its loops and its libraries' caches go; it cannot see the GPU worker's
settings or either token file. It is reached from this machine and the
tailnet and from nowhere else, and reaches nothing itself: systemd's own
filter says so (`IPAddressAllow=localhost 100.64.0.0/10
fd7a:115c:a1e0::/48`), where Windows needs a firewall rule. One line runs
NVIDIA's helper that makes the card's device nodes, as root, before the
service starts: the service cannot run it for itself, having been told it
may never become root.

The three loops are written through `imageio`, and the wheel for Linux
that the list pins (`imageio-ffmpeg`) carries an `ffmpeg` of its own, so
the distribution's is not asked for. Should the journal say a loop could
not be written, `sudo apt install ffmpeg` and restart.

**node1 and Douglas, under both systems.** The workstation has one name on
the tailnet under Windows and another under Linux. `AVATAR_URL`, in node1's
`/etc/flightsim/boot.env` and in Douglas's `/etc/douglas/voice.env`, takes
both, with a space between:

```
AVATAR_URL=http://dougwindows:9112 http://linuxmachine:9112
AVATAR_TOKEN=<the one token both systems have>
```
The live configuration check on 3 December found one address on each client. Applying the two-name setting and verifying failover are deployment tasks.

Every request goes to the address in use. When that one cannot be reached,
the next asking tries the next: one asking never waits for two, so a
workstation that is off costs a screen what it cost before. An answer that
is an error is still an answer, and moves nothing. One address there, as
before, is still one address.

#### Before it is offered under Linux

The service timing runs are complete. Windows seeded repeatability, a same-input cross-platform picture comparison, and the phone and panel checks remain outstanding.

"The same" needs saying carefully. Ditto samples the movement from noise
and does not seed it (upstream's `core/models/lmdm.py` draws it with
`np.random.randn`), so no two drawings of one speech are alike, on one
system or two, and comparing them would measure the noise. For this, and
for nothing a screen does, `POST /render` takes a number, `X-Seed`: the
noise for that one drawing is begun from there. `bench/frames.py` sends it
(`--seed`), keeps what the service draws, and says how far apart two such
drawings are, pair by pair, in dB (PSNR of the decoded pictures). It
measures; it passes nothing unless given a bar (`--at-least`).

1. **Windows against itself.** With the face running in its window, from
   the checkout, the same WAV of his voice (a few seconds) twice with one
   seed:

   ```
   C:\DougAvatar\env-ditto\Scripts\python.exe avatar\bench\frames.py save --token <AVATAR_TOKEN> --wav hello.wav --seed 7 --out hello.windows.frames
   C:\DougAvatar\env-ditto\Scripts\python.exe avatar\bench\frames.py save --token <AVATAR_TOKEN> --wav hello.wav --seed 7 --out hello.windows-2.frames
   C:\DougAvatar\env-ditto\Scripts\python.exe avatar\bench\frames.py compare hello.windows.frames hello.windows-2.frames --json windows-itself.json
   ```

   This establishes the Windows baseline if a compatible renderer becomes available. The Linux operator reported 105 identical frames in two seeded renders.
2. **Linux against Windows.** The same WAV and the same seed, there; then
   `hello.windows.frames` copied over and the two compared, with a sheet
   of some pairs to look at (Windows above, Linux below):

   ```
   export AVATAR_TOKEN="$(sudo sed -n 's/^AVATAR_TOKEN=//p' /opt/douglas-avatar/avatar.env)"
   py=/opt/douglas-avatar/venv/bin/python
   $py /opt/douglas-avatar/bench/frames.py save --wav hello.wav --seed 7 --out hello.linux.frames
   $py /opt/douglas-avatar/bench/frames.py save --wav hello.wav --seed 7 --out hello.linux-2.frames
   $py /opt/douglas-avatar/bench/frames.py compare hello.linux.frames hello.linux-2.frames --json linux-itself.json
   $py /opt/douglas-avatar/bench/frames.py compare hello.windows.frames hello.linux.frames \
       --sheet windows-above-linux.jpg --json windows-linux.json
   ```

   The engines are not the same engines (each system built its own), so
   the two will not agree to the last bit. The bar is that they are no
   further apart than each is from itself, or so little further that the
   sheet shows nothing. **No number has been chosen**: there is nothing
   to choose one from until these have been run.
3. **The budgets.** The two benches under Linux, with the WAVs and the
   settings Windows' results were made with, and the numbers committed in
   `bench/results/` beside Windows' (the names of the files there say the
   size, the steps and the lead). `ditto_bench.py` builds a pipeline of
   its own, so the service is stopped for it, and it is given the config
   the engine build wrote (`--cfg`): its own default for TensorRT is
   upstream's, which names engines this system never built:

   ```
   sudo systemctl stop douglas-avatar
   $py /opt/douglas-avatar/bench/ditto_bench.py --ditto /opt/douglas-avatar/ditto-talkinghead --backend trt \
       --cfg /opt/douglas-avatar/ditto-talkinghead/checkpoints/ditto_cfg/v0.4_hubert_cfg_trt_online_local.pkl \
       --portrait douglas-portrait.png --wav a.wav b.wav --max-size 512 --steps 10 --lead 1 \
       --json ditto-trt-512-s10-l1.linux.json
   sudo systemctl start douglas-avatar
   $py /opt/douglas-avatar/bench/service_bench.py --wav a.wav b.wav --turns 30 --json final-30turn.linux.json
   ```

The `.frames` files and the sheet are pictures of the portrait and are not
committed, as the contact sheets above are not; the JSON is numbers and is.

#### What was run of this, and what that shows

Run where this was written, a Linux container with no card:

- The service's own tests and `bench/frames.py`'s, under Python 3.10.20 on
  Linux with the list's numpy 2.2.6, OpenCV 5.1.0.95 and imageio 2.38.0,
  and the stand-in renderer: they pass. Started the same way with no
  `ffmpeg` on the PATH, the service wrote its three loops as H.264 with
  the one `imageio-ffmpeg` carries.
- The Python build the script names was fetched from its release on
  github.com and its sha256 is the one published there and pinned here;
  unpacked, it runs and makes an environment.
- Every one of the 78 packages Windows' list pins exists at that version
  for Linux and Python 3.10 on PyPI. PyTorch's `+cu128` builds and
  TensorRT's come from `download.pytorch.org` and `pypi.nvidia.com`,
  **which could not be reached from here**: that they are there for Linux
  was not seen.
- The installer whole, into a scratch folder, with stand-ins for what
  changes a machine and for what is not here (`systemctl`, `useradd`,
  `runuser`, pip, PyTorch, the hub, the build) and a real git against a
  stand-in for upstream: what it puts where and keeps, what it refuses,
  the patch applied once and only to a checkout that differs by nothing
  or by exactly it, and that nothing is set to start at boot
  (`tests/test_avatar_setup.sh`).
- `systemd-analyze verify` reads the unit.
- The patch the workstation wrote is in `patches/`; what was checked of it
  here is in that folder's own note.

On the Linux workstation the operator completed the installer, engine build and real-renderer trials described above. The open hardware checks are end-to-end playback, wake and secretary coexistence, GPU admission and recovery, cold boot, client failover and Windows visual parity. [Integration handoff](../docs/roadmap/integration-handoff.md)

### node1

`/etc/flightsim/boot.env`: `AVATAR_URL=http://<workstation>:9112` and
`AVATAR_TOKEN=<the same string>`, then restart deck-api. The phone page then
offers **SHOW HIS FACE**, and the DOUGLAS surface a **FACE · OFF** button
(off → auto → always). Where his face is set up under both of the
workstation's systems, `AVATAR_URL` holds both of its names with a space
between ("Under Linux", above), here and on Douglas.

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

Stop `douglas-avatar` (close its window under Windows; `sudo systemctl stop
douglas-avatar` under Linux); or remove `AVATAR_URL` from either env file;
or leave both and keep the two switches off. Any one is enough.

## How it behaves

- **Playback timing.** The phone starts the audio and schedules optional frame work separately. It selects frames by the media player's playback clock. House mirrors receive the clock and playback end through the existing frame stream.
- **Interruption.** Pausing or cutting in closes the local jaw, releases the frame buffer and cancels optional work. DougVoice also follows Wyoming interruption events and refreshes its house playback cue while speaking.
- **Expressions.** The operational state selects the pose. The approval queue, Secretary recorder and microphone contribute independent visible signals. The state table and palette are in [DESIGN.md](../docs/flight-deck/design.md#expressions-and-operational-signals).
- **Flight Deck.** The portrait docks while approvals and meetings need the existing controls. Critical notices keep priority. The owner can dismiss the face or select classic, auto or always.
- **Reduced motion.** System settings, the Flight Deck still preference and DougVoice's still setting retain the portrait and status marks.
- **What is kept**: nothing. Sound is held while it is drawn; a house turn's
  frames are dropped when it ends; the journal has sizes and timings.
- **`X-Seed`**, on `POST /render` only, is for the bench and for nothing
  else: a whole number from 0 to 4294967295, from which the noise the
  movement is sampled from is begun for that one drawing, so that one
  speech drawn twice can be compared (`bench/frames.py`; "Before it is
  offered under Linux"). No screen sends it, and without it every drawing
  is as it was: its own. Anything that is not such a number is refused.

## Between words (the robot)

When he is not speaking, a screen with WebGL draws the robot itself:
`pi/deck-ui/js/demeanor.js` decides how he carries himself and
`pi/deck-ui/js/robotface.js` draws it from the still in one shader pass. It
replaces the idle / listening / thinking / approval / error / sleeping /
completed loops on that screen, and needs neither the workstation nor any
model. The speaking frames are unchanged and always drawn over it. A screen
without WebGL, a legacy portrait, or "reduce motion" gets the loops or the
still as before.

- **Layers**: mood (from what the screen is told), a short expression on top
  (amused, exasperated, curious, satisfied, excited), gaze with the head
  following, blinks, mechanical fidgets with cooldowns, antennas on springs.
  Random choices are weighted and seeded; some stretches he simply sits still.
- **Idle**: attentive for 25 s after anything happens, neutral until 3.5 min,
  then increasingly bored, resting from 14 min (`PACE`). Being addressed
  (state `listening`, or the talk button pressed on the panel) brings him to
  attention within about 0.2 s of the screen knowing, from anything.
- **What drives it**: the state word, the approval and recorder flags, a
  workshop job running / done / failed, the deck's own machines and notices
  changing, and an optional cue: one of the five expression words, which
  `douglas-voice`'s `StateFile.express()` can set for up to 15 s and which
  douglas-agent and deck-api pass on only if it is one of them. Nothing sets
  it yet; nothing asks a model for one.
- **Cost**: it steps at most 30 times a second, draws only when the pose has
  visibly moved, and stops when the face is off, hidden or the page is not
  visible. The shader is built when the still loads, not at the first look.
- **The eyes**: the eyeballs are at x .381 / .616, y .495 on the portrait (the
  Python renderer's .392 / .605 are the irises, which look slightly inward);
  the gaze warp, shutters and glow are centred there.
- **The brows and mouth** (8 December 2026, made bigger after the first look
  on the panel): a brow sits on its eye's ring (brow y .37–.445, ring from
  .435), so lifting it alone uncovers the ring and copies it. Each brow goes up
  as one piece, evenly across its whole ring, and the band from it down to the
  iris (.425–.462) stretches; values past ±1.2 are clipped. The mouth's line
  (corners .385 / .62 at y .65) is bent as a whole, corners up and the middle
  held, not lifted at two points. Every warp's gain stays below where its
  slope reaches 1, the point at which the picture would fold over itself.

Measured 7 December 2026, `pi/deck-ui/avatar-ambient.html?bench=30`, 460 px
face, headless Chrome 150 on the workstation, against the 34 s idle loop the
robot renderer makes (512 px, 25 fps):

| Chrome CPU, % of one core | still only | the idle loop (before) | live (after) |
|---|---|---|---|
| RTX 5060 Ti (ANGLE / GL) | 3.8 | 10.7 | 4.2 |
| software GL (SwiftShader) | 14.5 | 122.9 | 59.0 |

Page frame time p99 was 16.8 ms in every case; the live face drew 3–5 frames
a second on average (it is still most of the time). Before the shader was
built ahead, its first draw took 250 ms.

**Not measured**: anything on the panel itself. A second, headless Chromium
on node1 would not get the Pi's GPU (EGL wants a display) and would not load
a page without one, so frame rate, GPU load, temperature and memory on the Pi
4 are still to do, on the panel. The kiosk was sampled once beforehand
(whatever it was showing, 2 minutes): Chromium 77 % of a core, its GPU
process 33 %, 59 °C, not throttled.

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
python3 avatar/test_frames.py             # bench/frames.py and the seed, with a renderer that draws noise; skips the same way
bash tests/test_avatar_setup.sh           # setup-linux.sh whole, into a scratch folder, with stand-ins for the card and the gigabytes
python3 pi/deck-api/test_avatar.py        # the routes, with a stand-in workstation
bash tests/test_deck_ui.sh                # the frame stream, which frame, what the face does, the Flight Deck's rules
python3 douglas/test_douglas_voice.py     # the house is told, never waited for; an overtaken reply keeps no sound
```

## Robot identity migration

The default renderer is now `robot`, not Ditto. It uses existing OpenCV
and NumPy on CPU. The canonical JPEG is in `assets/`; no facial landmark
detector, TensorRT, or new inference model is needed. Ditto was validated
against a human portrait, not this robot; do not feed the robot to Ditto
without separate validation. The original human image remains at
`AVATAR_PORTRAIT`, untouched. For an operator-selected legacy presentation,
set `AVATAR_RENDERER=ditto` on the workstation and `AVATAR_IDENTITY=legacy`
in node1's boot.env; restore robot by setting both values to `robot`.
The old human portrait is site-local, so no new copy is committed.

### Deploy to an existing installation

Check out the release revision from `codex/douglas-avatar-identity`. Confirm that the voice state is idle and that there is no recording or pending approval. Back up each destination with its ownership and mode before copying the files below.

| Host | Files and activation |
|---|---|
| Linux workstation | Install `avatar/douglas-avatar.py` and `avatar/assets/douglas-canonical.jpeg` under `/opt/douglas-avatar/`. Set `AVATAR_RENDERER=robot` in the service environment, reload systemd if using a drop-in, and restart `douglas-avatar`. The installed NumPy, OpenCV, imageio and ffmpeg suffice. |
| Douglas | Install `douglas/douglas-agent.py` and `douglas/douglas-voice.py` under `/opt/douglas/`. Restart `douglas-agent` and `douglas-voice` together. These provide state, playback and the time-limited satellite jaw cue. |
| node1 | Install `pi/deck-api/deck_api.py` as `/opt/flightdeck/deck_api.py`. Update the matching `pi/deck-ui/` assets under `/opt/flightdeck/deck-ui/`, including `avatar.css`, the desktop and mobile stylesheets, JavaScript and robot portrait. Restart `deck-api` for API changes. Reload the kiosk and open web clients. |
| DougVoice | Install `dougvoice.py`, `douglas-robot.rgb565` and `douglas-poses.zip` from `dougvoice/` under `/opt/dougvoice/`. Restart `dougvoice-face`. The satellite and wake services can continue running. |
| Native phone / Windows | Rebuild the native app with its bundled portrait through the existing app release process. For Windows, stage the same Python renderer and canonical asset and set `AVATAR_RENDERER=robot` before using `run-avatar.ps1`. |

The Windows release includes a loopback preflight for the existing Python environment. Run it from the staged directory before updating the installed launcher files. [Windows preflight and activation](WINDOWS-ROBOT.md)

Use the normal authenticated health route to confirm `renderer=robot`, `backend=cpu` and seven cached clips. On node1, `/api/avatar` reports the robot identity. If the renderer goes away it returns the static identity and serves the canonical derivative locally. Loop encoding runs in the background on first startup. The GPU worker is optional for this renderer. Retain the installed worker configuration when deploying the display changes.

To select the previous workstation portrait, set `AVATAR_RENDERER=ditto` on the workstation with the existing site-local human portrait configured as `AVATAR_PORTRAIT`. Set `AVATAR_IDENTITY=legacy` on node1. Restart the affected services. DougVoice's previous disc display is selectable with `DOUGVOICE_AVATAR=legacy`. To roll back a deployment, restore the backed-up file versions and service environment for each host, restart its listed units, and reload the kiosk. Node1 web-only updates can be restored and reloaded independently.

### Linux deployment verification, 4 December 2026

The Linux renderer, Douglas agent and voice service, Mission Control web, Flight Deck kiosk and DougVoice face service were deployed. The source JPEG matched the attachment byte for byte. Tests used the same synthetic microphone sample, the same web turn submission and the live voice stack. Each sample starts at the phone's audio POST and ends at the browser's `playing` event. WAV timing starts when the speech response headers arrive. Timings exclude the time spent holding the microphone button.

| Browser measurement, milliseconds | Ditto baseline, three turns | Robot release, three turns |
|---|---|---|
| Submission to playing | 5,490 / 4,338 / 3,288 | 10,119 / 21,098 / 3,114 |
| Median submission to playing | 4,338 | 10,119 |
| WAV response to playing | 408 / 245 / 225 | 13 / 11 / 12 |
| Median WAV response to playing | 245 | 12 |

The model journal recorded a 19.16 s prompt evaluation during the 21.10 s turn. The first post-restart turn, measured separately, took 39.10 s. A subsequent animated turn took 3.102 s and a subsequent static-only turn took 3.101 s. The sample establishes faster playback startup and exposes upstream variation. It is too small to establish whole-conversation latency parity.

- **Speech and interruption.** Seventeen distinct displayed frames were matched to their stream timestamps. They fell 0–16 ms behind the web audio clock. Pausing live playback at 53 ms closed the mouth in 2 ms. During a house count, Flight Deck and Mission Control drew 78 and 71 frames respectively. The DougVoice SPI bus recorded 22 mouth-strip writes and zero errors. A compositor capture also matched the canonical face during thinking on the physical 2560 × 720 Flight Deck. Acoustic speaker-to-panel skew was not measured.
- **Concurrent signals.** Read-only state replay through both deployed web clients exercised pending approval during thinking and speaking, recording and mute together, queue resolution during recording, pause, completion, error, sleep, loss and recovery of the voice link. The checks also covered steady cues under reduced motion. Agent tests exercised real Secretary fixtures and the ledger success/expiry rule, and satellite tests covered concurrent signals and offline button behavior.
- **Fallback and resources.** Stopping the Linux renderer produced a visible 768 px canonical Mission Control portrait. A separate voiced turn in a static-only browser played with zero frame requests. After restoration the endpoint exposed all seven clips. The Linux renderer reported 47.9 MiB current service memory and a 171.7 MiB peak. An offline 512 px render including JPEG encoding produced 250 frames in 0.577 s. The workstation reported the RTX 5060 Ti and an inactive GPU worker. System-wide GPU use was 3,759 MiB before the migration and 1,082 MiB in a post-deployment sample. No GPU compute process was listed in that sample.
- **Regression coverage.** Renderer and house-stream tests, deck API and UI tests, native TypeScript and 118 Jest tests, Douglas agent/voice, DougVoice, Secretary Mode, wake, paging, memory and GPU worker fixture suites passed. Windows playback, a physical native phone, room-level wake accuracy and physical LCD-to-speaker timing were outside the measured environments.

On the installed hosts, the first rollout's root-owned backups are in `/var/backups/douglas-avatar-release-<suffix>/`. Their `manifest.json` maps each destination to its saved copy.

| Host | Pre-migration backup suffix | Backup before the integrated expression release |
|---|---|---|
| Linux workstation | `d2b69zt4` | `3liibprx` |
| node1 | `j18jmmj0` | `3yjq8wxo` (subsequent web-only patch backed up under `6lxd3k7j`) |
| Douglas | `b3yhd2ji` | `sn_v2hkr` |
| DougVoice | `3uoyqwed` | `2rv8qj9g` |
