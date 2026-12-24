# The voice pipeline

**Status:** Deployed. See the [status legend](../README.md#status-legend).

**The voice pipeline.** `douglas-voice` connects *to* DougVoice's
`wyoming-satellite` (run in always-streaming mode: no wake word, no VAD) and
sends `run-satellite`; the satellite then streams its microphone for good.
That audio is dropped unless push-to-talk is held, so nothing reaches the
model without a press — DougVoice's own button or the deck's, both of which
`POST /ptt` (`{"action":"start|stop|cancel","via":"voice|deck"}`; DougVoice
needs `?token=`). On stop the kept audio goes to faster-whisper, the text to
llama.cpp as Douglas, the reply to Piper, and the speech back to the
satellite's speaker, resampled to the format its `run-pipeline` asked for.
`/run/douglas/voice.json` follows idle → listening → thinking → speaking →
idle and is rewritten at least every 5 s; each side of the exchange is one
line in `/var/lib/douglas/transcript.jsonl`. Pressing again while Douglas is
speaking interrupts the reply; cancel drops the turn wherever it is.
A question the owner asks from the phone or Flight Deck is answered by
`douglas-agent`, not here, and never shows in that file. So that a meeting
being summarized still gives the model up to it, the agent keeps a file of its
own, `/run/douglas-agent-state/owner-turn.json`, which says only the state
and when (written again every 5 s while a turn lasts): nothing of the question,
and nothing the house's screens show. `douglas-secretary` reads both
(`SECRETARY_VOICE_STATE` and `SECRETARY_OWNER_STATE`).
The agent's `GET /voice` does say that such a turn is in hand
(`owner_turn: true`), for the lamp ([DougBeacon](../fleet/dougbeacon.md)),
and nothing else of it; `state` and `line` there stay the pipeline's, so no
face and no panel moves. With it, for any line: `tool: true` while a tool
of his is in use, and `tool_uses`, how many have been since his programs
started. Never which tool or what it was asked. The pipeline writes both
into `voice.json` from the one place a tool is run.

**How he sounds.** Piper, the voice he started with, is quick and clear and
sounds like a machine reading. He speaks with Kokoro instead: a small neural
voice (82M parameters) that sounds like a person and still runs on the CPU,
about ten times faster than real time, so a fifteen-second reply is ready in
a second and a half and none of the graphics memory is spent on it.
`douglas-tts` serves it on `:10210` (loopback) over the same Wyoming
`synthesize` Piper answers, so the pipeline only needed a different port.
`KOKORO_VOICE` in `tts.env` picks the voice (`bm_lewis` by default; the
model has dozens, British and American among them) and `KOKORO_SPEED` the
pace. Piper stays installed: if `douglas-tts` is down or fails, the pipeline
says so in its journal and speaks the reply with Piper (`TTS_FALLBACK_PORT`).
Kokoro reads naturally but does not act: it will not sigh or lean on a word.

`douglas_v1` blends the local Kokoro speaker embeddings for `bm_daniel`
(70%) and `bm_fable` (30%) and uses British English phonemes. To audition it
without changing the running service, run on Douglas with the existing
Kokoro model and voices installed:

```sh
/opt/kokoro/bin/python tools/douglas-voice-audition.py /tmp/douglas-audition --reference am_puck
```

The audition explicitly uses the CPU and writes paired WAV files and
`timings.json`. First audio is the first PCM chunk received over a local
Wyoming connection, measured from the start of the request. It excludes
model reply generation, network delivery to a screen, and playback.
After audition and deployment, the **Douglas voice** control in Mission
Control's switches panel selects the preset and shows both weights. Set
Daniel's percentage and Fable receives the rest. Save applies to the next
spoken reply across Douglas's playback paths. **Configured default**
restores the existing voice selection, including a pipeline `TTS_VOICE`
override if configured. Piper remains the configurable fallback.

**From a phone's own microphone.** `POST /hear` takes a turn recorded
somewhere else (base64 16-bit mono PCM, with an id) and treats it as a spoken
turn, except that nothing is played in the house: the reply is synthesised
and kept, and `GET /speech?id=` hands it back as a WAV to whoever sent the
recording (202 while he is still thinking; `nothing` if no words were heard in
it). `douglas-agent` and deck-api relay both, and the phone page on HTTPS uses
them for HOLD TO TALK.

## In this section

- [DougVoice](dougvoice.md): the satellite hardware and its face
- [The house's microphone and the wake word](wake-word.md)
- [Secretary Mode](secretary-mode.md): recording meetings; [synopsis architecture](secretary-synopsis.md)
- [Secretary and wake-word plan](secretary-wake-plan.md)
- His face: [avatar](../avatar/README.md)
