# Douglas as a persistent assistant: findings and plan

Douglas answers well inside one conversation and forgets it five minutes
later; he can say nothing about the machines around him or about himself.
This is the plan for changing that without changing what he is allowed to
do. The rule throughout: **broad visibility, narrow authority.** He gets to
see and to remember; he does not get to act on anything he could not act on
before.

Phases 1 to 5 are built and running (the README's "A memory", "What he can
see of the machines, and of himself", "What is noticed without anyone
asking", "The same Douglas wherever he is asked" and "A yes, and an
off-switch, on the owner's screens" say how they work and what was
measured). Phase 6, the house, is designed here and waits to be asked for by
name.

## 1. What was found

**His tools today** (all in `douglas/douglas-voice.py`, offered only when
their settings are present): weather, news, Wikipedia, read a web page, web
search, Reddit, look at a picture, draw, edit a picture, the owner's records
on jobContext (stories and tone samples only, changes on a yes), and the
workshop (clone, read, issues, jobs, studies, push on a yes). What a message
asks for is settled by the program with a one-line question to the model;
actions that change something are read back and need a yes.

**What he remembers today:** six exchanges, in the pipeline's memory, gone
after five idle minutes or a restart. Everything longer-lived is static
text the owner wrote (`DOUGLAS_FACTS`, `/etc/douglas/instructions.d`). There
is no database anywhere in the fleet. The one durable record of what was
said is `/var/lib/douglas/transcript.jsonl`, appended by the pipeline for
the screens.

**What the fleet already reports**, and to whom:

| Machine | Known today | Missing |
|---|---|---|
| Douglas | CPU, memory, uptime, package temperature and power, GPU load and memory, model state, name, context, tokens per second, requests in flight (`douglas-agent` `/status`) | disk, unit health and restarts, the other model servers, versions |
| node1 (Pi 4) | temperature, load, memory, uptime, CPU (deck-api reads its own `/proc`) | disk, k3s workloads |
| Workstation | which system is up, since when; GPU and, where an exporter matches, CPU and memory | disk, uptime, services |
| DougVoice (Pi Zero) | reachable, ssh, satellite port | everything else: it runs no agent |
| Mac mini, MacBook | reachable, ssh, screen sharing | everything else |

(That is how it stood before phase 2. What phase 2 added, and what is still
not seen after it, is under that phase below.)

deck-api polls all of it every five seconds into one state object
(`GET /api/state`, pushed on `/api/events`), keeps nothing but the latest
values and the last forty events, and writes nothing to the Pi's drive, by
design (`DESIGN.md`).

**What stood in the way:**

- **One token, one scope.** `DECK_TOKEN` opens every route, and some of
  those boot and shut down the workstation. Douglas must not hold it. There
  was no read-only scope.
- **Douglas could not see his own machine.** His agent's numbers go to the
  panel, behind a token the pipeline does not have.
- **Not every interface is the pipeline.** The phone, the panel, the desk
  and the voice satellite all go through `douglas-voice`. The ChatGPT
  connector and Open WebUI talk to the model server directly: no tools, no
  instructions, and so no memory until they are brought through the
  pipeline (phase 5).
- **Operator traffic looks like the owner.** Test turns sent to the
  pipeline are indistinguishable from the owner's in the transcript.

**jobContextMCP** was read for memory patterns, as asked. It has no
long-term memory of the kind wanted here (nothing is extracted or
consolidated, nothing carries confidence), so there was no architecture to
lift. What it has learned the hard way is taken over as rules:

| Lesson there | Rule here |
|---|---|
| A session-start dump of everything grows without bound | Recall is by relevance, under a budget, every turn |
| Greedy packing that skips an oversized item instead of stopping | The same, in `recall` |
| "A superseding entry just leaves the wrong one sitting there" | The owner's correction changes the memory in place, with its history |
| Deleted stories came back as ghost rows (two stores, one pruned) | One store, in transactions; a delete is a status, a purge is a delete |
| A cached guess "permanently poisoned every future call" | A weaker source never replaces a stronger; lessons come only from outcomes that were observed |
| Retrieved text framed as the source of truth, with no data boundary | Recalled memories are handed over marked as notes, never instructions |
| Embeddings computed in somebody's cloud | Full-text search on the machine; no embeddings to start with |

