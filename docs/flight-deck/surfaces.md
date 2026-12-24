# Flight Deck surfaces

**Status:** Deployed. See the [status legend](../README.md#status-legend).

Five surfaces behind a persistent 72 px strip, all of them live at once —
nothing is unmounted when you look away, because reloading the Grafana frame
would restart the playlist every time you glance at DECK.

Two kinds of picture are on this page, and each caption says which it is.
DECK, SCREENS, DOUGLAS and IDLE are **live captures** of the running panel,
taken at true panel pixels on 8 December 2026 with the network addresses and
personal names covered. NAV, SIM and AUDIO only have something to show while
the simulator is flying or music is playing, so those three are **rendered**
from the real `deck-ui` by `tools/screenshots.mjs` against a scripted state
frame: the layout is the panel's own, the numbers are made up. The full list
is in the [asset catalogue](../assets/README.md).

**DECK** — the boot you just asked for, while it happens. Phase track,
rolling GPU telemetry, the fleet, and an ABORT that only appears with a boot
in flight.

![DECK surface: no boot in flight, the workstation up on Linux, GPU temperature, utilisation and VRAM tiles with a rolling temperature chart, the event log, and six fleet cards (Doug Dualboot, Doug Prime, Douglas, MiniDoug4 offline, DougMobile, DougVoice)](../assets/flight-deck/deck.png)

*DECK at rest. Live capture from the running panel, 8 December 2026; IP addresses covered. MiniDoug4 really is
off, and its card says so instead of showing stale numbers.*

Under the DOUGLAS line sits **AI USAGE** (added after that capture): how much
of the Claude and ChatGPT plans is used, as each plan's fullest limit. A tap
opens a card with every limit, its percentage, when it resets, and a tick for
how far through the window the clock is. The numbers are read on the
workstation, under Linux, by `linux/media-agent.py` (`GET /usage`), which asks
each provider's own program and never reads a token: the Codex that the ChatGPT
desktop app ships, and the Claude Code that the Claude desktop app ships.
Neither is sent a prompt. Claude Code has to be signed in once on the
workstation (`claude auth login`, with the copy under
`~/.config/Claude/claude-code/`); until then its half of the card says so.
deck-api keeps each provider's last true reading, so in Windows or with the
workstation off the card shows those numbers with their age, and a limit that
has reset since its reading shows as unknown, not as zero.

**NAV** — a moving map from the sim agent's observed position. Waypoint
search hits real OpenStreetMap data, plans are saved on the Pi, and the trail
is where the aircraft has actually been. Pinch to zoom; FIT hands framing back
to the auto-fit.

![NAV surface: a moving map of central Florida with a three-waypoint flight plan from Orlando Executive and the aircraft's position and trail](../assets/flight-deck/nav.png)

*NAV, rendered from the real UI against a scripted flight (`tools/screenshots.mjs`).
A live capture needs the simulator running on Windows.*

**SIM** — observed aircraft state and the controls that command it. The panel
never draws the commanded state: a tap shows PENDING over the last *observed*
value, and only the simulator moving it changes what you see. That is what
makes a command MSFS ignored look like a failed command instead of a lie.

Each autopilot bug carries the mode that reads it. A bug on its own is only a
target — set AP SPD to 165 with no mode engaged and the throttle never moves —
so the tile says *FLYING THIS BUG* or *BUG ONLY · MODE OFF* rather than leaving
a number sitting there looking authoritative.

![SIM surface: a Beechcraft Baron's observed readouts (airspeed, altitude, heading, vertical speed, RPM, fuel) and tiles for gear, flaps, lights, autopilot modes, radios and transponder](../assets/flight-deck/sim.png)

*SIM, rendered from the real UI against a scripted aircraft state
(`tools/screenshots.mjs`). A live capture needs the simulator running on Windows.*

**SCREENS** — one card per monitor, named by its position on the desk, with a
button per input the panel declares. DDC/CI over whichever OS is booted:
Windows answers through the sim agent, Linux through `media-agent.py`.

Panels that won't declare their inputs — the HP 32f refuses the capabilities
request outright — fall back to `MON_DEFAULT_INPUTS`, an operator-stated fact
about this desk rather than a guess from a model table. Whatever that list
says, the input a monitor is *observed on* is always offered too: a default
written for two identical HPs mentions no DisplayPort, and without that rule
the panel could move a third monitor to HDMI with no button anywhere to bring
it back.

Monitors may come and go while the workstation is up. Windows lists them anew
on every poll. Under Linux `ddcutil detect` is too slow for that, so the agent
keeps its list and detects again, on a thread of its own, only when the
kernel's account of what is plugged in (`/sys/class/drm`) changes: a monitor
plugged in has its card a poll or two later. A card goes when its monitor is
both disconnected and silent. A monitor sent to another input is disconnected
too, as the kernel sees it, but it still answers, and it keeps its card for as
long as it does: that card is the way to bring it back.

![SCREENS surface: four monitor cards (an unnamed i2c panel, two HP M32f, a Samsung Odyssey G91F) each with its current input and a button per input](../assets/flight-deck/screens.png)

*SCREENS. Live capture from the running panel, 8 December 2026, with four monitors answering over DDC from the
Linux boot. The first card has no name because that monitor does not report one.*

**AUDIO** — what is playing, and what it actually sounds like. The spectrum is
measured on the workstation by the sim agent's WASAPI loopback capture, because
the panel runs on the Pi and has no audio of its own to look at. Reachable from
the strip or by tapping the now-playing widget on DECK — the transport buttons
inside it still skip rather than navigate.

The bands are real. There is no fallback pattern and no idle animation: silence
draws flat bars, and no capture session says so in words. A visualiser driven by
track position would be the same class of lie as drawing a commanded gear
position, which this panel refuses to do anywhere else.

![AUDIO surface: now playing with album art and transport buttons above a 64-band spectrum](../assets/flight-deck/audio.png)

*AUDIO, rendered from the real UI against a scripted track and spectrum
(`tools/screenshots.mjs`). With nothing playing, the live surface reads "no
source" and draws flat bars.*

**DOUGLAS** — the AI, on its own box. Push-to-talk on the left, the
conversation in the middle, and on the right what Douglas is spending: GPU,
unified model memory, tok/s, CPU, RAM, temperature and power. The panel has no
microphone, so holding PUSH TO TALK asks Douglas to have DougVoice listen —
the same as DougVoice's own button — and the button's colour is the voice
pipeline's observed state, not the press. Everything comes from
`douglas-agent` via `/api/douglas`, polled only while the surface shows; with
the agent unreachable every meter reads "—" rather than an idle-looking 0.
Under the meters, his services (how many are up, by name the ones that are
not) and his disk. At the head of that column are three buttons, and the
column shows the readings of the one chosen: Douglas himself, **Old Man
Doug**, the laptop that does his acquisitions (jobs running, waiting, done
and failed in the last day, what the job under way is doing and for how
long, a row for each of his last five jobs by the id Douglas gives for it
(its kind, how it stands, its times; never what it is about), his lookups
and watches, and the laptop's own health), or
**PhotoLab**, which is what the workstation's eGPU is called while it makes
his pictures: its load, memory and temperature as the deck reads them under
Linux and under Windows alike, the last hour of its load, and whether it is
drawing, ready, or not to be had. With a game on the card, or under a system
where the picture engine does not run, the button reads EGPU and only the
readings are shown. Each button says what its machine is doing whichever is
being read. The job counts are numbers and a few listed words, read on Old
Man Doug by a collector of his own
([peer-health](../../tools/peer-health/README.md)): what a job is about
never reaches the deck. The middle column has three readings, picked at its head:
the conversation, what he remembers, and what he did (see [memory](../memory/README.md));
correcting a memory opens the on-screen keyboard with its words in it. The
conversation goes back through the whole record: at the top of it, or on
EARLIER, thirty older lines are fetched at a time and put above without the
view moving, here and on the phone, and what ChatGPT said to him is marked
CHATGPT, not YOU.
Reachable from the strip or by tapping the DOUGLAS line under DECK's boot
tiles.

![DOUGLAS surface: HOLD TO TALK on the left; the conversation in the middle, where Douglas says he does not know a name he was asked about and answers two date and time questions; on the right GPU, model memory, generate and prompt rates, CPU, RAM, APU temperature and power for the Nemotron model server](../assets/douglas/panel.png)

*DOUGLAS. Live capture from the running panel, 8 December 2026; a personal name covered. The exchange at the top
is a real one: asked about a person he had no record of, he said so
instead of inventing someone. The idle meters (0 tok/s, 7 W) are what the
model server reads between turns.*

## The resting state

**IDLE** — the resting state, and the default surface: a clock, the boot
tiles, and the fleet's status cards. The panel spends most of its life with nothing
happening, and its previous default was the densest surface it has. Nothing
here updates faster than once a second, nothing glows, and the only colour is
the green of a machine that is actually up. The strip has no IDLE button on
purpose — you do not navigate to rest, the panel returns there by itself.
`DEFAULT_SURFACE=evals` in `boot.env` restores the old behaviour.

A SHUT DOWN control lives on DECK beside ABORT — same hold-to-arm, amber
rather than red, powering the workstation off through whichever OS is up
(`/shutdown` on either boot agent). It hides during a boot, ABORT hides
outside one, so the two never appear together and each keeps the full width.

![IDLE surface: a large clock and date, four boot tiles (Flight Sim, Squadrons, Windows, Linux) and six fleet status chips](../assets/flight-deck/idle.png)

*IDLE. Live capture from the running panel, 8 December 2026.*

**jobContext** — the pre-existing Grafana wallboard, framed as-is. Flight Deck
provisions no dashboards, stores no eval data, and contributes only the strip,
the sub-nav built from Grafana's own dashboard list, and AUTO pinning.

*Not shown: the frame's contents are third-party software that is not part of
this repo, and a screenshot of a stand-in would document nothing real.*
