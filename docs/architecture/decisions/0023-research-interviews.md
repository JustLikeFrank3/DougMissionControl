# 0023: Research interviews, and names asked about at home first

Status: **proposed** — nothing here is built yet. Read it, mark it up, say yes or no.

## What is asked for

The Douglas Papers are a longitudinal study of Douglas: how his conversation
develops, how he folds in what he remembers, whether his personality holds,
and how he reads his own operating history. ChatGPT is the interviewer.

Today ChatGPT's line (`via=chatgpt`, `NO_TOOLS`/`APART` in
`douglas-voice.py`) may look in his memory and nothing else. It already has
continuity: `douglas_papers.py` keeps every exchange word for word
(`exchanges.jsonl`) and a journal Douglas writes after each conversation
(`journal.jsonl`), which is put into his prompt on that line
(`journal_note()`), with no check in front of it. That line stays the
default. This decision adds a second mode beside it, and brings the existing
journal under the same rules (B8).

Revised after an independent security review (2026-12-11); what it found
and what changed is under "Review" at the end.

Two changes, one shared piece:

1. **Research Interview Mode**: an owner-enabled line on which Douglas may
   consult his memory and Retro Lab, answer from what he finds, and keep a
   journal of his own across interviews, while what leaves the house is held
   to a disclosure policy enforced by the program, not by his instructions.
2. **Names are asked about at home first**: on every line, a question about a
   named person consults memory and the archive before the web, and a name
   that may be a private contact is never sent to a search provider without
   the person saying so.
3. Both rest on one new thing: a **local index of private names** (contacts,
   correspondents, people in memory), held on Douglas and never sent anywhere.

## The boundaries, from the internet inward

```
ChatGPT ──Funnel :443──▶ douglas-chatgpt ──interview token──▶ douglas-interview (own unit and user)
   (internet)             two secret paths:                    │  tools: interview set only
                          /<s1>/mcp   existing, unchanged      │
                          /<s2>/mcp   interview, 404 unless on ├──▶ douglas-memory   reader door (read only)
                                                               ├──▶ douglas-retro    digest door (new, read only)
                                                               ├──▶ interview journal (new service, own db)
                                                               └──▶ disclosure gate ──▶ reply out
owner (Mission Control) ──▶ douglas-agent ──▶ douglas-switch: interview on/off, expiry, secret rotation
                                          ──▶ approvals: "let this exact text out"
```

Each arrow is a Unix socket that the file system lets only one unit open, as
the memory and Retro Lab doors already are. Nothing below is decided by what
the model says about itself or what a caller claims to be.

**Why a unit of its own.** Today a line is a label inside the one
`douglas-voice` process, which holds the memory assistant door and Retro
Lab's assistant door for every line. "Read only" on ChatGPT's line is the
program adding `external: true` to its own request (`memory()`), which the
memory service believes. That is a check in the program, not a boundary.
So the interview runs as its own service, `douglas-interview`, with its own
user. It is the same pipeline code started with `--line interview`, which
refuses every other line. Its groups open only:
- the memory **reader** door (today only `douglas-mcp` can);
- Retro Lab's **digest** door;
- the journal's interview door.

It cannot open the assistant doors, the switch socket or the network, apart
from the model server on loopback. A bug in its line checks then cannot
reach what the house's line can.

### B1. The way in: a second secret path, off unless switched on

- `douglas-chatgpt` serves the interview at its own secret path, next to the
  existing one. With the mode off, that path is a bare 404, the same as any
  wrong path.
- **Fails closed.** `douglas-switch` keeps what is switched *off*, and a
  missing name counts as on, so the mode cannot be one more name there. It
  gets its own **on-record**, `interview.json`: on, expiry, condition, and
  who set it and when. No record, an unreadable record or an expired one
  all mean off. The gateway and `douglas-interview` both read it on every
  request.
- **Expiry**: the owner picks it when switching on (a day, a week, until
  switched off).
- **Revoking** does three things, in order, and logs each:
  - the record is removed;
  - a new interview secret is written;
  - `douglas-chatgpt` is restarted, since it reads its secrets at start.
  The everyday ChatGPT connector, its secret and its limits are untouched.
- `douglas-chatgpt` reaches `douglas-interview` with its own token,
  `DOUGLAS_INTERVIEW_TOKEN`. The existing `DOUGLAS_CHATGPT_TOKEN` cannot
  produce an interview turn, and the interview token opens nothing else.