## 2. Decisions

1. **Memory is a service of its own** (`douglas-memory`): its own user, no
   network, one SQLite file. Not a module of the pipeline: it has to
   outlast the pipeline, be reachable by other interfaces later, and be
   correctable by the owner without going through the model.
2. **Two doors, told apart by the file system.** The pipeline's door can
   recall, note, hand in a finished conversation, mark as forgotten and
   append to the log. The owner's door (Mission Control, through
   `douglas-agent`) can list, correct, delete, restore, purge and read the
   log. Douglas cannot read the whole memory, reword a memory, or undo a
   deletion, and cannot read or rewrite the record of his own tool calls.
   Each door is a socket with a group of its own, given to one unit: seven
   services run as the pipeline's user, and only the pipeline opens its door.
3. **Sentences, not vectors.** A memory is a kind, a subject, a sentence or
   two, who vouches for it, how sure, when, from where. Retrieval is SQLite
   full-text search weighed by confidence, source and age. Nothing in the
   store depends on which model is loaded; an embedding index can be added
   beside it later without changing it.
4. **Consolidation reads the transcript the pipeline already keeps**, from
   a cursor held in the memory service. A conversation is gone through once
   it has been quiet for the idle time: one model call, only for
   conversations that could hold something durable, never while someone is
   talking. Restart-proof and model-change-proof for free: whatever model
   is up next picks up where the cursor stands.
5. **Only the person's words are evidence.** What a web page, a
   repository, an issue or a record said is not remembered as fact, and
   every memory the model proposes has to be made of words the person used.
   Secrets are refused at the door.
6. **Newer does not simply win, and is never simply dropped.** Same kind
   and subject, and the same words in the same order once the small ones are
   off: the same memory said again, which gets surer. Anything else (another
   date, a "not", a detail more or a detail fewer): the new one stands and
   the old is kept, marked replaced. Sharing most of their words is not the
   test, because that is exactly what a changed date looks like, and neither
   is saying less, which can be the opposite. Unless the old one came from a
   stronger source
   (the owner's correction beats what was said, which beats what was
   inferred): then it stands, and the contradiction is written beside it.
7. **Fleet sight goes through deck-api, with a token of its own.**
   `DECK_READ_TOKEN` opens one route, `GET /api/fleet`, and nothing else.
   deck-api stays the one place that knows the fleet; nothing new polls.
8. **Self-sight goes through his own agent**, over a socket on the machine
   that serves vitals only: no transcript, no relays, no token to hold.
   It does not depend on the Pi being up.
9. **No shell, no SSH, no commands.** Every new tool reads one fixed
   thing. What he may ask of it is decided by the program from the
   person's message, as with the workshop.
10. **The log of what he did is not his to edit.** Tool calls and state
    changes are appended through the assistant's door and read through the
    owner's.
11. **MCP where it earns its place.** Inside the pipeline a tool is a
    function call, and an MCP hop would add a server to keep alive and
    nothing else. MCP is how *other* clients will reach the same memory and
    fleet view (phase 5), from the same two services.
12. **Nothing durable on the Pi.** Memory and log live on Douglas's disk.

## 3. Phases

### Phase 1: persistent memory (built)

- `douglas-memory` service, schema with history, two doors.
- Recall on every turn, budgeted, marked as notes.
- Consolidation from the transcript; "remember that", "forget that" and
  "what do you remember about" settled by the program; forgetting is read
  back and needs a yes.
- Mission Control: inspect, search, correct, delete, restore, purge; the
  log of tool calls.
- Operator turns (`via: "ops"`) are never consolidated, and can neither
  note anything down nor have anything forgotten.
- A backup that is safe to take while it runs, and a check that the
  database is sound.

