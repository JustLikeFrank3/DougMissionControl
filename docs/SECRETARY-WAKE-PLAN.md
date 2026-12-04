# Secretary Mode and "Hey Douglas" — discovery and plan

Phase 0 of the brief: what is there, what the brief assumed that is not so,
and a design, a sequence, an allocation of the hardware, the blockers and
the acceptance criteria. Since the third revision (below) the card's part
of it is built and tested here, without the machines. **Nothing has been
deployed, and nothing has been measured on the machines**: what the tests
show and what still waits for the workstation are kept apart in "What is
built, and what that shows".

Sources: this repository at `08f7651`, read on 3 December 2026; and the
packages the setup scripts install, fetched from PyPI and read
(`wyoming-satellite` 1.0.0, `wyoming-openwakeword` 1.8.2,
`wyoming-faster-whisper` 3.9.1, `faster-whisper` 1.2.1, `openwakeword` 0.6.0).
No machine of the house was reachable from where this was written: see
"Not verified, and why".

**Second revision.** The owner corrected the first: the dual-boot
workstation is always on, in Windows or in Linux, and its RTX 5060 Ti is a
standing resource of the fleet, not a lane to use when it happens to be up.
This revision adds a GPU worker that runs under both systems, as fleet
infrastructure with Secretary Mode as one of its users ("The GPU worker"),
and changes the hardware table, the sequence, the tests, the bars, the
blockers and the decisions to match. For it the face's service (`avatar/`),
both systems' setup scripts (`linux/`, `windows/`), the sim agent's GPU
bridge and deck-api's probes of the workstation were read.

**Third revision.** The owner approved D7 to D10 with refinements, which
"Decisions for the owner" now records as given, and asked for the parts
that need no hardware to be built and tested while the hardware is checked.
Built since: the worker (`gpu/`), the transcription engine, `douglas-compute`
on Douglas, both systems' setup scripts, a tool that measures the card, and
the card on Mission Control's screens. Changed from the second revision,
because the owner said so: the worker **watches** the face and does not
start or stop it; the ledger keeps each finished piece of a transcript on
Douglas, so a restart of the workstation costs the piece in hand and not
the recording; the worker is found on the tailnet and not named; no
automatic sign-in is used to make it available; and the face under Linux
is a deliverable of its own that nothing else waits for. "The GPU worker"
is rewritten to say what is there.

**Fourth revision.** The rest of what needs no hardware is built: Secretary
Mode (the service, a meeting written down through `douglas-compute`, the
summary and its check, what waits for a yes, the screens, a meeting saved
as a PDF), the audio states in the voice pipeline, mute, a meeting recorded
with the house's microphones, DougVoice's face for all of it, and the wake
word on a stock word with its detector and installer. Steps 5 to 11 and 13
of "Sequence" say what each is; "As built" under the wake word and the
audio state says where the building departed from the plan; and "What is
built, and what that shows" has a row for each. D1 to D6 have not been
answered. So that the work could go on, each was taken as recommended
below, and each is cheap to change: they are marked. **Still nothing has
been deployed**, and what was measured here was measured on a container
with a synthesiser's voice, not on the machines.

**Fifth revision.** The face under Linux is written, and has not been run
there. The owner ran the export on the workstation, so the changes Windows
made to Ditto are in the repository (`avatar/patches/`). Built since: an
installer for the face under Linux (`avatar/setup-linux.sh`) and a unit
for it; a tool that keeps what the face draws for one speech and says how
far apart two such drawings are (`avatar/bench/frames.py`), with a seed
the service takes for that and for nothing a screen does; and node1 and
Douglas finding the face under whichever system the workstation started
as (`AVATAR_URL` may hold both of its names). "As built", under "The face
under Linux is a deliverable of its own", says what each of its six steps
became and where it is not the plan, and "What is built, and what that
shows" has a row for each part. All of it was tested where it was
written, a container with no card. **The installer has not been run on
the workstation, Ditto has drawn nothing under Linux, and nothing has
been deployed.**

## What the brief assumed, and what is so

