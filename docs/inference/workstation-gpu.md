# The workstation's GPU as a fleet resource

**Status:** Built and tested; partly deployed. `douglas-compute` runs on Douglas. Since 2026-12-17 the `douglas-gpu` worker runs on the workstation under Linux, for pictures only ("Pictures on the card", below); transcription still runs on Douglas's CPU, and nothing has been run under Windows yet (pictures there are built: "Under Windows", below). See the [status legend](../README.md#status-legend).

The dual-boot workstation is on all the time, in Windows or in Linux, and
its RTX 5060 Ti is the one real graphics card in the house. It is treated
as something the whole fleet has, under whichever system is up: work is
sent to it, and done on Douglas's own CPU when it cannot be had. Secretary
Mode's transcription is the first user (`docs/voice/secretary-wake-plan.md`,
which has the design and the decisions it follows); pictures are the second
(below, "Pictures on the card").

**Transcription on the card has not been run on the machines yet.** It is
built and tested with a scripted card and a stand-in recogniser. What that
shows, and what still needs the workstation, is a table in the plan ("What
is built, and what that shows"); the short of it is at the end of this
section. Pictures have been: they are installed and measured on the card.

Three parts:

- **`douglas-gpu`**, the worker, on the workstation under each system
  (`gpu/`). One door on `:9113`, tailnet and loopback only, its own token.
  It is handed a piece of work, does it on the card, hands back the result
  and keeps nothing. Each kind of work is an engine, a process of its own.
  It gives way, by itself, to the simulator and the games named in
  `GPU_YIELD_TO`, to anything else that has the card busy, to his face
  while it is drawing, and to a conversation. His face is not its to
  start or stop: `douglas-avatar` keeps the life it has (by hand or at
  sign-in under Windows; a unit the owner starts and stops under Linux),
  and the worker only watches it.
- **`douglas-compute`**, on Douglas (`douglas/douglas-compute.py`). The
  ledger. A job has an id of the caller's choosing, so asking twice is
  asking once. Its input is kept in a folder only this service can read
  until the job is over; each piece of the result is kept as it comes.
  So when the workstation restarts into its other system in the middle of
  a job, the job goes on from the end of its last piece, on whichever
  system answers, or on Douglas. Tries are counted and bounded. A job
  marked private never leaves Douglas.
- **Finding it.** Nothing names the workstation. Every machine `tailscale
  status` lists is asked who it is; the worker answers with proof that it
  holds the token, made from a number sent with the question, so the token
  is never shown to anything that has not proved itself. It is known by
  its card, so its two names on the tailnet are one worker.

Work someone is waiting for is never kept waiting for the card: it goes
there if the card will have it this moment and is done on Douglas at once
otherwise. Work that can wait, waits three minutes (`COMPUTE_WAIT_S`) for
a card that is away or given over to a game, and is then done on Douglas.

**Installing**, in this order. On the workstation, under each system, from
a checkout:

```
sudo ./gpu/setup-linux.sh                    # Linux; prints the token
.\gpu\setup-windows.ps1 -Token <that token>  # Windows, elevated PowerShell
```

Each makes a user of its own for the worker, starts it when the system
starts (a systemd unit; a scheduled task, `DouglasGpuWorker`), and fetches
the model once. Neither installs a graphics driver, touches his face, or
switches on automatic sign-in. Under Linux the unit has systemd run
NVIDIA's own helper for the card's device nodes, as root, before the
worker starts: the worker and its engines may never become root, so CUDA
cannot have them made, and an engine that found no card would leave
Douglas doing the work himself without a word. (Untried on the
workstation, like the rest.) Giving both systems one token is the simple
way; if each has its own, both go on Douglas with a space between. Then on
Douglas:

```
sudo ./douglas/compute-setup.sh
sudoedit /etc/douglas/compute.env            # COMPUTE_GPU_TOKEN=<the token>
sudo systemctl restart douglas-compute
```

Until a token is there the card is not used and everything is done on
Douglas. `check` says which machines it would ask and whether its own
engine starts; it takes its settings from the environment, so it is run
the way the unit is:

```
sudo systemd-run --pipe --wait --quiet -p User=douglas-compute \
     -p EnvironmentFile=/etc/douglas/compute.env \
     python3 -I /opt/douglas/douglas-compute.py check
```

**Then measure, before anything is trusted to give way by a number.** The
worker has no thresholds of its own: what counts as "somebody else is
using the card", and how much memory to leave, are not guessed. On the
workstation, with the worker running, once under each system:

```
sudo python3 tools/gpu-bench.py --env /opt/douglas-gpu/gpu.env --wav speech.wav
python tools\gpu-bench.py --env C:\ProgramData\douglas-gpu\gpu.env --wav speech.wav --face --game
```

(`gpu.env` has the token in it and is closed to ordinary users, so `sudo`
under Linux and an elevated prompt under Windows.)

It reads the card idle, with one transcription, with his face up
(`--face`) and with the simulator in play (`--game`), asking before each
step that needs something started by hand, and prints the lines for
`gpu.env`, each marked as measured or as a margin somebody chose. It
changes nothing itself. Until then the worker says `measured: false`, the
screens say "not measured on this card yet", and it gives way only to the
programs it is told the names of, which needs no number.

**On Mission Control.** The DOUGLAS surface has a row for the card (which
system, and whether it is to be had) and one for its work when there is
any; the whole of it is under TOOLS, and on the phone page under THE
CARD: the workstation's system, the card's load, memory and temperature,
each engine there and on Douglas, what is waiting, how far along each job
is and on which machine, and what was done on Douglas instead and why
("a game or the simulator is running"). Nothing that was said comes
through: that door is given numbers and reasons only. Two switches are
beside it, a touch to switch off and a hold to switch on, like his tools:

- **USE THE CARD**, kept on Douglas, for whichever system the workstation
  is in. Off, everything is done on Douglas.
- **TAKE WORK UNDER WINDOWS** (or LINUX), the worker's own, kept on the
  workstation for the system it is in. Off, it takes nothing there.

The watch raises a notice for what is not meant to happen: the card not
answering for longer than a change of system takes (ten minutes,
`WATCH_CARD_AWAY_S`), something answering as the worker that cannot prove
the token, an engine that does not start, a job given up on, the card too
hot, work waiting while nothing is under way. Work done on Douglas because
a game has the card is not one.

## Pictures on the card

Douglas draws with FLUX.1 schnell and edits with FLUX.1 Kontext on his own
machine (`douglas-draw`, the integrated graphics). The workstation's card
does both faster and can hold a bigger model for drawing, so where it is
to be had a picture is made there, and on Douglas, exactly as before,
whenever it is not. Nothing about what he can do changes when the
workstation is off, in Windows with no worker, or in a game.

On the deck the card in this role is called **PhotoLab**: the DOUGLAS
surface, the phone page and the app show its load, memory and temperature
live under either system, and whether it is drawing, editing, ready or not
to be had ([surfaces](../flight-deck/surfaces.md)). It is the eGPU again,
by name, whenever the picture engine cannot have it.

- **The engine** is `gpu/engines/image.py`, kinds `draw` and `edit`. It
  runs stable-diffusion.cpp's `sd-server` (the program `douglas-draw`
  runs, built with CUDA) as a process of its own on a loopback port nobody
  else is told, started at the first picture and ended five minutes after
  the last (`GPU_ENGINE_IMAGE_IDLE_S`), so the card's memory is not held by
  a model nobody is using. FLUX.1 Krea [dev] draws, in 20 steps, and FLUX.1
  Kontext [dev] edits, in 8; which model, and in how many steps, is the
  workstation's to say (`gpu.env`), never the caller's.
