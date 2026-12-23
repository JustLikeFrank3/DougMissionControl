# WALL-E — the fleet's physical operations unit

**Status:** Deployed, not validated: no command has been sent to him yet. See the [status legend](../README.md#status-legend).
Built on the branch `claude/walle` and, on the owner's word, installed on
19 December 2026: the services and the card on node1, the five tools on
Douglas, every switch off. He is read, and nothing has been sent to him
yet: [what is built](#what-is-built-and-what-has-not-been-tried) says what
has been tried and what has not. The discovery below was read-only and is
finished: the owner signed in on 19 December 2026 and `walle/discover.py`
read WALL-E's record at SharkNinja
([what it showed](#what-his-record-showed)). That sign-in was moved to
node1 at install and lives only there (`/var/lib/shark2mqtt`); changing
the SharkClean password ends it.

WALL-E is the household's Shark Matrix robot vacuum (model UR26503CUS). He
keeps his name. This page is the design for bringing him into Mission
Control: his state on the fleet dashboard, and five narrow tools for Douglas
(status, rooms, clean, pause, dock), with the owner's own word, or his
yes, in front of every clean.

Sources: [CamSoper/shark2mqtt](https://github.com/CamSoper/shark2mqtt) at
commit `c1036799` (11 December 2026, MIT), read in full where it signs in,
talks to SharkNinja and takes commands;
[sharkiqlibs/sharklocal](https://github.com/sharkiqlibs/sharklocal) (the
only local-control work found for Shark robots); this repository and the
machines as they were on 18 December 2026; WALL-E's own record, read on
19 December 2026.

## What the brief assumed, and what is so

| Brief | Actually |
|---|---|
| shark2mqtt is a ready starting point | It is, for everything but signing in. By default it signs in by driving a hidden Chromium ("patchright") past SharkNinja's "verify you are human" check and typing the account password. This design does not use that: see [Signing in](#signing-in). |
| Our model is on its confirmed list | Yes: `UR26503CUS`, two units, one reporter (May 2026). Start, pause, stop, dock, battery, charging, errors and signal were reported working. Room cleaning was not mentioned. The note about Eco and Normal is one person's ear, with no measurement. |
| An MQTT bridge can stand alone | Yes. Home Assistant is only one consumer of its topics. It does need a broker, and the fleet has none today: one is added, closed to everything but two local programs. |
| Local-only may be possible | No. See the next section. |
| Factory reset and map deletion must be kept from Douglas | shark2mqtt has no such commands at all. SharkNinja's service does: his record carries a `MapsDelete` setting, with schedules and map exploring beside it, and the sign-in can write any of them, as the SharkClean app can. That is why the program holding the sign-in is shut in. What shark2mqtt itself has that Douglas must not get: a free-form command topic, suction and water settings, stop, locate. |
| Mission Control has egress controls to enforce | Services that need no network have one (`IPAddressDeny=any`). Nothing in the fleet limits a service to named internet hosts yet, DougRing included. This design adds that for the bridge. |

## Local-only, evaluated

**Verdict: not available for WALL-E. The cloud path is the only one.**
Final since 19 December 2026, when his own address was found and checked.

What was looked for. Some Shark robots answer on the home network with no
account and no password: an MQTT broker of their own on port 1883, or a
small web API on 443, 80 or 8080 (this is what `sharklocal` uses). Where it
exists it covers start, stop, dock and battery only: no rooms, no pause, no
errors.

What was found, from the workstation, on 18 December 2026:

- The 21 devices that answered on the home network (192.168.68.0/22; the
  router and one work laptop left alone) were asked on ports 80, 443,
  1883, 8080 and 8883.
  None has 1883 or 8883 open. The only web ports open belong to node1,
  Douglas, the soundbar, a television and one computer.
- Three devices could not be named from the network (a Texas Instruments
  radio at .65, a Shenzhen Along radio at .67, a Samsung at .52). All
  65,535 TCP ports were tried on each: none is open on any of them. None
  of the three turned out to be WALL-E: he was not on the network during
  that look.
- WALL-E does not announce himself (nothing in mDNS), and the router does
  not give names.
- `sharklocal` lists the closest relative, the Matrix Plus `UR2360EEUS`, as
  "Local Control Disabled: both REST and MQTT ports appear locked down or
  unreachable". `UR26503CUS` is not listed.
- The maintainer of Home Assistant's own Shark integration wrote in 2023
  that local control was looked into and may not be possible.

WALL-E himself, on 19 December 2026. His record at SharkNinja gives his
address on the home network, 192.168.68.66; the device there has the
hardware address the record names (an FN-Link radio). All 65,535 TCP ports
were tried: none is open. Ports 80, 1883 and 8080, the ones local control
would use, do not answer at all; the rest refuse. That is the "locked
down" `sharklocal` reports for his relative.

Had a local port been open, it would still not have been used as it stands:
it takes commands from anything on the home network without asking who is
there.

## What his record showed

Read on 19 December 2026 with `walle/discover.py read`, which can only
read. The whole answer is kept on the workstation in `~/.config/walle/`
(only the owner can read it); nothing that identifies the account or the
robot is written here.

- The account is on SharkNinja's current service: one household, one
  robot. The older Ayla hosts are not needed.
- He is `UR26503CUS` by his own report (the registry also carries a second
  model number, `RV2530AWFB`), online, docked, charging at 100, no error.
- Eight rooms, named as in the SharkClean app. They come from the room
  file, which is fetched from one storage host (pinned
  [below](#the-shape)).
- Everything the dashboard needs is reported: battery, charging, docked,
  what he is doing, the error code, signal, and when he last joined and
  left SharkNinja's service.
- Suction is `Power_Mode`, 0 at the time of reading, last changed on
  13 September 2026. See [Eco and Normal](#eco-and-normal).
- Among the settings the account can write: `MapsDelete`, `Schedule`,
  `MapExploreStatus`, `Find_Device`, `Robot_Volume_Control`. shark2mqtt
  writes none of them but the locate one, which `walle` never sends.

## The shape

Everything runs on node1, as DougRing does. Douglas's machine gets a
token and nothing else.

```
 SharkNinja cloud  <── https, named hosts only ──  walle-egress (allow-list proxy)
                                                        ▲ loopback
                                                   shark2mqtt  (holds the sign-in; no password)
                                                        │ loopback, own account
                                                   mosquitto   (no network door; two accounts)
                                                        │ loopback, own account
 panel, phone ── deck-api ── unix socket ────────  walle       (switches, allow-list, yes, journal)
 Douglas ── token ──┘  /api/walle/mcp (five tools)
```

| Piece | What it is | User | May reach |
|---|---|---|---|
| `mosquitto` | Debian's broker. Loopback only, no anonymous access, two accounts with a topic list each (`walle/mosquitto-walle.acl`): the gateway's account can write two topic shapes and nothing else, whatever the gateway asks | `mosquitto` | nothing (`IPAddressDeny=any`, loopback allowed) |
| `shark2mqtt` | Upstream at a pinned commit, kept in this repository unchanged (`walle/upstream/`, a hash for every file), run by our launcher (`walle/bridge.py`) in a virtualenv with upstream's exact dependency versions by hash, without patchright or Chromium. The launcher fixes the settings (`BROWSER_LOGIN=false`, no password), sends every connection through the proxy, and replaces upstream's automated login with a message that the owner has to sign in | `shark2mqtt` | loopback only: the broker and the proxy |
| the fence | `walle/fence.nft`, loaded by `walle-fence.service`, which the others will not start without and stop with: each of the four users above may open what is listed for it on loopback and nothing else, IPv4 and IPv6, so none of them can reach deck-api, to which loopback is the owner. The service stays to compare the table, rule for rule, every twenty seconds with the copy taken when it was loaded, and loads it again if the machine's firewall was emptied or the table changed. Removed only by `setup.sh off` | root | — |
| `walle-egress` | A forwarding proxy that allows `CONNECT` on 443 to a short list of names and logs each one | `walle-egress` | the internet over IPv4, but not the home network or the tailnet |
| `walle` | Ours, in the house style (`python3 -I`, one file, tests with stand-ins). Reads WALL-E's state from the broker; is the only thing that may publish a command; keeps the switches, the room list, the waiting yes and the journal. A Unix socket for deck-api, with the roles `owner` and `douglas` | `walle` | nothing but loopback |
| deck-api | New routes: the owner's (`/api/walle`), and Douglas's (`/api/walle/mcp`) on a token of its own, `DECK_WALLE_TOKEN`, checked like the camera token | as today | the socket |

node1 has the room: Debian 13, Python 3.13, 1.8 GB of memory free, 6.7 GB
of disk. No broker, no container runtime, nothing on 1883.

The names the proxy allows, three and no more: `login.sharkninja.com`
(renewing the sign-in), `stakra.slatra.thor.skegox.com` (SharkNinja's
current service, which the account is on), and the storage host the room
file is fetched from,
`sn-field-devicefiles-779846783218-us-east-2.s3.us-east-2.amazonaws.com`
(read off the discovery run). If SharkNinja moves the room file, the rooms
stop updating and the proxy's log names the new host; it is not widened to
all of Amazon's storage.

## What Douglas gets

An MCP endpoint with exactly five tools, each with a closed set of
arguments. He reaches it the way he reaches jobContext, with its own token
and its own switch (WALL-E, under WHAT HE MAY USE).

| Tool | Arguments | What happens |
|---|---|---|
| `walle_status` | none | State (docked, cleaning, paused, returning, idle, error), battery, charging, online, the error in words, and how old the reading is. A reading is never called live: the bridge asks SharkNinja every 5 minutes while he is docked and every 20 seconds while he works |
| `walle_rooms` | none | The rooms on his map, by name, as SharkClean has them |
| `walle_clean` | `rooms` (chosen from that list; none means the whole floor), `passes` (1 or 2) | Goes at once when the owner asked for those rooms in his own words on his own line. Anything else is read back and waits for his yes, three minutes, like every other approval |
| `walle_pause` | none | Pauses a clean in progress |
| `walle_dock` | none | Sends him home |

Not offered, to Douglas or to any line: stop, locate, suction, water flow,
mopping, exploring (which redraws the map), schedules, any setting, any
topic, any raw value. The ChatGPT line gets none of it, as with the
cameras. Room names come from the account and are treated as data: Douglas
picks from the list, he does not type a name through.

## How the three "nevers" are kept

Factory reset, map deletion and arbitrary MQTT publishing are each shut out
more than once:

1. Douglas has no account on the broker and no route to it: it listens on
   node1's loopback only.
2. `walle` builds every message from a fixed table: three words on the
   command topic (`start`, `pause`, `return_to_base`) and one room-clean
   message whose only variable parts are room names from the discovered
   list, a pass count of 1 or 2, and WALL-E's own id. There is no code path
   that takes a topic or a payload from a caller.
3. The broker's topic list for `walle`'s account allows writing to those
   two topics for WALL-E's id and reading the bridge's state. A write
   anywhere else is refused by the broker, whatever `walle` asks.
4. shark2mqtt itself knows no reset, no map deletion and no "explore", and
   checks command names, room counts and pass counts before anything
   reaches SharkNinja. At most 10 commands a minute per robot.
5. The tests break each of these on purpose, one at a time, and must catch
   every one, as the approvals tests do.

What cannot be narrowed is the sign-in itself: it is the owner's whole
SharkClean account, and his record shows that includes deleting maps and
changing schedules. The proxy cannot narrow it either, since it sees which
host is reached and not what is asked. So the sign-in lives in one program
at a pinned commit, read before it is pinned, that takes no input but those
checked topics and can talk to nobody but SharkNinja; and whoever can read
the token file can do all of it, which is why nobody but that program's
user can.

## Authorization, egress, secrets, the record

**Owner authorization.** As for the cameras: deck-api decides who is
asking (the owner's token and screens, or Douglas's narrow token), and
`walle` keeps the rules. A switch for everything (off until switched on), a
switch for each of clean, pause and dock, and Douglas's own switch on
Douglas. Decided by the owner on 19 December 2026, in two answers. A
clean goes on his word: "tell him to clean the living room and have him do
that", with no APPROVE to hold. Where a yes is still needed, it is given in
Mission Control, on the panel or in the iPhone app.

What "his word" is, so that it stays his:

- It is said or typed on one of the owner's own screens: Mission Control
  on the panel, the phone page, the iPhone app. Never the ChatGPT line or
  the ops line, and not the puck: whoever is in the room, or a television,
  can be heard there, so a clean asked for on the puck is taken, read back,
  and waits for a yes on a screen. (The owner named the deck and the iPhone
  app; the puck can be made to count with one line if he wants it to.)
- The sentence is a request to clean those rooms and nothing but that.
  Douglas's program, not the model, sends the line and the exact words
  along with the request, and `walle` reads them itself against a short
  list of what such a sentence may be made of: a way of asking, a word for
  cleaning, the rooms' names from its own room list. "Clean up this email
  draft", "the kitchen is clean now" and "clean the kitchen in an hour" are
  not requests to clean now, and wait. "Clean the house" is the whole
  floor; a bare "clean" is not. A request whose rooms are not in his words
  (something Douglas proposes, something he read) does not go: it is read
  back and waits, for his plain yes on that screen's line or the hold on
  APPROVE.
- Douglas says what he started, the card shows it, and the journal keeps
  the words beside the message that was sent.
- Not while WALL-E is already cleaning, and a handful of starts an hour at
  most.

What this gives up, plainly: Douglas's side can start a clean, so a fault
in his program, or a misheard room, can send WALL-E to clean a room nobody
asked for. It cannot do more than that: the five tools and the fixed table
are unchanged, and the switch for Douglas's cleans turns it off.

Pause and dock, asked for on the owner's own lines, need no yes (decided
the same day).
node1's known weakness applies here too: any program on the Pi itself is
the owner to deck-api ([security](../security/README.md)); the bridge's
user is firewalled off it, and that is checked by trying as that user.

**Egress.** Broker and `walle`: no network at all. Bridge: loopback only,
and the internet only through the proxy's list. Proxy: named hosts, port
443, IPv4 only, never a private address. This is stricter than anything in
the fleet today. One limit is accepted: the third name is Amazon's shared
storage, and what is sent inside the encrypted connection to it cannot be
seen by the proxy, so a bridge that had been taken over could send the
sign-in to a store of somebody else's there. Closing that would mean
opening the bridge's encryption on this machine; the bridge's code is
pinned and read instead.

**Secrets.** Nothing takes a secret on a command line or prints one.

| What | Where | Who can read it |
|---|---|---|
| SharkClean password | Nowhere. It is typed by the owner into SharkNinja's own page, once | nobody |
| The sign-in (a renewable token) | `/var/lib/shark2mqtt/` on node1, 0600 in a 0700 directory. Until the install it is on the workstation, `~/.config/walle/`, 0600 in a 0700 directory. `walle/install-token.py` moves it over ssh standard input and removes the workstation's copy: SharkNinja hands out a new token at each renewal, so one sign-in lives in one place | user `shark2mqtt`; until then the owner |
| The two broker passwords | made on node1 by the setup script; `/etc/walle/` 0600 root; handed over by `LoadCredential`; the broker keeps only hashes | root, each service its own |
| `DECK_WALLE_TOKEN` | made on node1 by `pi/walle-token.sh`, in `/etc/flightsim/boot.env`; on Douglas it is `WALLE_TOKEN` (with `WALLE_MCP_URL`) in `/etc/douglas/voice.env` for the voice side and in `/etc/douglas/owner-capabilities.env` for the owner's own chat (douglas-agent reads that one, not voice.env), sent over ssh stdin | root / the services |

**The record.** `walle` keeps a journal in the DougRing form (when, who,
what, which rooms, result; the last 500, and a line to journald): every
switch, every request Douglas makes, every refusal, every yes with the
screen it came from, the exact message published, and what WALL-E reported
afterwards. Douglas's own record of what he did gets its line as for any
tool. The proxy logs each host reached.

## The dashboard

A WALL-E card with the fleet (panel, IDLE grid, phone page, and the iPhone
app, which already has an approval card and is where the owner wants to be
able to say yes), read from `walle` on deck-api's usual round:

- battery, and whether he is charging;
- what he is doing: docked, cleaning (which rooms, when asked for by
  room), paused, returning, idle off the dock, error;
- reachable or not, said three ways because they fail separately: WALL-E
  off the network (after 15 minutes, since he drops and rejoins many times
  a day), the bridge down, or the sign-in ended ("needs the owner to sign
  in again");
- the error in words, and a notice on the phone when one appears;
- how old the reading is.

The card is also the owner's own control, on the panel and in the app: a
room or several from the list, clean, pause, dock. Started there by the
owner it is his own command, held to start, and needs no second yes.

In `/api/fleet` he is `walle`, "WALL-E", role "physical operations".

node1's deck still runs pull request 43's branch on top of main. Decided by
the owner on 19 December 2026: the deck change is built on what is running
(that branch), so installing it takes nothing away, and it is merged after
that pull request is.

## Signing in

shark2mqtt's own way is to automate the login page and click through the
human check. It is not used, for two reasons. It is a way round a check
that exists to stop automated logins. And upstream's own notes record
SharkNinja answering it with "Your account has been locked" for about ten
days, which would cost the SharkClean app too.

Instead the owner signs in himself, once, in his own browser, on
SharkNinja's own page (`walle/discover.py signin` on the workstation opens
it). The page hands back a one-time code; the script turns it into the
token file shark2mqtt already knows how to read and renew. The bridge runs
with `BROWSER_LOGIN=false` and has no browser installed, so it cannot fall
back to the automated way. If SharkNinja ends the session (a password
change does), the card says so and the owner signs in again.
`walle/discover.py signout` ends a sign-in at SharkNinja without touching
the password.

How the code gets back: SharkNinja sends the browser to an address only
the phone app understands (`com.sharkninja.shark://…`). For the length of
the sign-in the script asks the desktop to send that kind of address to
it, and puts the desktop's settings back exactly afterwards; failing that,
the address is pasted into the script, unseen.

Done for real on 19 December 2026, at the second go. Chrome does not run
the default program for such an address itself: it asks the desktop's
"open with" service, and that service only offers a program that is listed
for the address scheme. Being the default was not enough, and the first go
ended with the desktop saying it had no app for it. The script now lists
its helper for the length of the sign-in (the applications cache, put back
byte for byte afterwards, like the settings file), opens the page in a
window of its own, and waits ten minutes.

Two things seen on 18 December 2026 that the design lives with and does
not work around:

- SharkNinja's login host refuses Python's built-in HTTP client outright
  (Cloudflare error 1010). It answers aiohttp, the client shark2mqtt uses,
  which says plainly what it is. Nothing here pretends to be a browser or
  the phone app's own client. If SharkNinja shuts that client out too, the
  integration stops until they offer a way in; it is not disguised.
- The simpler sign-in for a machine with no screen (a code typed on
  another device) is switched off for the app's client: asked once,
  refused.

This is not an official interface. It is the SharkClean app's own, used
with the app's identifiers, as Home Assistant's Shark integration does.
SharkNinja can change or close it without notice, and its terms may not
allow it. That risk is the owner's to accept.

## Eco and Normal

Upstream sends suction as a number: 0 for Eco, 1 for Normal, 2 for Max. The
report for this model is that "Eco" sounded stronger than "Normal". Nobody
measured it.

What his record adds (19 December 2026): suction is reported as
`Power_Mode`, 0 at the time of reading and last changed on 13 September
2026. Three other values that look like suction (`fan_speed`,
`suction_power`, `fanjet_speed`) have not changed since 5 July 2026, by
the look of it the day he was set up, so `Power_Mode` is the one the app
writes. What the app called the setting at that moment was not noted, so
this is not yet a data point.

1. **By reading, no movement.** The owner sets Eco, Normal and Max in the
   SharkClean app in turn, and the number WALL-E reports each time is
   written down (`walle/discover.py read` does it today, without the
   bridge). That gives the app's own meaning of each number on this model.
   If he only takes the setting while cleaning, the owner starts a clean
   from the app and the same is done then.
2. **By measuring, with the owner's yes.** During a clean on hard floor,
   each number is sent in a shuffled order, twice. For each: the number he
   reports back, what the app shows, and twenty seconds of sound level
   from a phone beside him.
3. **Result.** A table for `UR26503CUS` in `walle`, and the evidence
   sent upstream. Until then nobody but the owner's own app sets suction,
   and the card shows the raw number beside the word.

## Keeping SharkClean as it is

- No automated login, so nothing to trip a lockout.
- The bridge is a second sign-in beside the phone's. Checked first thing
  after it is added: the app is still signed in and still drives him.
- The bridge reads. It writes only the fixed commands above. It never
  touches the map, rooms, no-go zones, schedules or settings.
- Pause is tried once on him before Douglas gets it: on some models the
  bridge's pause is ignored, and the alternative value means stop.
- Off, quickest first: the WALL-E switch in Mission Control; Douglas's
  switch; `walle/setup.sh off` (stops all four units); changing the
  SharkClean password (ends the bridge's sign-in at SharkNinja). The app
  and the robot are as they were before any of it.

## Order of work

| Step | What | Moves WALL-E | Needs |
|---|---|---|---|
| 0 | This page, and the look round the home network | no | done |
| 1 | Cloud discovery from the workstation: `walle/discover.py signin`, then `read`. His record, rooms and reported values; which service the account is on; which address on the home network is his. Nothing installed, nothing written to SharkNinja (the script has no way to write, and its test proves a write would be noticed) | no | done, 19 December 2026 |
| 2 | Build on a branch: `walle`, the proxy, the units, setup script, deck routes and card, Douglas's five tools, tests with a stand-in SharkNinja and a stand-in broker; one security review | no | done, 19 December 2026, on `claude/walle` |
| 3 | Install on node1, with every command switch off: broker, bridge, proxy, `walle`, the card; Douglas's five tools on Douglas, his switch off | no | done, 19 December 2026, on the owner's "let's deploy" |
| 4 | Eco/Normal by reading; pause, dock and one room clean tried by the owner from Mission Control | **yes** | **the owner's yes, each time** |
| 5 | Douglas's tools switched on: status and rooms first, then clean, pause and dock | on his word | **the owner's yes** |

## What is built, and what has not been tried

Built on `claude/walle`, from what node1's deck runs (pull request 43's
branch). Nothing is installed, and nothing has been sent to WALL-E.

| Piece | Where | Its tests |
|---|---|---|
| The gateway | `walle/walle.py` | `walle/test_walle.py` |
| The proxy | `walle/egress.py` | `walle/test_egress.py` |
| Upstream, its launcher, the locked packages | `walle/upstream/`, `walle/bridge.py` | `walle/test_bridge.py` |
| Units, fence, broker lists, install script and its checks | `walle/*.service`, `walle/fence.nft`, `walle/mosquitto-walle.*`, `walle/setup.sh`, `walle/helper.py`, `walle/install-token.py`, `pi/walle-token.sh` | `walle/test_install.py` |
| Mission Control's routes, the fleet entry, the phone notice | `pi/deck-api/deck_api.py` | `pi/deck-api/test_walle_routes.py` |
| The card: panel tab, IDLE line, phone page | `pi/deck-ui/js/walle.js` and the pages | `tests/test_deck_ui.mjs` |
| The card in the iPhone app, and the waiting clean on its approval page | `phone/src/cards/WallE.tsx`, `phone/src/lib/walle.ts` | `phone/__tests__/walle.test.ts` |
| Douglas's five tools | `douglas/douglas-voice.py` | `douglas/test_walle_tools.py` |
| All three programs chained, with a list where the broker would be | | `walle/test_together.py` |

The interfaces are in [agent/walle.md](../agent/walle.md).

Tried at install on node1, 19 December 2026 (Debian 13, mosquitto
2.0.21, Python 3.13.5):

- **The broker.** Both accounts let in, the gateway's two topics
  delivered, every other topic dropped by mosquitto itself, a wrong
  password and no account refused, loopback only.
- **The fence.** Tried as each of the four users, as root, by
  `helper.py fence-check`: none can reach deck-api or a spare door on IPv4
  or IPv6, and each can open exactly what is listed for it. node1 has
  tables of its own from k3s and Tailscale and no `nftables.service`.
- **The units**, sandboxing and all: the five are up, and the gateway's
  door is `walle:walle-api`, 660.
- **The bridge against SharkNinja**, through the proxy, with the moved
  sign-in: WALL-E found, eight rooms, docked, battery and suction read.
  At each start upstream first tries SharkNinja's older service; the
  proxy refuses that name and upstream goes on to the current one.
- **The panel's card**, seen through a tunnel to node1: his state, the
  rooms, the switches. The phone page carries the same card.
- **Douglas's route**: from Douglas, with his token, a status request
  reaches the gateway and is refused there ("WALL-E is switched off for
  Douglas"); a wrong token is refused by deck-api.

Never tried, and to be tried in this order when the owner says so:

- **Any command at all.** Pause (upstream's value for it is a guess for
  this model), dock, a room clean, and the Eco/Normal question are step 4.
- **Douglas asking**, once his switch is on: status and rooms, then a
  clean on the owner's word and one that waits for a yes.
- **The iPhone card.** It passes its tests and needs a build on the Mac.
  The app as it is still reaches Douglas, and the phone page has the card
  and the yes.
- **The fence watch under systemd.** Its one step is tried on a real
  table; nothing on node1 has emptied the firewall yet.

Known and left as it is:

- A room name from the account that is also somebody's name could turn up
  in a later web search of Douglas's; his own people's names are already
  kept out of searches, room names are not marked.
- A waiting clean shows on WALL-E's card and on the app's approval page;
  the amber bar and the app's icon number still count only Douglas's own
  changes.
- Douglas's installed program on his machine carried lines from an
  unpushed branch when it was last compared with main (17 December 2026);
  installing this branch there has to keep them.

## The review, and what came of it

Two independent reads on 19 December 2026. The first was of the whole
change, with the code and the brief's requirements and none of this page's
conclusions. It
found no way for Douglas to reach a factory reset, a map deletion or a
topic outside the table, no secret in a log or on a command line, and
nothing existing that now accepts less. It found these, each proved by
running it where that was possible, and each is fixed and has a test:

- "His word" was a list of words a sentence may not contain, so sentences
  about something else started a clean ("clean up this email draft": the
  whole floor). It is now a list of what the sentence may be made of.
- The install step that puts the sign-in in place runs as root in the
  bridge's own directory and followed a link planted there. It no longer
  follows any, and makes the file new or not at all.
- The gateway held its lock while waiting for the broker's
  acknowledgement, and the thread that reads the acknowledgement could be
  waiting for that lock: a delivered command was then written down and
  reported as refused. Reading and handing on are separate now, and a
  message that went unconfirmed is called that, never a refusal.
- `setup.sh` set the services to start by themselves before its proof had
  passed. It does so after, a failed proof leaves them stopped for good,
  and what it says of the switches at the end is read, not assumed.
- The fence is the only thing keeping these services off deck-api on
  loopback, and nothing put it back if the machine's firewall was emptied.
  `walle-fence` now watches for the table and puts it back; the services
  are bound to it and look for it in the kernel before they start; and the
  proof no longer depends on deck-api happening to be up.
- The puck counted as the owner's own line. It no longer does (above).
- Refusals could fill the journal and push the owner's lines out. They
  cannot now.
- A plain yes could be a question ("Is it ok?"). Not now.
- The proxy took some IPv6 addresses that carry a home address inside
  them. It is IPv4 only now.
- deck-api's owner check compared tokens in a way that is not constant
  time, and a page from elsewhere open in a browser on the Pi could have
  asked as the panel. The comparison is constant time, and WALL-E's
  routes take the panel's own page only.

The second read was of those fixes alone, and was asked to break them.
It found the token step, the proxy, the lines and the lock order sound,
and these, fixed and tested the same way:

- Nothing tied a yes to a later turn than its request, so the words that
  made a request could have been handed in again as its yes. Douglas's
  program does not do that, and the gateway no longer depends on it: each
  turn has a mark, and a yes counts only under another mark than the
  request's, at least two seconds after it.
- "His word" was still a set of words in any order before the word for
  cleaning, so "I'd like to vacuum the bathroom" and "can the robot clean
  the bathroom?" passed. It is a shape now: a greeting, then a way of
  asking that is addressed to Douglas or to WALL-E, then the word.
- Words in another alphabet were dropped before the sentence was judged,
  and the sentence was cut to 400 characters first, so "clean the
  kitchen" followed by a "no" the gateway could not read, or could no
  longer see, went. A sentence with anything unreadable in it, or longer
  than a request is, is not his word; it is judged whole.
- A yes could be "Yeah, right". The yes is a shape as well.
- Requests and noes from Douglas's side were not counted, and could push
  what was sent and what WALL-E reported out of the journal. Those are
  kept like the owner's own lines now, and requests are counted.
- A journal that could not be written after a command went turned into an
  error that read as "nothing happened". The command is reported as sent.
- A send to a broker that had stopped reading could wait for ever with
  the gateway's lock held. It fails after five seconds.
- The fence watch looked for the table, not its rules, and the table was
  removed when the watch stopped. It is compared rule for rule against
  the copy taken when it was loaded (tried on the kernel's own table in a
  private network namespace: emptied, removed and opened up are each put
  back), and it is never removed except by `setup.sh off`.

Neither read could try anything as root, a real mosquitto, or systemd on
a live machine; those are the first things `setup.sh` proves on node1.
The fixes of the second round have had no third read.

Left as they are, and why:

- deck-api takes loopback for the owner, and `/etc/flightsim/boot.env`
  (where `DECK_WALLE_TOKEN` goes, beside the deck's other tokens) can be
  read by the deck's own user, which is also the login user on node1
  (`root:fvm3`, 640, when installed on 19 December 2026). That user is
  also in `walle-api`, so anything running as it can open the gateway's
  door as the owner. All of that was so before this
  ([security](../security/README.md)); WALL-E's own services are fenced
  off deck-api and cannot read that file.
- The broker's lists hold the gateway to two topics, not to what it writes
  on them: on those two the bridge would also take stop, locate and the
  mop. The table in `walle.py` is what keeps those out, and upstream has
  no factory reset or map deletion to reach at all.
- mosquitto and python3-venv come from Debian's signed archive, not by
  hash. The bridge's own packages are by hash.

The first run of the checks on GitHub (20 December 2026) found one more,
which neither read had: the gateway's door refused a request with no role
before taking what the caller had sent, so a caller still writing met a
shut door and a broken pipe where the refusal should have been. It failed
one run there and none here until tried under load (254 of 4,000). The
door now takes what was sent before it answers, as deck-api does, and a
test sends the head first and the rest half a second later. Mission
Control always names a role and writes once, so nothing it asks was
affected; node1 runs the door from before this until it is installed
again.

## What the owner decided

On 19 December 2026:

1. **The unofficial interface: go ahead**, with its risk.
2. **A clean goes on his word.** Told on his own line to clean rooms he
   names, Douglas has WALL-E do it, with no APPROVE to hold ("mission
   control, through either the deck on the corsair/pi or the iphone app. i
   want to be able to tell him to clean the living room and have him do
   that"; then, asked which: "Go on my word"). Where a yes is still needed,
   it is given in Mission Control, on the panel or in the iPhone app. The
   puck is not among the lines he named, and the review's point about it
   stands until he says otherwise: asked for there, a clean waits for a
   screen.
3. **Pause and dock need no yes** when asked for on the owner's own lines.
   Never on the ChatGPT line.
4. **The deck change is built on what node1 runs** (pull request 43's
   branch), and merged after it.

None of this changes how the work itself is done: nothing is installed
without his yes, and no command that moves WALL-E is sent in building or
testing without his yes, each time.
