# Secretary Mode

**Status:** Deployed: `douglas-secretary` is running on Douglas, and the first real meeting has been recorded (see [synopsis](secretary-synopsis.md)). The installation notes below were written before deployment. The hardware checks they list (iPhone background recording, a real room) remain open. See the [status legend](../README.md#status-legend).

A meeting recorded when the owner asks, kept on Douglas, written down and
summarized there, and kept apart from what Douglas remembers
(`docs/voice/secretary-wake-plan.md` has the design). It is a service of its
own, `douglas-secretary` (`douglas/douglas-secretary.py`), under a user of
its own, and on purpose: the voice pipeline holds every key Douglas has
and writes the record his memories are made from, so hours of other
people's speech are kept somewhere it cannot open.

**None of this has been installed or run on the machines yet.** It is
built and tested with a stand-in recogniser and a stand-in model, and the
whole chain was run by hand here with a browser on the phone page and the
panel. What that shows and what it cannot is at the end of this section.

**Recording.** On the phone page, under MEETINGS, RECORD A MEETING puts
the question first: "Everyone who can be heard has to know that this is
being recorded, and to have agreed to it. Say so out loud before you hold
the button." The recording begins on a hold of THEY HAVE AGREED, and the
service refuses a start that does not carry that word. Nothing else
starts one: no schedule, no calendar, nothing he hears, and no tool of
his. There is one at a time, the whole house over. For as long as it goes
on it shows on every screen, REC and the time on the phone page and in
the panel's top bar. The phone that is recording can pause it and mark a
place in it (MARK THIS PLACE); any screen can stop it, with a hold.

**With the house's microphones**, where the owner has switched that on
(`SECRETARY_HOUSE=1` in `secretary.env`, then `secretary-setup.sh` again:
that is what gives the voice pipeline the door for sound). The panel and
the phone page then both offer RECORD WITH THE HOUSE'S MICROPHONES, with
the same question and the same hold. It is refused while Douglas is
listening to someone, while DougVoice is not connected, and while the
microphone is muted, and each refusal says which. When it begins he
stops speaking, at once, and says nothing in the house until it is over.
The pipeline hands what DougVoice sends to `douglas-secretary` twenty
seconds at a time and keeps none of it; if the service is being
restarted, up to ten minutes wait in memory, and past that the oldest
piece is dropped and shows as a gap. A meeting recorded this way is
paused, gone on with, marked and stopped from any screen, since no one
screen holds the microphone. Besides REC on every screen, DougVoice
itself says RECORDING, with a steady red light, for as long as it goes
on (see [the house's microphone](wake-word.md)). It needs DougVoice in stream
mode: with a wake word on the Pi itself nothing reaches Douglas to record.

The phone records with its own microphone. The sound is cut into pieces
of twenty seconds and each is kept on the phone until Douglas has
answered for it, so a link that drops loses nothing, a phone out of reach
of the house sends what it has when it is back, and a page reloaded in
the middle goes on from where it was. What a reload does lose is the
piece that was not yet cut, twenty seconds at most, and the gap shows on
the meeting's timeline rather than being closed up.

**Written down.** Stopped, the sound is cut at quiet places and each
span is a job for `douglas-compute`: done on the workstation's card, or
on Douglas's own CPU when the card is not to be had. A meeting marked
PRIVATE is written down on Douglas only and nothing is proposed from it.
Nothing is sent to a service outside the house, ever.

**Meeting synopsis.** Douglas reads short timestamped sections independently. The executive summary and
categorized notes use the verified wording of the transcript. Decisions keep their history, assigned work
is distinguished from suggested follow-up, and each finding carries its supporting times. The meeting
page and PDF flag incomplete coverage. The full transcript is available for review, and the owner can
request a new synopsis from it. [Synopsis architecture and evaluation](secretary-synopsis.md)

**What needs a yes.** Things that look worth his remembering are
proposed, under PROPOSED FOR HIS MEMORY, each with the line it rests on.
Each waits for the owner: a hold puts it in his memory (as it stands, or
reworded first), a touch dismisses it. Until then nothing of a meeting is
in his memory, and his memory never reads a transcript. What is put there
says which meeting it came from. A private meeting proposes nothing.

**As a document.** A meeting's page on the phone has SAVE AS PDF, and
PDF OF THE NOTES ONLY once there is a summary. The document has what the
page has: what it was about, when and for how long, that those present
agreed, the summary, the notes with their times, the places marked and
what was said, with the gaps where there are any, and a line at the foot
saying it was written down by a machine and not checked by a person.
What was proposed for his memory is not in it. It is made when it is
asked for and kept nowhere on Douglas or the Pi: the file is the phone's
from then on, and where it goes is the owner's doing. The route is
`GET /api/douglas/secretary/pdf?id=<meeting>&what=all|notes|transcript`,
behind the deck's token like the rest. `douglas/douglas_pdf.py` writes
it, with no library and no font carried in the file, so its letters are
those of Western European writing; a character they do not have is shown
as "?" and the document says how many there were.

**Kept, and deleted.** The sound is kept for seven days after it has
been written down (`SECRETARY_KEEP_AUDIO_D`; `SECRETARY_DROP_AUDIO=1`
keeps none), the meeting for ninety after it stopped (`SECRETARY_KEEP_D`),
a private meeting for the shorter of the two. HOLD TO DELETE on its page
removes its sound, its words and its rows at once and leaves one line:
the day, and that a meeting was deleted. The folder
(`/var/lib/douglas-secretary`) is closed to every other user on Douglas.
It is not encrypted.

**Installing**, on Douglas, after `compute-setup.sh`:

```
sudo ./douglas/secretary-setup.sh
```

It makes the user, the two doors (the owner's, which `douglas-agent`'s
unit is given, and one for sound from the house's microphones, which
nothing is given unless `SECRETARY_HOUSE=1`, and then only the voice
pipeline), and writes `/etc/douglas/secretary.env` if there is none.
Nothing is recorded by installing it. `check` says what it would run with:

```
sudo systemd-run --pipe --wait --quiet -p User=douglas-secretary \
     -p EnvironmentFile=/etc/douglas/secretary.env \
     python3 -I /opt/douglas/douglas-secretary.py check
```

`sudo ./douglas/secretary-setup.sh off` stops it all and leaves what was
recorded where it is. The screens are the Pi's: `sudo ./pi/setup-deck.sh`
there.

**The watch** raises a notice for a recording that no sound has reached
for ten minutes, one that has gone on for two hours (it stops by itself
at four), the room for recordings nearly used up, a meeting none of which
could be written down, and, as information, a meeting that is ready and
has things waiting for a yes. A meeting is named in a notice by its day,
never by its title or by anything that was said.

| File | Settings |
|---|---|
| `/etc/douglas/secretary.env` | `SECRETARY_HOUSE` (`0`: only a phone records), `SECRETARY_KEEP_AUDIO_D`/`SECRETARY_KEEP_D`/`SECRETARY_DROP_AUDIO` (7, 90, 0), `SECRETARY_QUOTA_MB` (4096: past it no recording is begun), `SECRETARY_ASK_H`/`SECRETARY_MOST_H` (2, 4), `SECRETARY_QUIET_S` (600: no piece for this long is shown as interrupted), `SECRETARY_SETTLE_S`/`SECRETARY_AWAIT_H` (600, 24: how long a stopped meeting's last pieces are waited for), `SECRETARY_SPAN_S`/`SECRETARY_LOOK_S` (300, 30), `SECRETARY_LANGUAGE` (empty: the recogniser finds out), `SECRETARY_COMPUTE` (`douglas-compute`'s door; empty: nothing is written down), `SECRETARY_LLM_URL`/`SECRETARY_LLM_MODEL` (`http://127.0.0.1:8081`, `douglas`; no URL: nothing is summarized), `SECRETARY_SLOT`, `SECRETARY_LLM_TOKENS` (1500), `SECRETARY_PART_CHARS` (optional smaller input cap) |
| `/etc/douglas/agent.env` | `SECRETARY_OWNER_SOCKET` (written by the installer; without it the screens say it is not installed) |

What the tests show, and what they cannot. They run the real service,
the real ledger beside it and the real installer under a scratch root,
with a recogniser and a model that are stand-ins: consent refused and
given, pieces in and out of order, a pause and a gap, a phone that goes
away and comes back, the spans and their times put back, every way a
note fails the check, a yes and a no, deleting, the two doors, the PDF
taken apart and read back, and that no title and no word is in a
journal. In a browser here, against the whole chain: a meeting recorded
on the phone page from a made-up microphone, marked, paused, stopped,
written down, summarized, approved into the real memory, saved as a PDF
that two other programs opened, and stopped from the panel; and a
meeting recorded with the house's microphones, from the panel and from
the phone page, with the real voice pipeline in the chain and a made-up
DougVoice sending it sound: begun, refused while muted, paused, gone on
with, marked, stopped and written down. They do not
show that a real iPhone lets the page keep its microphone with the
screen locked or in the background, or saves the PDF where the owner
expects; what `faster-whisper` makes of a real room, or of DougVoice's
microphones across one; how good the notes of the real model are, only
that bad ones are dropped; or anything about the units under real systemd.
