# The house's microphone and the wake word

**Status:** Built and tested; not installed. `douglas-wake` is not running, and DougVoice uses push-to-talk. See the [status legend](../README.md#status-legend).

DougVoice sends its microphone to Douglas for as long as it is connected,
and always has: the voice pipeline decides whether a sound is listened
to, and until now it listened only while a button was held. A wake word,
a mute and a meeting are added to that, under one rule
(`douglas/douglas_audio.py`, which is the rules by themselves): at any
moment the microphone has one holder, or none.

| He is | The house's microphone | A press | The wake word | He speaks |
|---|---|---|---|---|
| in standby | the detector's, where the wake word is on; otherwise nobody's | begins a turn | begins a turn | yes |
| listening | the turn's | nothing new | not listened for | no |
| thinking, speaking | nobody's | cuts him short | not listened for | he is, or is about to |
| muted | nobody's: what arrives is dropped | refused | not listened for | yes |
| recording a meeting | the meeting's, if it is recorded with the house's microphones; nobody's, if a phone is recording | refused | not listened for | no: a typed message is answered in writing |
| recording, paused | nobody's | refused | not listened for | no |

Every screen says which it is: a line under the talk button, and a box on
MEETINGS (THE HOUSE'S MICROPHONE) that also has the mute. The talk button
is greyed out and says why when a press would be refused. A phone's own
microphone is the phone's: a turn spoken into one is taken while the
house's is muted, and refused during a meeting like everything else.

**None of this has been installed or run on the machines yet.** What was
run here, and what could not be, is at the end of this section.

**The wake word** is off until it is installed:

```
sudo ./douglas/wake-setup.sh          # on Douglas, after update.sh
sudo ./douglas/wake-setup.sh off
```

It installs a detector of its own, `douglas-wake`: openWakeWord 0.6.0 on
onnxruntime, in a Python of its own under `/opt/douglas-wake`, behind a
small Wyoming server on `127.0.0.1:10400`. The three model files come
from openWakeWord's release on github.com and are installed only if each
is, byte for byte, the file this was tried with. Before anything is
switched on the detector is asked whether it starts; then `WAKE=1` is
written to `voice.env`, unless there is a `WAKE=` line there already,
which is the owner's and is left as it is.

The word is **"hey jarvis"**, a stock word standing in. openWakeWord
ships no "hey douglas", and a model for it has to be trained, which
wants the workstation (`docs/voice/secretary-wake-plan.md`). A model of your
own goes in `/etc/douglas/wake.env` as a path.

It changes nothing about where sound goes. In standby the pipeline
passes what DougVoice sends to the detector, on the same machine, and
keeps the last two seconds in memory. When the word is heard he listens
as if the button were held, until whoever spoke has been quiet for 0.8
seconds. Five seconds with nothing said and he stops listening; twenty
seconds is the most such a turn may be, and what has been said by then
is what he answers. The detector names the end of the word a tenth to
three tenths of a second after it (measured), by when someone speaking
in one breath is into the next word, so the turn begins three tenths of
a second before the moment it names. Where an utterance ends is judged
by loudness against the room's own level, nothing cleverer, and less
than a quarter of a second of sound does not end a turn at the first
pause: it may be the last of the word, and it may be "stop", so it is
waited on for the five seconds and then given to the recogniser. The word is not listened for while
he is muted, during a meeting, while he is listening, thinking or
speaking, or for a second and a half after he has spoken or a turn has
ended, so that his own voice does not wake him; each of those is
counted, and the counts are in his status. Nothing of standby is written anywhere: the pipeline
has its two seconds in memory and the detector scores what it is sent
and drops it. The pipeline will not send sound to a detector that is not
on loopback, and the detector will not answer anywhere else.

To try the word with a voice and a room of your own, and the threshold
with it, record a few seconds (`arecord -f S16_LE -r 16000 -c 1 one.wav`
on any machine with a microphone) and have the detector score it:

```
sudo -u douglas-wake /opt/douglas-wake/venv/bin/python -I /opt/douglas/douglas-wake.py score one.wav two.wav
```

Each line says how many times the word was heard, where, and how sure
the detector was at its surest, beside the threshold it has to pass.

**Mute.** MUTE IT, on MEETINGS, is a touch; HOLD TO UN-MUTE is a hold. It
is a mute on Douglas and not at the microphone: DougVoice goes on
sending, and the pipeline drops what arrives without passing it to
anything. Muted, a press is refused, on the panel and on DougVoice's own
button, and the wake word is not listened for; he still speaks. It is
kept in a file (`/var/lib/douglas/muted`), so a restart or a power cut
does not un-mute him. A meeting that has the house's microphones cannot
be muted from under it (stop the meeting), and one cannot be begun while
he is muted. The route is `POST /api/douglas/mute {"on": true}`, behind
the deck's token.

**At the microphone.** DougVoice's face has three more things to say,
which Douglas alone decides and nothing on the Pi overrules: RECORDING,
a red disc and a steady red light as bright as any it shows, while a
meeting is recorded with the house's microphones; PAUSED, an amber ring;
and MUTED, a grey ring and no light. Its button does nothing in any of
the three. A meeting recorded by a phone is not shown as RECORDING
there: that microphone is not the one being recorded.

| File | Settings |
|---|---|
| `/etc/douglas/voice.env` | `WAKE` (`0`; `wake-setup.sh` writes `1`), `WAKE_HOST`/`WAKE_PORT` (`127.0.0.1`, `10400`: loopback or nothing is sent), `WAKE_WORD` (`hey_jarvis`), `WAKE_LEAD_S` (2: how much of standby is held in memory), `WAKE_QUIET_S`/`WAKE_NONE_S`/`WAKE_MOST_S` (0.8, 5, 20: where a turn the word began ends), `WAKE_BACK_S` (0.3: how long before the moment the detector names the turn begins), `WAKE_SETTLE_S` (0; for a detector that names a moment before the word is over, how long after it nothing is weighed as speech), `WAKE_COOLDOWN_S` (1.5), `VOICE_MUTE_FILE` (`muted`, beside the transcript), `VOICE_SECRETARY_STATE` (`/run/douglas-secretary-state/state.json`: where `douglas-secretary` says a recording is under way) and `VOICE_SECRETARY_SOCKET` (`/run/douglas-secretary/capture.sock`: its door for sound) |
| `/etc/douglas/wake.env` | `WAKE_WORD` (`hey_jarvis`, or the path of a model), `WAKE_THRESHOLD` (0.5), `WAKE_REFRACTORY_S` (2), `WAKE_PORT` (10400; changed here, it is changed in `voice.env` as well) |

What was run here, and what it shows. The rules and the pipeline are
tested with the real `douglas-secretary` and the real detector program
beside them, the detector with a stand-in for its model (it takes a loud
tone for the word). The whole chain was then run by hand with a browser
on the panel and the phone page: muted and un-muted, the word "said" to
a made-up DougVoice and a turn begun, the word ignored while muted and
during a meeting. The real installer was run into a scratch folder with
the network: it built the Python, fetched the three models and the
detector started. And the real openWakeWord, through `douglas-wake.py`,
was given speech from a synthesiser (`espeak-ng`, four voices at two
speeds): it heard "hey jarvis" 16 times of 16, alone and at the head of
a sentence; never heard "jarvis" alone or an unrelated sentence; never
passed "hey douglas", though one voice came to 0.48 against a threshold
of 0.5; and took "hey travis" for the word in 4 of 8. With that detector
behind the real pipeline, "hey jarvis what time is it" in one breath
reached the recogniser with the whole of the question, "hey jarvis stop"
with the whole of "stop", and "hey jarvis", a second's pause and a
sentence with the sentence. That is a robot's voice into a file. It says the path works and that a near-rhyme can wake
him; it says nothing of how often a real room does, how often a real
voice is missed, or how either changes with the threshold. Those, where a
turn ends for a real speaker, what DougVoice's microphones make of a
voice across a room, the unit under real systemd, and the face on the
real Whisplay are all still to be measured on the machines.
