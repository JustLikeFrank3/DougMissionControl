# Secretary Mode and "Hey Douglas" — discovery and plan

Phase 0 of the brief: what is there, what the brief assumed that is not so,
and a design, a sequence, an allocation of the hardware, the blockers and
the acceptance criteria. Nothing but this file was changed. Nothing here has
been built, deployed or measured on the machines.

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
- **For the GPU worker**: the face's service whole, as the first thing the
  worker runs, with nothing in it changed; its way of being asked (a token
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

Fleet infrastructure. Secretary Mode is one of its users, the face is the
one it already has, and drawing is the next one named.

```
      Douglas                                 the workstation: Windows or Linux, always one of them
                                          ┌────────────── douglas-gpu, the worker ───────────────┐
douglas-secretary ─┐                      │ :9113  health · capabilities · jobs · hold · metrics │
douglas-voice      ├─► douglas-compute ══►│  the gate   the face > someone waiting > background  │
 (drawing, later)  ┘   the ledger: each   │  the card   free memory, load, what it gives way to  │
                       job, its lane,     │  engines, each a process of its own:                 │
                       its attempts       │    transcribe   faster-whisper, CUDA                 │
                          │               │    image        later                                │
                          └► the CPU lane │    face         douglas-avatar.py, as it is          │
                             on Douglas:  └───────────────────────────────▲──────────────────────┘
                             the same                                     │ :9112, as today
                             engine file         deck-api, douglas-voice's Face
```

**Three parts.**

- **`douglas-gpu`, on the workstation** (`gpu/douglas-gpu.py`, standard
  library only, the same file under both systems). It owns the door, the
  token, the card's readings and the rule for who has the card. It does no
  model work itself: each kind of work is an **engine**, a process of its
  own in the Python it needs, on loopback. Three reasons, all from the
  face's own install: its environment is Python 3.10 with PyTorch and
  TensorRT and should not have a second runtime's libraries loaded into it;
  an engine that crashes or hangs must not take the face with it; and the
  only sure way to have a card's memory back is for the process that held
  it to end.
- **Engines.** `face` is `avatar/douglas-avatar.py` unchanged, on its own
  port with its own token, so nothing on node1 or Douglas is pointed
  anywhere new: the worker starts it, restarts it, reports it and can stop
  it. `transcribe` is new: `faster-whisper` on CUDA in half precision, with
  segment and word times, loaded at the first job and gone after ten idle
  minutes. `image` is a place kept, not a thing built: its natural engine
  is the `sd-server` Douglas already runs (`douglas-draw`), built for CUDA,
  so that the pipeline's calls would not change shape.
- **`douglas-compute`, on Douglas.** The one queue: a user of its own, a
  socket for each program that may ask, the worker's token, and the ledger.
  It decides where a job runs (the card, or Douglas's CPU), sends it, and
  is what still knows the job when the workstation comes back as the other
  system. D7.

**Not proposed:** moving his recogniser for spoken turns, his voice or his
model to the card. A turn must not depend on a machine that restarts into
another system. They stay on Douglas.

**The same door under both systems.** A Bearer token in a header
(`GPU_TOKEN`, its own: the face's token opens the face and nothing else, as
the sim agent's does not open the boot agent). Loopback and tailnet
addresses only. It answers and never calls, and it holds none of Douglas's
tokens.

| Route | What it is |
|---|---|
| `GET /health` | which system, a boot id made at start, the card (name, driver, memory in all, used and free, load, temperature), each engine (ready, loading, stopped, failed and why; the memory it holds), and whether the batch lane is open, or why not |
| `GET /capabilities` | the kinds of work it can do now, each with its model, its precision, the memory it needs and the speed last measured: what Douglas's list of what he can do is drawn from |
| `POST /jobs` | one piece of work: `X-Job` (Douglas's id), `X-Kind`, `X-Priority`, `X-Params`, and the input as the body. The answer is a stream of JSON lines: accepted, or refused with the reason; results as they are made; `held` while it waits for the card; then done or failed. The caller going away cancels it, as it does for `/render` |
| `POST /hold` | someone is talking to him: the batch lane shuts at its next boundary for the seconds given, and is asked again while it lasts |
| `POST /jobs/cancel` | by `X-Job` |
| `POST /engines` | the owner's switch: stop or start an engine, or shut the batch lane. The face's window was its off switch, and a task that starts by itself has no window; the panel reaches this through deck-api instead |
| `GET /metrics` | the card under the four names `GpuBridge.cs` uses, so the panel's gauges can read it under Linux as they read the sim agent under Windows |

**The worker keeps nothing.** No queue, no file of what it was sent, no
result once it has been answered. A job is one request. Its input is at
most the 12 MB the face already allows a WAV, which is five minutes of
16 kHz speech; a meeting is many such jobs, cut at silences. So a restart,
a crash or a change of system loses the piece in hand at most, and there is
nothing on the workstation to reconcile afterwards. Nothing it is sent is
written down, and its journal has kinds, sizes and timings, never words:
the face's rule, kept. (The system can page memory to disk; the worker
itself writes nothing.)

**Who has the card.** One card, three ranks:

1. *The face.* It takes the card at once, as now, and new speech takes it
   from old.
2. *Work someone is waiting for*: a picture he was asked to draw.
3. *Background work*: a meeting's transcript.

A lower rank stops for a higher one. It does not share: with one picture a
second to spare, "less of the card" for the face is a face that falls
behind. An engine stops at its next boundary (for Whisper, one window of
audio: about a second on this card, to be measured), and goes on from there
when the card is free. Two signals shut the batch lane. The early one is
Douglas's: `douglas-compute` reads `voice.json` as the job runners do, and
sends `/hold` the moment someone begins to talk to him, seconds before
there is any speech to draw. The late one is the worker's own: it asks the
face's `/health` four times a second and holds while `busy` is true. If
measurement shows the late one is too slow, the face gets a few lines that
tell the gate when it takes the card and when it lets go, never waited for.

*Memory.* An engine is started only if the card's free memory, read at that
moment, covers what the engine was measured to need and a reserve.
Otherwise the job is refused (`no room`) and Douglas decides. Idle engines
end. The face stays loaded (about 2.8 GB) unless the owner stops it.

*What is not Douglas's.* Under Windows the card is also the desktop's and
the simulator's. The worker has a list of programs it gives way to
(`GPU_YIELD_TO`): while one runs the batch lane is shut, and says why.
Whether the face stops too is D9. Use by anything else shows as load while
the worker's own engines are idle, and is reported.

**The queue, on Douglas.** A job is a row: id, kind, who asked, rank, state
(queued, running, done, failed, cancelled), lane (the card or the CPU),
attempts, the boot id of the worker that had it, sizes and timings. **No
audio and no words.** The input stays with whoever asked and is handed over
when the job is sent; the result goes back to them and is not kept. One job
at a time on each lane.

- *Where it runs.* On the card, if the worker answered in the last few
  seconds, lists the kind, and its lane is open. Otherwise the job waits
  for the card as long as its rank allows (a setting: no time for work
  someone is waiting on, a few minutes for background work, which is longer
  than a change of system takes) and is then done on the CPU.
- *The CPU lane* is the same engine file, run from the Whisper venv on
  Douglas with a smaller model, one job at a time, standing aside while
  someone talks. It is the fallback, not a second implementation. For a
  picture the fallback is `douglas-draw`, which exists. For the face it is
  the still portrait, which every screen falls back to already.
- *A change of system.* The stream of the job in hand breaks. Its row goes
  back to queued with the attempt counted. `douglas-compute` asks both of
  the workstation's names for `/health` every few seconds. When one
  answers, the boot id is new and the system may be the other one: its
  capabilities are read again (they can differ: the face may be there
  under one system and not yet under the other) and the queue goes on. A
  result can only arrive on the request that asked for it, so nothing
  comes twice. After three attempts a job goes to the CPU; a job the CPU
  fails is failed, with its reason, and the meeting is shown as partial
  (Retro Lab's word).
- *Mixed lanes.* A meeting transcribed partly on the card and partly on
  the CPU says so on each segment, and can be done again on the card for
  as long as its audio is kept.

**Starting by itself.**

- *Linux*: a system unit, `douglas-gpu.service`, a user of its own, after
  the network and Tailscale, `Restart=always`. Installed by
  `gpu/setup-linux.sh`, apart from `linux/setup.sh` as
  `setup-sim-agent.ps1` is apart from `setup.ps1`.
- *Windows*: a scheduled task at startup, as `FlightSimBootAgent` is,
  restarted when it fails, with no time limit, under an account of its own
  and not SYSTEM (it loads model code). It replaces the Startup-folder
  file that starts the face at sign-in. Two things decide whether "at
  startup" is possible, and both are probes: whether CUDA runs with nobody
  signed in, and whether Tailscale is set to run unattended. If either
  says no, it starts at sign-in, with the automatic sign-in the README
  already recommends. D10. `gpu/setup-windows.ps1` also writes the
  firewall rules the README now leaves to the reader.

**Native CUDA on both.** No WSL and no containers: neither is set up on
the workstation, and the face's measured path is native. Windows keeps the environment it
has. Linux gets the NVIDIA driver (checked, and installed only when asked
for: the desktop may be on that card) and the CUDA libraries from the same
pip wheels. The transcription engine has an environment of its own on
each. Models are fetched once, at setup, at a pinned revision; engines run
with the hub switched off, so a job fetches nothing and nothing is sent to
anyone.

**Setting up the face under Linux** is a step of its own, because it has
never run there:

1. The driver: one that knows the 50 series, NVIDIA's kernel module loaded
   and not nouveau, signed if Secure Boot is on.
2. Python 3.10 beside the system's, since the lock file's versions are for
   it; and the lock resolved again for Linux and committed as a second
   file, because the Windows freeze names Windows-only packages.
3. Ditto at the pinned commit and its checkpoints at the pinned revision,
   with the same changes Windows has. Those are on the Windows disk only:
   they are exported from it as a patch and committed, so that both
   systems apply the same one.
4. The twelve engines built there with `ditto_build_trt.py` (about five
   minutes on Windows). An engine belongs to the TensorRT build, the
   system and the card that made it.
5. The portrait copied over (it is not in git), `ffmpeg` from the
   distribution, `avatar.env` with the same token and port.
6. `bench/ditto_bench.py` and `bench/service_bench.py` run, and the
   results committed beside Windows'. The face is offered under Linux when
   it meets the bars it met under Windows, and not before. Until then it
   is absent under Linux, which is what it is today.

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
- The card and the queue: which system the workstation is in and since
  when; the card's memory, load and temperature; each engine's state; the
  lane open or shut, and why; jobs queued and running by kind; the
  real-time factor of the last job on each lane; jobs sent to the CPU, by
  reason (away, no room, giving way, attempts); the time from a hold to the
  card being quiet.
- The watch: the unit down; a session interrupted; a recording past two
  hours; a job failed; the quota nearly full; a summary ready (which
  `push_watch` sends to the phone); the worker not answering for longer
  than a change of system takes; an engine failed; the card hot; jobs
  waiting for hours behind a shut lane.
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
   system as well. They settle D1, D10 and the models.
1. **The worker on Windows, round the face as it runs today**: the door,
   health, capabilities, the card's readings, the switch, the task at
   startup, the firewall rules. The face is started by it and is otherwise
   untouched: `service_bench.py` is run again and has to give the numbers
   it gave. Nothing new is on the card yet.
2. **Linux**: the driver checked, the face installed and measured there for
   the first time ("Setting up the face under Linux"), the worker as a
   unit. *From here the face is there under either system.*
3. **The transcription engine**, on the card under both systems and on
   Douglas's CPU. `tools/gpu-bench.py` measures speed, memory, and how
   long it takes to stop; then the face's own bars, with a transcript being
   made beside it.
4. **`douglas-compute`**: the ledger, the lanes, the hold from
   `voice.json`, the wait and the CPU, and coming back after a change of
   system. Built and tested against a stand-in worker, then run against the
   real one through a restart into each system.
5. **The service**: sessions, pieces, keeping and deleting, the two doors,
   the agent's and the deck's routes. Stand-in recogniser and model. No
   screen yet.
6. **Transcription for a meeting**: spans, jobs, and times put back
   together across spans. `tools/secretary-eval.py` (`--bench` anywhere,
   `--live` on Douglas) measures speed, accuracy, and what a turn costs
   while it runs.
7. **Summary and check**, measured for faithfulness on scripted meetings.
8. **Screens, phone first**: the HTTPS page records, spools and resumes;
   panel and page show the strip, the session, the transcript, the summary
   and the candidates; approve, dismiss, delete. *Secretary Mode is usable
   here.*
9. **Audio state**: `douglas_audio.py`, the `audio` object, the refusals.
   Every existing voice test passes unchanged.
10. **House recording** through DougVoice from the panel, after a real room
    has been recorded and scored.
11. **Wake, on a stock word**: detector, pre-roll, VAD, tone, gating,
    counts. Also puts the README right about wake mode.
12. **"Hey Douglas"**: trained on the card, scored on the owner's voice,
    threshold set.
13. **Mute** on DougVoice and the screens.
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
| The worker, with stand-in engines and a scripted card (no GPU, as the face's own tests have none): who may ask and from where; what health and capabilities say; a batch job stops when the face takes the card and goes on after; a hold, and a hold running out; no room; giving way; an engine that dies is restarted, more slowly each time; idle engines end; the caller gone is a cancel; nothing written, and no words in the journal | `gpu/test_douglas_gpu.py` (one more glob in the workflow) |
| The queue: every transition; one job a lane; rank; the worker gone in mid-job, and back as the other system with other capabilities; the wait, then the CPU; three attempts; Douglas restarted with a job running; no audio and no words in the ledger; a deleted meeting's jobs cancelled | `douglas/test_douglas_compute.py` |
| The face, unchanged, by itself and started by the worker | `avatar/test_douglas_avatar.py` as it is; `gpu/test_douglas_gpu.py` |
| The Linux setup against stand-ins for `nvidia-smi` and `systemctl`: nothing installed when the driver is wrong, the token kept across runs, a second run changing nothing | `tests/test_gpu_setup.sh`; the PowerShell one is held to ASCII by `test_ps1_encoding.sh` and otherwise run by hand on the machine |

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
| The face under Linux | the bars it met under Windows |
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
6. **The Linux half of the card does not exist yet.** No driver,
   environment, engines or unit are recorded; the face has never run
   there; its changes to Ditto are not in git. Until step 2 is done and
   measured the workstation under Linux has no face, and it has no
   transcription either until step 3 proves the engine there.
7. **No echo cancellation** on the Whisplay; replies may come from the
   workstation's speakers.
8. **node1 trusts any local process as the panel**, so consent on a screen
   is not enough by itself: the tone and the lights are the service's.
9. **Law and workplace.** The sheet records that consent was confirmed; who
   may be recorded where is the owner's to know. Nothing records unasked.
10. **Starting before sign-in under Windows is unproven**: CUDA with no
    session, and Tailscale left running with nobody signed in.
11. **Windows' Application Control** already refuses one of CUDA's DLLs on
    this machine (`avatar/README.md`). Whether it lets ctranslate2's load
    is not known. If it does not, the Windows engine is written on PyTorch,
    which is known to load there.
12. **Under Windows the card is shared** with the desktop and the
    simulator, and the face is closed by hand before a flight today. The
    rule is the owner's (D9).
13. **Two names for one machine** on the tailnet (to confirm); and node1
    reaches the face by the LAN address, which the workstation has not
    always kept.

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
git -C C:\DougAvatar\ditto-talkinghead diff > ditto-windows.patch          # the changes that are not in git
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
- **D7. `douglas-compute` as a service of its own** (recommended: one
  queue is what makes an order on the card possible, a second user is
  already named, and the worker's token stays with a user that has nothing
  else); or inside `douglas-secretary` until there is a second user.
- **D8. Whether a meeting's audio may leave Douglas for the workstation**:
  inside the tailnet, in memory only, to a machine of the owner's that is
  also a desk with games and a browser on it. Recommended: yes, under
  either system, and never for a session marked private.
- **D9. What the card gives way to.** Recommended: the batch lane shuts by
  itself while the simulator runs; the face stays the owner's to stop, as
  now, by the switch in place of the window.
- **D10. Windows: at startup, under an account of its own** (recommended,
  if the two probes pass); or at sign-in, with automatic sign-in.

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
- Whether each system is a tailnet node of its own; how long a change of
  system takes; whether either system sleeps when left alone.
- Whisper's memory and speed on the card, and how long one window takes:
  none was measured, and the bars above are proposals.
- How Safari on the owner's phone treats a long recording with the screen
  kept on.