- **A game has the card the moment it starts.** A picture cannot be put
  down and picked up again, so while one is being made the engine asks
  every three seconds whether it may go on; when a program named in
  `GPU_YIELD_TO` has started, the picture is dropped, the image server is
  ended with it and the job is handed back, and Douglas draws it himself.
  While the game runs the card refuses pictures at once.
- **On Douglas** the pipeline asks `douglas-compute` first
  (`IMAGE_CARD` in `voice.env`, the door for work): is the card taking
  pictures; if so the job is handed over as work someone is waiting for,
  and the picture comes back as its one piece. A card that does not start
  on it in four seconds (`IMAGE_CARD_START_S`), hands it back, fails it or
  has not finished in 150 (`IMAGE_CARD_TIMEOUT_S`) is not waited for: the
  job is taken back and the picture is made on Douglas. The job, with its
  words and its picture, is taken out of the ledger again however it ends.
- **The words** of a prompt travel as the job's input, which nobody keeps,
  and never among its parameters, which are logged. Neither the engine nor
  the image server writes them anywhere (the image server's output goes
  nowhere); the journals have sizes and timings.

Measured on the card (RTX 5060 Ti 16 GB, Linux, driver 595, the Q8 files,
2026-12-17), at 1024×1024 unless said:

| | on the card | on Douglas |
|---|---|---|
| draw, FLUX.1 Krea [dev], 20 steps | 34 s (46 s the first time, or after an edit: the model is changed) | not run there |
| draw, FLUX.1 schnell, 4 steps | 10 s | 25 s |
| edit, FLUX.1 Kontext [dev], 8 steps | 24 s at 1024×704 (34 s when the model is changed first) | about 72 s at 1024×704 |
| a game starting mid-picture | picture dropped and the card's memory back 4 s after the game began; Douglas drawing it himself 6 s after | |