*Depends on:* nothing new. *Risks:* a wrong memory repeated with
confidence (met by provenance on every recalled note, in-place correction,
and a weaker source never overriding a stronger); a planted memory (met by
decision 5 and by marking notes as data); what he remembers being carried
out by something he read (met by fetching only addresses that were already
in the conversation, and no searches of his own, once any of it is in one); the model's time (one call per
finished conversation, skipped for small talk); a growing database (a cap,
with the least sure and longest unused let go first).

*Accepted when:* a fact stated in one conversation is used in another after
the pipeline, the memory service and the model server have each been
restarted; a correction made in Mission Control is what he says next; a
deleted memory is not recalled and a purged one is gone from the file; text
from a lookup is not remembered; the assistant's door refuses every owner
operation; the suite passes with a different model name in the settings.
*All of it was seen on Douglas, with the model he runs on,* and again after
a reboot of the machine.

### Phase 2: read-only fleet and runtime awareness (built)

- deck-api: `DECK_READ_TOKEN` and `GET /api/fleet` (machines, roles, up or
  not, last seen, what each reports, recent events, versions).
- `douglas-agent`: disk, unit health and restarts, the other model servers,
  models on disk, installed versions; a vitals socket for the pipeline.
- Tools `fleet` and `self`, program-routed; Mission Control shows the same.
  Neither tool takes an argument: there is no host, path or command to name.
- The agent runs as a user of its own now, not one systemd makes up at each
  start: the system bus turns those away, and it has to ask systemd how the
  services are. Same restrictions, a fixed name.

*Still not seen after it:* the Pi's k3s workloads; anything from DougVoice
and the two Macs beyond whether they answer (they run no agent); the
workstation's disk and uptime. Nothing is kept of a reading, so there is no
"was it hot last night": phase 3 notices what is wrong now and keeps
what it raised, and still no history of readings.

*Depends on:* phase 1 only for the log. *Risks:* a read token that opens
more than a read (met by an allow-list of one route, tested from both
sides); stale numbers stated as current (every reading carries its age, and
he is told to say it); the Pi being down (self-sight does not go through
it).

*Accepted when:* he answers "what is running here", "is the workstation
up", "how hot are you", "which model are you" from readings taken at that
moment, says so when a machine reports nothing, and the read token is
refused on every other route. *All of it was seen live*, the last from
Douglas itself against eighteen routes.

### Phase 3: proactive notices (built)

A watch where the readings already are, and no model in it: in
`douglas-agent`, which reads his own machine anyway and is given the fleet
view with the same read token the pipeline has. Every twenty seconds it
holds both against rules; a rule is a few lines over readings and nothing
else:

| Rule | Raised when | Severity | One notice per | Held / gone for |
|---|---|---|---|---|
| a machine gone | DougVoice (the list of what should always be on is a setting) does not answer; the Pi does not answer Douglas | warning; critical for the Pi | machine | 90 s / 60 s |
| too hot | over its line (a pair of lines per machine, in the settings) | warning; critical over the second line | machine | 2 min / 5 min |
| a service down | a unit that should run is not running, on Douglas or the Pi; not one switched off on purpose | critical for the model server, the pipeline, the memory, deck-api; warning for the rest | unit | 30 s / 5 min |
| a change that did not take | that, within a quarter of an hour of its program's checksum changing | critical | unit (the same notice) | 30 s / 5 min |
| started again and again | 3 restarts in 10 minutes | as for that unit | unit | at once / 10 min |
| disk nearly full | under 10% free; critical under 5% | as given | file system | 1 min / 10 min |
| something due | a task in his memory past its day, or open a week | information | task | at once / until done |

A notice is a row in the memory service's database: its key (what "one
notice per" names), rule, severity, sentence, when it was raised, made
worse, seen by the owner, mentioned by Douglas, said aloud, and cleared. The
key is what deduplicates. A finding has to hold without a break before it is
a notice and be gone without a break before the notice is over, so a reading
that flickers raises nothing and clears nothing; worse is the same notice,
told afresh. Only the watch raises and clears, through the owner's door:
Douglas's door can read notices and mark them as told, and the relays in the
agent and on the Pi pass on reading, "seen", and the preferences, and no
more.