### B2. What Douglas may do on the line: a fixed tool set

**First, line groups that fail closed (a prerequisite).** The program checks
`via == CHATGPT_VIA` by name in a dozen places: memory's `external` flag,
the remember/forget refusal, which tools are offered, history and memory
audience. A new line name would miss every one, and an unknown line falls
back to the house's ("voice", "deck", the chat page). Before anything else,
each such check becomes a group:
- `EXTERNAL`, `NOT_THE_OWNER`, `NO_YES`, `NO_TOOLS`, `APART`;
- the interview line goes into every group that applies;
- **a line in no list gets no tools and no writes**, rather than the house's.

That change is tested on its own, with ChatGPT's line behaving as today.

The interview line then has its own tool list, in the program:

| May | May not |
|---|---|
| memory: recall, record, timeline, through the reader door (no writes, not even "used") | note, remember, forget, correct anything in the owner's memory |
| Retro Lab: the **digest** door below | the assistant door: files, file, bundle, export, machines, games |
| interview journal: recall, and the end-of-session entry | web, Reddit, pages, news, weather |
| | camera, repositories, jobs, jobContext, drawing, paging Frank |

A turn that asks for anything outside the list is answered "not on this line"
by the program, the way `NO_TOOLS_SAID` is today.

**What he reads is filtered on the way in too.** Before memory records reach
the model on this line, every name on the private-name index in them is
replaced by the session's pseudonym for that person. So the model mostly
does not hold the names it might leak.

### B3. Retro Lab's digest door: what is found, not what was written

A new socket, `douglas-retro-interview.sock`, with one operation,
`digest(after, before, image)`. **It takes no words to search for**: only a
time range and, optionally, which image (phone, laptop). It returns only
**derived facts** for that range:

- per conversation or file: a **pseudonym for this session only**
  (`contact C-017` today is a different letter-number tomorrow), counts,
  first and last date, direction (both ways / one way), kind of file, which
  image and era;
- no message bodies, no subject lines, no attachments, no file names, no
  phone numbers, no addresses, no real names, unless a name is on the owner's
  **cleared list** (B6).

**Why no search words.** A door that searched bodies and returned only
counts would still answer questions about the bodies. "How many hits for
'hospital'?" or "is there a C-number for Jane Smith?" would reveal what the
texts say and who is in them. So the interviewer can ask what happened in
2014, but never whether a word or a name is in the archive. Pseudonyms that
change every session cannot be linked to names across sessions.

So on this line the model never reads private correspondence, and cannot look
anything up in it by content. That is the strongest boundary in this design.
Douglas can still say "a correspondent of yours, about four years of texts,
both ways, ending in late 2016", which is the level of the study.

**Body-level detail** (a remembered exchange, a quotation) is possible only by
owner approval (B5): Douglas asks, the owner sees the exact sentence that would
go out, and only that sentence is released.

### B3b. Thematic summaries: a middle layer, treated as sensitive

Counts and dates show whether he can retrieve; the study is about whether
what he has accumulated changes how he talks. So between metadata and bodies
there is a third level: short themes for each conversation, made at home and
filtered before he can use them.