The models take 15.3 GB of the card's 16 at their peak, and the image
server fits itself to what is free.

**Installing.** The models (41 GB: the two above, schnell, and the text
encoders and VAE they share) are in a folder laid out as Douglas's
`/srv/models/draw` is. On the workstation:

```
sudo GPU_IMAGE_MODELS=$HOME/models/draw \
     GPU_IMAGE_SD_SERVER=$HOME/stable-diffusion.cpp/build/bin/sd-server \
     ./gpu/setup-linux.sh
```

The files are given a second name under `/srv/models/draw` (the worker's
unit cannot see `/home`), the image server is put at
`/opt/douglas-gpu/bin/sd-server` (built from source with CUDA if none is
named), and the engine's lines are added to `gpu.env` once. Without
`GPU_IMAGE_MODELS` the engine is installed and not offered. Then on
Douglas, with `douglas-compute` installed and holding the worker's token:

```
sudo ./douglas/pictures-setup.sh        # off: sudo ./douglas/pictures-setup.sh off
```

which gives the voice pipeline's unit the group that may hand
`douglas-compute` work and writes `IMAGE_CARD` into `voice.env`. The
pipeline has to be one that knows `IMAGE_CARD`.

Installed and running on both machines since 2026-12-17, with the worker
offering pictures only (`GPU_ENGINES=image`): its transcription engine has
not been run on this card yet. `GPU_ENGINE_IMAGE_NEEDS_MIB`
(how much of the card must be free for a picture to be taken) is unset
unless given to the installer: nobody has measured what a game leaves.

#### Under Windows

**Built 2026-12-17 and not yet run there**: the installer below has been
read and checked for its shape on Linux, never executed, and Windows has
not made a picture. Until it has, in Windows the card does not draw and
Douglas does.

```powershell
# Windows, elevated PowerShell, from a checkout
.\gpu\setup-windows.ps1 -SkipEngine -ImageModels D:\models\draw
```

- The models are the same files as under Linux (`diffusion_models\`,
  `text_encoders\`, `vae\`). They are moved into
  `C:\ProgramData\douglas-gpu\draw` when they are on that drive, and copied
  otherwise.
- The image server is stable-diffusion.cpp at the commit Linux builds, as
  its authors built it for Windows with CUDA 12, with the three CUDA
  libraries it needs beside it. It is taken from `-ImageServer <folder>`
  (the two archives, or the files out of them), else fetched from the
  project's GitHub release, about a gigabyte. Either way each archive is
  checked against its SHA-256, which is in the installer.
- Windows ends a process at once, with no word first, and that is how the
  worker ends an engine there. So the engine puts its image server in a
  job that the system closes when the engine is gone
  (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`): the image server never outlives
  it, and the card's memory is never left held.
- A Python installed for one person is inside that person's folder, which
  the worker's account cannot read. The installer copies it beside the
  worker then (`C:\ProgramData\douglas-gpu\python`).
- `-YieldTo 'a.exe b.exe'` adds programs to the ones the card is given up
  to (`GPU_YIELD_TO`). Under Windows that list is how the worker knows a
  game is running until the thresholds are measured.
- What a run found and did is kept in
  `C:\ProgramData\douglas-gpu\logs\setup-report.txt` (never the token), so
  it can be read afterwards, from Linux too.

