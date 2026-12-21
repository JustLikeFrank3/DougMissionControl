# DougBeacon

**Status:** Deployed, not validated: it runs on node1 and follows Douglas,
but speaking and a meeting recording have not been seen on it, and nobody
has yet looked at the lamp and said what the eye sees. See the
[status legend](../README.md#status-legend) and [what is proven](#what-is-proven).

A lamp in the room that shows what Douglas is doing: idle, listening,
thinking, speaking, recording a meeting, work that is out, a yes that is
waited for, a job that finished, or that he cannot be reached. It is an
indicator and nothing more. It decides nothing, asks no model anything, and
Douglas neither calls it nor knows it is there.

The lamp is the Octolamp given out at GitHub Universe
([martinwoodward/octolamp](https://github.com/martinwoodward/octolamp)): an
Adafruit Sparkle Motion Mini (ESP32) driving one strip of 110 LEDs, running
the [WLED](https://kno.wled.ge/) firmware it came with. Nothing was flashed
and nothing was added to it: it is driven over WLED's own
[JSON API](https://kno.wled.ge/interfaces/json-api/) on the house network.

Fleet id: `dougbeacon`. Its address, hardware address and network are this
house's own and are not kept in this repository.

## What is proven

| | |
|---|---|
| Tests against a stand-in lamp and a stand-in agent | `dougbeacon/test_dougbeacon.py` (104), `pi/deck-api/test_beacon.py` (40 checks), the card's wording in `tests/test_deck_ui.mjs`. The stand-in lamp behaves as this lamp was seen to behave and numbers its effects differently, so nothing passes by knowing a number. |
| Safeguards removed one at a time in a copy | 31 of 31 noticed by the tests (recording above everything, the green flash only on `completed: true`, the role on the door, the three paths, no redirect, no proxy, and the rest) |
| The whole chain on loopback (page, `deck-api`, the service, stand-ins) | by hand, 2026-12-20; it found one fault the unit tests had not (changing one state twice), now a test |
| On the real lamp, as the lamp itself reports (its JSON API, read from node1) | every state's look, and again on 2026-12-21 after the owner's scheme went in (all nine, `Blink` found by name); idle → thinking → idle through a real turn of Douglas's, the lamp 0.4 s behind the agent; the test pattern; set by hand with its automatic return after a minute; the lamp restarted (its own look for 3 s, then put back); the service frozen (dark by itself within a minute) and released; the service restarted. 2026-12-20. It found one fault (a red flash after a stall), now a test. |
| The fence around the service | tried on node1: inside it the lamp connects and nothing else does |
| The panel itself | The card first went in as `js/beacon.js`. The panel's browser blocks that name, so the whole page stopped there and nowhere else, and it was not noticed until the next day: after the install the page was fetched, the panel was not looked at. Renamed `js/dougbeacon-control.js` on 2026-12-21; the panel then showed the page with the lamp's word beside BEACON (a picture of its screen, taken over SSH). `pi/deck-api/test_ui_names.py` now holds every page file and route to names that are not blocked, and against the blocker's own rules on the panel's machine. |
| Typed questions and tools in use | Measured before the change, on the owner's own turns of 2026-12-21: a question from the panel with no press before it took the agent 68 s, and the lamp's own record has nothing in that time: idle until the spoken press that came 46 s into it, which showed listening, thinking, speaking. After the change, in tests only: a real owner conversation with a tool in it (`douglas/test_owner_turn_yield.py`), the pipeline's state file and what the agent passes on (`douglas/test_douglas_voice.py`, `douglas/test_douglas_agent.py`), and the lamp's reading of it (`AtWork` in `dougbeacon/test_dougbeacon.py`). And once by hand on loopback with the real programs (the owner's conversation with a stand-in model and a real tool call, `douglas-agent` answering `/voice` over HTTP, the service driving a stand-in lamp): idle, thinking, purple for a three-second tool and two seconds more, thinking, idle; and the same for a tool of 20 ms, shown for two seconds by the count. Each new safeguard removed in a copy: 15 of 15 noticed on the lamp's side, 13 of 13 on Douglas's (two of those by the suite stopping, not by a named check). Installed on Douglas and on the Pi on 2026-12-21. On the real lamp since, by its own report: one silent test turn (`ops`) in which he used a lookup of his read idle, thinking (yellow), then `delegated` for the reason `tool` (purple) for 2.4 s, thinking again, and idle when the turn ended after 8.8 s. And one turn in the owner's own conversation, which the test did not send: thinking for the reason `owner` (yellow) for the two minutes the agent took over it (119.6 s by the agent's record), with two tools in it shown purple, for 2 s and for 15 s, and idle when it ended; the file the Secretary reads still held only `state` and `ts`. Nobody has confirmed either by eye: these are the lamp's own reports. |
| Not yet seen | **speaking** and **a meeting recording** on the real lamp: they need somebody in the room, and a recording is never started for a test. A finished job, a waiting yes and delegated work were shown only as test looks, not staged. |
| The owner's to say | what the eye sees. Everything above is the lamp's own account of itself: that yellow reads as yellow and not as amber from across the room, and that a pulse is gentle, is not something a program can report. |

## How it works

```mermaid
flowchart LR
    voice["douglas-voice (the pipeline)"] -- "writes /run/douglas/voice.json" --> agent["douglas-agent :9111"]
    agent -- "GET /status, 1 Hz" --> dv["DougVoice face and LED"]
    agent -- "GET /voice, 2 Hz" --> svc["dougbeacon (node1)"]
    svc -- "WLED JSON API, HTTP" --> lamp(("the lamp"))
    deck["deck-api"] -- "/run/dougbeacon/api.sock (owner)" --> svc
    panel["panel: DOUGLAS › BEACON"] --> deck
    phone["phone: fleet list"] --> deck
```

**One source of state.** The pipeline already writes its state on every
change, and `douglas-agent` already serves it: `GET /status` for DougVoice's
face, and `GET /voice` for Mission Control. DougBeacon reads `GET /voice`
twice a second. It is the same reading the existing indicators use, so there
is no second idea of what Douglas is doing, and no new message bus: the agent
has no push channel, and a poll every half second over the tailnet costs
about 10 ms. Nothing of what was said is in that reading or is kept: the
service takes the state word, whether a recording is on, whether a yes is
waited for, whether a job runs or just finished, and nothing else.

**Three words more, for what the pipeline's word does not say.** A question
typed on the panel or the phone is answered inside `douglas-agent`, by the
owner's own conversation, and is kept out of the pipeline's state on
purpose: no face in the house moves for it. And a tool he uses inside a turn
is only "thinking" to the pipeline. So `/voice` says, beside the word:

| In `/voice` | Means | Where it comes from |
|---|---|---|
| `owner_turn: true` | a turn is being answered in the owner's own conversation | that conversation, asked directly by the agent it runs in |
| `tool: true` | a tool of his is in use, on any line | the one place a tool is run (`_execute_tool`), once it is past every refusal |
| `tool_uses: n` | how many have been since his programs started | the same place; for a reader that looks twice a second and would miss a short one |

`state` and `line` are as they were, so DougVoice's face and the panel do
what they did. None of the three says which tool, which line or a word of
what was asked, and the file the Secretary reads
(`owner-turn.json`) is unchanged. An agent that says none of them is read
as before.

**One service, on node1.** `dougbeacon/dougbeacon.py` runs beside `deck-api`
as its own user, fenced like `dougring`. It is not on Douglas because his
machine does inference and recording, and a lamp must never be able to
disturb either: the service only ever reads him, on a two-second timeout,
from another machine. If the lamp, the service or node1 is away, Douglas
does not notice.

**Two files.** `dougbeacon/wled.py` is the transport: a WLED lamp, a look
(`{"on", "color", "brightness", "motion", "speed"}`), health, snapshot and
restore. It knows nothing of Douglas. `dougbeacon/dougbeacon.py` decides
which state holds and what look that is. Another light (LIFX, say) would be
another transport with the same six methods (`ready`, `connect`, `apply`,
`off`, `read`/`shows`, `health`); the half that reads Douglas would not
change.

## States and what they look like

These are the looks it comes with. Colour, brightness and way of moving are
the owner's to change, per state, from the card.

| State | When | Look |
|---|---|---|
| idle | nothing below holds | green, low, steady |
| listening | the pipeline's word | magenta, gentle pulse |
| thinking | the pipeline's word, or a question typed on the panel or the phone being answered | yellow, slow pulse |
| speaking | the pipeline's word | blue, pulse |
| recording | a meeting recording is on, or paused (dimmer) | white, steady |
| delegated | a tool at work: one in use inside a turn, a workshop job running, or his editor has work of his | purple, pulse |
| approval | something of his waits for a yes | amber, blinking |
| completed | his job's own report says done and complete | green, brighter, steady, five seconds |
| error | his pipeline is not running, or his machine does not answer | red, steady |

Six of these are the owner's scheme of 2026-12-21: ready, thinking,
speaking, a tool at work, a yes waited for, an error. Three follow from it:

- **A tool at work is `delegated`.** A job of his running, his editor
  having work of his, and a tool in use inside a turn (a search, a look
  through a camera, his memory) all turn the lamp purple. Inside a turn it
  is purple for as long as the tool is in use and two seconds more
  (`TOOL_SHOW_S`), because most tools are over within one read; then yellow
  again until he answers.
- **A recording is white.** It was purple until purple became the tool's.
  A recording has to look like nothing else, and white is the one look
  with every colour in it; a test holds the defaults to that.
- **Completed is a brightening of the same green as ready**, for five
  seconds, since ready is green now.

The ways of moving are found on the lamp by name (`Solid`, `Breathe`,
`Blink`, `Chase`), not by number, each time it is connected to: WLED's
effect numbers are not promised across versions. A slow pulse and a pulse
are both `Breathe`, at two speeds. Where the lamp lacks one, the next
candidate is used (`Fade` for breathing, `Strobe` for blinking, `Chase 2`,
`Running` or `Scan` for the chase), and steady at the last. The card says
which effect each movement got. No state comes with the chase any more; it
is still there to choose.

## When several things hold

One rule, top to bottom, the same every time:

1. **recording**, above everything, what was set by hand included. The light
   a recording has is for whoever is in the room. A test is refused while it
   is on, and one that was running ends. Quiet hours dim it and never put it
   out (it has a floor).
2. **a test**, then **what the owner set by hand**, until its time is up.
3. **error**: Douglas cannot be asked.
4. **completed**, for its few seconds.
5. **speaking, listening**: what the room hears and says.
6. **thinking**: a turn in hand, on a line of the pipeline's or in the
   owner's own conversation. While a tool is in use in it, or was within
   the last two seconds, **delegated** is shown in its place. A tool with
   no turn in hand that this lamp follows is not shown.
7. **approval**: a yes is waited for.
8. **delegated**: work of his is out.
9. **idle**.

What he is doing now outranks a waiting yes, as on DougVoice.

**The green flash is only ever a finished job.** It is shown when the agent
says `completed: true`, which it says for four seconds after a job's own
report reads done *and* complete. A job that failed, or one that is merely
over, is never green. One job is one flash, however many times the agent is
read while it says so, and one that ends during a recording is not kept for
afterwards. When the flash is over the lamp shows whatever holds *then*, not
what was there before it.

**Not answering is counted in failed reads, not on the clock.** Ten seconds
of reads that failed is an error. Ten seconds in which the service itself
stood still is not: on the real lamp a service frozen for a minute and let
go showed red for half a second before it had asked him anything, and that
is now a test.

## By hand

From the card the owner can set the lamp to any state's look, to a colour,
off, or leave it to its own page (nothing is sent to it, for people who want
to play with WLED's page). Each of these is for a time: 30 minutes if none
is given, a day at most. There is no "forever": the lamp always goes back to
following Douglas by itself, and FOLLOW DOUGLAS does it at once. What was set
by hand is kept across a restart of the service, and not past its time.

A change made at the lamp's own page while it follows Douglas is put back
within about fifteen seconds. That is deliberate: the lamp is checked
against what it should show, which is also how a lamp that was switched off
and on again gets its state back.

## Mission Control

- **Panel**: DOUGLAS › BEACON. What it shows and why, who decides (Douglas,
  the owner's hand, a test), whether the lamp answers and when it last did,
  how Douglas was last read, set by hand, test all or one state, brightness,
  quiet hours, each state's look, and what it showed lately. The word beside
  the tab is the state.
- **Fleet**: where the service is installed the lamp is a line of
  `GET /api/fleet` (`id: dougbeacon`): up when its service answers and the
  lamp answers its service, with the one word for what it shows. The phone's
  fleet list shows it. A lamp that is off raises no notice and pushes
  nothing: it is not one of the machines Douglas's watch expects to be on.
- **Routes** (`deck-api`, owner only: the deck's token, or the panel itself):
  `GET /api/beacon`, and `POST /api/beacon` with
  `{"op": "override" | "release" | "test" | "settings", ...}`. `deck-api`
  carries these to the service's socket and decides nothing. Douglas has no
  token that opens them.

Brightness scales every state. Quiet hours put a ceiling on it between two
times of day, by node1's clock; what the owner set by hand is not dimmed.

## Configuration

`sudo ./dougbeacon/setup.sh install <lamp name or address>` on node1. It
creates the user and group, installs the two files and the unit, copies
Douglas's agent token from Mission Control's file into the service's own
(without showing it), looks up the lamp's and Douglas's addresses, and
writes them into `dougbeacon.service.d/scope.conf`.

| Setting | Where | Default |
|---|---|---|
| The lamp | `DOUGBEACON_LAMP` (host or host:port), written by setup | none: the service will not start without one |
| Douglas | `DOUGBEACON_DOUGLAS`, written by setup from the deck's `DOUGLAS_HOST` | `douglas:9111` |
| How often he is read | `DOUGBEACON_POLL_S` | 0.5 s |
| Failed reads before "error" | `DOUGBEACON_GRACE_S` | 10 s |
| How often the lamp is checked | `DOUGBEACON_VERIFY_S` | 15 s |
| The lamp's own timer | `DOUGBEACON_DEADMAN_S` (0 switches it off) | 60 s |
| Which lines count | `DOUGBEACON_LINES` (space-separated; `owner` is the owner's own conversation) | all of them |
| Request timeout, tries | in `wled.py`: 1.5 s, two more tries, then a wait that doubles from 1 s to 30 s | |
| The owner's settings | `/var/lib/dougbeacon/settings.json`, changed from the card | |

## Security

- All of it is on the house network and the tailnet. Nothing is published.
- WLED's API has no login: anything on the lamp's network can set it, as
  with any WLED light. What the service adds is that the lamp is checked
  and put back, and that nothing it does reaches beyond the lamp.
- The service may talk to two addresses, the lamp's and Douglas's, and to
  nothing else (`IPAddressDeny=any` with those two allowed). Checked on
  node1: inside that fence the lamp connects, and Mission Control on
  loopback, node1's own address, the router and the internet do not. That
  matters because `deck-api` trusts loopback as the panel.
- The transport itself asks three paths (`/json/info`, `/json/state`,
  `/json/effects`), follows no redirect, uses no proxy, and never writes
  the lamp's configuration, presets, segments or LED settings.
- It holds Douglas's agent token, as DougVoice does: the agent has no
  narrower token for `/voice`. It is handed over by systemd
  (`LoadCredential`), is in no environment or command line, and the address
  that carries it is never logged.
- The socket is `0660` for the group `dougbeacon-api`, which `deck-api`'s
  user is in.
- **On the lamp, the owner's to do**: WLED's fallback access point and its
  update lock have default passwords until changed (Config › WiFi Setup, and
  Config › Security & Updates, on the lamp's own page). The Wi-Fi password is
  never read or logged by anything here: WLED does not hand it out.

## Limits

- **A typed question now shows in the room.** Whoever can see the lamp
  can see that Douglas is answering something, wherever it was typed. Not
  what, and not from where. To keep the owner's conversation off the lamp,
  name the lines that count in `DOUGBEACON_LINES` and leave `owner` out.
- **Not every tool lasts long enough to be read.** The lamp is told twice
  a second. A tool that begins and ends between two reads is still shown,
  by the count; two that do are shown as one. A tool that was refused
  (switched off, not allowed on that line) was never in use and is not
  shown. Turning speech into text before a typed turn starts is not a turn
  yet, and is not shown.
- **Needs Douglas's side.** The three words come from `douglas-voice.py`,
  `douglas_private_chat.py` and `douglas-agent.py`. A Douglas whose
  programs do not say them (an install from before this, or one that put
  the older files back) leaves the lamp showing what it showed before:
  nothing for a typed question, nothing for a tool.
- **Stock WLED cannot tell that Douglas is gone.** It has no way to ask
  anything of anyone. What it has is a timer ("timed light"), and that was
  verified on this lamp: started with one minute, it turns the light off by
  itself, and it restarts only after it has been switched off and on. So
  the service restarts it every twenty seconds; if the service or node1
  dies, the lamp goes dark within a minute. Dark means "nobody is driving
  me", never "Douglas is offline": that is red, and it takes a live service
  to say it. A lamp that could tell by itself would need custom firmware,
  which is left alone.
- **Research handed to Old Man Doug does not show.** It is not in `/voice`.
  Only workshop jobs and work at his editor are "delegated".
- **A failed job shows nothing**, and neither does a turn that went wrong:
  the pipeline writes no error word today, so red means only that it is not
  running or not answering.
- Up to half a second behind Douglas, plus the fade.
- The lamp's address is looked up when `setup.sh` runs. Give it a DHCP
  reservation on the router; if it moves anyway, run `setup.sh` again.
- The card is on the panel. The phone shows the lamp in its fleet list and
  has no controls for it.
- A muted microphone, and a meeting being written up after it has ended,
  have no look of their own: neither is among the nine states.

## Recovery

| What is seen | What to do |
|---|---|
| The lamp is dark | The service is not driving it. `sudo ./dougbeacon/setup.sh status` on node1; `journalctl -u dougbeacon`. |
| The card says NO LAMP | The lamp is off, off the network, or has a new address. Open its page by name; then `sudo ./dougbeacon/setup.sh` to look its address up again. |
| The lamp is red | Douglas's pipeline is not running, or his machine is not answering node1 ([deck shows Douglas offline](../operations/troubleshooting.md)). |
| Wrong colours after playing with its page | Nothing: it is put back within fifteen seconds. To keep its own page's look for a while, ITS OWN PAGE on the card. |
| Douglas's agent token was changed | `sudo ./dougbeacon/setup.sh`: it copies the new one. |
| The lamp will not join the network | Hold nothing, flash nothing: it opens its own access point (`WLED-AP`) after a while; its page there has the Wi-Fi settings. This one needed its password typed again and "force 802.11g" ticked. |
| The panel shows its frame and nothing else | A page file has a name the panel's browser blocks, or is missing ([troubleshooting](../operations/troubleshooting.md)). |
| Take it out | `sudo ./dougbeacon/setup.sh off`. The lamp goes dark and is WLED again; the tab says NOT INSTALLED. |
| Put the lamp back as it came | Its configuration and presets as they were on 2026-12-20 are kept outside this repository; WLED restores them from Config › Security & Updates › Backup & Restore. |