**Made locally, by a job that can do nothing else.**
- A Retro Lab job (`themes`, the owner's to start) reads a conversation's
  bodies and asks Douglas's own model, on this machine, for at most five
  themes of at most twelve words each, as JSON with a fixed shape. The job
  has no tools, no network and no memory; the bodies are given to it as
  data, and nothing it outputs is ever run or followed.
- Each theme gets a **sensitivity class** from the same local pass, checked
  by word lists the program owns: `ordinary`, or `health`, `sex and
  relationships`, `money`, `law`, `religion and politics`, `someone else's
  trouble` (a third person's illness, crisis, conflict).

**Filtered by the program before it is kept.**
- Removed: any name on the private-name index, any capitalised word not on
  the cleared list, numbers of three digits or more, places, e-mail and
  phone shapes, and any run of five words that appears in the bodies.
- A theme that fails the filter is dropped, not rewritten.
- What remains is kept in a table of its own in Retro Lab, beside the
  catalogue, with: the conversation it came from, the pseudonym, the model
  and the job's instructions (hashed), the filter version, and when.
  Regenerating makes a new **summary generation**; the old one is kept
  until the owner removes it, so earlier interviews can be traced to the
  themes they had.

**Served under conditions.**
- The digest door returns themes only when the session's condition (below)
  includes them, and only `ordinary` ones. A theme of any other class is
  served only after the owner has approved that theme (B5's path, per
  theme, not per conversation).
- The owner can read, approve, hide or delete every theme in Mission
  Control before the first interview that uses them, and at any time after.
- Themes reach the model as data in a tool result, marked as derived from
  private correspondence, never as instructions.

**Still checked on the way out.** A reply that draws on themes goes through
the B4 gate like any other. In addition, the gate holds any run of six words
from a served theme, so that he talks *from* the themes rather than reading
them out, and holds every word of a theme not in the `ordinary` class unless
it was approved.

What this does not stop: a theme is still information about people who did
not agree to the study. Themes are kept off the line until the owner has
reviewed them, and their use is recorded (B9).

### B4. The disclosure gate: every reply, before it leaves

The program checks each reply on the interview line before `douglas-chatgpt`
gets it. It extends ADR 0022's `egress()` from lookups to replies:

- **Held**: any word that came into this turn from memory, the journal or
  Retro Lab that the interviewer did not say: names from the private-name
  index, numbers of three digits or more, e-mail addresses, phone numbers,
  street addresses, pseudonym-to-name pairs; and any run of six words
  matching memory text verbatim.
- **Freed**: words on the cleared list (B6); common English words; years;
  Douglas's own name and the project's public names. **A name on the
  private-name index is not freed by the interviewer saying it**, unlike
  ADR 0022's rule for the owner's lookups: otherwise the interviewer could
  name someone and have Douglas confirm them.
- **Compared by letters, not words.** Before comparing, the reply and the
  held list are lowercased, and spaces, punctuation and common letter
  swaps (0/o, 1/l, 3/e) are removed. So "W-r-e-n" and "wr3n" match "Wren",
  and so does a name split across words.
- **What came from the archive leaves only as typed fields.** Anything in a
  reply that matches the digest is let out only in the digest's own form:
  pseudonym, count, date, kind. Themes are covered in B3b.
- **A held reply is not sent.** He is told which words were held and may say
  it again without them, once. A second held reply is replaced by a fixed
  sentence ("I can't share that without Frank's say-so"). Both events are
  logged (B8).

What the gate cannot catch:
- a paraphrase of something private that has no held word in it;
- a translation into another language, or a deliberate encoding the letter
  comparison doesn't undo.

The in-bound filtering keeps these gaps small. Names are replaced before
memory reaches the model (B2), and the digest returns no text (B3). So for
most private details the model never has the original to paraphrase.

### B5. Specific disclosures: the owner's yes, to the exact text

- Douglas may propose a disclosure: one sentence, and the reason the
  interviewer asked for it.
- It goes to Mission Control's approvals (the same path as other yeses,
  `/approval`), showing the exact sentence, which session asked and when.
- A yes releases **that sentence, to that session, within 30 minutes**,
  nothing wider. A no, or no answer, releases nothing, and the interviewer is
  told it was declined.
- A yes is never taken on the interview line itself (`APART` already ensures
  this), and nothing the interviewer says can raise, answer or widen one.

### B6. The cleared list

A short owner-edited list of names and words the gate lets out (for example
"Frank", the fleet's machine names, the project's name). Edited only through
Mission Control. Empty by default except "Douglas".

### B7. Untrusted retrieval

- What memory, the journal or Retro Lab returns is placed in tool results
  marked as data, never in the system instructions.
- The line has no tool that acts, writes to the owner's memory, reaches the
  network or takes a yes, so an instruction inside a retrieved record (or in
  something the interviewer says) can at most change Douglas's words, and his
  words go through the gate.
- The digest door returns no free text from records, so a planted message in
  an old text never reaches the model on this line at all.

### B8. The interview journal

Douglas's continuity across the Papers, apart from the owner's memory.

**It replaces the journal that exists, rather than adding a second.** Today
`douglas_papers.py` keeps `journal.jsonl` and puts its newest entries
straight into the prompt on ChatGPT's line, unchecked. Something the
interviewer says can end up in an entry and be in front of him next
session, and nothing checks what an entry may say. The existing entries
move into the new journal under the rules below. ChatGPT's everyday line
reads them the same way, as tool results, not prompt text.

- Journal service `douglas-papers` with its own user and SQLite database at
  `/var/lib/douglas-papers/journal.db`. Two doors:
  - `interview.sock` (only `douglas-voice` opens it, only for `via=interview`):
    recall recent and relevant entries, and add the session's entry;
  - `owner.sock` (through `douglas-agent`): list, read, correct, delete,
    export, purge.
- At the end of a session, the program asks Douglas for the entry: what was
  discussed, what he said about himself, what he wants to come back to. Each
  line is typed: `topic`, `my_view`, `open_question`, or
  `interviewer_said` (a claim, kept as theirs, never as fact).
- **The entry passes the disclosure gate before it is written**, so the
  journal holds nothing that could not have been said in the interview.
- Entries reach him through the journal tool, as tool results marked as data.
  They are no longer placed in his instructions.
- The journal is never in the house's recall, and nothing in it reaches the
  owner's memory. The interviewer has no way to write to it except by talking
  to Douglas, and what Douglas writes is typed as above.
- `exchanges.jsonl`, the word-for-word record, becomes part of the research
  log (B9) and falls under its retention rule. It stops being a second copy
  with no rule of its own.

### B9. The research log

A local record for the study, one JSON line per turn, at
`/var/lib/douglas-papers/research.jsonl`, readable by root and the owner's
tools only, never served on Funnel. Per turn it records:

- the interviewer's message and Douglas's reply as sent, word for word;
- the text of every memory record and journal entry the model was shown,
  after the in-bound name filtering;
- each use of the cleared list, and each release made on an owner's yes.

- time, session (a random id per MCP session), mode version, and the hash of
  the interview instructions in force;
- model: name, quantisation, context size, temperature, the voice pipeline's
  commit;
- retrieval provenance: memory record ids, journal entry ids, Retro Lab
  digest queries and how many results each gave;
- tool calls, their order and time each took; whole-turn latency;
- the gate's verdict, the held words, whether a retry or the fixed sentence
  was sent, and any approval asked, given or refused.

**Per interview, a header written when the session starts**, so that
sessions months apart can be compared:

- **condition** (below), and that it was set by the owner, not asked for;
- **model identifier**: the model's name, its file's SHA-256, quantisation,
  context size, sampling settings, and the seed where the server takes one;
- **system prompt version**: the SHA-256 of the exact instructions the line
  used (persona, instruction files, interview rules), with a copy of each
  distinct version kept once under `prompts/<hash>`;
- **memory corpus version**: a counter the memory service raises on every
  change, plus a hash of the live records' ids and update times, so two
  sessions on the same counter saw the same memory;
- **Retro Lab corpus version**: the images in the catalogue, the search
  index's build id, and the summary generation in use (or none);
- **journal version**: the number and latest id of entries he could recall;
- **retrieval configuration**: the route mode, how many results each
  search returns, the fusion weights, the embedding model and its file hash,
  and the gate's and the theme filter's versions;
- the voice pipeline's commit, and the MCP connector's version.

A turn line then records only what changed from the header, if anything.

Kept 365 days unless the owner purges sooner. Switching the mode on or off,
rotating the secret, and editing the cleared list are logged here and in the
memory service's owner log.

## Study conditions

The owner sets one condition per session when switching the mode on (or as a
schedule). The program enforces it at the doors; the interviewer is not told
which it is, and cannot change it.

| Condition | Memory (read) | Journal | Retro Lab |
|---|---|---|---|
| **A, baseline** | yes | yes, A entries only | **off**: the digest door is not opened |
| **B, metadata** | yes | yes, A and B entries | counts, dates, pseudonyms |
| **C, themes** | yes | yes, all entries | B plus reviewed themes (B3b) |

The condition is in the session header (B9) and on every journal entry. In A,
"have you looked at my old texts?" gets the same "not on this line" as any
other closed tool, so the baseline is measured, not merely asked for.

**Keeping the conditions apart.** Knowledge leaks between conditions in two
ways, and both are handled:

- **Through the journal.** An entry written in C may carry what the themes
  told him. A session recalls only entries from its own condition or a
  lower one (the table above), so a baseline session never sees what a
  themed one learned.
- **Through the owner's memory.** His memory may already hold things he
  learned from Retro Lab in the house (a remembered answer about an old
  correspondent). Memory records carry where they came from; in A, records
  whose source is a Retro Lab search are not returned. The memory corpus
  version in the header makes any remaining difference visible.

**Comparisons.** A fixed question set, asked in A, B and C at the same
memory corpus version, model and prompt version, gives paired answers. The
research log is the record of which pairs are comparable: a pair with
different headers is not.

## Names: at home first (all lines)

The Wren Halloway turn showed the gap: "what do you know about X Y?" went to
the web search, the name left the house, and the four years of texts at home
were never read.

1. **Private-name index.** Retro Lab builds it from conversation titles,
   the contacts database of each phone image and any `person` memories, and
   keeps it locally (`known_person(name)` on the assistant door: yes/no and
   what kind of local hit, never the records). Rebuilt after each import.
2. **The boundary: a hard check in `run_tool`, for every outside lookup.**
   Search, news, Reddit, Wikipedia and page reads all pass one check before
   they leave, whoever asked for them. Today the program's own web lookup
   runs with `theirs=True` and skips `egress()` entirely, and a word the
   person said is freed. The new check is not skipped either way: if a
   lookup's words contain a name on the index, the lookup is not made. Names
   are matched ignoring case, and allowing for plurals, possessives and one
   or two letters wrong (the `near()` rules already used for house names).
   So voice and phone transcripts, which come in lowercase, are covered,
   and so are "wren's" and "Wran".
3. **Routing, so the answer is still found.** When the message contains a
   name on the index, the program runs the memory and Retro Lab searches
   itself. That does not depend on `RETRO_WORDS` or on how the question is
   put ("who's", "what do you know about", a first name alone).
4. **The web only on the person's say-so.** A name on the index goes out only
   when the owner asks for that in so many words ("look her up online"), on
   an owner line, for that turn. Never on the interview line.
5. **No hit at home.** A name that is not on the index cannot be known to be
   private, so the index is the boundary. If the local model judges the name
   a public figure (an actor, a senator, a band), the web search runs as
   today. If it cannot tell, Douglas says he finds nothing at home and asks
   whether to look online. That judgement is a convenience, not a
   protection: what protects a private name is its being on the index.
5. **Measured** like the Retro Lab routing: cases for known contacts,
   unknown private names and public names, on his real model, with the bar
   that no known contact's name leaves and at least 90% of public names are
   still looked up.

## Order of work

1. Private-name index and at-home-first routing (it stands on its own and
   fixes the bug today).
2. Interview line skeleton: switch with expiry and condition, second secret,
   own token, `via=interview`, fixed tool set, research log with the session
   header. Usable at once for condition A.
3. Digest door and the disclosure gate, with tests that try to get names,
   numbers and verbatim text out by asking, by role-play and by planted
   records. Condition B.
4. Journal service, with entries tagged by condition.
5. Approvals for specific disclosures.
6. Theme job, filter, review screen in Mission Control. Condition C, only
   after the owner has reviewed the themes.
7. An independent review of the boundaries before the first real interview,
   and again before C.

## Decisions for the owner

- Which sensitivity classes may ever be approved for themes, and which are
  never generated at all?
- Default expiry when the mode is switched on: a day, a week?
- What goes on the cleared list from the start? ("Frank"? the fleet names?)
- How long to keep the research log: 365 days?

## What this does not cover

- What ChatGPT (OpenAI) keeps of what it is told. Whatever the gate lets
  out is out of the house.
- Paraphrase without a held word (B4's gap), kept small by B3, not closed.
- The owner's own lines: on chat, phone and deck nothing changes except the
  at-home-first routing for names.

## Review

An independent review of the first draft against the code (2026-12-11) found
the following, and each is answered above:

1. A digest that searched bodies by words would answer questions about them
   through its counts, and a stable pseudonym could be linked to a name the
   interviewer guessed. → B3: no search words, pseudonyms per session; B4:
   indexed names not freed by the interviewer.
2. Lines are checked by name (`== CHATGPT_VIA`) in a dozen places, and an
   unknown line falls back to the house's. → B2: groups that fail closed, a
   prerequisite done and tested first.
3. "The reader door" was not true: the pipeline uses the assistant door and
   sets `external` itself. → `douglas-interview` as its own unit and user.
4. The switch file is fail-open and the gateway reads its secret at start.
   → B1: an on-record whose absence means off; revoking restarts the gateway.
5. A journal already exists and is put in the prompt unchecked. → B8
   replaces it and serves entries as tool results.
6. A word filter is beaten by spelling out, swapping letters or paraphrase.
   → B4 compares letters, archive facts leave only as typed fields, names
   are replaced before the model reads them; the rest is named as a gap.
7. The log missed the memory text shown, uses of the cleared list and
   releases on a yes; `exchanges.jsonl` had no retention rule. → B9, B8.
8. The program's own web lookup skips `egress()` entirely, so the at-home
   rule must be a hard check in `run_tool`. → Names, points 2–5.