| Brief | Actually |
|---|---|
| Doug Prime as the first wake-word satellite | Doug Prime is node1, the Pi 4 that draws the panel, and **the repository records no microphone on it** ("The panel has no microphone", README; no ALSA capture set up anywhere under `pi/`). **DougVoice** (Pi Zero 2 W, Whisplay HAT: two microphones, a speaker, an LCD, an LED, a button) is already the house's ears and already has an optional openWakeWord unit. It is the first satellite. Doug Prime can be the second once it has a microphone. |
| Wake word is new work | Half of it exists and half of what exists does not work. `dougvoice-wake` runs openWakeWord on the Pi with a stock word (`ok_nabu`). But `douglas-voice.py` has no handler for a detection and no voice-activity detection: `satellite_event` acts on `audio-chunk` and `played` only, and audio is kept only in `listening`, which only `/ptt` sets. The README's "the turn then ends on Douglas's voice-activity detection" describes code that is not there. As the code reads (it was not run), a detection in wake mode opens nothing. |
| Raspberry Pi nodes do wake-word detection | Possible on the Zero, with four gaps in the satellite as installed (1.0.0, the only version on PyPI): **no pre-roll** in wake mode (the ring buffer exists only in its VAD mode), **no cooldown**, **no muting of the microphone while he speaks**, and a `detection` sent by the server does not open the stream, so the panel's and the phone's push-to-talk stop working (the README already says so). Detection on Douglas, against the stream DougVoice already sends, has none of the four. See "Wake word". |
| RTX 5060 Ti for transcription and diarization | Yes, and for more than that. The workstation is always on in one system or the other (the owner's correction to the first revision of this plan), so the card is always there. What the repository adds: one thing runs on it today, the face (`avatar/douglas-avatar.py`), under Windows only, started by hand or, where that was asked for, at sign-in by a file in the Startup folder; under Windows the same card draws the desktop (about 2.1 GB of it) and the simulator; and there is nothing for it under Linux at all (next row). See "The GPU worker". |
| The Linux GPU configuration is there to inspect | There is none in the repository. `linux/setup.sh` installs no driver, no CUDA and no unit that uses the card; the one mention is `nvidia-smi` in the logon greeting, with its failure hidden. The face has never run under Linux (the owner; and `avatar/README.md`: "it has not run there"). Its TensorRT engines were built on Windows and cannot be copied; its changes to Ditto's source are on the Windows disk and not in git; its lock file is a Windows freeze for Python 3.10. Linux is an install to be made and measured, not a port to be switched on. |
| The workstation is one place on the network | One machine, two systems, and (to confirm) a tailnet node for each, with its own name and address: Tailscale's identity belongs to the installed system. deck-api already tells them apart by which agent answers (`:9107` Windows, `:9108` Linux). Whoever sends work has to try both and be told by the answer which it has. |
| Always on, so always available | Always on is not always answering. A change of system is a minute or two with nothing there. Under Windows nothing of the face starts until someone signs in, at the earliest. And the card is shared with whatever the owner is doing at that desk. So the CPU on Douglas stays as the way through, as the correction itself asks, and the worker says when it is not to be used. |
| Avatar animation is a job to schedule | It is not queued work. It is a stream with a third of a second to its first picture and 26.1 pictures a second against the 25 that speech needs (`avatar/README.md`): about one picture a second to spare. Anything else on the card while he speaks puts it behind. So "unified" means one arbiter and one door, not one queue: the face takes the card at once, and everything else stops for it. |
| "Douglas AMD workstation" summarizes | Yes: Douglas (GEEKOM A9 Mega, Ryzen AI Max+ 395, 128 GB). The model is asked for by alias (`LLM_MODEL=douglas`) and its real name is read from `/v1/models`, so nothing new needs to name Nemotron or anything else. Two limits are real whatever the model: a slot holds about 16,000 tokens (`-c 32768 --parallel 2`), so an hour's transcript (about 12,000 tokens) does not fit beside instructions and is summarized in parts; and there are two slots, one of which the house keeps warm. |
| "Existing Whisper infrastructure" gives a timestamped transcript | The Wyoming service on `:10300` returns text only (`faster_whisper_handler.py` joins the segments and drops their times), runs `small`/int8/beam 1 on the CPU, and takes one request at a time under a lock. A meeting sent through it would have no timestamps and would hold the recogniser against every spoken turn. What is reusable is its **venv**: `/opt/wyoming-whisper` already holds `faster-whisper`, PyAV and `pysilero-vad`. |
| A recording is captured on the initiating device, from Flight Deck or mobile | True for the phone. The panel has no microphone, so from Flight Deck "record" can only mean DougVoice's microphones, as PUSH TO TALK there already does. Then the audio crosses Wi-Fi before it is kept, and a dropped link is a gap, not something a local buffer can cover. |
| One state machine of nine states | Two of the nine (TRANSCRIBING, SUMMARIZING) must not block talking to him, by the brief's own Phase 1. They are jobs, not states of the microphone. And `voice.json`'s `state` is a closed set of four words that the agent, the panel, the phone page, the app, the face, DougVoice and both job runners switch on: the pipeline refuses to write a fifth, and one would read as "absent" on the panel, the phone and the face. See "Audio state". |
| Approval reuses the existing workflow | The existing yes is one slot, in memory, gone after 180 s, at a restart, or at the next message (`CONVO["pending"]`). It cannot hold a meeting's proposals overnight. And the memory has no "proposed" state: `remember`, `consolidate` and `add` all write a memory that is in use at once. |
| Transcripts stay apart from memory | Only if they never touch `transcript.jsonl`. That file is world-readable (0644) and every minute the pipeline goes through finished conversations in it and notes what it finds, with no approval. A meeting written there, or a summary he reads out in a turn, would become memories by themselves. |
| A red recording light | `deck.css`: "Never red: red in this bar is the aircraft." The strip's own pattern for something of his that needs attention is the amber `dgl-cue`. An owner's decision; see D3. |
| The mobile interface can record a meeting | Not as built. Both clients stop at 20 s, keep the audio in RAM and send it as one request. The phone page keeps nothing across a reload and Safari stops the microphone when the page is hidden or the phone locks. The app has no background audio mode (`app.json`) and throws a recording away when it leaves the foreground (`douglas.ts`). |

## What is reused

- **Retro Lab's shape** (ADR 0001, 0004, 0007): a service of its own with an
  owner's door and an assistant's door; an upload taken a piece at a time,
  only at the offset the server expects, resumed by asking where it stands;
  jobs as rows, requeued at a restart; `stand_aside()` while
  `voice.json` says someone is talking; news through the agent's watch.
- **The relay**: phone or panel → deck-api (`DECK_TOKEN`) → douglas-agent →
  a socket. A 20 s piece of 16 kHz PCM is 640 KB, 853 KB as base64, inside
  what every hop already passes for Retro Lab.
- **Capture code**: `toPcm16`/`toBase64` in `m.js`, `pcm.ts` and
  `useAudioStream` in the app; question ids and `_once` for a piece sent
  twice.
- **In the pipeline**: `loudness`, `grounded`, `as_json`, `unthought`,
  `complete`, the `_turn` number that makes an old reply stale, `_hush`,
  `Speaker`, `Face`, `state_more()` for what the screens are shown.
- **On the screens**: the strip's `dgl-cue` with its ticking count,
  `wireHold`, the DOUGLAS surface's tabs, the app's page for one waiting
  thing, `push_watch`.
- **For the owner's control**: douglas-switch (two new switches), the
  capability list (a `capabilities` op and a `caps_*` mapper, as Retro Lab
  has), `AGENT_UNITS`, the watch.
- **On DougVoice**: the face's states, the LED, the wake shim, the button.
- **For the GPU worker**: the face's service whole, with nothing in it
  changed and nothing of its life taken over; its way of being asked (a token
  in a header, compared in constant time; no listening beyond loopback
  without one; settings in a file beside the program; work that ends when
  the caller goes away); `Stage`'s rule that one thing has the card and new
  speech takes it from old; `card()`; `Fake`, which is how everything round
  the card is tested without one; `bench/` and its committed results as the
  way a measurement is kept; `ditto_build_trt.py`, as it is, for Linux's
  engines. From the workstation's scripts: a token minted once and kept
  across re-runs, the task at startup (`FlightSimBootAgent`), the firewall
  rule on every profile, `is_lan` with the tailnet's range, a unit that
  restarts. From `GpuBridge.cs`: the four metric names deck-api already
  reads. On Douglas: `talking()` and `stand_aside()`, Retro Lab's rows
  requeued at a restart, the Whisper venv for the CPU, `douglas-draw` as
  what draws when the card cannot.

## Design

### Who does what

```
phone page / app ──pieces──► deck-api ──► douglas-agent ──► owner.sock ─┐
panel (control, review) ───────┘                                        │
                                                              douglas-secretary
DougVoice ══mic stream══► douglas-voice ──house pieces──► capture.sock ─┤  (new; user of its own,
   ▲  LCD / LED / tone         │  owns the house microphone             │   no network, 0700 state)
   └──────────────────────────┤  audio state → voice.json "audio"      │
                               │                                        ├─ transcribe: asked of douglas-compute
                    wake detector (loopback, CPU)                       │    (the card, or his own CPU)
                                                                        ├─ summarize: the model server,
                    douglas-memory ◄── owner's door, on a tap ──────────┘    by alias, a slot of its own
```

**`douglas-secretary`, a service of its own**, and the reason it is not
part of `douglas-voice`: the pipeline's user "holds every key he has and writes the
record his memories are made from"; it is restarted at every update, which
would end a meeting in progress; and hours of other people's speech should
be somewhere the program that reads the web cannot open. Its two doors are
the permission: the owner's (through douglas-agent) does everything; the
pipeline's can hand over house audio and nothing else. Douglas himself has
no door to it in Phase 1. The transcribing is not its own work: it asks for
it, as the next section says.

### The GPU worker

Fleet infrastructure. Secretary Mode is one of its users and drawing is the
next one named. The face is not one of them: it stays a program of its own
that the owner starts and stops, and the worker only watches it (D9, D10).

*Built, and tested without the machines; see "What is built, and what that
shows".*

```
      Douglas                                   the workstation: Windows or Linux, always one of them
                                            ┌──────────── douglas-gpu, the worker ───────────────┐
douglas-secretary ─┐  consumer.sock         │ :9113  hello · health · capabilities · jobs · hold │
 (drawing, later)  ├─► douglas-compute ════►│  the gate   someone waiting > work that can wait   │
                   │   the ledger: each job,│  the card   memory, load, what it gives way to     │
Mission Control ───┘   its pieces, its tries│  engines, each a process of its own:               │
 (douglas-agent)       the spool: its input │    transcribe   faster-whisper, CUDA               │
   owner.sock             │                 │    image        later                              │
                          └► the CPU lane   └───────────────────────┬────────────────────────────┘
                             on Douglas:                 watches, never starts or stops
                             the same                               ▼
                             engine file         douglas-avatar :9112, the owner's, as today
```

**Three parts.**

- **`douglas-gpu`, on the workstation** (`gpu/douglas-gpu.py`, standard
  library only, the same file under both systems). It owns the door, the
  token, the card's readings and the rule for who has the card. It does no
  model work itself: each kind of work is an **engine**, a process of its
  own in the Python it needs, spoken to over its standard input and output
  (`gpu/douglas_engine.py`), not over a port. An engine that crashes or
  hangs takes nothing with it, and the only sure way to have a card's
  memory back is for the process that held it to end. It keeps nothing: no
  queue, no file of what it was sent, no result once it has been answered.
  The workstation is a machine that can be replaced.
- **Engines.** `transcribe` (`gpu/engines/transcribe.py`): `faster-whisper`
  with segment and word times, loaded at the first job and gone when idle.
  It stops at a boundary when told to and says how far it got, which is
  what lets a job go on elsewhere. `image` is a place kept, not a thing
  built. **The face is not an engine.** `avatar/douglas-avatar.py` is
  unchanged, on its own port with its own token, started and stopped by
  the owner as before; the worker asks its `/health` and stops everything
  else while it is drawing.
- **`douglas-compute`, on Douglas** (`douglas/douglas-compute.py`, the rules
  in `douglas/douglas_compute.py`). A user of its own. It owns the ledger,
  the scheduling, the retries and finding the worker. It decides where a
  job runs (the card, or Douglas's CPU), sends it, keeps each piece of the
  result as it arrives, and is what still knows the job when the
  workstation comes back as the other system. D7.

**Not proposed:** moving his recogniser for spoken turns, his voice or his
model to the card. A turn must not depend on a machine that restarts into
another system. They stay on Douglas.

**The same door under both systems.** A Bearer token in a header
(`GPU_TOKEN`, its own: the face's token opens the face and nothing else).
Loopback and tailnet addresses only (`100.64.0.0/10`, `fd7a:115c:a1e0::/48`,
and whatever `GPU_ALLOW` adds). It answers and never calls, and it holds
none of Douglas's tokens. The answers have the same keys under both
systems; a test holds them to that.

| Route | What it is |
|---|---|
| `GET /hello?nonce=` | no token: which machine this is (the card's own id), which system, this start's id, and an HMAC over the nonce made with the token. So whoever is looking for the worker never shows the token to something that has not proved it holds it |
| `GET /health` | which system, the card (name, driver, memory in all, used and free, load, temperature), each engine (state, what it loaded, why it failed), the face (there, drawing), the lane (open, or why not: the word is part of the contract), the job in hand, and the thresholds, with whether anybody has measured them |
| `GET /capabilities` | the kinds of work it can do now, each with its model, the memory it needs and the speed last seen |
| `POST /jobs` | one piece of work: `X-Job` (Douglas's id), `X-Kind`, `X-Priority`, `X-Params`, `X-Max-Hold`, and the input as the body. Refused with the reason (409), or a stream of JSON lines: accepted; results as they are made; `held` while it waits for the card; then done, failed, gave up (and how far it got) or cancelled. The caller going away cancels it |
| `POST /hold` | someone is talking to him: work that can wait stops at its next boundary for the seconds given |
| `POST /jobs/cancel` | by `X-Job` |
| `POST /engines` | the owner's switch on this system: shut or open the lane, stop or start an engine |
| `GET /metrics` | the card under the four names `GpuBridge.cs` uses, so the panel's gauges can read it under Linux as they read the sim agent under Windows |

**Who has the card.** In this order, and a lower rank stops; nothing shares:

1. *The face*, when the owner has it running. The worker does not start
   it, stop it or queue it: it sees that it is drawing and gets out of the
   way.
2. *Work someone is waiting for* (`interactive`). Never made to wait: it is
   taken at once, putting background work aside, or refused, and Douglas
   does it on his own CPU.
3. *Background work* (`background`): a meeting's transcript.

The lane is shut, and says why, for (in this order): the owner's switch on
that system (`shut`); a program of the owner's that it gives way to
(`yield`: `GPU_YIELD_TO`, the simulator and the games); somebody else's load
on the card, by its use and by memory that is not ours (`foreign`); the face
drawing (`face`); a conversation (`hold`); and the moments after a turn
(`listening`). The first three last, so a job held for one of them is given
back to Douglas at once and not kept waiting.

*The thresholds are not set.* What counts as somebody else's load, how
much memory to leave, how long "busy" has to last: none of these has a
default. Until `tools/gpu-bench.py` has been run on the card with the
simulator and the face on it, the rules that need them are off, `/health`
says `measured: false`, and Mission Control shows "not measured on this
card yet". Giving way to the named programs needs no threshold and works
from the first day. D9.

*Memory.* An engine is started only if the card's free memory, read at that
moment, covers what the engine was measured to need and the reserve.
Otherwise the job is refused (`no room`) and Douglas decides. Idle engines
end.

**The ledger, on Douglas.** A job is a row: the caller's own id, a group
(a recording, say), kind, rank, state, lane, the tries on each lane, sizes
and timings. Its input is kept in a folder only this service can read
(0700) until the job is over, and removed then. Each piece of the result
is kept as it arrives. What the owner asked for, and how each part is met:

- *One id is one job.* The same id again, with the same input, is the job
  that is already there; with another input it is refused.
- *Private stays here.* A job marked private is done on Douglas's CPU and
  is never sent, whatever its rank. D8.
- *Where it runs.* Work someone is waiting for goes to the card if the card
  will have it this moment, and to the CPU at once otherwise. Background
  work waits for the card while the card is doing our own work, and for
  `COMPUTE_WAIT_S` (three minutes, longer than a change of system) while
  the card is away or given over to something else; then it is done here.
- *The CPU lane* is the same engine file, run from the Whisper venv on
  Douglas, one job at a time, standing aside while someone talks. It is the
  fallback, not a second implementation.
- *Finding the worker.* Every machine `tailscale status` lists as online
  is asked at `/hello` who it is, with any addresses named in
  `COMPUTE_WORKERS`. One that proves a token Douglas holds is the worker.
  It is known by its machine, the card's own id, so the workstation's two
  names on the tailnet are one worker and not two. Something that answers
  and cannot prove the token is noted, shown, and sent nothing.
- *A change of system.* The stream of the job in hand breaks. What had
  come back is already kept. The job goes back to the queue; when the
  worker answers again its start's id is new and its system may be the
  other one, which is noted as that. The job is sent again **from the end
  of its last piece**: the sound is cut there, and the times of what comes
  back are moved to where they are in the whole. A recording is not begun
  again because the workstation restarted.
- *Bounded tries.* Three on the card, two on the CPU. Being refused, held
  or put aside for someone is not a try. An engine that says the input
  itself is bad is not asked again on that lane. Then the job is failed,
  with its reason.
- *Douglas restarting.* What was running is queued again from what was
  kept. An input with no job, and a job with no input, are cleared.
- *Forgetting.* `forget` removes a job, its input and every piece. What is
  finished is removed by itself after `COMPUTE_KEEP_H` (72 hours). **The
  pieces are words**, so this folder is closed to everything but this
  service, the door Mission Control uses is given none of them, and
  nothing of them is in a journal. Douglas himself has no door to it.

**Two switches, and whose they are.** `card` is kept on Douglas and holds
whichever system the workstation is in: off, everything is done here.
`lane` is the worker's own, kept on the workstation for the system it is
in: shut, it takes no work under that system. Both are on the owner's
screens and nowhere Douglas can reach.

**Starting by itself.** D10.

- *Linux*: `douglas-gpu.service`, a system unit, a user of its own
  (`douglas-gpu`), `Restart=always`. `gpu/setup-linux.sh`.
- *Windows*: a scheduled task at startup, `DouglasGpuWorker`, restarted
  when it fails, with no time limit, under a standard local account of its
  own (`douglas-gpu`) that is not shown on the sign-in screen and is not
  an administrator. `gpu/setup-windows.ps1`, which also writes the firewall
  rule for the tailnet's addresses. **No automatic sign-in is switched on
  for it.** If CUDA turns out not to run with nobody signed in, that is
  reported and the owner decides; it is not worked round.
- *The face* keeps the life it has: it wants a desktop and starts when the
  owner signs in or starts it. The worker running before that, and
  without it, is the point of the separation. (Under Linux, as since
  written, the face is a unit of its own that the owner starts and stops
  and that is not set to start at boot: "As built", below. The worker
  still neither starts nor stops it.)

**Native CUDA on both.** No WSL and no containers. Each system gets a venv
for the transcription engine with `faster-whisper` and NVIDIA's cuBLAS and
cuDNN wheels; the model is fetched once, at setup, and engines run with
the hub switched off, so a job fetches nothing and nothing is sent to
anyone.

**The face under Linux is a deliverable of its own**, and nothing above
waits for it. It has never run there:

1. The driver: one that knows the 50 series, NVIDIA's kernel module loaded
   and not nouveau, signed if Secure Boot is on.
2. Python 3.10 beside the system's, and the lock resolved again for Linux
   and committed as a second file: the Windows freeze names Windows-only
   packages.
3. Ditto at the pinned commit with the same changes Windows has. Those are
   on the Windows disk only. `avatar/export-ditto-patch.ps1` writes them
   out as `avatar/patches/ditto-windows.patch` with the commit they are
   against, to be committed, so that both systems apply the same one.
4. The engines built there with `ditto_build_trt.py`. An engine belongs to
   the TensorRT build, the system and the card that made it: none is
   copied.
5. The portrait copied over (it is not in git), `ffmpeg` from the
   distribution, `avatar.env` with the same token and port.
6. `bench/ditto_bench.py` and `bench/service_bench.py` run, and the results
   committed beside Windows'; and the same speech rendered under both and
   compared, picture for picture. The face is offered under Linux when it
   meets the bars it met under Windows, and not before.

**As built** (`avatar/setup-linux.sh`, `avatar/douglas-avatar.service`,
`avatar/bench/frames.py`, and `X-Seed` in the service), step by step, and
where it is not the plan above. `avatar/README.md`, "Under Linux", has the
commands. **None of it has been run on the workstation.**

1. *The driver* is asked after and not installed: the installer asks
   `nvidia-smi` for a card and begins nothing that needs one where it does
   not answer. Which driver, the kernel module and its signing are still
   the owner's, and still unknown.
2. *Python 3.10*: the system's where it has one; where it has none, a
   build of 3.10.20 (python-build-standalone, release 20260718) fetched
   from its release and taken only if its SHA-256 is the one the installer
   carries. No package source is added to the system. **The second lock
   is not there yet**, and cannot be made without the workstation: the
   first install takes Windows' list without the two packages only
   Windows needs (`pyreadline3`, `colorama`), from the same two extra
   indexes, and writes what it then installed as
   `requirements-ditto-linux.lock.txt`, to be committed from there. Once
   that file is in the checkout, it is the list. Python 3.10 passed the
   end of its life in October 2026; it is kept because it is what Windows
   runs, and moving both is a later change.
3. *Ditto and the changes.* The patch and the commit it is against
   (`c3e47ee`) are in `avatar/patches/`, and that folder's note says what
   the patch holds: nothing in it is Windows' own. The installer clones
   Ditto at that commit and applies the patch whole. A checkout already
   there is taken only if it differs from that commit by nothing or by
   exactly the patch (`git patch-id`); anything else is somebody's own
   change, is left alone, and nothing is built on it. The checkpoints
   come from Hugging Face at the revision Windows has (`e4a2f60328ee`),
   fetched as the service's user by a tool kept out of the environment
   the face runs in.
4. *The engines* are built there by `ditto_build_trt.py`, as the service's
   user, and none is copied. What they were built with (the TensorRT, the
   card) is written beside them; when that is no longer what is there,
   the installer says so and builds again only when asked
   (`AVATAR_REBUILD=1`).
5. *The portrait* is copied from where the owner says
   (`AVATAR_PORTRAIT_FROM`). *The token* is Windows' when it is given
   (`AVATAR_TOKEN=`), and is kept in `/etc/dualboot/avatar.token`; given
   none, one is made and said once, with the two ways of making the
   systems agree (the installer again with Windows' token, or this one
   put on Windows, node1 and Douglas). `avatar.env` has the same port and
   Windows' settings with this system's paths. **`ffmpeg` is not taken
   from the distribution**: the loops are written through `imageio`, and
   the `imageio-ffmpeg` the list pins carries one of its own for Linux.
   That was seen here, with the stand-in renderer and no `ffmpeg` on the
   PATH, and not on the workstation; if the journal there says a loop
   could not be written, the distribution's is one command away.
6. *The benches* are as they were, and are to be run there; nothing has
   been. **Picture for picture needed something the plan did not have.**
   Ditto samples its movement from noise it does not seed, so two
   drawings of one speech are never alike, on one system or two, and
   comparing them would have measured the noise. `POST /render` therefore
   takes a seed (`X-Seed`, for the bench and for nothing a screen does);
   `bench/frames.py` sends it, keeps what is drawn, and says how far
   apart two drawings are, pair by pair, in dB. The order is Windows
   against itself, Linux against itself, then one against the other.
   **No bar has been chosen**: there is nothing to choose one from until
   those have been run, and what a seed leaves between two drawings by
   the real renderer on one system is itself not known.

And what the six steps did not foresee:

- **A unit, not a window.** Under Linux the face is
  `douglas-avatar.service`, under a user of its own (`douglas-avatar`)
  that can write one folder, reached from that machine and the tailnet
  only, and unable to read the GPU worker's settings or either token
  file. The installer starts it once, to see that it draws, and **never
  sets it to start at boot**: stopping it is the off switch, as closing
  its window is under Windows, and enabling it is the owner's to say.
  The worker neither starts nor stops it, as D10 has it.
- **The worker is told where the face is.** Where the GPU worker is
  installed on that system and its `gpu.env` names no face, the installer
  writes `GPU_FACE_URL` and `GPU_FACE_TOKEN` there, so that the worker
  watches the face and gives the card up while he is being drawn. A
  `GPU_FACE_URL` already there is the owner's, and is left.
- **The device nodes.** A unit that may not become root cannot make the
  device nodes CUDA wants where nothing else has made them. Both units
  (`douglas-avatar`, and `douglas-gpu`, which gained the same line) have
  systemd run NVIDIA's helper for that, as root, before they start; where
  the helper is not installed, that is no error. Untried.
- **One workstation, two names.** It is one machine on the tailnet as
  Windows and another as Linux, and the screens were told one address.
  `AVATAR_URL`, in node1's `boot.env` and Douglas's `voice.env`, may now
  hold several, with spaces between. Every request goes to the address in
  use; when that one cannot be reached, the next asking tries the next,
  so one asking never waits for two; an HTTP error is an answer and moves
  nothing. One address is still one address.

### Secretary Mode

**A session** has an id the client makes (so "start" sent twice is one
session), a scope (`phone` or `house`), the consent given, and a timeline of
pieces, pauses, bookmarks and gaps. Timestamps are wall time from the start,
so a pause or a gap is a hole in the timeline and nothing after it drifts.

**Starting.** RECORD is a latched button behind one sheet: who is present
has been told and agrees, held to confirm (`wireHold`). The service refuses
a start without it. One session at a time, the whole house over.

**While it runs.** The strip carries `REC 00:41:07` on every surface
(panel, phone page, app), from the service's own clock, not the client's.
DougVoice's LCD and LED say RECORDING, and a house session begins and ends
with a tone: the indicator is the service's doing, so that a start from any
program on node1 (which the deck trusts as the panel) is seen and heard like
any other. PAUSE, RESUME, BOOKMARK (a time, and a word or two if typed),
STOP, and CANCEL (held; discards everything).

**Douglas is silent.** No reply is spoken anywhere, no notice is said aloud
(they wait), the remote speaker and the face are not used, the wake word is
not listened for, and push-to-talk is refused with the reason. A typed
question is still answered, in writing. A paused meeting is still a
meeting: the same holds.

**Pieces.** 16 kHz mono PCM, about 20 s each: every piece stands by itself,
its place in the timeline is exact, and one lost is one gap. (An hour is
115 MB. Opus would be a tenth of that, but a recorder's chunks are not
decodable apart, and a lost one takes what follows with it. FLAC per piece
is the later saving.) Each is written to the device's own storage first
(IndexedDB on the page, the app's files), sent when the link allows, and
dropped from the device when the service says it has it. The service takes
a piece only at the number it expects and answers with that number, writes
it through to the disk, and counts staged audio against a quota.

**Interruptions.** Link down: recording goes on, pieces queue, the strip
says how many wait. Page reloaded or app killed: the session is still on the
device; on return it offers RESUME, FINISH or DISCARD and never resumes the
microphone by itself. Service or Douglas restarted: the session and its
pieces are rows and files; uploads carry on. A session with no piece for ten
minutes is shown as interrupted on every screen. At two hours a notice asks
whether it is still wanted; at four it stops itself.

**From the house.** For a session begun at the panel the pipeline, which
already receives DougVoice's stream, hands it to the service in the same
pieces. A drop of the link is written into the timeline as a gap with its
length. How well two small microphones hear a room is not known: it is
measured before this is offered (see the sequence).

**Afterwards**, as jobs, each standing aside while someone talks to him:

1. *Transcribe.* The service cuts the audio at silences (VAD) into spans of
   five minutes at most and asks `douglas-compute` for each as a job. What
   comes back is segments and words with their times, and which lane made
   them. On the card: `faster-whisper` in half precision, the model chosen
   by measurement there (`large-v3-turbo`, `large-v3`). On Douglas's CPU,
   when the card cannot be had: the same engine from the existing venv,
   with a smaller model (`small` as now, `distil-large-v3`) and a bounded
   number of threads. Never the `:10300` service, which stays free for
   turns. A session marked private is never sent off Douglas (D8).
2. *Diarize* (optional, off by default): sherpa-onnx, no torch and no
   account anywhere; on the CPU first, and a job for the card once the
   worker is there. Speakers are "Speaker 1", "Speaker 2". A name is only
   ever one the owner typed.
3. *Summarize*, in parts, with whatever model is loaded. The window is
   sized from the server's own `/props`. Each part of the transcript yields
   items as JSON at temperature 0: discussion points, decisions, action
   items, open questions, each with the times it rests on and the words it
   rests on. The parts are merged, and the executive summary is written
   from the items, not from the transcript. Requests name a slot of their
   own (as `WORK_SLOT` does for jobs), and stop the moment someone speaks.
4. *Check*, by program, not by the model. An item with no time, or a time
   not in the transcript, is dropped. An item whose telling words are not in
   the lines it cites is dropped (`grounded`). An owner is kept only if the
   name or speaker is in those lines; a deadline only if a date or time is.
   "We should probably" is a discussion point, not a decision. What was
   dropped is counted and shown, so that a summary that lost half its items
   says so.

The result: the transcript with times (and speakers, if asked for), the
executive summary, discussion points, decisions, action items, open
questions, suggested reminders and follow-ups, and candidate memories. Every
line of the summary opens the transcript at its time.

**What needs a yes.** Nothing leaves the session by itself. Candidate
memories and suggested reminders are a list in the session, kept there as
long as the session is. Each is approved, edited or dismissed on the
owner's screens (the panel or the phone, never a chat page), one at a time.
An approved one is written through the **owner's** door of the memory by
douglas-agent, as the owner's own note, with the meeting it came from in its
text; a reminder becomes a `task` there. Nothing is sent to anyone and no
other tool is called: there is no external action in Phase 1 to approve.
The transcript and the summary are never written to `transcript.jsonl`.
Later, a read-only `notes` tool can let him answer "what did we decide on
Tuesday": its lines in the record are then marked, as a camera's are, so
that the memory pass leaves them alone, and it is not offered on the chat
page's, the editor's or ChatGPT's line.

**Keeping and deleting.** `/var/lib/douglas-secretary`, 0700, a user of its
own, no network, hidden from every other unit. Audio is kept 7 days after
the transcript is made, a transcript and summary 90, both set in
`secretary.env`, and "delete the audio once transcribed" is one of the
settings. DELETE (held) on a session removes its audio, transcript, summary
and candidates, cancels its jobs in the queue, and leaves one line saying
that a session of that date was deleted. Memories already approved are the
memory's, and are removed there. Audio sent to the card goes by
`douglas-compute`, inside the tailnet, and is in memory there for the
length of the job: it is not kept on the workstation.
A session can be marked **private**: no candidates are made for it, and it
is deleted at the shorter of the two times. Nothing starts a recording but
a person at a screen: no schedule, no calendar, no voice command.

### Wake word

**Where it listens.** Recommended: on Douglas, against the stream DougVoice
sends today. In stream mode the satellite announces a pipeline that begins
at the wake stage, which is Wyoming's own way of saying the server does the
detecting. The pipeline feeds the stream to a small detector on loopback
while nothing else has the microphone, keeps the last two seconds in memory
only, and on a detection opens a turn with that pre-roll in front of it.

| | On Douglas, against the stream | On the Pi (wake mode) |
|---|---|---|
| Pre-roll | yes, in memory | not in satellite 1.0.0 |
| Push-to-talk from panel, phone, button | unchanged | needs a new path to the Pi |
| Not waking himself | the pipeline knows when he speaks, on either speaker | the Pi cannot know of the workstation's speakers |
| Cooldown, sensitivity, arbitration | one place | each Pi |
| Installs | `openwakeword` with onnxruntime, which has wheels for Douglas's Python | `wyoming-openwakeword` needs `tflite-runtime-nightly`, which has an ARM wheel for Python 3.11 and none for 3.12 or 3.13 (nor for Douglas's 3.12) |
| Room audio on the network | as today: always, inside the tailnet | only after a detection |
| Cost | a few percent of one of sixteen cores (to measure) | about 150 MB of the Zero's 512 MB |

The last row but one is the honest cost: the stronger privacy is on the Pi.
It is also no change from today, since stream mode is the default and the
audio is dropped on arrival. Both stay possible per satellite; the
arbitration and the gating are the pipeline's either way. D1.

**The word.** There is no "Hey Douglas" model. openWakeWord trains one from
synthetic speech: an hour or so on a GPU, some tens of gigabytes of public
negative audio, and no recording of anyone. The 5060 Ti can do it once.
Then it is tested against the owner's real voice and a threshold chosen
from the curve. Until it exists the path is built and measured with a stock
word (`hey_jarvis`). Nothing is trained from the house's audio, and the
detector's own `--output-dir` (which saves what it hears) is never set.

**A turn by voice.** Detection → refused if muted, recording, inside the
cooldown, or he is listening or thinking → a short tone and the LED →
listening, with the pre-roll → the end of the utterance found by VAD
(`pysilero-vad`, which the Whisper venv's pinned version brings with it): 0.8 s of quiet after speech, 5 s with
no speech at all, 20 s at most → the turn as now.

**Not waking himself.** While he speaks, and for a moment after, a
detection is counted and not acted on. There is no echo cancellation on the
Whisplay and none is promised: cutting in on him is by button, as now.
Cutting in by voice is a later setting, to be tried only with a measured
false-accept rate while he talks.

**Mute.** A long press on DougVoice's button, or MUTE on a screen. On the
Pi it switches the codec's capture off (ALSA), so silence is what leaves
the device; the pipeline also drops what arrives. The LCD says MUTED and
the LED is red. It survives a restart.

**Standby keeps nothing.** The pre-roll is a ring in memory, overwritten
every two seconds. Nothing is written, logged or sent to the recogniser or
the model until a detection is accepted. The journal has counts.

**As built** (`douglas/douglas-wake.py`, `wake-setup.sh`, and `Ears` and
`WakeLink` in the pipeline), and where it is not the plan above:

- The detector is a service of its own, `douglas-wake`, on loopback, in a
  Python of its own; the pipeline stays on the one Ubuntu ships. The
  pipeline refuses a detector that is not on loopback. `openwakeword` 0.6.0
  is installed without its dependencies, because it asks for
  `tflite-runtime`, which has no build for Python 3.12 or later and is not
  used; the three model files are fetched from its release and checked
  against hashes in the installer.
- **Where an utterance ends is found by level, not by a VAD model.** The
  pipeline measures loudness against the room's own floor: 0.8 s of quiet
  after speech, 5 s of none, 20 s at most. Less than a quarter of a second
  of sound does not end a turn at the first pause (it may be the word's
  own tail, and whoever said it may be drawing breath); if nothing follows
  it goes to the recogniser at five seconds, since it may have been
  "stop". It was the way to keep the pipeline on the standard library and
  to have something to measure. If a real room shows it is not good
  enough, `pysilero-vad` goes behind the same two calls.
- **No tone.** A detection lights the face (the satellite is told
  `voice-started`, as on a press) and says nothing. A tone is a setting to
  add once it has been heard on the real speaker.
- **Mute is on the screens, and at the pipeline.** Not a long press on
  DougVoice's button (anyone in the room could lift it), and not at the
  codec: DougVoice goes on sending and the pipeline drops it. Muting the
  capture on the Pi itself, so that silence is what leaves the device, is
  still worth doing and needs the device to try it on. Muted, the LED is
  dark, not red: red is a recording's.
- What followed the word is kept by arithmetic on the detector's own
  clock: it says how far into the stream the word ended, the pipeline
  knows how much it had sent, and the difference is taken from the ring.
  Tested with the stand-in to the sample. **The real model names that
  moment late**: 0.10 to 0.28 s after the end of a synthesised "hey
  jarvis", across eight voices. Taken at its word, the pipeline lost the
  start of anything said in the same breath, and threw "hey jarvis stop"
  away as silence. So the turn begins 0.3 s before the moment named
  (`WAKE_BACK_S`), and that much is weighed with the rest. Run again
  with the real detector behind the real pipeline: the question, "stop",
  and a sentence after a second's pause each reached the recogniser
  whole. Whether a first word is ever clipped for a real speaker is one
  of the bars and has not been measured; `WAKE_BACK_S`, and
  `WAKE_SETTLE_S` for a model that names the moment early, are what to
  move if it is.
- `douglas-wake.py score` runs the detector over recordings and says how
  many times it heard the word and how sure it was: the tool for the
  false-accept and false-reject bars, on the owner's own voice.

### Audio state

`voice.json`'s `state` stays exactly as it is: `idle`, `listening`,
`thinking`, `speaking`. Beside it goes `audio`, written by the same
heartbeat and passed on by the agent in a fixed shape:

```
"audio": {"mode": "standby", "mic": "wake", "muted": false, "wake": true,
          "session": {"id": "...", "scope": "house", "state": "recording",
                      "elapsed_s": 2467, "waiting": 0},
          "jobs": {"transcribing": 1, "summarizing": 0},
          "counts": {...}}
```

The house microphone has one holder at a time, and the pipeline is the
only one that hands it over:

| Mode | Holder | Wake | Push-to-talk | He may speak |
|---|---|---|---|---|
| MUTED | nobody | no | refused: muted | yes (typed turns, notices) |
| STANDBY | the detector (nobody, if wake is off) | yes | yes | yes |
| LISTENING | the turn | no | cancels / stops | no |
| THINKING | nobody | no | refused, as now | no |
| SPEAKING | nobody | counted only | cuts in, as now | yes |
| RECORDING | the session | no | refused: recording | no |
| RECORDING_PAUSED | nobody | no | refused: recording | no |

Those seven exclude one another. TRANSCRIBING and SUMMARIZING are jobs and
run beside any of them, with two rules: both stand aside while the state
is listening, thinking or speaking; and summarizing never runs while a
turn is with the model. STANDBY with the wake word off is today's idle:
with nothing switched on, nothing changes.

Into RECORDING from STANDBY, MUTED (after unmuting, asked) or SPEAKING
(which it ends); not from LISTENING or THINKING, which are refused as busy.
Entering it bumps the turn number, so a reply still being voiced is stale
and is not played, and a phone's waiting reply is dropped.

The same in one module, `douglas/douglas_audio.py`, with no I/O in it,
loaded from beside the pipeline as `douglas_capabilities.py` is: the table,
the transitions, the cooldown, and "which satellite answers". Arbitration
is there from the start with one satellite in it: detections inside 0.5 s
of each other are one, the loudest pre-roll wins, the others are told
nothing.

On a phone the microphone is the phone's: its HOLD TO TALK is disabled
while it records, and its audio session stays in recording, so nothing of
his is played there.

**As built** (`douglas/douglas_audio.py`, and `Ears` in the pipeline):

- The shape is smaller than the one above, and carries nothing that names
  a meeting: `{"mode", "mic", "muted", "wake", "word": "off"|"on"|"away",
  "session": {"scope", "state", "fed"}, "counts"}`. `word` is whether the
  detector is answering; `fed`, for a meeting with the house's
  microphones, whether its sound is reaching `douglas-secretary`. The id,
  the time and the jobs are the secretary's and the ledger's to say, and
  the screens have them from there.
- **A recording is refused only while he is listening**, not while he is
  thinking. A meeting that begins while he is thinking or speaking ends
  what he was about to say: it is not spoken, and a typed turn is answered
  in writing. Listening is different because someone is in the middle of
  saying something to him.
- The pipeline learns of a recording from a small file `douglas-secretary`
  writes, read four times a second, and believes it for a short while
  only: a service that has died does not silence him for good.
- Arbitration is there with one microphone in it, as planned.
- **No tone** at the start or end of a meeting with the house's
  microphones. What says so in the room is DougVoice's face: RECORDING, a
  red disc and a steady red light.

### What is watched

No store of readings is added; there is none in this house. Counts and
last-values go where `heard` and `paging` go: into `voice.json`, through
the agent's `/status`, onto the DOUGLAS surface.

- Wake: heard, accepted, refused by reason (speaking, cooldown, recording,
  muted), turns that came to nothing, time from detection to listening, the
  detector's CPU and memory.
- Secretary: sessions by state, pieces waiting, gaps, seconds transcribed,
  the real-time factor of the last job, summary time, items dropped by the
  check, disk used of the quota.
- The card and the queue (built: douglas-compute's `overview`, the
  agent's `/status` and `/compute`, deck-api's `/api/douglas/compute`, the
  DOUGLAS surface and the phone page): which system the workstation is in;
  the card's memory, load and temperature; each engine's state, there and
  on Douglas; the lane open or shut, and why, in words; whether its
  thresholds have been measured; jobs waiting and under way, how far each
  is and on which; what is being done on Douglas instead and why, and how
  many jobs went that way in the last day; the speed of each lane. The
  owner's two switches are beside it. No words: none comes through that
  door.
- The watch, for a meeting: the unit down; a session interrupted; a
  recording past two hours; the quota nearly full; a summary ready (which
  `push_watch` sends to the phone).
- The watch, for the card (built): the worker not answering for longer than
  a change of system takes; something answering as the worker that cannot
  prove the token; an engine that does not start, there or here; the card
  hot, by the worker's own reading under either system where the Pi has
  none; a job given up on; work that waits while nothing at all is under
  way. Work done on Douglas because a game has the card is not a notice:
  that is the card doing as it was told.
- Two entries in the list of what he can do, each with its five readings,
  and two switches under WHAT HE MAY USE.

## Hardware

| Machine | Proposed | Recommended |
|---|---|---|
| DougVoice (Pi Zero 2 W, Whisplay) | capture, wake | Capture, the tone, LCD/LED, mute. Wake detection only if D1 says the Pi. |
| Doug Prime (Pi 4, 4 GB) | capture, wake | Control and review on the panel. No microphone is recorded for it; it also draws 2560×720, runs deck-api, DougRing and a k3s. Second satellite when it has a USB speakerphone (which would bring echo cancellation the Whisplay lacks). |
| Douglas (Ryzen AI Max+ 395, 128 GB) | summarizing | Wake detection (CPU), VAD, summarizing (the model, its GPU), storage, the queue (`douglas-compute`), and transcription on the CPU when the card cannot be had. Whisper stays off his GPU: it is the model's, and ctranslate2 has no Vulkan. |
| Workstation (RTX 5060 Ti 16 GB eGPU; always on, in Windows or Linux) | transcription, diarization | The fleet's card, under both systems: the face (as now), transcription, later diarization and drawing, and the one-off training of the wake word. Not the conversation: his recogniser for turns, his voice and his model stay on Douglas. It gives way to the face first, and to the owner's own use of that desk (D9). |
| Phone | control, review | Also the microphone for a meeting, and the only one away from the house. |

## Sequence

Each step is tested by itself, changes nothing that is not switched on, and
is deployed only with the owner's word. Steps 1 to 4 (the card) and step 5
(the service) do not wait for one another; step 6 needs both.

0. **Probes** (below), run by the owner, on the workstation under each
   system as well. They settle D1 and the models, and say whether the
   Windows task can do its work with nobody signed in.
1. **The worker** *(built; to be installed)*: the door, health,
   capabilities, the card's readings, the gate, the switch, and the task or
   unit that starts it under each system. The face is not touched:
   `service_bench.py` is run again with the worker beside it and has to
   give the numbers it gave.
2. **The transcription engine** *(built against a stand-in; the real one
   to be proved)*, on the card under both systems and on Douglas's CPU.
   `tools/gpu-bench.py` then measures the card idle, with the engine, with
   the face and with the simulator, and prints the thresholds to put in
   `gpu.env`. Until then the rules that need them are off.
3. **`douglas-compute`** *(built; to be installed)*: the ledger, the lanes,
   finding the worker, the hold from `voice.json`, the wait and the CPU,
   and going on after a change of system. Tested against the real worker
   run twice over as the two systems; then run against the workstation
   through a restart into each.
4. **The face under Linux** *(written; to be installed and measured)*, a
   deliverable of its own ("The face under Linux is a deliverable of its
   own", and "As built" there). Nothing below waits for it.
5. **The service** *(built; to be installed)*: sessions, pieces, keeping
   and deleting, the two doors, the agent's and the deck's routes.
6. **Transcription for a meeting** *(built against the stand-in
   recogniser)*: spans, jobs, and times put back together across spans.
   `tools/secretary-eval.py`, which is to measure speed, accuracy and what
   a turn costs while it runs, **is not written**: everything it would
   print needs the real recogniser, which could not be fetched here.
7. **Summary and check** *(built)*: the check is tested against a model
   that lies on purpose. How faithful the real model's notes are on
   scripted meetings is not measured.
8. **Screens, phone first** *(built; run in a browser here)*: the page
   records, spools and resumes; panel and page show the mark, the meeting,
   the transcript, the summary and what waits for a yes; approve, dismiss,
   delete; and a meeting saved as a PDF.
9. **Audio state** *(built)*: `douglas_audio.py`, the `audio` object, the
   refusals. Every voice test that was there passes unchanged.
10. **House recording** through DougVoice *(built, and off:
    `SECRETARY_HOUSE=1` is the owner's to set)*, from the panel and the
    phone page. A real room has not been recorded and scored, which the
    plan put first; that is the first thing to do with it on Douglas.
11. **Wake, on a stock word** *(built; to be installed)*: detector,
    pre-roll, where an utterance ends, gating, counts, installer. No VAD
    model and no tone: see "As built" under the wake word.
12. **"Hey Douglas"**: trained on the card, scored on the owner's voice,
    threshold set. Not begun: it needs the card.
13. **Mute** *(built on the screens and in the pipeline; not at
    DougVoice's codec or button)*.
14. **The app**: background audio, file spool. Needs a Mac and a build.
15. **Diarization on the card; drawing on the card, behind the same door; a
    second satellite.**

## Tests

In the house style (plain scripts with `check`, picked up by the workflow's
globs; `node` for the panel's modules; jest for `phone/src/lib`):

| Covers | Where |
|---|---|
| Session lifecycle, every transition and refusal | `douglas/test_douglas_secretary.py`, `douglas/test_douglas_audio.py` |
| A piece twice, out of order, cut short; link down ten minutes; service killed mid-piece; client gone; restart with a job running | the same; `pi/deck-api/test_secretary.py` |
| Microphone contention: wake, press and record racing; two starts; a start while thinking | `test_douglas_audio.py`; `test_douglas_voice.py` (the pipeline with a fake satellite) |
| Wake false accepts and rejects (gating, cooldown, arbitration, with scripted scores) | `test_douglas_audio.py` |
| Not waking himself while speaking, on either speaker | `test_douglas_voice.py` |
| Times: a gap, a pause, a bookmark land where they were | `test_douglas_secretary.py` |
| A hallucinated action item, owner, deadline or decision is dropped; a meeting with none yields none | the same, with a model that lies on purpose |
| No memory without a tap; exactly N after N; nothing in `transcript.jsonl`; a chat page's yes counts for nothing | the same, against a real `douglas-memory` in a temp directory |
| Jobs stand aside; a turn during summarizing is answered | the same, with a fake `voice.json` and model server |
| What exists today | the existing suites, unchanged; `dougvoice/test_dougvoice.py` gains the new faces |
| Screens: the count, the queue, resume after reload | `tests/test_deck_ui.mjs` (`js/secretary.js`), `phone/__tests__/secretary.test.ts` |
| The worker, with a stand-in engine and a scripted card (no GPU, as the face's own tests have none): who may ask and from where; the proof at `/hello`; what health and capabilities say, and that they say it with the same keys under both systems; background work stops when the face draws and goes on after; a hold, and a hold running out; giving way to a named program and to somebody else's load; no room; someone waiting puts background work aside; an engine that dies is started again, more slowly each time; idle engines end; the caller gone is a cancel; nothing written, and no words in the journal | `gpu/test_douglas_gpu.py` (161 checks) |
| The queue, with the real worker run twice as the two systems of one workstation: one id is one job; a private job never leaves; two addresses are one worker, and something that cannot prove the token is sent nothing; a change of system in mid-job, and the transcript the same as one made in one go, the second system sent only the rest; the wait, then the CPU; someone waiting is not kept waiting; giving way to a game; a conversation; bounded tries; the service itself restarted with a job running; forgetting; no words and no tokens in any journal or at the owner's door | `douglas/test_douglas_compute.py` (202 checks) |
| Both Linux installers against stand-ins for `systemctl`, `useradd`, `nvidia-smi` and `tailscale`: files, modes, the token minted once and kept, a second run changing nothing, `off`, a machine with no card; the installed worker started and given a job; every setting an installer writes is one its program reads, and both systems' installers write the same ones | `tests/test_gpu_setup.sh`; the PowerShell ones are held to ASCII by `test_ps1_encoding.sh` and are otherwise **not run anywhere yet** |
| The tool that measures the card: its arithmetic, and a whole run against the real worker with a scripted card | `gpu/test_gpu_bench.py` (25 checks) |
| The card on Mission Control: the agent's relay, the short of it in `/status`, the watch's rules, and a real `douglas-compute` behind the owner's door; deck-api's routes; what the screens make of every state | `douglas/test_douglas_agent.py`, `pi/deck-api/test_douglas_routes.py`, `tests/test_deck_ui.mjs` |
| The face, unchanged | `avatar/test_douglas_avatar.py` as it is |
| The face's installer for Linux, run into a scratch folder with stand-ins for what changes a machine and for what is not here (the card, pip, PyTorch, the hub, the engine build), and a real git against a stand-in for upstream: what it puts where; the token given, kept, or made once; what the owner wrote kept across a second run; `off`; a machine with no card; the patch applied once, and only to a checkout that differs by nothing or by exactly it; the GPU worker told once; nothing ever set to start at boot | `tests/test_avatar_setup.sh` |
| The tool that holds two drawings against each other, and the seed, against the real service with a renderer that draws noise: one seed twice is the same to the last bit, and no seed is not; a drawing that began late, stopped early or is another size is said to be so; a bar that is not met fails | `avatar/test_frames.py` (it needs numpy and OpenCV; where they are not installed it says so and passes) |
| His face found at either of the workstation's names: the address in use; one that cannot be reached moving the next asking to the next, and not asked twice; an HTTP error moving nothing; one address as before | `pi/deck-api/test_avatar.py`, `douglas/test_douglas_voice.py` |

What needs real models is measured, not asserted in CI. The fixtures are
scripted meetings spoken by his own voices (Kokoro, Piper), so the truth is
known to the word and the second and nobody's speech is in the repository.
What needs the card is measured on it, under each system, and the results
committed as `avatar/bench/results` are.

## Acceptance

Proposed bars; the first run on Douglas sets the baseline and they are
confirmed or moved then, in the open.

| Measured | Bar |
|---|---|
| Wake detector idle | under 3 % of one core, under 200 MB |
| Wake latency, end of phrase to listening | 500 ms at p95 |
| False accepts | at most 1 in 24 h of household sound |
| False rejects, owner's voice at 2 m | 5 % quiet, 15 % with a television |
| Accepted while he speaks | 0 in 200 replies, his own name among them |
| First word clipped | 0 in 50 commands spoken without a pause |
| Transcription on the card | 15× real time or better, under each system; reported per model |
| Transcription on Douglas's CPU, the fallback | 5× real time or better; reported per model |
| The face while a transcript is being made | as it is alone: 25 pictures a second sustained, first picture within 500 ms at p95, no failed turn in 30 |
| From a hold, or the face taking the card, to the batch engine being quiet | 1 s at p95 |
| The face under Linux | the bars it met under Windows; and, reported, how far one speech drawn with one seed is from Windows' drawing of it, beside how far each system is from itself (`bench/frames.py`; no bar chosen yet) |
| A change of system with a job in hand | the job finishes; no segment lost and none twice; reported: how long until the worker answers again |
| The worker after a cold start of each system, nobody signed in | answering within 2 minutes (Windows: if D10's probes allow) |
| Work when the card cannot be had | done on the CPU after the wait that is set, and marked so |
| The worker idle | under 1 % of a core; no memory of the card beyond the face's |
| Word error on the scripted meetings | 10 % or under; reported for a real room |
| Segment start against the truth | 0.5 s median, 1.5 s at p95 |
| Summary items with a valid time | all |
| Unsupported action items, owners, deadlines, decisions | 0 on the adversarial scripts |
| Scripted decisions and actions found | 90 % |
| Summary time | reported per hour of audio |
| A turn while a job runs | tokens a second within 10 %, first word within 300 ms |
| Memories after a full run with no tap | 0 |
| Audio lost to a killed client | one piece at most; to a ten-minute outage, none |
| Push-to-talk, typed turns, `/hear` | as before, by the existing tests and timings |

## Blockers

1. **Nothing was measured.** No machine of the house is attached to this
   session. Every figure above marked as a bar is a proposal.
2. **Doug Prime has no recorded microphone**, and its headroom is unknown.
3. **DougVoice's Python is unknown.** If its OS is Trixie (3.13), the wake
   unit as written cannot be installed at all: no TFLite wheel exists.
4. **No "Hey Douglas" model.** A GPU hour, public data, then real-voice
   scoring.
5. **A phone in a pocket cannot record from a web page.** Background
   recording is the app's, and the app needs a Mac to build.
6. **The Linux half of the card is written and not installed.** No driver
   is recorded there; `gpu/setup-linux.sh` checks for one and installs
   none, and `avatar/setup-linux.sh` does the same. The face has never
   run there. Its changes to Ditto are in git now (`avatar/patches/`) and
   its installer is written; neither has been tried on the workstation.
   Until the face is installed and measured there, the workstation under
   Linux has transcription and no face.
7. **No echo cancellation** on the Whisplay; replies may come from the
   workstation's speakers.
8. **node1 trusts any local process as the panel**, so consent on a screen
   is not enough by itself: the tone and the lights are the service's.
9. **Law and workplace.** The sheet records that consent was confirmed; who
   may be recorded where is the owner's to know. Nothing records unasked.
10. **Starting before sign-in under Windows is unproven**: CUDA with no
    session, Tailscale left running with nobody signed in, and the task's
    account being allowed to run it. The owner's word is that automatic
    sign-in is not to be switched on for this; if it does not work, the
    worker under Windows is there from the first sign-in and the plan says
    so, and the CPU on Douglas carries the time before.
11. **Windows' Application Control** already refuses one of CUDA's DLLs on
    this machine (`avatar/README.md`). Whether it lets ctranslate2's load
    is not known. If it does not, the Windows engine is written on PyTorch,
    which is known to load there.
12. **Under Windows the card is shared** with the desktop, the simulator
    and games. The rule is settled (D9): background work gives way by
    itself, work someone waits for goes to the CPU, the face stays the
    owner's to start and stop. What is not settled is the numbers: no
    threshold is set until the contention has been measured on the card.
    The names in `GPU_YIELD_TO` are to be checked against `tasklist`.
13. **Two names for one machine** on the tailnet (to confirm). The worker
    is found whichever answers and known by its card, so nothing has to be
    named; whether the card gives the same id under both systems is the one
    thing that rests on, and `GPU_MACHINE` settles it by hand if not. node1
    still reaches the face by the LAN address, which the workstation has
    not always kept.

### Probes

```
# node1 (Doug Prime)
arecord -l; lsusb; nproc; free -m; uptime; vcgencmd measure_temp
# dougvoice
python3 --version; cat /etc/os-release | head -2; free -m; uptime
arecord -l; systemctl is-active dougvoice-wake; grep WAKE_WORD /etc/dougvoice/dougvoice.env
# douglas
/opt/wyoming-whisper/bin/pip list | grep -i -E 'whisper|ctranslate2|silero|^av '
curl -s 127.0.0.1:8081/props | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["default_generation_settings"]["n_ctx"], d.get("total_slots"))'
grep -E 'LLAMA_ARGS|WORK_SLOT' /etc/douglas/llama.env /etc/douglas/work.env; nproc; free -g
# workstation, Linux boot
head -2 /etc/os-release; uname -r; python3 --version; gcc --version | head -1
nvidia-smi; cat /proc/driver/nvidia/version; lspci -k | grep -A3 -i -E 'vga|3d'
nvidia-smi --query-compute-apps=pid,name,used_memory --format=csv   # is the desktop on the card
mokutil --sb-state; df -h / /opt /home
tailscale status --self; systemctl is-active flightsim-boot-agent tailscaled
gsettings get org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type
# workstation, Windows boot (PowerShell)
nvidia-smi --query-gpu=name,driver_version,memory.total,memory.used --format=csv
C:\DougAvatar\env-ditto\Scripts\python.exe -c "import torch; print(torch.__version__, torch.cuda.is_available())"
# (done: the changes to Ditto, written out by avatar\export-ditto-patch.ps1, are in avatar/patches/)
tailscale status --self; tailscale debug prefs | findstr ForceDaemon       # true: runs unattended
Get-CimInstance -Namespace root\Microsoft\Windows\DeviceGuard -ClassName Win32_DeviceGuard | fl *CodeIntegrityPolicyEnforcementStatus
Get-NetFirewallRule | ? { $_ | Get-NetFirewallPortFilter | ? LocalPort -eq 9112 } | ft DisplayName,Profile,Enabled
powercfg /a
# and one that needs a restart: a task at startup that writes torch.cuda.is_available() to a
# file, read after a restart with nobody signed in
```

## Decisions for the owner

- **D1. Where the wake word is listened for.** On Douglas against the
  stream (recommended: pre-roll, push-to-talk untouched, one place for the
  gating) or on the Pi (nothing leaves the device until a detection; the
  four gaps to close first).
- **D2. Silence during a recording.** Everywhere, push-to-talk refused
  (recommended, and the brief's words); or only on the device recording.
- **D3. The recording mark on the strip.** His accent colour, steady, with
  a dot and the count (recommended: the strip's red is the aircraft's); or
  red, as an exception.
- **D4. Keeping.** Audio 7 days, transcript 90, private sessions shorter;
  and whether the folder is encrypted at rest as well as closed.
- **D5. A service of its own**, `douglas-secretary`, as argued above.
- **D6. The app** in this work, or after it.

D1 to D6 are open: the owner has not answered them. What was built since
took each as recommended, so that the work could go on, and each can be
turned round:

- D1: on Douglas, against the stream. The Pi's own wake mode is untouched
  and still there.
- D2: silence everywhere, and push-to-talk refused, on every device.
- D3: his accent colour for the mark on the screens. On DougVoice itself
  the light is red, because a red light is what a recording has
  everywhere; that is an exception to say yes or no to.
- D4: 7 days, 90 days, a private meeting the shorter; settings, all three.
  The folder is closed to every other user and **not encrypted**.
- D5: a service of its own.
- D6: after this work. The app is not touched, and a phone records from
  the page.

D7 to D10 are settled, in the owner's words, and what was built follows
them:

- **D7. `douglas-compute` is a service of its own on Douglas.** *Approved.*
  "Douglas owns the persistent job ledger, scheduling, retries and worker
  discovery. The workstation is a replaceable compute worker, not a source
  of authoritative state." So the worker keeps nothing, and everything a
  job is lives in one database and one folder on Douglas.
- **D8. A meeting's audio may go to the workstation.** *Approved*, over
  authenticated connections on the tailnet, for transcription there.
  "Sessions marked private must remain on Douglas or the initiating
  device. Temporary worker audio must be deleted after successful
  processing. No external cloud transcription." So: a private job is never
  sent; the worker writes its input nowhere and empties the engine's
  folder after every job, however it ended; engines run with the hub
  switched off.
- **D9. What the card gives way to.** *Approved.* The workstation stays a
  machine for games and the simulator. Background transcription and
  diarization give way to them by themselves; work someone is waiting for
  falls back to the CPU when the card is not to be had; the face stays
  under the owner's hand; availability, contention, what is running and
  what fell back are on Mission Control. **"Benchmark actual contention
  before establishing scheduling thresholds"**: so no threshold has a
  default, and `tools/gpu-bench.py` is how they are set.
- **D10. Starting.** *Approved*: a dedicated account and a task at startup
  under Windows, systemd under Linux. "Do not enable automatic Windows
  sign-in merely to make the worker available. If the avatar requires an
  interactive desktop session, separate its lifecycle from the headless
  compute worker." So the worker neither starts nor stops the face.

And, with them: both systems are one resource and are found by
themselves; one workstation is never two workers; a change of system is
seen and the job in hand goes on; ids are the caller's and tries are
bounded; finished pieces are kept on Douglas; the worker says the same
things under both systems; Mission Control shows which system, the card,
the engines, the queue and how far each job is. The face under Linux is a
deliverable of its own: its changes exported and committed, its engines
built there, its speed and its pictures compared with Windows'.

## What is built, and what that shows

Everything in the left column is shown by a test that runs here and in CI,
with no card, no model and no tailnet. Nothing in the right column has
been tried: each needs the machine named.

| Part | Shown by the tests | Not shown: needs the machines |
|---|---|---|
| The worker's door, gate and engine host (`gpu/douglas-gpu.py`, `douglas_engine.py`) | Who may ask; the proof; every reason the lane shuts and their order; putting work aside at a boundary and saying how far it got; engines dying, restarting, idling out; nothing written. With a scripted card and a stand-in engine | That `nvidia-smi` gives what is read from it on this card, under each system. That the card's id is the same under both. Giving way to the real simulator by its process name |
| The transcription engine (`gpu/engines/transcribe.py`) | The protocol, the boundaries, the resuming, with a stand-in recogniser. The calls it makes were checked against `faster-whisper` 1.2.1 as installed from PyPI, by signature, without a model | **It has never transcribed anything.** Whether `ctranslate2` drives a 50-series card; whether NVIDIA's cuBLAS and cuDNN wheels are found the way the installers arrange (`LD_LIBRARY_PATH`, `PATH`); whether Windows' Application Control lets them load; speed, memory, and how long a boundary takes |
| `douglas-compute` | Everything in the tests table, against the real worker over real sockets on one machine | `tailscale status` read from inside the unit; two real tailnet nodes; a real restart into the other system, and how long it takes; the CPU engine on Douglas with the Whisper venv as it is there, and how fast `large-v3-turbo` is on it |
| `gpu/setup-linux.sh`, `douglas/compute-setup.sh`, the units | Run whole under a scratch root with stand-ins for the system's programs; the unit files pass `systemd-analyze verify` where that is installed | Never run on a real system: the users, the venv, the model fetch, the units starting, the sandboxing letting the card be used |
| `gpu/setup-windows.ps1`, `avatar/export-ditto-patch.ps1` | That they are ASCII, and (by reading them as text) that the Windows installer writes the same settings the Linux one does | **Never parsed or run here**: there is no PowerShell here. `avatar/export-ditto-patch.ps1` has since been run by the owner on the workstation, and what it wrote is in `avatar/patches/`. `gpu/setup-windows.ps1` has been run nowhere: the account, its right to run a task, the task starting with nobody signed in, CUDA in that session, the firewall rule, Tailscale unattended |
| `tools/gpu-bench.py` | Its arithmetic, and a whole run against the real worker with a scripted card | Every number it exists to produce |
| The card on the screens | The agent, deck-api and the screens' logic by their tests; and the whole chain run by hand here (worker, compute, agent, deck-api, a browser): the panel and the phone page looked at, both switches thrown from the phone, the workstation taken away and brought back as the other system | The panel itself and a real phone |
| The changes Windows made to Ditto (`avatar/patches/`), written out by the owner on the workstation | That the patch applies to upstream at `c3e47ee`, that the two files it changes still parse, and that a checkout it has been applied to is recognised as having it | That Ditto with them runs against the card under Linux |
| The face under Linux: `avatar/setup-linux.sh`, `avatar/douglas-avatar.service` | The installer run whole into a scratch folder, with stand-ins for what changes a machine and for what is not here (the card, pip, PyTorch, the hub, the engine build) and a real git against a stand-in for upstream: what it puts where and keeps, what it refuses, the patch applied once, the GPU worker told, nothing set to start at boot. `systemd-analyze verify` reads the unit. And by hand here: the Python build it names fetched from its release, its SHA-256 the one pinned, and run; each of the 78 pins of Windows' list found for Linux and Python 3.10 on PyPI; the service and its tests under Python 3.10.20 with the list's numpy, OpenCV and imageio and the stand-in renderer, its loops written with no `ffmpeg` on the PATH | **Never run on the workstation, and Ditto has drawn nothing under Linux.** The driver; pip resolving the list with PyTorch's and NVIDIA's indexes, which could not be reached from here; the checkpoints fetched (huggingface.co could not be reached either: that step has never run); the twelve engines built; CUDA inside the unit's fences, and the device-node helper; every number the face was measured by under Windows |
| `avatar/bench/frames.py` and the seed (`X-Seed`) | Against the real service with a renderer that draws noise: one seed twice is the same to the last bit, another seed or none is not; a drawing that began late, stopped early or is another size is said to be so; a bar that is not met fails | Anything about Ditto: what a seed leaves between two of its drawings on one system, and how far Linux's are from Windows'. No bar has been chosen |
| His face found under either system (`AVATAR_URL` with both names; deck-api and the voice pipeline) | By their tests, against stand-ins for the face on one machine: every request to the address in use; one that cannot be reached moves the next asking to the next and is not asked twice; an HTTP error moves nothing; one address behaves as before | The workstation's two real names on the tailnet; how long node1 and Douglas wait for the one that is not up; a restart into the other system with a screen showing his face |
| `douglas-secretary`: sessions, pieces, keeping, deleting, the doors | The real service, with the real `douglas-compute` beside it: consent refused and given, one at a time, pieces in every order, pauses and gaps, a client gone and back, the service killed in mid-meeting, each door refusing the other's questions, no title and no word in a journal | The unit under real systemd and its sandbox; the disk it is kept on; a meeting of real length |
| A meeting written down | Spans cut at quiet, handed over, their times put back; a private meeting never leaving Douglas. **With a recogniser that makes its words up** | Everything about the words: accuracy, speed, what a real room and DougVoice's microphones give it |
| Summary, check, and what waits for a yes | Every way a note fails the check; a model that lies on purpose dropped; nothing in his memory without a hold, through the real `douglas-memory` | How good the real model's notes are, and how many true ones the check drops |
| The meetings' screens, and the PDF | Their logic by test; and in a browser here, against the whole chain: a meeting recorded on the phone page from a made-up microphone, reloaded in the middle, stopped from the panel, approved, deleted, saved as a PDF that two other readers opened | A real iPhone: the microphone with the screen locked or the page in the background, where a saved PDF goes; the panel's own touch screen |
| The audio states, mute, a meeting with the house's microphones | The rules by themselves; the real pipeline with the real `douglas-secretary` and a fake satellite: silenced at once, each refusal, pieces handed over, a door that is shut, mute across a restart; and in a browser against the whole chain with the real pipeline in it, from the panel and the phone page | DougVoice's real microphones and what a meeting recorded with them sounds like to the recogniser; DougVoice in the Pi's own wake mode, where nothing reaches Douglas to record |
| The wake word | The real pipeline against the real detector program with a stand-in for its model: a turn begun with what followed the word, each way it ends, each thing that keeps the word from counting, the detector killed and back. The real installer run into a scratch folder with the network. The real openWakeWord given a synthesiser's speech: "hey jarvis" heard 16 of 16, "jarvis" and an unrelated sentence never, "hey douglas" never (0.48 at its nearest, against 0.5), "hey travis" 4 of 8 | **Every bar in "Acceptance" for it.** A person's voice, a room, a television; false accepts over a day; his own voice from either speaker; a first word clipped; the detector's cost on Douglas; Python 3.12 there (it was run on 3.13 here); the unit under systemd |
| DougVoice's face | Its logic, the frames and the light by test, and that what `douglas-agent` says is what it reads | The Whisplay itself: what the red looks like across a room, and the poll once a second being soon enough |

## Not verified, and why

- Anything on node1, DougVoice, Douglas or the workstation: not reachable.
- How a newer `wyoming-satellite` than PyPI's behaves: only 1.0.0, which is
  what `setup.sh` installs, was read.
- The size of openWakeWord's training data and the time it takes: from its
  documentation as remembered, not run.
- Whether ctranslate2 drives a 50-series card under either system: the
  face's README shows PyTorch and TensorRT doing so under Windows, no more.
- Anything about the workstation's Linux: its distribution and Python, its
  driver, which card draws its desktop, whether Ditto and TensorRT run
  there and how fast.
- The face's installer on a real system. It has been run into a scratch
  folder with stand-ins and nowhere else. `download.pytorch.org`,
  `pypi.nvidia.com` and `huggingface.co` could not be reached from here,
  so that PyTorch's and TensorRT's pinned builds are there for Linux, and
  that the checkpoints can be fetched the way the installer fetches them,
  was not seen.
- The face's unit under a real systemd with the card: whether its fences
  leave CUDA working, and whether NVIDIA's helper for the device nodes is
  needed there, or enough.
- What a seed leaves between two drawings by the real renderer, on one
  system or between the two. `bench/frames.py` was run against a renderer
  that draws noise, which shows the tool and nothing about Ditto.
- The workstation's two names on the tailnet, and how long node1 and
  Douglas wait for the one that is not up: the rule was tested against
  stand-ins on one machine.
- `avatar/export-ditto-patch.ps1`, here: the owner ran it on the
  workstation, and what was checked here is what it wrote.
- Whether each system is a tailnet node of its own; how long a change of
  system takes; whether either system sleeps when left alone.
- Whisper's memory and speed on the card, and how long one window takes:
  none was measured, and the bars above are proposals.
- How Safari on the owner's phone treats a long recording with the screen
  kept on.
- The wake word with a person's voice. What was run was a synthesiser
  (`espeak-ng`) into a file: enough to say the path works and that a
  near-rhyme wakes him, and not a measurement of anything in "Acceptance".
- Whether level alone finds the end of what a real speaker says in a real
  room, with a television on, or with DougVoice's own gain.
- Whether he wakes himself: the cooldown is tested as a rule, and no sound
  of his has been played at a microphone.
- `faster-whisper` and its models, here: huggingface.co could not be
  reached, so no real transcript of anything has been made.
- The tests named in "Tests" that were planned and are not there:
  `pi/deck-api/test_secretary.py` (the routes are in
  `test_douglas_routes.py`), `phone/__tests__/secretary.test.ts` (the app
  is D6), and `tools/secretary-eval.py`.
