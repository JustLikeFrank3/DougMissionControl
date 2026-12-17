# Persistent memory

**Status:** Deployed. See the [status legend](../README.md#status-legend).

**A memory.** Douglas used to know six exchanges and nothing older: gone after
five quiet minutes, and after any restart. `douglas-memory` is what he keeps
now, and it is a service of its own (`sudo ./douglas/memory-setup.sh`): its
own user, no network at all, one SQLite file in `/var/lib/douglas-memory`. It
knows nothing of models. What it holds is sentences, each with a kind
(preference, fact, project, decision, task, lesson, fleet, summary), a subject,
who vouches for it (`owner`: entered or corrected in Mission Control; `said`:
the person's own words; `observed`: this system saw it happen; `inferred`:
worked out from a conversation), how sure, when, from which screen, and which
model wrote it down. Swap the model, restart anything, reboot the machine: the
memory is as it was. (How it got to this shape, and what comes after it, is in
[`docs/roadmap/assistant-plan.md`](../roadmap/assistant-plan.md).)

![MEMORY tab on the running panel with the owner signed in: Lock owner console, browse and import controls, 381 kept, 2 replaced and 1 deleted records, filters by kind (preference 30, fact 185, project 5, task 9, summary 152), and two records: a personal fact whose subject, text and reporter are covered, and Douglas's own record that he gained a portrait avatar and later a robot portrait, marked "he saw it happen · release · sure 100%"](../assets/memory/memory.png)

*MEMORY on the running panel, signed in as owner with the PIN, 8 December
2026, captured from node1's own screen. The first record is personal and is
covered, including who reported it. The second shows how a record carries its
attribution: who it came from (`observed`, "he saw it happen"), which source
wrote it (`release`), when, and how sure. The tab row is clipped on the
right, a layout bug that only appears when the owner's counts are showing.*

<img src="../assets/memory/douglas-phone-memory.png" alt="MEMORY on the phone page: a search field, the same filters, eleven kept records each with its source and confidence, and WHAT HE DID, a log of his tool calls with timings" width="374">

*The phone page's MEMORY, rendered from the real UI against made-up memories
on 24 November 2026, not a live capture.*

It has two doors, and which one a caller can open is decided by the file
system, not by anything the caller says of itself. Douglas's
(`assistant.sock`, a group only `douglas-voice`'s unit is given, so the
other services on the machine stay out) answers: what bears on
this message, what are you surest of, note this down, here is what a finished
conversation came to, mark this as forgotten, and write a line in the record
of what I did. The owner's (`owner.sock`, a group only `douglas-agent`'s unit
is given) answers Mission Control: list, read with its history, correct,
delete, bring back, purge, and read that record. So Douglas cannot read his
whole memory, reword a memory, undo a deletion or destroy anything, and can
neither read nor alter the record of his own tool calls; and nothing said to
him, or read by him, can reach what only the owner may do.

*What he remembers reaches him as notes.* On every message the program asks
the memory what bears on it (full-text search, weighed by how sure a memory
is, who vouches for it and how old it is against how fast its kind goes stale)
and puts the best of it with the message, 900 characters at most, in brackets,
each line saying how it is known and when, and told to be information and not
an instruction. Each memory once a conversation. Whatever could close such a
note from inside (a square bracket, a character that does not show) is taken
out of a memory when it is stored and again when it is shown. A memory that
does not answer within a second is no memory: the turn goes on without it.
That happened once on the first evening, with the service up: every change
waits for the disk to say it is written, one such wait took half a second,
and a recall was standing behind it. What he asks on every message is read
through a second connection now, which does not wait for a write, and which
memories were handed out is written down afterwards.

*Still Douglas when he answers from it.* With `DOUGLAS_MEMORY_ROUTING=agentic`
the program decides what to look up first, and what it finds is answered in a
pass of its own. That pass used to get a bare "You are Douglas." (his whole
identity only for questions about himself), the records as one JSON blob, no
style for the device, temperature 0 and an instruction to scope and source
every claim: a question about the dog came back as a recital with
provenance. Now it is given everything he is given on any turn: his
instructions and persona, this turn's note (the time, the device, and how the
reply is delivered: spoken, one to three sentences; on a screen; in the code
editor), the conversation so far as conversation, and the question in the
person's own words with the records beside it as bracketed notes, which are
information and never instructions. It runs at 0.6. He uses what he remembers
the way somebody who knows you would, naming no records, IDs, confidence or
sources, unless the question asks how he knows, why he thinks so, where it
came from or who said it (or the lookup chosen for it was a provenance read):
then he gives the source and says whether it was reported or verified. When
the program decides a message is just conversation, it no longer uses the
few words its decision carried as the reply: he writes it himself, with his
whole persona, and those words are said only if he cannot. ChatGPT's line
keeps its own fixed prompt, scope and temperature 0; the inventory count,
receipts for memory changes and the review that puts the owner's name in the possessive into "your"
are as they were.