| File | Settings |
|---|---|
| `gpu.env` (beside the worker: `/opt/douglas-gpu/`, `C:\ProgramData\douglas-gpu\`) | `GPU_BIND`/`GPU_PORT` (`0.0.0.0:9113` as installed; the source addresses are what is limited), `GPU_TOKEN`, `GPU_ALLOW` (more networks that may ask), `GPU_MACHINE` (what this machine is called under both systems: the card's own id unless set), `GPU_TRANSCRIBE_MODEL` (`large-v3-turbo`), `_DEVICE`, `_COMPUTE`, `_PYTHON`, `_MODEL_DIR`, `GPU_FACE_URL`/`GPU_FACE_TOKEN` (his face on this machine, to watch; under Linux `avatar/setup-linux.sh` writes both, under a line of its own, where there is no `GPU_FACE_URL` there already, and keeps the token in step), `GPU_YIELD_TO` (programs it gives way to, by name: check them against `tasklist`), `GPU_MAX_HOLD_S` (how long a job waits, held, before it is given back: 120), and the thresholds, all unset until measured: `GPU_ENGINE_TRANSCRIBE_NEEDS_MIB`, `GPU_RESERVE_MIB`, `GPU_BUSY_UTIL_PCT`, `GPU_BUSY_FOR_S`, `GPU_QUIET_FOR_S`, `GPU_BASELINE_MIB`, `GPU_FACE_MIB`, `GPU_FOREIGN_MIB`, `GPU_LISTEN_S`. For pictures: `GPU_ENGINES` (`transcribe image`), `GPU_IMAGE_SERVER` and `GPU_IMAGE_MODEL_DIR` (the image server and its models), `GPU_IMAGE_DRAW`/`GPU_IMAGE_EDIT` (each "recipe file"; an empty `GPU_IMAGE_EDIT` is a card that only draws), `GPU_IMAGE_DRAW_STEPS`/`GPU_IMAGE_EDIT_STEPS` (20, 8), `GPU_IMAGE_PARTS`, `GPU_IMAGE_ASK_S` (3), `GPU_IMAGE_TIMEOUT_S` (300), `GPU_ENGINE_IMAGE_IDLE_S` (300), `GPU_ENGINE_IMAGE_NEEDS_MIB` (unset) |
| `/etc/douglas/voice.env` | `IMAGE_CARD` (`/run/douglas-compute/consumer.sock`; unset, every picture is made on Douglas), `IMAGE_CARD_START_S` (4), `IMAGE_CARD_TIMEOUT_S` (150) |
| `/etc/douglas/compute.env` | `COMPUTE_GPU_TOKEN` (the worker's; several with spaces), `COMPUTE_WORKERS` (addresses to ask besides those found), `COMPUTE_TAILSCALE` (`none` not to look), `COMPUTE_WAIT_S` (180), `COMPUTE_GPU_TRIES`/`COMPUTE_CPU_TRIES` (3, 2), `COMPUTE_GIVE_UP_S` (3600: work with nowhere to be done is failed after this), `COMPUTE_KEEP_H` (72: a finished job, and its words, are forgotten after this), `COMPUTE_SPOOL_MB` (2048), `COMPUTE_YIELD` (`0`: his CPU does not stand aside for a conversation), `COMPUTE_CPU` (`0`: no engine here, so the card or nothing), `COMPUTE_CPU_MODEL`, `COMPUTE_CPU_THREADS` (8), `COMPUTE_CPU_PYTHON` |

What the tests show, and what they cannot. They run the real worker, the
real ledger and the real installers (the Linux ones, under a scratch
root), with a scripted card and a recogniser that makes its words up: the
door, the proof, giving way, a change of system in the middle of a job
with the transcript coming out the same, the fallback, the bounded tries,
that no word is in a journal. And the whole chain was run by hand here,
with a browser on the panel and the phone page. They do not show that
`faster-whisper` drives this card under either system, how fast, or with
how much memory; that the Windows task runs with nobody signed in and
finds CUDA there; that either PowerShell script runs at all (there is no
PowerShell where this was written). The Linux avatar is installed and the real Ditto service completed 45 short, long and interrupted turns. GPU transcription, client playback and service restoration still need hardware acceptance. [Linux benchmarks](../../avatar/README.md#linux-service-benchmarks) · [Integration handoff](../roadmap/integration-handoff.md)
