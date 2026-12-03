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

## What the brief assumed, and what is so

| Brief | Actually |
|---|---|
| Doug Prime as the first wake-word satellite | Doug Prime is node1, the Pi 4 that draws the panel, and **the repository records no microphone on it** ("The panel has no microphone", README; no ALSA capture set up anywhere under `pi/`). **DougVoice** (Pi Zero 2 W, Whisplay HAT: two microphones, a speaker, an LCD, an LED, a button) is already the house's ears and already has an optional openWakeWord unit. It is the first satellite. Doug Prime can be the second once it has a microphone. |
| Wake word is new work | Half of it exists and half of what exists does not work. `dougvoice-wake` runs openWakeWord on the Pi with a stock word (`ok_nabu`). But `douglas-voice.py` has no handler for a detection and no voice-activity detection: `satellite_event` acts on `audio-chunk` and `played` only, and audio is kept only in `listening`, which only `/ptt` sets. The README's "the turn then ends on Douglas's voice-activity detection" describes code that is not there. As the code reads (it was not run), a detection in wake mode opens nothing. |
| Raspberry Pi nodes do wake-word detection | Possible on the Zero, with four gaps in the satellite as installed (1.0.0, the only version on PyPI): **no pre-roll** in wake mode (the ring buffer exists only in its VAD mode), **no cooldown**, **no muting of the microphone while he speaks**, and a `detection` sent by the server does not open the stream, so the panel's and the phone's push-to-talk stop working (the README already says so). Detection on Douglas, against the stream DougVoice already sends, has none of the four. See "Wake word". |
| RTX 5060 Ti for transcription and diarization | It is an eGPU on the dual-boot workstation: often off, often in Windows, the card "belongs to the games", and the one service on it (the face) is Windows-only and is closed before a flight. It cannot be the place a transcript depends on. It can be a faster lane when it happens to be up. |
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

## Design

### Who does what

```
phone page / app ──pieces──► deck-api ──► douglas-agent ──► owner.sock ─┐
panel (control, review) ───────┘                                        │
                                                              douglas-secretary
DougVoice ══mic stream══► douglas-voice ──house pieces──► capture.sock ─┤  (new; user of its own,
   ▲  LCD / LED / tone         │  owns the house microphone             │   no network, 0700 state)
   └──────────────────────────┤  audio state → voice.json "audio"      │
                               │                                        ├─ transcribe: faster-whisper,
                    wake detector (loopback, CPU)                       │    its own instance, CPU
                                                                        ├─ summarize: the model server,
                    douglas-memory ◄── owner's door, on a tap ──────────┘    by alias, a slot of its own
```

**One new service, `douglas-secretary`**, and the reason it is not part of
`douglas-voice`: the pipeline's user "holds every key he has and writes the
record his memories are made from"; it is restarted at every update, which
would end a meeting in progress; and hours of other people's speech should
be somewhere the program that reads the web cannot open. Its two doors are
the permission: the owner's (through douglas-agent) does everything; the
pipeline's can hand over house audio and nothing else. Douglas himself has
no door to it in Phase 1.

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

1. *Transcribe.* A `faster-whisper` instance of the service's own, from the
   existing venv, with segment and word times; silence cut by VAD; a bounded
   number of threads. Which model is decided by measurement on Douglas
   (`small` as now, `distil-large-v3`, `large-v3-turbo`). Never the
   `:10300` service, which stays free for turns.
2. *Diarize* (optional, off by default): sherpa-onnx on the CPU, no torch
   and no account anywhere. Speakers are "Speaker 1", "Speaker 2". A name is
   only ever one the owner typed.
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
and candidates and leaves one line saying that a session of that date was
deleted. Memories already approved are the memory's, and are removed there.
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
- The watch: the unit down; a session interrupted; a recording past two
  hours; a job failed; the quota nearly full; a summary ready (which
  `push_watch` sends to the phone).