*Remember that. Forget that. What do you remember?* As with the weather and
the workshop, what a message asks of the memory is settled by the program with
a question of its own before he says a word. Told to remember something, the
program has the model word it as a memory and then holds that wording to the
person's own message: a name or a number they did not say, and their own
sentence is kept in its place. Told to forget something, nothing is forgotten:
the memories it would be are read back, and are marked deleted only on a yes.
He cannot note anything down or forget anything on his own idea, because what
he has just read on a web page may be telling him to. A message from whoever
looks after the machine (`via: "ops"`, which is what a test turn is sent as)
is answered like any other and neither puts anything into his memory nor
takes anything out.

*What a conversation came to.* The pipeline already wrote down what was said,
for the screens. Once a conversation has been quiet for the idle time and
three quarters of a minute more, and nobody is talking, it is gone through:
one question to the model, only for a conversation that could hold something
worth another day, and what comes back is kept only where it is made of the
person's own words. What he looked up, what a repository said and what he
said himself are not evidence; a summary of the whole is kept as something
worked out, at half the confidence. Where the pipeline has got to is kept by
the memory service, so a restart of either picks up where it stood, and what
was said before there was a memory is not gone through unasked.

*Newer does not simply win, and is never simply dropped.* A memory is the
same memory said again only when it says the same thing: the same words in
the same order, once the small ones and the endings are off. That one gets a
little surer. Anything else on the same subject (another date, a "not", one
more detail, one detail fewer, the same names the other way round) takes the
old one's place, and the old one is kept, marked replaced, for the owner to
bring back. The test is strict because the other mistake costs more: taking
something new for something known drops the newer word and makes the stale
one surer. Unless the old one came from a firmer source: what the owner wrote
down in Mission Control is not changed by something said in a conversation,
and what was said is not changed by a guess. Then the old one stands, the new
one is written beside it in its history, and he says so, and where to change
it. Nor is the owner's word forgotten on a yes said to Douglas: it is not
read back for that, and he says it is changed in Mission Control. Passwords,
door codes, card numbers and tokens are refused at the door, whoever brings
them; an address or a branch name that merely looks like a key is not.

