# Flight Deck surfaces

**Status:** Deployed. See the [status legend](../README.md#status-legend).

Five surfaces behind a persistent 72 px strip, all of them live at once —
nothing is unmounted when you look away, because reloading the Grafana frame
would restart the playlist every time you glance at DECK.

These are rendered from the real `deck-ui` at true panel pixels by
`tools/screenshots.mjs`, against a scripted state frame. They are what the
panel looks like, not a mock-up, and they can be regenerated after any change.

**DECK** — the boot you just asked for, while it happens. Phase track,
rolling GPU telemetry, the fleet, and an ABORT that only appears with a boot
in flight.

![DECK](../img/deck.png)

**NAV** — a moving map from the sim agent's observed position. Waypoint
search hits real OpenStreetMap data, plans are saved on the Pi, and the trail
is where the aircraft has actually been. Pinch to zoom; FIT hands framing back
to the auto-fit.

![NAV](../img/nav.png)

**SIM** — observed aircraft state and the controls that command it. The panel
never draws the commanded state: a tap shows PENDING over the last *observed*
value, and only the simulator moving it changes what you see. That is what
makes a command MSFS ignored look like a failed command instead of a lie.

Each autopilot bug carries the mode that reads it. A bug on its own is only a
target — set AP SPD to 165 with no mode engaged and the throttle never moves —
so the tile says *FLYING THIS BUG* or *BUG ONLY · MODE OFF* rather than leaving
a number sitting there looking authoritative.

![SIM](../img/sim.png)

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

![SCREENS](../img/screens.png)

**AUDIO** — what is playing, and what it actually sounds like. The spectrum is
measured on the workstation by the sim agent's WASAPI loopback capture, because
the panel runs on the Pi and has no audio of its own to look at. Reachable from
the strip or by tapping the now-playing widget on DECK — the transport buttons
inside it still skip rather than navigate.

The bands are real. There is no fallback pattern and no idle animation: silence
draws flat bars, and no capture session says so in words. A visualiser driven by
track position would be the same class of lie as drawing a commanded gear
position, which this panel refuses to do anywhere else.

![AUDIO](../img/audio.png)

**DOUGLAS** — the AI, on its own box. Push-to-talk on the left, the
conversation in the middle, and on the right what Douglas is spending: GPU,
unified model memory, tok/s, CPU, RAM, temperature and power. The panel has no
microphone, so holding PUSH TO TALK asks Douglas to have DougVoice listen —
the same as DougVoice's own button — and the button's colour is the voice
pipeline's observed state, not the press. Everything comes from
`douglas-agent` via `/api/douglas`, polled only while the surface shows; with
the agent unreachable every meter reads "—" rather than an idle-looking 0.
Under the meters, his services (how many are up, by name the ones that are
not) and his disk. The middle column has three readings, picked at its head:
the conversation, what he remembers, and what he did (see [memory](../memory/README.md));
correcting a memory opens the on-screen keyboard with its words in it. The
conversation goes back through the whole record: at the top of it, or on
EARLIER, thirty older lines are fetched at a time and put above without the
view moving, here and on the phone, and what ChatGPT said to him is marked
CHATGPT, not YOU.
Reachable from the strip or by tapping the DOUGLAS line under DECK's boot
tiles.

![DOUGLAS](../img/douglas.png)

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

![IDLE](../img/idle.png)

**jobContext** — the pre-existing Grafana wallboard, framed as-is. Flight Deck
provisions no dashboards, stores no eval data, and contributes only the strip,
the sub-nav built from Grafana's own dashboard list, and AUTO pinning.

*Not shown: the frame's contents are third-party software that is not part of
this repo, and a screenshot of a stand-in would document nothing real.*
