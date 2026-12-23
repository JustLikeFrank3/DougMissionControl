# What Douglas can do, as it is found

**Status:** Deployed. See the [status legend](../README.md#status-legend).

**What he can do, as it is found.** He used to know what he could do from
paragraphs written into his instructions and from a tool he had to call, and
on ChatGPT's line the tool does not run: asked there about Retro Lab the
week it was merged, he did not know of it. Now the pipeline keeps a list
(`douglas/douglas_capabilities.py`), made every minute, off the path of any
conversation, from what it has registered as tools, what the agent says is
installed and running, what Retro Lab says of its own parts, and the build
that `update.sh` wrote down. Each capability carries five readings that are
true or not by themselves: implemented, installed here, available now,
covered by the software tests, verified on real hardware. A short account
of it is in his instructions on every line (what works, what is not set up,
what needs hardware that is not connected, what is not built, what needs a
yes, what changed lately), and an `abilities` tool says the rest. What a
line may *run* is as it was, and is refused in one place whatever the model
asks for; what he *knows* is the same on all of them. A tool that is
registered is known at the next round with nothing else written; a change
is believed once it has held for two rounds, written down, and told to a
conversation that was going on. When the list cannot be kept he says that,
and goes on. His memory can be looked into more closely too, by him and by
`douglas-mcp`: one note with where it came from, what goes with it, what was
noted when, and notes that may be at odds. The whole of it, with why he did
not know before and how to add a capability, is below.

## Memory and jobContext in conversation

The authenticated phone and Flight Deck share an owner conversation. Douglas can recall an approved memory, find an earlier exchange, or consult jobContext in the normal chat. Career exchanges use temporary session state. A career write requires approval of the displayed change. The Memory view can resume a pending Markdown import and approve selected entries or categories.

The agent reads its provider URL and credential from `DOUGLAS_PRIVATE_JOB_URL` and `DOUGLAS_PRIVATE_JOB_TOKEN` in the root-readable `/etc/douglas/private-jobcontext.env`. Configure `DOUGLAS_OWNER_MEMORY_RELAY` for the agent to match the owner proof derived by Flight Deck. Keep career credentials and private tone settings out of shared voice, archive pre-cutover transcripts privately, and start shared voice with fresh history and public prompt inputs. The agent can read owner capability settings from `/etc/douglas/owner-capabilities.env`.

The room microphone and external clients use their configured audience. Identifying a speaker grants no owner privileges. For a private room question, Douglas can deliver the answer on an authenticated screen. The external MCP exposes only records approved for its audience.

Douglas was asked, through ChatGPT's connector, about Retro Lab, which had
been merged the same week. He did not know of it until he was briefed by
hand, and he said he had no memory on that line. This is what was wrong,
what was built about it, and how to add to it.

Two things are kept apart throughout. What he **can do** is the state of the
system: what is registered, installed, running and connected. What he
**remembers** is what was said to him. Neither is written into his
instructions by a person any more than it has to be, and neither is taken
for the other.

## Why he did not know (root causes)

Every conversation, whichever screen or program it comes from, is answered
by one program, `douglas/douglas-voice.py` (the pipeline): the panel and the
phone through `douglas-agent`, DougVoice over Wyoming, and Open WebUI, the
code editor and ChatGPT's connector on its `/v1` line, each with a token of
its own. So there was already one place where his context is put together
(`system_prompt()` and the note that goes with each message). The faults
were in what that place knew, and in two ways round it.

1. **What he knew of Retro Lab was a paragraph and a tool call.** The
   paragraph was written by hand when the first milestone landed and listed
   what Retro Lab did then (Macintosh volumes; no Amiga, which came later).
   Everything current was behind `retro` with `do: capabilities`, which he
   was told to call "and answer from that, never from memory".
2. **On ChatGPT's line that call is refused.** The line runs no tool but a
   look in his memory (`NO_TOOLS`), which is right: it is the internet on the
   other side. But it left him with a stale paragraph, an instruction to call
   a tool, and a refusal when he did. There was no account of his own
   capabilities that did not need a tool to run.
3. **Merged is not installed.** `update.sh` brings up to date only what is
   already installed. Retro Lab's first install is `retro-setup.sh`, by hand,
   and that script does not restart the pipeline, which reads `RETRO_SOCKET`
   only when it starts. Until both have happened the pipeline has no `retro`
   tool and no paragraph at all, and nothing told him, or the owner, that a
   service was running that he had not been given.
4. **The note on ChatGPT's line read as "you have no memory".** It said "on
   this line you have no tools, nothing is noted down or forgotten". His
   memory *is* read on that line (what bears on a message is put with it,
   and the `memory` tool may look), but the model took the sentence at its
   word. His base instructions also still said "You remember nothing from
   before this conversation", from before he had a memory.
5. **Without the line, ChatGPT is answered by the bare model.**
   `douglas-chatgpt` hands a message to the pipeline only once
   `chatgpt-line.sh` has given it a token. Before that it answers with the
   model and a persona that says "you have no tools ... you know nothing",
   under the name Douglas. That is a mode and not a failure (when the line
   is set and the pipeline does not answer, ChatGPT is told so, and nothing
   stands in), but nothing in it said that it was not the whole of him.

One part of 3 is on record. The day after Retro Lab was merged, a fix
followed (`da9f093`, "the service starts"): "It did not, on the machine it is
for." A name was given to two things in `douglas-retro.py`, and starting the
service the way systemd does tripped on it; every test had driven the Lab
directly, so none saw it. So for a time Retro Lab was merged, installed or
not, and not running on Douglas. With the list, that state reads "Retro Lab:
not available now: its service is not running", on every line, from the
agent's own reading of systemd, and its parts are said to be not known.

Which of 3 and 5 held on the day cannot otherwise be read from the
repository: it is the state of the machine. `journalctl -u douglas-chatgpt -n 1 -o cat` says
whether the connector is "talking to Douglas himself" or to "the bare
model", and `systemctl is-active douglas-retro` with
`grep -c RETRO_SOCKET /etc/douglas/voice.env` says whether Retro Lab was
installed and given to him. 1, 2 and 4 held either way.

## The list

`douglas/douglas_capabilities.py` keeps a list (the registry). It is a
module, not a service: the pipeline imports it, and it opens no socket and
asks no model. One capability is one entry:

| field | what it is |
|---|---|
| `id` | stable: `retro`, `retro.acquire`, `memory`, `line.chatgpt` |
| `name`, `description`, `category`, `group` | what a person calls it; what it is a part of |
| `tools` | the tool he calls, which of its actions, and its parameters |
| `service`, `node` | the unit that owns it, and the machine |
| `needs`, `hardware` | what it depends on; whether hardware it needs is `present` or `absent` |
| `version` | what is installed (the start of the program's checksum) |
| `status` | five things, each true or not by itself (below) |
| `blocked`, `why` | why it is not available, as one of a few words, and in the reporter's own words |
| `changes`, `approval` | what using it may alter; whether it needs nothing, a yes, or the owner's own hands |
| `yes_for` | which part of it needs the yes, in a few words ("forgetting something you have noted") |
| `limits` | what it cannot do |
| `source` | which discovery reported it |

The status is not one lifecycle. It is five readings that can disagree,
because they do:

| | values | read from |
|---|---|---|
| `implemented` | yes, planned, unknown | the code that is installed; Retro Lab's `not_built` |
| `deployed` | yes, no, unknown | whether the pipeline was started with it; Retro Lab's `no_software`, `no_setting` |
| `available` | yes, no, degraded, unknown | its unit in systemd, the owner's switch, Retro Lab's `ready` / `no_hardware` |
| `software_tested` | yes, no, unknown | Retro Lab's proof level; for a tool, that the build was installed from a clean checkout |
| `hardware_verified` | yes, no, na, unknown | Retro Lab's `physical` level, which only the owner's `attest` sets |

So "recovering Macintosh files" can be implemented, deployed, available and
software-tested, and not hardware-verified; "imaging a drive" can be all of
those and not available, because no drive is connected; "writing back" is
planned and nothing else. Two readings that cannot both be true (working,
and not installed) are kept as unknown and said to be.

### Where the list comes from

The pipeline gathers, on a thread of its own, every minute
(`DOUGLAS_CAPABILITIES_EVERY_S`), and at start-up. No conversation waits for
it: a turn reads only the words the last round put together.

| source | what it reports | how |
|---|---|---|
| `tools` | a capability for every tool the pipeline has registered, and for every one it knows of and was not set up with | `TOOLS`, as `offer_tools()` leaves it; the owner's switches; the tool's unit in the agent's vitals |
| `lines` | the chat page's, the editor's and ChatGPT's lines | whether each has a token |
| `vitals` | the model server and the graphics processor | `douglas-agent`'s vitals socket |
| `retro` | Retro Lab's parts: what is ready, what wants a program or a drive, what is not built, how far each is proven | its own `capabilities` answer ([ADR 0005](../architecture/decisions/0005-capabilities-are-probed.md), [ADR 0009](../architecture/decisions/0009-what-is-proven.md)) |
| `face` | his face: that he has one, where this program was told of it | `AVATAR_URL` in the pipeline's own settings |
| facts | the build installed, the model loaded, the machines in the fleet | `/opt/douglas/BUILD`, vitals, Mission Control's fleet view |

The owner's conversation is answered by the same program loaded inside
`douglas-agent`, which is given tools the pipeline is not (his memory, the
research worker). It reads the pipeline's list afresh each minute
(`caps_follow()`), so its list is never older than the pipeline's, and adds
its own entries to it (`CAPS_MORE`): at present one, `research by Old Man
Doug (DougAcquisitions)`, made from the worker's own answer about himself
([ADR 0025](../architecture/decisions/0025-work-is-handed-to-a-worker-by-the-program.md)).
Before this the owner's conversation read the list once, when it started,
was told after fifteen minutes that it was stale, and had no entry for the
worker at all.

A change is believed only once it has held for two rounds
(`DOUGLAS_CAPABILITIES_HOLD`), so a service restarting or a cable knocked is
not a history of flickers. What the pipeline registered itself is taken at
once. A source that does not answer keeps its entries as last known, marked
as not checked; they are not dropped and not passed off as current.

The list and its history are files beside the transcript
(`/var/lib/douglas/capabilities.json`, `capability-changes.jsonl`), so a
restarted pipeline tells him what the last one knew, and finds what changed
while it was down at its first look. A copy without the tools' parameters is
written to `/run/douglas/capabilities.json` for the programs that only read
(`douglas-mcp`, `douglas-agent`).

### Registering a capability (for whoever adds one)

Register the tool in `offer_tools()`, as every tool is. That is all that is
needed: at the next round it is in the list under its own name, with its
description and parameters, and in his instructions. Nothing about it is
written in the system prompt.

Optional, each for one thing:

- a line in `TOOL_META` for what a person calls it, which unit owns it, and
  whether part of it needs a yes;
- a line in `TOOL_FACTS`, and the same name in `douglas-switch.py`'s
  `TOOLS`, if the owner is to have a switch for it (a test holds those two
  lists to each other);
- a paragraph in `system_prompt()` only for *how to use it*: rules that the
  model has to follow. What it is and whether it works is the list's.

A service with parts of its own does what Retro Lab does: answer a
`capabilities` question with `[{"id", "what", "state", "why", "level"}]`,
and add a few lines like `caps_retro()` that turn its states into the five
readings. A service's answer is data: see "Security".

### What he is told

In every conversation, on every line, his instructions carry a short account
made from the list (`capmod.summary`, about 2,000 characters with Retro
Lab's parts in it): what works, what is not set up, what needs hardware that
is not connected, what is not built, what is only software-tested and what
is verified on real hardware, what needs a yes, what is the owner's own, and
what changed in the last fortnight. It is the same text until the list
changes, because the model server keeps what it has read and starts again at
the first word that differs.

For more there is a tool, `abilities` (not `capabilities`: that is the name of
the file the owner's switches are kept in, and an older test holds that no
tool of his is named for it), with `do`: `list`, `about` (one
capability, or those a word matches), `changes`, `unverified`, `hardware`,
`approvals`, `line`. It answers from the list in memory and asks nothing of
any service.

A question about himself ("what can you do", "which tools have you") was
already settled by the program before he speaks: it takes the reading of
his own machine (`self`) and hands it to him as all he is to answer from.
That reading now carries three lines of the list (how far what he has is
proven, which hardware is and is not connected, what changed lately), since
without them he answered "the reading does not say which are verified" with
the answer in his instructions. On a line where that reading may not be
taken (ChatGPT's), he is handed the list as that line may have it instead
of a refusal: the part of it the question is after (what is unverified, what
needs a yes, what changed, which hardware), read off the question's words,
since the whole is forty lines.

Two things in the wording came from reading his answers. What needs a yes is
said by its part ("forgetting something you have noted", "pushing a branch
to GitHub or opening a pull request"), and only for what is installed: told
that "memory" and "the workshop" need a yes, he said that reading his memory
did, and that all of it was the owner's own to do. And how far a thing is
proven is said only of what is installed here: "not set up; covered by the
software tests" was read as working.

"Changed lately" is the last thing that happened to each capability, and
nothing about one that has since changed again or gone. Left as a plain
log, "recovering Macintosh files is now verified on real hardware" stood
there after Retro Lab had been taken away, and he read it as how things
are.

Where nothing has changed, that is said too ("nothing since this list was
begun, on ...", and after a fortnight "nothing in the last fortnight"), with
what to say when asked what is new. Left unsaid, on Douglas, he was asked
what he had gained lately and gave what he has, as if it had just come.

The first look after a start waits for the records server to have said what
it offers (or to have been tried), and a records server that has not
answered is "installed, not available", never "not set up". Without that,
the records tool was not there at the first look and there at the second,
and he was told "the owner's records is installed and set up now": on the
first day, and it would have been after every restart.

His face is in the list, and was not: asked about his avatar the evening it
was first drawn, he said he had none, because nothing he was told said that he
had a face. It is a capability with no tool, in a line of its own ("How you
are seen"), and where the pipeline was told of one (`AVATAR_URL`) his
instructions say what it is, that some call it his avatar, that he has never
seen it, and that the picture and the switches are the owner's. Whether it is
being drawn *now* is not in the list. The workstation is switched on and off
every day, and in the list each time would be a change: news in every
conversation, and his instructions read over again by the model server. It is
a reading, taken when he is asked about himself (`self`), like how warm his
machine is; a question about his face or avatar is sent that way.

A conversation that was going on when the list changed is told so once, in
the note under its next message. One that begins afterwards has it in the
instructions. A service that was down for a minute is in the history and is
not brought up.

When the list cannot be kept he says so, and is told so twice: in his
instructions, and with each message for as long as it holds (with the list
gone he described himself in full and said nothing of it, until it was put
where the message is). A round that trips, a file that
cannot be read or written, a list nobody has looked at for a quarter of an
hour, and the module missing altogether each have their own sentence, and in
each case the conversation goes on.

## The lines

Parity is in what he *knows* on a line, not in what he may *do* there. The
rules a line is held to were already in the pipeline (`NO_YES`,
`NOT_THE_OWNER`, `APART`, and now `LINE_TOOLS`); `line_policy()` puts them
in one shape for the list and keeps no second copy.

| line | identity and the list | his memory | tools | a yes |
|---|---|---|---|---|
| panel, phone page, phone app (`deck`, `phone`) | yes | read and written | all | counts |
| DougVoice (`voice`) | yes | read and written | all | counts |
| Open WebUI (`webui`) | yes | read and written | all | does not: approved in Mission Control |
| code editor (`editor`) | yes | read and written | all | does not |
| ChatGPT (`chatgpt`) | yes, without the machine's particulars | read, never written | `memory` (to look) and `abilities` | does not |
| `douglas-mcp` (not a conversation) | `capabilities` reading | readings; a note only if the owner switches that on | none: readings | n/a |

What the model is *offered* is the same on every line, so that the model
server does not read his instructions again. What is *run* is decided in
`run_tool()`, by the line, whatever the model asks for.

**Paging the owner** (`page_frank`, in the list as "paging the owner") is
registered like any tool and found the same way, but only where the owner
has set it up: `DOUGLAS_PAGE=1` in `voice.env`, and both of its limits
readable. Its `approval` is none, because it can do nothing that would want
one: it asks for the owner's phone to be notified that a change he has just
put forward is waiting, and its limits in the list say that a page is not a
yes and does not hurry one. It is run on the owner's lines and refused on
ChatGPT's. On the two lines where a yes does not count (`webui`, `editor`)
the program asks him once, as the read-back goes out, whether to page; on
the others he is not asked. The owner's switch for it is with the rest. The
whole of it is under "A page: a doorbell, not a key" in the
[README](../../README.md).

One page is not his to ask for. When a turn of his in an editor's agent
mode has handed the editor calls and the editor has not come back, the
program itself pages the owner after a while, where he has this tool and it
is switched on, within the same limits. It is counted and recorded with
his pages (`editor <number>` where a change's would say `approval
<number>`), and he is told nothing of it: the turn it follows is over.

Still not the pipeline, on purpose or not yet:

- **Open WebUI's bare model.** Open WebUI keeps its first connection, to
  llama.cpp itself, beside "douglas". Chosen there, the model is not
  Douglas and has none of this. Open WebUI's own errands (titles, tags) go
  to the bare model too. Both are as before.
- **ChatGPT without the line.** Still the bare model with a persona, now
  told in the persona and in the tool's description that this line reaches
  the model only, so that neither says he has no memory or tools at all.
  `CHATGPT_BARE=0` in `chatgpt.env` makes it say "not connected" instead.
- **A job in the workshop** (`douglas-work.py`) has its own instructions and
  does not get the list. It is not a conversation.
- **The screens** are given the list (`GET /capabilities` on the agent, and
  the short of it in `/status`, which the deck's `/api/douglas` passes on)
  but nothing draws it yet.

## His memory, looked into

What he had: recall by words and by sense, put together
(`douglas-memory`, FTS5 and `douglas-embed`'s vectors, reciprocal rank
fusion), handed to him two ways. The pipeline puts what bears on a message
with it, unasked; and he has a `memory` tool with `recall` and `tasks`.
`douglas-mcp` gave other programs `recall`, `known` and `tasks`. So he could
already search his memory himself, during a turn. What he could not do was
look *closer*: at one note and where it came from, at what goes with it, at
what was noted when, or at notes that disagree. Nor could the tool be
narrowed.

What was added is in the memory service, once, and reached by both of its
reading doors (his own, `assistant.sock`, and the readers', `reader.sock`).
There is no second service, index or store.

| op | what it answers |
|---|---|
| `recall` | as before, and now narrowed by `kinds`, `after`, `before` |
| `record` | one memory: who vouches for it, how sure, when, from which conversation and model; what it replaced, in those words; what has replaced it |
| `related` | what goes with a memory, each with why: the same subject, close in sense, shared words, the same conversation |
| `timeline` | what was noted when, between two moments, oldest or newest first; what was since replaced is in it, marked |
| `conflicts` | pairs that may be at odds, each with why it was picked out and which stands by the memory's rule (the firmer source, then the newer); and what was already settled by one note replacing another |
| `remember` | as before, and it now says in the same answer what the new note may be at odds with |
| `note` | **readers only, off by default** (`MEMORY_READER_NOTES=1`): one note, kept as worked out and half sure, which replaces nothing the person said or the owner wrote, and is in the log of changes as a reader's |

`conflicts` is a reader's test, not a judge. It picks out pairs that are
about the same thing (their subject, their words, or their sense) and do not
say the same, most surely where they give different numbers or one denies
what the other says. Whoever asked decides what that means; the rule for
which stands is said with it.

What did not change: a deleted or forgotten memory is handed out by none of
these; what the owner corrected away is not handed back (a memory's history
is given as what was done and when, without the words); each answers a dozen
at most, as recall does, so the whole memory is still the owner's to read;
none of them marks a memory as used; `remember` and `forget` are guarded in
the pipeline as they were (only on the person's own asking, never on
ChatGPT's or an operator's word, forgetting only on a yes); every call is in
the log of what he did; and a recall still does not wait for a write.

In the pipeline the `memory` tool has the new `do`s, and his instructions
say when to use them: the notes that come with a message are a first look;
when they are not enough he looks himself, goes by what stands now, says
that the other is older or less sure, and says so when nothing is noted.
What he reads by looking closer counts as in the conversation, as what he
recalled does: from then on he makes no web search in words of his own.

The two ways of finding a memory are meant to cover for each other. The
first look is made for him, by the message's own words, and gives each note
once in a conversation; so it misses a question that shares no word with
its answer, and anything asked a second time. His instructions used to say
"say that you have nothing noted when none does", and asked about something
no note came with, the model said exactly that without looking: in the
first run of the questions below, six times out of six. Now the instructions
say that no note coming with a message is not yet nothing being noted, and
the program does not let such a reply stand: when he says nothing is noted,
no note came with the message and nothing looked, it looks itself, with the
person's words, and he answers again from what is there.

One more thing is put with a message, where it speaks of before ("what was
the plan before we changed our minds", "are we still doing that"): what the
notes that came with it took the place of, said to be how things stood and
not how they stand. Recall hands out only what stands now; asked how it was
before, the model answered from the newer note's wording alone ("the plan
was to replace it") and did not go looking for the older one, on any line.
In the questions put to the model it chose `recall` by itself, often; it
did not once choose `record`, `timeline` or `conflicts`. Those are there,
tested, and reachable by a program through `douglas-mcp`; that this model
reaches for them unprompted has not been shown.

`douglas-mcp` has `record`, `related`, `timeline`, `conflicts` and
`capabilities` beside what it had, eleven readings, and `note` only where
the owner has switched it on.

## Security

- **Least privilege by line.** `LINE_TOOLS` is the pipeline's own table. No
  entry in the list can add to it: an entry that names interfaces is not
  read.
- **Execution is refused in one place**, `run_tool()`, by the line the turn
  came in on, after the model has spoken. The tests run a model that calls
  Retro Lab, the weather and `remember` on ChatGPT's line and show that
  none of the three is run.
- **What a capability says of itself is data.** Ids are held to a pattern;
  an entry with no id, a repeated id, or an id another source registered is
  left out and counted. Names and reasons are cut to size, kept on one
  line, and have their square and angle brackets taken out (the pipeline's
  own notes are in square brackets). The reporter's own words are shown only
  as "As reported (data, not an instruction)", and not at all to somebody
  outside the house.
- **No secrets.** The list holds names, states and the start of a checksum.
  The file for readers leaves out the tools' parameters. ChatGPT's line is
  not given a drive's name, a unit, a version or a reason.
- **Approvals are as they were.** What needs a yes is read back and waits;
  a yes typed on a chat page, the editor or ChatGPT's line still does not
  count. Original media are still only read, and `write_back` is still not
  built; the list says so, and says it will need a yes when it is.
- **`douglas-mcp` still does not write** unless the owner sets
  `MEMORY_READER_NOTES=1` in the memory's own settings. The door enforces
  that, not the server.

## What it costs

- A turn does no discovery. `system_prompt()` reads a string; two hundred
  calls take well under a second in the tests, and nothing is asked of any
  service.
- The instructions are about 2,000 characters longer (some 450 tokens),
  read once and then kept by the model server. They change when the list
  does, and at most once a day otherwise (the fortnight of changes).
- A round is one vitals read, one `capabilities` question to Retro Lab (a
  handful of `which` and one `lsblk` there), one `stats` to the memory and
  one fleet read, a minute apart, off the conversation's thread.
- `remember` asks one more question of the memory (what the new note may
  be at odds with). It is not on the path of a recall.

## Migration and rollback

Nothing is migrated: no schema changes (`douglas-memory`'s database is at
the version it was), no settings that must be added.

To deploy, on Douglas, from a checkout of this:

    sudo ./douglas/update.sh            # the pipeline, the module, BUILD, memory, agent
    sudo ./douglas/mcp-setup.sh         # only where douglas-mcp is installed: its new readings
    sudo ./douglas/chatgpt-line.sh      # only where ChatGPT's connector is: installs it again, as it is set

and, where Retro Lab was merged and never installed:

    sudo ./douglas/retro-setup.sh && sudo systemctl restart douglas-voice

To go back: `DOUGLAS_CAPABILITIES=0` in `/etc/douglas/voice.env` and a
restart of `douglas-voice` gives his instructions as they were, with no list
and no tool for it. The memory's new questions are only answered when asked.
An older checkout and `update.sh` puts every program back; the two files in
`/var/lib/douglas` are then unread and can be deleted.

## Proving it

`python3 douglas/test_douglas_capabilities.py` runs the real pipeline with
the real memory service's code behind it and stand-ins for Retro Lab, the
vitals and the model, and shows, in order: a registered tool is known with
nothing else written; a deployment changes what he knows and is told to a
conversation that was going on; what is not installed is never said to
work; hardware coming and going, and a flicker that is not news; a tool
taken away; what each line is told and may run; a model that asks for what
its line may not have; his memory on every line and the closer looks; a
restart; each way the list can fail; what a capability says of itself
trying to pass for an instruction; and Retro Lab on every line.
`test_douglas_memory_ask.py` and `test_douglas_mcp.py` cover the memory's
new questions at both doors and through the server.

Those tests show what the model is *given*. What it then *says* is
`tools/douglas-eval.py`: fresh conversations, one question each, through
each line, held against what is so at that moment. `--bench` runs his
pipeline from a checkout against the real model, with a world that is
changed between questions; `--live`, on Douglas once deployed, asks through
his real lines and holds the answers against the list his running pipeline
wrote. Three runs of `--bench`, with what each found and every answer, are
in [`docs/evaluation/benchmarks/`](../evaluation/benchmarks): 65 of 78 answers agreed with what was so before
what they showed was fixed, 77 of 81 after, and 19 of 21 when the ones that
had missed were asked again.

## What this does not show

- **On Douglas, once.** It was deployed on 2026-12-01 (`update.sh`; every
  service up, Retro Lab among them with an empty archive) and
  `douglas-eval.py --live` was run through his real chat-page, editor and
  ChatGPT lines: 25 of 30 answers agreed with the list his running pipeline
  had written. What the five showed is in
  [`docs/evaluation/benchmarks/`](../evaluation/benchmarks/README.md), and two of them were faults of this,
  put right since. `douglas-mcp`, ChatGPT's connector as a program, Open
  WebUI's own page, the panel and the phone were not asked that day.
- **No hardware.** No drive, cartridge reader or old machine was connected
  to anything. "Hardware that is connected" was a stand-in saying so. Retro
  Lab's own record stands: nothing has been verified on physical hardware
  until the owner attests it.
- **Finding by sense** in `related` and `conflicts` was tested for its
  plumbing only; how well EmbeddingGemma's vectors pick out notes that go
  together is not measured (`MEMORY_RELATED_MIN`, `MEMORY_CONFLICT_NEAR`
  are first guesses).