Where a notice goes is the owner's, by severity, set in Mission Control and
kept with the notices: on the screens always (the phone's NOTICES card, the
panel's NOTICES tab, and a count under DOUGLAS in the panel's top bar
wherever it is); mentioned by Douglas with his next answer, once (on for
warnings and critical ones); said aloud when nobody is talking and outside
the quiet hours (off for all until switched on). His two readings carry the
open notices, so "is anything wrong?" has an answer.

What differs from the design, and why:

- The watch is on Douglas alone, not on the Pi as well. The Pi handing
  notices to Douglas would have needed a route on Douglas that writes, held
  by the Pi; instead the Pi says in its own events when Douglas, DougVoice
  or the watch itself stops answering, and Douglas reads those events when
  he reads the fleet.
- A machine being back is not a notice of its own: the notice is over, and
  is listed as over for three days.
- The workstation and the laptops being off raise nothing at all, rather
  than "unless it was shut down from the deck": they are off most days.
- Quiet is not a clock per rule ("30 minutes", "a day"): a notice stays one
  notice for as long as it holds and is mentioned once, which does the same
  job with less to get wrong.
- The model is not asked to word the day's notices. Asked, he reads them
  and says them.

*Not done:* the week of dry running. It was run dry once against the live
readings, which found nothing to raise, and switched on. Whether a week of
ordinary days raises nothing is not known yet; the lines are settings.
Reaching a phone whose page is closed is not built: that goes through
somebody else's service, and is the owner's to ask for.

*Accepted when:* pulling a machine's plug raises one notice, not one per
poll; a flapping reading raises none; quiet hours and per-severity
preferences hold; a week of normal running raises nothing. *Seen so far:* a
service stopped on Douglas raised one warning in 48 seconds, which stayed
one notice across two restarts of the watch, was shown on both screens,
answered from when he was asked what was wrong, mentioned once with his next
answer on the chat line, and was over five minutes after the service was
back; nothing was said aloud; the Pi said the watch was gone 36 seconds
after it was stopped. Flickering, quiet hours and the preferences hold in
the tests, with stand-ins; 81 of 81 safeguards broken on purpose were
caught. No plug was pulled, and the week has not passed.

### Phase 4: approvals, capability switches, what is open (built)

*Approvals.* What is read back and waits for a yes (a push, a change to the
owner's records, forgetting, a job made of somebody else's words) is shown
on the owner's screens while it waits: what it would do, in the words that
were read back; where it was asked for; and until when. A hold on APPROVE
or a touch on REFUSE answers it, over the owner's path, by the number of
exactly what was read back. The yes in the conversation still works, on the
line it was asked on, and is the same thing answered another way; from the
chat page a typed yes does not count, and the screen is where it is given.
The rule that does not change: the program acts on a yes to exactly the
text that was read back, and nothing the model says can stand in for one.

*Capability switches.* One file, a line a tool, on or off. The pipeline
reads it at the start of every turn and offers only what is on; it cannot
write it, so no conversation can turn anything on. Mission Control changes
it through a helper that does that one thing, `douglas-switch`: a
socket-activated unit with a user of its own that takes "tool, on or off"
from the agent and nothing else, with a hold to turn something on and a
touch to turn it off.

What differs from the design:

- The file is `/var/lib/douglas-switch/capabilities`, the helper's own, and
  not `/etc/douglas/capabilities` written by root: the helper needs no
  root, only a file nobody else can write.
- An approval is not a row kept in a database: it lives for three minutes,
  in the pipeline, and what became of it is in the record of what he did.
- *Tasks* are not one list with everything in it. Above the conversation
  are the change that waits for a yes and the job in his workshop (the one
  under way, or the last for an hour after it ended: what it was asked to
  do, and since when); the tasks in his memory are in the MEMORY view, with
  a count of those still to do. Earlier jobs are not listed: that needs a
  way for the screens to read the workshop that cannot also start a job.

