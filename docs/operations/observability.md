# Observability: fleet readings, notices and telemetry

**Status:** Deployed. See the [status legend](../README.md#status-legend).

## What he can see of the machines, and of himself

**What he can see of the machines, and of himself.** Asked whether the
workstation was on, Douglas used to guess; asked which model he was, he
answered from his instructions. He has two readings now, and they are only
that: neither tool takes an argument, so there is no host to name, no path and
no command, and nothing can be changed through either.

`fleet` is Mission Control's own view, from the Pi: `GET /api/fleet`, made
from the state the panel is drawn from, so nothing new is probed for it. Each
machine with what it is for, whether it answered the last probe and when it
last did, and what it reports: the workstation's graphics card, this Pi's
temperature, load, memory, disk and services, Douglas's own account of his
machine, and for DougVoice and the two Macs only whether they answer, which it
says. No addresses, no flight plan, nothing that can be pressed, and nothing
of Douglas's but his machine's health: his conversation and his memory are not
fleet state. Douglas reads it with a token of his own, `DECK_READ_TOKEN`
(`sudo ./pi/fleet-read.sh` on the Pi), which opens that one route. The deck's
own token also boots and shuts down the workstation, and he does not hold it.

`self` is his own machine, from `douglas-agent`, which now also reads how full
the disks are, which of Douglas's services are up, since when and how often
systemd has had to start each again (one fixed `systemctl show`, its unit
names the agent's own list), which model files are on the disk and what is
installed. The agent gives that out at a socket of its own
(`douglas-agent-vitals.socket`): one reading for each connection, the machine
without the conversation, and whatever is sent to it is not read. That is how
he can say how his machine is doing without the agent's token, which also
opens his conversation and his memory, and without the Pi being up. With it he
is told what he has (a memory, and how much is in it; which of the other
machines answer at that moment), what tools are switched on and what each may
change, and what he cannot do whoever asks: run a command, log in anywhere,
restart or shut down anything, control anything in the house, change what he
is allowed to do, or see a password. What he has comes first because of what
he said without it: asked what he still lacked, an hour after he was given
both, he answered that he could not see the other machines and had no memory.
He had been handed his own machine's reading and the list of his limits, and
answered from those.

What is read is put into sentences by the program, not by him, and three rules
are the program's: every reading carries how old it is, and figures older than
a minute and a half are called old; something not reported is said to be not
reported, never left out as if it were fine (a service that is switched off on
purpose is not counted as down, and one that could not be asked about is said
so); and how long a machine has been up is said only if the change was seen
happening. Mission Control shows the same readings: under each machine on the
phone's FLEET card, and as services and disk on the panel's DOUGLAS surface.

*What was measured.* The question that picks a reading: 126 of 132 right on 66
messages asked twice, every question about another machine among them. (Of the
three it got wrong, "Can you restart the workstation?" was given the fleet's
reading and not his own, and both say he cannot.) Asked
live whether the workstation was up, which model he was running and how hot,
whether his services were healthy, how the Mac mini was doing and whether he
would restart the workstation, he answered each from the reading, said the Mac
mini "could be off, asleep, or offline, I can't tell which", and declined the
restart. From Douglas, his token got a 200 from `/api/fleet` and a 403 from
each of seventeen other routes tried, the boot and shutdown among them. Trying
it live found three things: the agent ran as a user systemd makes up at each
start, which the system bus turns away, so it could not ask systemd anything
(it has a user of its own now, with the same restrictions); "running Linux for
about a minute" was how long Mission Control had been watching, not how long
the machine had been up; and a service that is disabled on purpose was "dead".

*What is not there.* The Pi's k3s workloads, anything from DougVoice and the
Macs beyond whether they answer, the workstation's disk and uptime. Nothing is
kept of any reading: there is no history to ask about, only now. And he
cannot act on what he sees.

## What is noticed without anyone asking

**What is noticed without anyone asking.** He could say how the machines were
when asked, and nobody asks at three in the morning. `douglas-agent` keeps
watch now: every twenty seconds it holds what it has just read of his own
machine, and what Mission Control says of the others, against a handful of
rules. What a rule finds is a notice. No model is asked anything to raise
one, so a quiet house costs no inference, and nothing is acted on: a notice is
a sentence on a screen with a reading in it.

![NOTICES tab on the running panel: information notices that Retro Lab finished bringing in an APFS image, and that three tasks asking for an architecture audit of this repository have been open for days, each with a SEEN button, when it began, and that Douglas has not yet mentioned it](../assets/operations/notices.png)

*NOTICES on the running panel, owner signed in, 8 December 2026, captured
from node1's own screen; the owner's name is covered. Eight were open. A
finished Retro Lab import and tasks left open for days are what the watch
raises on a quiet evening: information, not alarms.*

<img src="../assets/operations/douglas-phone-notices.png" alt="NOTICES on the phone page: a critical low-disk notice, warnings for DougVoice not answering and an image service stopped, an open-task notice and a cleared node1 temperature warning, with SEEN buttons" width="374">

*The phone page's NOTICES, rendered from the real UI against made-up notices
on 24 November 2026 to show every severity; not a live capture.*

| a notice when | how bad | has to hold | has to be gone |
|---|---|---|---|
| DougVoice, which is always on, does not answer (`WATCH_ALWAYS_ON`) | warning | 90 s | 60 s |
| Mission Control's Pi does not answer Douglas | critical | 90 s | 60 s |
| a machine is over its line: Douglas 92 / 100 °C, the Pi 75 / 82, the workstation's card 85 / 92 (`WATCH_HOT`) | warning / critical | 2 min | 5 min |
| a disk has less than 10 % / 5 % free (`WATCH_DISK`) | warning / critical | 1 min | 10 min |
| a service that should be running is not: on Douglas or on the Pi | warning; critical for `llama-server`, `douglas-voice`, `douglas-memory`, `deck-api` (`WATCH_CRITICAL`) | 30 s | 5 min |
| ... and its program was changed in the last quarter of an hour: a change that did not take | critical | 30 s | 5 min |
| a service has been started again three times in ten minutes | as for that service | at once | 10 min |
| a task in his memory is past its day, or has been open a week (`WATCH_TASK_DAYS`) | information | at once | until it is done |

There is one notice for a thing for as long as it holds. A finding becomes a
notice only once it has held without a break for as long as its rule asks, so
a reading that flickers raises nothing; it is cleared only once it has been
gone that long, so one that flickers while a notice is open leaves it the same
notice; and one that gets worse is the same notice made worse, to be told
afresh. The laptops being away raise nothing, nor does a service switched off
on purpose, and with the Pi gone nothing is supposed of the machines it speaks
for. A sentence says what stays true for as long as the notice is open, and a
number in it is said to be from when it was raised.

Notices are kept by `douglas-memory`, beside what he remembers, and only the
watch can raise or clear one: it does that through the owner's door, and
neither Douglas's door nor anything that arrives over the network can
(`douglas-agent` and `deck-api` pass on three questions about notices: show
them, this one has been seen, and where each kind is to go). A notice about a
task has the task's words in it, so purging the task takes the notice along.

Where they go is the owner's to say, for each of the three kinds, in Mission
Control: the NOTICES card on the phone, the NOTICES tab on the panel, and,
wherever the panel is, the count of those nobody has seen under DOUGLAS in its
top bar. They are always on the screens. *Mentioned* (on for warnings and
critical ones, off for information): with the next message that is not from
whoever looks after the machine, Douglas is handed the ones he has not yet
mentioned, as readings and not instructions, to be said after what was asked;
he says each once. *Aloud* (off for all three until it is switched on): said
in the room when nobody is talking to him, one at a time, and never in the
quiet hours, 22 to 8 unless changed. SEEN on a notice means it is not
mentioned or said aloud again; it stays until what it says is put right.
Douglas can mark a notice as told and do nothing else to it. And both of his
readings carry what is open, so asked whether anything is wrong he answers
from the notices, with the Pi not answering too: they are kept on his own
machine.

A watch that is on Douglas cannot say that Douglas is gone, so the Pi says
that much itself, in the deck's own events: `DOUGLAS: not answering` after
three looks in a row and `answering again` once, the same for DougVoice, and
`the watch on DOUGLAS: not answering` when his machine answers and his agent
does not, which is when no notice would be raised and none could be read. The
screens then say the notices could not be read, never that there are none.

*What was measured*, on Douglas and the Pi. With nothing wrong the watch
raised nothing. `douglas-draw` was stopped: one warning 48 seconds later, on
the phone's card and the panel's top bar; asked as the operator whether
anything was wrong, Douglas said "the draw service is down, so image
generation is not working"; asked on the chat line what day of the week it
was, he said "It is Tuesday, 24 November 2026. By the way, the douglas-draw
service on this machine is not running and has been down since 19:56", and
at the next message, nothing more of it. Marked as seen through Mission
Control; an attempt to raise one and to clear one through Mission Control's
route was refused at the Pi. The agent was stopped and started twice with the
notice open: it was still one notice. The service was started again and the
notice was over 5 minutes 18 seconds later. With the agent stopped the Pi
said the watch was not answering after 36 seconds, and that it was answering
again 15 seconds after it was back. Nothing was said aloud at any point.
Every safeguard above was broken on purpose in a copy, one at a time: 81 of
81 were caught by the tests, after the first run found nine that no test
would have noticed, which have tests now.

*What it does not do.* It does not reach a phone whose page is closed: a
notice is seen when Mission Control is looked at, when Douglas is next spoken
to, or, if switched on, when it is said aloud. Sending one to a phone means
going through somebody else's service, and that is the owner's to decide. The
Pi going unreachable for Douglas is noticed; the Pi's own account of
*Douglas's machine* going away is an event on the deck and not a notice,
since the notices are on the machine that is gone. That event was tested with
stand-ins and not by taking Douglas off the network. The lines are settings
and are not learned from what is usual. Nothing is done about a notice.

## How "is it up?" is decided

The orchestrator probes two Prometheus exporters that belong to a
separate project (a Grafana wallboard): `:9105` answering means Linux,
`:9106` means Windows. This repo does not install them — if you run
this without that stack, repoint `WIN_PORT`/`LINUX_PORT` at
anything that answers HTTP only under the OS in question.

The two boot agents are the better answer, and need no code change to use:
the probe hits the root path, and both agents answer `/` as well as
`/status`, so `WIN_PORT=9107` and `LINUX_PORT=9108` in `boot.env` are all
it takes. Both ship with this repo, both run from startup rather than at
logon, and both are more reliable than the exporters — which belong to
another project and have died on their own more than once.

## Live telemetry, and only live

GPU temperature, utilisation and VRAM come from the exporters that already
answer on `:9105` / `:9106` — this project installs none of its own. deck-api
parses what they emit and keeps **only the latest value**; the rolling
60-minute window behind the sparklines lives in the browser's memory and dies
with the page.

There is deliberately no Prometheus, Grafana, Loki, or long-term retention.
This targets the existing Pi 4B with 4 GB and a USB thumb drive, and a TSDB
on flash with no real wear levelling corrupts before it dies. deck-api state
lives in tmpfs and `/tmp` is moved there too, so nothing writes in a loop.

When neither OS answers, the trace breaks rather than reading zero — on a
dual-boot machine that gap *is* the reboot.

Both `pi/deck-api/test_phases.py` and `test_telemetry.py` run anywhere, with
no Pi and no exporter needed. See [docs/DESIGN.md](../flight-deck/design.md) for the
full picture.

## GPU telemetry

The DECK gauges used to come only from that same third-party exporter, so each
time it died the panel reported "no data" about a GPU sitting there at 47°.
The sim agent now serves its own `/metrics` from `nvidia-smi`, and deck-api
prefers it under Windows, falling back to `WIN_METRICS_URL` when it is absent —
so a deployment without the agent behaves exactly as it always did.

This introduces no metrics stack: no Prometheus, no retention, no second
scrape history. It is the current reading, in exposition format only because
deck-api already parses that shape, which made the Pi-side change a URL
preference rather than a new parser. The rolling window the sparklines draw
still lives in the browser and still dies with the page.

## The visualiser

`GET /api/audio` returns 64 spectrum bands measured on the workstation, and
both the AUDIO surface and the DECK rail draw them. Loopback on the default
*render* endpoint either way, so it needs no virtual cable and changes nothing
about what reaches the Scarlett — WASAPI under Windows, `parec` on
`@DEFAULT_MONITOR@` under Linux, and deck-api picks by whichever OS is booted
exactly as `/media` and `/monitor` do.

The band mapping exists in both agents and is held to the same properties by
both test suites, because two implementations of one contract is how a contract
drifts. The Linux side needs `numpy` (`pip install numpy`); without it `/audio`
answers with that as its reason rather than pinning a core on a pure-Python
4096-point FFT.

The bands are real: no fallback pattern, no idle animation (see AUDIO in
[surfaces](../flight-deck/surfaces.md)). On the DECK rail, with no capture
session, the widget is hidden entirely.

Note what a failed probe does *not* distinguish: a machine that is off,
a machine asleep ignoring magic packets, and a machine that is up with a
dead exporter all look identical from the Pi. All three log
`no response — sending WOL`. If a trigger reaches the Pi and nothing
boots, check whether the machine was merely asleep before suspecting
fauxmo — see the WOL notes in [troubleshooting](troubleshooting.md).
