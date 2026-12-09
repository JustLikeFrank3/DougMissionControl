# DougVoice: the voice satellite

**Status:** Deployed. See the [status legend](../README.md#status-legend).

DougVoice is a Raspberry Pi Zero 2 W wearing a PiSugar Whisplay HAT (WM8960
codec with two mics and a speaker, a 1.69" 240×280 LCD, an RGB LED, one
button). It does no inference: it is a [Wyoming
satellite](https://github.com/rhasspy/wyoming-satellite) on `:10700` that
Douglas's voice pipeline connects to, sending the mic one way and Douglas's
text-to-speech the other. Flash Raspberry Pi OS Lite (64-bit), then on the Pi:

    sudo DOUGLAS_AGENT_TOKEN=<from Douglas's /etc/douglas/agent.env> ./dougvoice/setup.sh
    sudo reboot          # first run only: loads the Whisplay sound card

`setup.sh` names the Pi `dougvoice`, joins the tailnet (set `TS_AUTHKEY` to skip
the login URL), installs the Whisplay driver, puts `wyoming-satellite` in a venv,
and installs three units, configured from `/etc/dougvoice/dougvoice.env`:

| Unit | Does |
|---|---|
| `dougvoice-satellite` | `wyoming-satellite` on `:10700`, mic and speaker through the `whisplaysound` ALSA card |
| `dougvoice-face` | the LCD and LED show **offline / idle / listening / thinking / speaking**, and **recording / paused / muted** when Douglas says that of this microphone; the button is push-to-talk |
| `dougvoice-wake` | local openWakeWord, only when `WAKE_WORD` is set |

**The driver is PiSugar's own.** It comes from
[PiSugar/Whisplay](https://github.com/PiSugar/Whisplay): its `install_driver.sh`
enables SPI and installs PiSugar's `whisplay-soundcard` overlay and WM8960
driver. PiSugar ships this driver themselves; it is not the Seeed or Waveshare
one. Their `runtime/whisplay.py` drives the LCD, LED and button, and the face
imports it from the same checkout. `WHISPLAY_REF` pins a commit. Check the card
with `aplay -l | grep whisplay`, and the levels with
`alsamixer -c whisplaysound`.

**What the face shows** comes from whichever source changed most recently:
the satellite's own events (`--event-uri`), Douglas's voice state polled from
`douglas-agent` once a second, and the button, which lights "listening" the
moment it is pressed. Douglas unreachable, no pipeline on Douglas, or the
pipeline not connected to the satellite all show **offline**, a red ring.
"Thinking" breathes amber on the LED, so a long answer still looks alive.
Over all of those, while Douglas says a meeting is being recorded with
the house's microphones the face says **recording** (a red disc, and the
LED a steady bright red) or **paused**, and while he says the microphone
is muted it says **muted** whenever he is not speaking. The button does
nothing in those three: a meeting is stopped, and a mute lifted, from the
owner's screens.

**Push-to-talk, two ways:**

- *Stream mode* (default, `WAKE_WORD` empty). The satellite streams the mic to
  Douglas whenever Douglas is connected, about 32 KB/s, and Douglas's pipeline
  gates it. The button posts `{"action": "start|stop|cancel", "via": "button"}`
  to `douglas-agent`'s `/ptt`, the same path the deck's on-screen button
  uses. Hold to talk. A tap shorter than 0.25 s cancels, and a press while
  Douglas is thinking or speaking cancels the turn. If a wake word is wanted
  in this mode, it runs on Douglas, against the stream
  (`douglas/wake-setup.sh`; see [the house's microphone](wake-word.md)). A meeting
  recorded with the house's microphones needs this mode too.
- *Wake mode* (`WAKE_WORD=ok_nabu`, then re-run `setup.sh`). openWakeWord runs
  on the Pi, and the satellite streams only after a detection. The face sits
  between the two as the satellite's wake service, and the button injects a
  detection, so it still opens a turn. The turn then ends on Douglas's
  voice-activity detection. One trade-off: the deck's on-screen push-to-talk
  cannot open the mic in this mode, because nothing reaches Douglas until the
  Pi has woken. openWakeWord takes roughly 150 MB of the Zero's 512 MB, and
  its unit is capped at 200 MB so it cannot starve the satellite.

**Hardware caveats.**

- **Use standoffs.** The Whisplay sits on a shallow GPIO header. Without
  standoffs between the HAT and the Zero, pressing the button rocks the board
  on its pins, and the audio and LCD drop out intermittently.
- **Do not pair it with a PiSugar S battery board.** That combination has been
  reported to destroy both the Whisplay and the Zero under it. Power DougVoice
  from USB, or use a battery that PiSugar documents as Whisplay-compatible.