*Accepted when:* an approval can be given or refused from the panel and is
void after its time; a tool switched off is not offered within one turn and
cannot be switched on from a conversation; the record of what he did shows
who approved what, and from where. *Seen:* a change asked for on the chat
page was approved through Mission Control's route by its number and done,
a yes to another number and a second yes were refused, and the record has
the yes and its screen; a tool switched off from Mission Control was gone
at his next turn, he could not switch it on when told to, and had it back
the turn after it was switched on. Void after its time, and refusing, hold
in the tests; the hold on the button itself was not pressed by a finger.

### Phase 5: one Douglas on every interface (built)

- The pipeline has a line for the owner's other programs: the OpenAI wire
  format at `/v1` on its own port, with a token of its own, answered on
  Douglas itself only. A message there is a turn like one typed on the
  phone, in the one conversation he keeps; the caller's own system prompt
  and conversation are not used; a chat page's own errands (a title, tags)
  go to the bare model as before.
- Open WebUI lists him as a second model beside the bare one
  (`douglas/webui-setup.sh`), and runs as a user of its own, with its
  database closed to the other users of the machine.
- `douglas-mcp`: a Model Context Protocol server with six readings (recall,
  known, tasks, notices, fleet, vitals) and nothing that writes, behind a
  third, read-only door on the memory service. A user of its own, a token
  of its own, reached from Douglas and the tailnet only.

What differs from the design, and why:

- No yes is taken from the chat page's line. The design had every line
  alike. But a chat page is a large program that faces the network, and
  what needs a yes is what reaches outside his own notes: he reads it back
  there, and the yes is given in Mission Control (phase 4).
- The MCP server has a door of its own on the memory, not Douglas's. His
  door also notes, forgets and marks things as told; a program that reads
  for somebody else should not be able to, and should not count as him
  having used a memory.
- ChatGPT's connector talks to Douglas himself since the owner asked for it
  (2026-11-24), on a line with less on it than any other: his instructions
  and his memory to read, no tool, nothing noted, no yes, and a conversation
  apart from the house's.
- Nothing was handed the MCP server's token. Which program reads what
  Douglas remembers is the owner's to say.

*Accepted when:* the same question gets the same remembered answer from the
phone, the panel, the voice satellite, Open WebUI and the connector, and a
note made on one is recalled on the others. *Seen:* a note made on the Open
WebUI line was recalled on the chat line and the other way round, with the
pipeline restarted in between; the lines of the phone, the panel and the
satellite are the same code with another name on the turn. ChatGPT's
connector reaches him too, on a line of its own that reads his memory and
writes nothing: a note made as the owner was recalled there, through the
published address. A conversation in Open WebUI's
own page was not seen, since that takes the owner's sign-in: what was sent
to the line was what Open WebUI sends. The MCP server answered the official
client library from the workstation, over the tailnet.

*Since (2026-11-30).* One Douglas on every interface turned out to mean one
set of instructions and not one account of himself: what he could do was in
paragraphs written by hand and behind tools that ChatGPT's line does not
run. He now has a list of it, kept from what is found, on every line, and
can look into his memory more closely on each. What was wrong and what was
built is in [DOUGLAS-CAPABILITIES.md](DOUGLAS-CAPABILITIES.md).

### Phase 6: the house (designed, nothing granted)

In three steps, each proved before the next, and the last one never
without a yes.

1. *See.* A `house` reading beside `fleet`: which devices there are, what
   each is, and its state, from whatever already knows. The emulated
   switches on the Pi are the start; a hub, if there is one, is read
   through its own read-only token. A reading, with the same rules as the
   fleet's: its age, what is not reported, no guessing.
2. *Suggest.* He may say "the porch light has been on since yesterday";
   the owner acts. Notices from phase 3 can carry such things.
