# WALL-E: the interfaces

**Status:** Deployed, not validated: installed on 19 December 2026 with every switch off, and no command has been sent to him yet. See the [status legend](../README.md#status-legend).
The design, the reasons and what the
owner decided are in [fleet/walle.md](../fleet/walle.md). This page is the
reference for the three places WALL-E can be asked for something: the
gateway's own door, Mission Control's routes, and Douglas's five tools.

```
 Douglas ── DECK_WALLE_TOKEN ──▶ deck-api  POST /api/walle/mcp ─┐
 panel, phone page, iPhone app ─▶ deck-api  /api/walle…         ├─▶ unix socket ─▶ walle ─▶ broker ─▶ bridge ─▶ SharkNinja
                                              (owner)           ┘   X-WallE-Role
```

## 1. The gateway's door (`walle/walle.py`)

A Unix socket, `/run/walle/api.sock` (0660, `walle:walle-api`). deck-api is
the only member of that group. It speaks HTTP and says who asks in the
header `X-WallE-Role`: `owner` or `douglas`. Anything else is refused (403).
Bodies and answers are JSON.

A refusal is always `{"error": "refused", "why": "<plain words>"}` with a
status that says what kind: 400 a malformed request, 403 not allowed
(a switch is off, not the owner's line), 404 no such room or request, 409
WALL-E's state does not allow it, 429 too soon after the last command, 503
nothing can be sent just now (no broker, bridge down, sign-in ended, WALL-E
off the network), 502 the message went out and the broker never confirmed
it: it is not known whether WALL-E got it, and that is what the `why` says.

| Method and path | Who | Body | Answer |
|---|---|---|---|
| `GET /status` | both | | the reading, below |
| `GET /rooms` | both | | `{"rooms": ["Kitchen", …]}` |
| `GET /journal` | owner | | `{"journal": [entry, …]}`, newest first, up to 100 |
| `POST /switch` | owner | `{"name", "on", "screen"}` | `{"switches": {…}}` |
| `POST /clean` | both | owner: `{"rooms", "passes", "screen"}`; Douglas: `{"rooms", "passes", "line", "owner_line", "words", "turn"}` | started, or waiting (below) |
| `POST /pause` | both | owner: `{"screen"}`; Douglas: `{"line", "owner_line"}` | started |
| `POST /dock` | both | same as pause | started |
| `POST /yes` | both | owner: `{"id", "screen"}`; Douglas: `{"id", "line", "owner_line", "words", "turn"}` | started |
| `POST /no` | both | owner: `{"id", "screen"}`; Douglas: `{"id", "line", "owner_line"}` | `{"ok": true}` |

`rooms` is a list of names from WALL-E's own list (matched without regard
to case or punctuation); an empty list or none is the whole floor. `passes`
is 1 or 2; 2 is the app's Matrix clean and needs rooms. `screen` is a short
word for the journal: `panel`, `phone`, `app`.

Douglas's side reads nothing unless the switches `on` and `douglas` are on
(403 otherwise).

**The reading** (`GET /status`). Both roles get:

```json
{"name": "WALL-E",
 "state": "docked | cleaning | paused | returning | idle | error | unknown",
 "battery": 100, "charging": true, "docked": true,
 "error": null,
 "age_s": 212,
 "reachable": true, "trouble": null, "needs_signin": false,
 "rooms": ["Kitchen", "Hall"]}
```

`error` is `{"code": 7, "text": "…"}` when WALL-E reports one. `age_s` is
how old the reading is (the bridge asks SharkNinja every 5 minutes while he
is docked, every 20 seconds while he works): a reading is never live.
`trouble` is null or the reason nothing can be sent, in words; `reachable`
is `trouble == null`. `needs_signin` is true only when the sign-in to
SharkNinja has ended and the owner has to sign in again; while SharkNinja's
sign-in is merely slow or limiting, `trouble` says the bridge is waiting
and `needs_signin` stays false.

The owner also gets `switches` (`on`, `clean`, `pause`, `dock`, `douglas`,
`word`, each true or false), `bridge` (`online`, `offline`, `auth_error`,
`unknown`, `no broker`), `robot` (the last four of his id), `robots_seen`,
`suction` (the raw value), `signal`, `model`, and `pending`: null, or the
request that is waiting, `{"id", "rooms", "passes", "line", "words", "why",
"left_s"}`.

Douglas also gets `may` (`{"clean", "pause", "dock"}`, what he may ask for
just now) and `waiting`: null or `{"id", "rooms", "passes", "left_s"}`.

**Started** is `{"ok": true, "started": "clean | pause | dock", "rooms":
[…], "passes": 1}`. **Waiting** (only ever for Douglas's clean) is
`{"ok": true, "waiting": true, "id": "…", "rooms": […], "passes": 1,
"why": "<plain words>", "for_s": 180}`: nothing has moved; the request
waits three minutes for the owner's yes.

**Whose word.** `line` is the name of the line the owner spoke or typed on,
`owner_line` is true only when Douglas's program has established it is one
of the owner's own lines, `words` is what the owner said in that turn,
exactly and whole, and `turn` is a mark Douglas's program makes for that
turn (8 to 64 letters, digits, `-` or `_`; the same all through one turn,
another for the next). All four are set by Douglas's program, never by
the model.

The gateway knows three lines and refuses every other, whatever
`owner_line` says: `deck` and `phone`, the owner's own screens (Mission
Control on the panel, the phone page, the iPhone app), and `voice`, the
puck. On `deck` and `phone`, with the `word` switch on, a clean goes at
once when `words` is a request to clean exactly the rooms asked for and
nothing but that: a way of asking that is addressed to Douglas or to
WALL-E ("clean", "can you clean", "have him vacuum", "I want you to
clean"), a word for cleaning, the rooms' names and a few small words
around them. Anything else and it waits instead: a word outside that
("clean up this email draft", "the kitchen is clean now", "clean the
kitchen in an hour"), a sentence about himself ("I want to clean the
kitchen"), a question that is not asking for it ("can the robot clean the
bathroom?"), more than 200 characters, or anything in it the gateway
cannot read (another alphabet, a picture). `words` is judged whole, never
a shortened copy; deck-api passes on none of it rather than cut it. No
rooms is the whole floor, and goes on his word only when he named it
("the house", "everywhere"). On `voice`
anybody in the room can be heard, so a clean asked for there always waits,
and a yes said there is not one; a no and a pause said there count.
Douglas's side cannot start a second clean while WALL-E has not reported
on the first (two minutes at most), and may leave four requests a minute
waiting, no more (429). A waiting request goes on
`POST /yes`: from the owner's screens, or (with `word` on) from Douglas's
side when `words` is the owner's plain yes, and nothing else, on the
`deck` or `phone` line the request was made on, under another `turn`
than the request's and at least two seconds after it. The words that
made a request are never its yes; a request or a yes with no `turn` has
its yes on a screen. It is taken away by `POST /no`: from the owner's screens, or from
Douglas's side when the owner said no on that same line. A no needs no
switch: it can only take a waiting request away.

**A journal entry** is `{"at": <ms>, "role": "owner | douglas | walle",
"what": "switch | clean | pause | dock | asked | yes | no | expired |
withdrawn | reported", "result": "ok | refused: … | waiting: … | sent, not
confirmed: … | <state>"}`
plus what applies of `rooms`, `passes`, `screen`, `line`, `words`, `how`
(`his word` or `yes`), `id`, `switch`, `after`, and `sent` (`{"topic",
"payload"}`, the message as it went, his id shortened). The last 500 are
kept. Refusals to Douglas's side beyond twenty a minute are still refused
and no longer written down, and what the owner did is the last to be
dropped, together with everything that was sent to WALL-E and everything
he reported, so Douglas's side cannot push those out of it. If the journal
cannot be written after a command went, the command is still reported as
sent and the entry goes to the service's own log.

## 2. Mission Control's routes (deck-api)

The owner's, behind the same check as every other owner route:

| Route | Does |
|---|---|
| `GET /api/walle` | the owner's reading, plus `"installed": true`. `{"installed": false}` when the gateway's socket is not there |
| `GET /api/walle/journal` | the journal |
| `POST /api/walle/switch` | `{"name", "on"}` |
| `POST /api/walle/clean` | `{"rooms", "passes"}` |
| `POST /api/walle/pause`, `POST /api/walle/dock` | |
| `POST /api/walle/yes`, `POST /api/walle/no` | `{"id"}` |

deck-api adds `screen` itself. A refusal from the gateway is passed on with
its status and its `why`. The six POST routes move a machine, so a request
let in as the panel (loopback, no token) must be the panel's own page
asking for `127.0.0.1`: one that says it comes from another site, or that
asks under another name, is refused.

Douglas's, on a token of its own (`DECK_WALLE_TOKEN`, which opens this one
route and nothing else): `POST /api/walle/mcp`.

In `/api/fleet` he is `walle`, "WALL-E", role "physical operations".

## 3. Douglas's five tools (MCP)

`POST /api/walle/mcp` is an MCP server over streamable HTTP, JSON-RPC 2.0,
one JSON answer per request (no stream, no session). It answers
`initialize`, `notifications/initialized`, `ping`, `tools/list` and
`tools/call`, and nothing else.

| Tool | Arguments (closed: nothing else is accepted) | Gateway call |
|---|---|---|
| `walle_status` | none | `GET /status` |
| `walle_rooms` | none | `GET /rooms` |
| `walle_clean` | `rooms`: array of strings, at most 32, optional; `passes`: 1 or 2, optional | `POST /clean` |
| `walle_pause` | none | `POST /pause` |
| `walle_dock` | none | `POST /dock` |

Who is speaking travels beside the arguments, in the request's `_meta`,
where the model cannot write:

```json
{"jsonrpc": "2.0", "id": 7, "method": "tools/call",
 "params": {"name": "walle_clean",
            "arguments": {"rooms": ["Living Room"]},
            "_meta": {"walle": {"line": "deck", "owner_line": true,
                                "words": "clean the living room",
                                "turn": "5f2c9a17d0b34e68"}}}}
```

A sixth thing exists that is not a tool and is never offered to the model:
the owner's spoken yes, or no, to a waiting request. Douglas's program
sends it itself as `tools/call` `walle_clean` with no arguments and
`_meta.walle.yes` (or `_meta.walle.no`) set to the waiting request's id,
with `line`, `owner_line` and, for a yes, `words` and `turn` as above (the
turn the yes was said in); deck-api turns
that into `POST /yes` or `POST /no`. Both together, either with arguments,
or either on another tool is refused before the gateway is asked.

Douglas's program is given the route and its token as `WALLE_MCP_URL` and
`WALLE_TOKEN` in `/etc/douglas/voice.env` (`pi/walle-token.sh lines` writes
the two lines); without both he has no WALL-E tools at all. He offers and
runs them only on the house's own lines: `voice`, `deck` and `phone` in
the house's conversation, and `deck` and `phone` in the owner's own
conversation (the iPhone app's and the panel's chat) unless the turn was
brought in from a room's microphone.

The answer to `tools/call` is `{"content": [{"type": "text", "text":
"<the gateway's JSON>"}], "isError": false}`; a refusal is the same with
`isError` true and the gateway's `{"error": "refused", "why": …}` as the
text. No factory reset, no map deletion, no setting, no schedule, no topic
and no raw value can be asked for here: the tool list is the whole of it.