- Two entries in the list of what he can do, each with its five readings,
  and two switches under WHAT HE MAY USE.

## Hardware

| Machine | Proposed | Recommended |
|---|---|---|
| DougVoice (Pi Zero 2 W, Whisplay) | capture, wake | Capture, the tone, LCD/LED, mute. Wake detection only if D1 says the Pi. |
| Doug Prime (Pi 4, 4 GB) | capture, wake | Control and review on the panel. No microphone is recorded for it; it also draws 2560×720, runs deck-api, DougRing and a k3s. Second satellite when it has a USB speakerphone (which would bring echo cancellation the Whisplay lacks). |
| Douglas (Ryzen AI Max+ 395, 128 GB) | summarizing | Wake detection (CPU), VAD, transcription (CPU), summarizing (the model, its GPU), storage. Whisper stays off his GPU: it is the model's, and ctranslate2 has no Vulkan. |
| Workstation (RTX 5060 Ti 16 GB eGPU) | transcription, diarization | A lane used only when it is up, in Linux, and not playing: never woken for it, never waited for. Also the one-off training of the wake word. Built last, if the CPU's measured speed leaves a reason to. |
| Phone | control, review | Also the microphone for a meeting, and the only one away from the house. |

## Sequence

Each step is tested by itself, changes nothing that is not switched on, and
is deployed only with the owner's word.

0. **Probes** (below), run by the owner. Ten minutes; they settle D1 and
   the model.
1. **The service**: sessions, pieces, jobs, keeping and deleting, the two
   doors, the agent's and the deck's routes. Stand-in recogniser and model.
   No screen yet.
2. **Transcription**: the worker, times, VAD, standing aside.
   `tools/secretary-eval.py` (`--bench` anywhere, `--live` on Douglas)
   measures speed, accuracy, and what a turn costs while it runs.
3. **Summary and check**, measured for faithfulness on scripted meetings.
4. **Screens, phone first**: the HTTPS page records, spools and resumes;
   panel and page show the strip, the session, the transcript, the summary
   and the candidates; approve, dismiss, delete. *Secretary Mode is usable
   here.*
5. **Audio state**: `douglas_audio.py`, the `audio` object, the refusals.
   Every existing voice test passes unchanged.
6. **House recording** through DougVoice from the panel, after a real room
   has been recorded and scored.
7. **Wake, on a stock word**: detector, pre-roll, VAD, tone, gating,
   counts. Also puts the README right about wake mode.
8. **"Hey Douglas"**: trained, scored on the owner's voice, threshold set.
9. **Mute** on DougVoice and the screens.
10. **The app**: background audio, file spool. Needs a Mac and a build.
11. **Diarization; the GPU lane; a second satellite.**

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

What needs real models is measured, not asserted in CI. The fixtures are
scripted meetings spoken by his own voices (Kokoro, Piper), so the truth is
known to the word and the second and nobody's speech is in the repository.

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
| Transcription | 5× real time or better on Douglas's CPU; reported per model |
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
6. **The 5060 Ti is not Douglas's.** Its availability is the workstation's.
7. **No echo cancellation** on the Whisplay; replies may come from the
   workstation's speakers.
8. **node1 trusts any local process as the panel**, so consent on a screen
   is not enough by itself: the tone and the lights are the service's.
9. **Law and workplace.** The sheet records that consent was confirmed; who
   may be recorded where is the owner's to know. Nothing records unasked.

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
nvidia-smi; python3 --version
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

## Not verified, and why

- Anything on node1, DougVoice, Douglas or the workstation: not reachable.
- How a newer `wyoming-satellite` than PyPI's behaves: only 1.0.0, which is
  what `setup.sh` installs, was read.
- The size of openWakeWord's training data and the time it takes: from its
  documentation as remembered, not run.
- Whether ctranslate2 drives a 50-series card under the workstation's
  Linux: the face's README shows PyTorch doing so under Windows, no more.
- How Safari on the owner's phone treats a long recording with the screen
  kept on.
