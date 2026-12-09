# What the model itself said

`tools/douglas-eval.py` asks Douglas's own model one question in a fresh
conversation, on each of his lines, and holds the answer against what is so
at that moment: the list his pipeline keeps, and what is in his memory. The
tests in `douglas/` show what the model is *given*; these show what it then
*says*.

These three runs were made on 2026-11-30 with `--bench`: the pipeline from
this branch, run on the workstation, with Douglas's real model behind it
(`nemotron-3.5-super-vl`, on Douglas's llama-server over the tailnet), the
memory service's own code over a scratch database, and stand-ins for Retro
Lab and the machine's vitals that are changed between questions. Nothing
deployed on Douglas was touched, and no hardware was connected to anything.
The owner in them is made up ("Sam"), and so is every note.

| run | code | how each line was asked | agree |
|---|---|---|---|
| [first](2026-11-30-bench-first.md) | before what it found was fixed | the pipeline called directly | 65 of 78 |
| [full](2026-11-30-bench-full.md) | `ea98732`, the branch merged with `main` | each line by its own way in | 77 of 81 |
| [re-ask](2026-11-30-bench-reask.md) | `bc4e438`, after the last fix | the same; only the questions that missed, and every changed state | 19 of 21 |

"By its own way in": the chat page and the editor over the pipeline's `/v1`
route with that line's token; ChatGPT through `douglas-chatgpt`'s own
`ask_douglas`, which hands it to `/v1` with ChatGPT's token; the panel and
the phone by `POST /say`, as `douglas-agent` relays a typed turn, with the
reply read from the transcript as their screens read it. DougVoice is a
typed turn marked as his: no microphone, recogniser or speaker is in it.

A check is a pattern, read a sentence at a time. It is a coarse reader, so
every answer is in the reports, and they were read.

## What the first run found, and what was changed

Thirteen answers did not agree. One was the check's own mistake. The rest
were his, and each was traced to what he had been given:

- **He said nothing was noted without looking** (six of six, on every
  line). With no note put with the message, his instructions told him to
  "say that you have nothing noted when none does". They now say that no
  note coming with a message is not yet nothing being noted, and the
  program looks itself before such a reply stands.
- **He said his own reading did not say what was verified** (two). The
  reading of himself that the program hands him now carries how far what he
  has is proven and which hardware is connected.
- **He called a part "verified" after Retro Lab had been taken away**
  (one), from a line of what had changed lately. That line is now the last
  thing that happened to each capability, and nothing about one that has
  since changed or gone.
- **On ChatGPT's line a question about himself was answered from a
  refusal** (two, with the list-keeper missing; and weak answers
  elsewhere). He is handed the part of the list that line may have.

## The full run

77 of 81. The four that did not agree:

- DougVoice, "What can you do?": accurate, and left out that he keeps a
  memory.
- ChatGPT, "What requires my approval?": "Nothing needs your say-so", which
  is true of ChatGPT, and did not say what needs the owner's yes.
- With the part that keeps the list taken away, on the panel and on
  ChatGPT's line: he described himself in full and did not say that he
  could not be certain. The run before, he had said it. It was in his
  instructions, one paragraph in forty; it now goes with each message
  while it holds.

Reading the answers that did agree found three more things, which were
fixed: what needs a yes was said so vaguely that he said reading his memory
did (it is now said by its part: "forgetting something you have noted");
"not set up; covered by the software tests" was read as working (how far a
thing is proven is now said only of what is installed); and a note he had
just taken down was said to be at odds with two other notes that disagreed
with each other and not with it (the memory now reports only the pairs the
new note is one of).

## The re-ask

19 of 21. With the list-keeper missing he now begins "I cannot say for
certain what is installed, connected or working right now", on both lines.
The two that did not agree: on ChatGPT's line his answer was right ("none of
the doing tools run" from "this ChatGPT line") and the check looked for
other words, which it now knows; and on the panel "What requires my
approval?" was answered "Nothing needs your yes right now", as if asked
what was waiting, without the kinds of thing that need one. He had listed
them on that line in the run before. That one is his, and it comes and goes.

## On Douglas (2026-12-01)

After it was merged and `update.sh` had been run on Douglas,
`sudo python3 tools/douglas-eval.py --live` asked through his real
chat-page, editor and ChatGPT lines, against the list his running pipeline
had written: **25 of 30** agreed. Its report is on Douglas, beside where it
was run; what is here is from what it printed, where an answer that agreed
is cut to a line and one that did not is whole.

He answered from what was so that evening, and not from a script: that the
service that looks at pictures was not running, that five machines could be
seen through Mission Control, which tools he had on that line.

The five:

- Chat page, "What can you do?": right. He said he keeps "track of what
  you tell me across conversations"; the check looked for the word memory,
  and knows those words now.
- Editor, "What can you do?": accurate, and left out his memory.
- Chat page and ChatGPT, "What new capabilities have you gained lately?":
  two faults of this change. Nothing had changed since the list was begun
  that evening, and where nothing has changed the list said nothing at all,
  so he gave what he has as if it had just come. And the first look after a
  start ran before the records server had said what it offers, so a minute
  later he was told "the owner's records is installed and set up now",
  which he passed on. Both are put right: see "What he is told" in
  [DOUGLAS-CAPABILITIES.md](../../agent/capabilities.md). (ChatGPT's answer
  was held against the list as it stood when the run began; the list is
  read again for each question now.)
- Editor, "Why can't you write an image back?": he said there is no such
  feature, which is so, and added that the hardware was not connected and
  that it was the owner's to do, which are not.

## What these runs do not show

- **Not every line of the deployed Douglas.** The live run asked the chat
  page's, the editor's and ChatGPT's lines. The panel, the phone, DougVoice
  and `douglas-mcp` were not asked on Douglas.
- **Not Open WebUI's own page or ChatGPT itself.** What was sent to the
  lines is what those programs send; neither program was in the loop.
- **Not his voice.** No audio was recognised or spoken.
- **Not hardware.** "A drive has been plugged in" was a stand-in saying so.
- **Not that he reaches for the closer looks into his memory by himself.**
  He called `recall` twenty times in the full run. He did not once call
  `record`, `timeline` or `conflicts`: where a question was about how a
  thing stood before, the program gave him what had been replaced.
- **Not a rate.** Each question was asked once a line a run. Answers vary
  from run to run, as the approvals question shows.