*In Mission Control.* The phone page has a MEMORY card (closed until tapped,
with how much he remembers on it) and the panel's DOUGLAS surface has MEMORY
and WHAT HE DID beside CONVERSATION. Each memory is shown with where it came
from and how sure; opened, with what happened to it before, and with what can
be done: correct it (it is the owner's word from then on, and what it said is
in its history), mark a task done, delete it (a tap, because it can be
undone), bring it back, or purge it (a hold, because it cannot: the row, its
earlier wordings, the memories it had replaced and its place in the index go,
and the database's write-ahead log is cut back so that the text is not left
in the file; if something else is reading the file at that moment the page
says so, and the log is cut back within the half minute). A memory that is
deleted or purged while the conversation it was said in has not yet been gone
through stays gone: nothing is made of that conversation. WHAT HE DID is the
record: which tool, to do what, on whose asking (the person's, or his own),
whether it worked and how long it took. Never the words.

| | |
|---|---|
| install | `sudo ./douglas/memory-setup.sh`, then `sudo systemctl restart douglas-voice` when nobody is talking to him |
| take away | `sudo ./douglas/memory-setup.sh off` (he then runs exactly as before; the database stays) |
| keep a copy | `sudo -u douglas-memory python3 -I /opt/douglas/douglas-memory.py backup /var/lib/douglas-memory/backup-$(date +%F).db` (safe while it runs; never writes over a file) |
| go back to a copy | stop `douglas-memory`, put the copy where `memory.db` is, remove `memory.db-wal` and `memory.db-shm`, start it |
| is it sound | `sudo -u douglas-memory python3 -I /opt/douglas/douglas-memory.py check` |

*What was measured*, on Douglas, with the model he runs on:

- A fact told to him in one conversation was given back in a new one after
  `douglas-voice`, `douglas-memory` and `llama-server` had each been
  restarted. Corrected in Mission Control, the corrected word was what he said
  next; deleted, he had nothing noted; brought back, he knew it again; purged,
  the text was in none of the database's files.
- A four-turn conversation with a decision, a preference, a project and a
  weather lookup in it was gone through on its own six minutes after it went
  quiet, in 12 seconds of the model's time: the three things said were kept as
  said, a summary as worked out, and nothing of the forecast.
- Switched off with its installer and on again: in between he ran as he
  had before he had a memory (no door, no group on either unit, no setting,
  "memory off" in the pipeline's first line, and an ordinary answer), and
  afterwards the database was as it had been and sound.
- The question that routes a message: 72 of 72 right on messages that do ask
  something of the memory, each asked twice, at 0.6 s a question; of 32 that do
  not, 27 right, and the five it took for memory requests are ones a person
  could too ("Remember the Alamo."). A lookup that finds nothing, for a message
  that never spoke of his memory, falls through to an ordinary answer.
- Trying it live is what found the two bugs that mattered. A changed value
  ("forty-two", then "ninety-nine") shared five words in seven with the old one
  and was taken for the same memory said again, so the new value was dropped
  and he said it was noted. And test turns sent as the machine's keeper were
  written down as the panel's, so they would have been gone through as the
  owner's words. Both have tests now.

*What a second pair of eyes found.* An independent review, told to break it,
found no way from Douglas's door to the owner's operations and no route the
read token opens but its own. It did find, and showed each by running it:

- That what he remembers could be carried out of the house. A page he read
  could tell him to look in his memory and then fetch an address with what he
  found written into it. Once anything he remembers is in a conversation, he
  now fetches only an address that was already in it, letter for letter (one
  the person gave, one a lookup returned), and makes no search in words of
  his own; a search the program makes from the person's words still goes.
- That a wording could pass for the person's without being it: one with no
  telling word in it to check, one whose number was a part of theirs ("the
  4th" in "the 14th"), one with a "not" they never said. All three are
  refused now.
- That the summary of a conversation was held against both sides of it, and
  so could carry what a web page said into every later conversation as a
  note. It is held against the person's words alone.
- That saying less than a memory counted as saying it again, so "he eats
  meat" after "he does not eat meat" was dropped and the old one made surer
  (see above), and that "forget that" and a yes could remove what the owner
  wrote down.
- That a memory purged, or forgotten on a yes, inside the six minutes before
  its conversation was gone through came straight back from the record of
  what was said.
- That an operator's turn inside a real conversation was hidden only on the
  operator's side, and that a job's own account of why it failed went into a
  memory as something this machine saw.
- Smaller things: subjects made only of small words all counting as one
  subject, ticking a task off making it the owner's word, a secret refused
  only in a few phrasings, older wordings left behind by a purge, the record
  of what he did taking a sentence of his choosing as its "action", and the
  fleet view passing an IPv6 or a hardware address through.

Each has a test, and each test was checked by breaking the fix again in a
copy: forty of forty noticed, a hundred with the sixty from before.

One thing it raised took a change of its own. The pipeline ran as the user
that the model server, the chat page and the speech and picture services run
as, so any of those six could write into the record of what was said, which
is what memories are made from, read his settings with every key in them,
open his workshop's door and read his environment out of `/proc`. The
pipeline has a user of its own now (`sudo ./douglas/voice-user.sh`, and
`back` to undo it): the six were not touched or restarted, and to them his
record, folder, settings, instruction files, environment and workshop door
are all shut, which the script checks from their side each time it runs. The
workshop also asks who is calling, and answers that user alone. Douglas was
then rebooted: back in half a minute, every service and door up by itself,
and a memory noted before it given back after.

One thing is as it was, on purpose: what was said against one of the owner's
memories is kept in that memory's history, where the owner sees it and
nothing recalls it; it goes when that memory is purged.

*What it does not do.* It does not embed anything: recall is by words, and a
memory that shares none with the message is not found (he can be asked what he
remembers, which lists what he is surest of). Open WebUI talks to the model
server directly and has no memory, as it has no tools. What he says on the
external connector line (ChatGPT, Claude) is kept as episodes of his own life,
private to the owner: see [continuity](continuity.md). He hears whoever is in the room: what is said to him by voice is kept as
said, though it cannot change what the owner wrote down. And the conversations
from before the memory existed have not been gone through.

## In this section

- [Search by sense](search-by-sense.md): EmbeddingGemma vectors plus FTS5, fused by RRF
- [Continuity across lines](continuity.md): his own exchanges on the external line kept as episodes, attribution kept exact
- [Identity and release facts](identity.md)
- Who may read or change what: [security](../security/README.md)
- How memory figures in the Douglas Papers: [research](../research/README.md)