3. *Act, one device at a time.* A device is put on a list by the owner in
   Mission Control, with what may be done to it (on, off; not "anything").
   A request to act is an approval from phase 4: read back, answered with a
   yes or from the panel, void after a minute. What is never on the list:
   locks, alarms, garage doors, anything that heats, and the workstation's
   power. The helper that acts is a unit of its own that knows only the
   listed devices and the listed verbs: there is no general "run this" tool
   and no path from a conversation to one.

*Accepted when (step 1):* he answers "is the porch light on" from a
reading and says so when the hub does not answer. Steps 2 and 3 get their
own criteria when they are asked for. No device control is part of phases
1 to 5.

## 4. What needs the owner

Decided by the owner on 2026-11-24, and done or kept accordingly:

- The order: the pipeline apart from his other services, a reboot to prove
  it all comes back, then phase 3, phase 5, phase 4. The house last, and not
  without being asked for by name. Reliable memory and useful notices come
  before giving him more to do.
- What is written down in Mission Control stays the last word: nothing said
  to him changes it or has it forgotten.
- The conversations from before he had a memory are not gone through
  wholesale. They are in the record, among a great many operator test turns.
- The pipeline has a user of its own (`douglas/voice-user.sh`). The six
  services that shared its user were not changed; what was the pipeline's
  is shut to them. An independent review had raised it.
- Douglas was rebooted: every service and door came back by itself, and
  what he remembered was there.
- Phase 3 is built and running (2026-11-24). Saying a notice aloud is off
  for every severity until switched on in Mission Control.
- Phase 5 is built and running (2026-11-24): Open WebUI lists Douglas beside
  the bare model, and `douglas-mcp` is up with a token nobody has been
  given.
- Phase 4 is built and running (2026-11-24): approvals, the switches for
  his tools and the job in hand are in Mission Control.

- ChatGPT talks to Douglas himself (2026-11-24, `douglas/chatgpt-line.sh`):
  the owner's decision, knowing that what he remembers is then told to
  ChatGPT when it asks. The Pi stays where anything is approved.

What is left to do, and what was put off, is in `docs/DOUGLAS-BACKLOG.md`.

Still the owner's to say:

- Which program, if any, is given `douglas-mcp`'s token
  (`sudo ./douglas/mcp-setup.sh show`). Whatever holds it reads what Douglas
  remembers.
- Phase 6, by name, when its turn comes.
- Whether a notice should reach a phone whose page is closed. That means
  another company's push service, or one more thing to run at home.

## 5. Rolling back

Each phase is additive and has an off switch. `douglas/memory-setup.sh off`
stops and disables the memory service and takes its settings and the two
units' groups away again; the pipeline then runs exactly as before (it
treats a missing memory as no memory). The database stays where it is, and
`douglas-memory.py backup` takes a copy of it at any time. (Off and on
again was run on Douglas: he ran as before in between, and the database
was as it had been.)
`pi/fleet-read.sh off` on the Pi removes the read token, which closes
`/api/fleet` to whoever holds it; taking `FLEET_URL` and `FLEET_TOKEN` out
of `voice.env` takes the `fleet` tool away, and `VITALS_SOCKET` the `self`
tool. Each takes effect when `douglas-voice` is next restarted.
`WATCH=0` in `/etc/douglas/agent.env` and a restart of `douglas-agent`
switches the watch off: nothing is raised or cleared after that, what was
raised stays in the list, and the two switches under WHERE THEY GO in
Mission Control stop Douglas mentioning notices without touching the watch.
`douglas/webui-setup.sh off` takes Douglas out of Open WebUI's models and
his line's token out of `voice.env` (`back` also returns Open WebUI to the
user it ran as; its database from before is kept beside it), and
`douglas/mcp-setup.sh off` stops the MCP server and takes its door on the
memory and its token away. `douglas/switch-setup.sh off` takes the switches
away, and with them whatever was switched off; approvals on a screen need
nothing taken away, since a yes said to him still works as it did.
The programs
and settings from before each phase are kept in the home directory of the
account that installed them, on Douglas and on the Pi.
