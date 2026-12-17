# 0022: What may leave the house is decided on the words, not the wording

## Decision

Every lookup that goes out of the house (`search`, `reddit`, `read_page`,
`wikipedia`, `news`, `weather`) is held to one check, `egress()` in
`douglas-voice.py`, on every line:

- **A lookup this program makes** (the web question's search, the weather,
  a pasted address read) is not held to it. The questions that choose its
  words are shown what the person said and nothing else.
- **A lookup he asks for himself** may not carry a word that came into the
  conversation from the house's own material and that the person has not
  said:
  - what he remembers, the records, a repository, Retro Lab, a camera: every
    word of it but the common words of English, single letters, numbers of
    one or two digits, and years;
  - the instruction files and earlier conversations put with a message, which
    are written for the house rather than kept by it: their names, numbers of
    three digits or more, and e-mail addresses.
- A word the person said frees it in another spelling as well ("ks6" for
  "k6", "photochromatic" for "photochromic", "visors" for "visor"). A word a
  lookup returned does not: a page can be made to say anything.
- A refusal names the word, so that he can search again without it or ask
  the person to say it. Past 60,000 held words, nothing of his own goes.
- In a question about the person's own people ("my uncle", "my sister"), the
  program does not search, and the names in it are held back.
- After the records or a private repository, a page he chooses is fetched
  only at an address the person gave; after anything else of the house's, at
  one the person gave or a lookup outside returned. After a camera look, no
  search or fetch of his own at all (a picture's words are anybody's).
- A conversation kept before this check, with a memory or the records in it,
  keeps the old rule: no searches of his own.

Every decision about a lookup outside is written to the journal as one line
of JSON (`search {...}`): wanted, not wanted, refused and by which rule, not
run, a time allowance spent, and what came of one that ran (results, how many,
the endpoint, how long, the error). What was asked is a hash keyed per run and
a length, never the words.

A turn's time is three allowances, kept apart: the lookups' own time
(`DOUGLAS_TOOL_BUDGET_S`, 30 s), the model's (`DOUGLAS_INFERENCE_BUDGET_S`,
240 s) and the whole turn's (`DOUGLAS_REQUEST_BUDGET_S`, 300 s). Past any of
them no new round of lookups begins.

## Why

Of fifteen web searches made from 2026-11-20 to 2026-12-08, every one
worked. The failures were searches never made, stopped by three rules:

- owner chat let a lookup go only if every one of its words was, letter for
  letter, in the owner's last message, so a research request in the owner's
  words was refused three times ("photochromatic" asked, "photochromic"
  searched for);
- after any memory was recalled, or the records read, no search of his own
  went, and memory is consulted on nearly every turn;
- the lookups' twenty seconds counted from the turn's start, and on a long
  conversation the model read its prompt for 70 to 87 s first.

Owner chat silenced the journal, so none of it showed. Each rule guarded
something real: what the house knows must not be sent to a service outside,
whether by a careless query or because a page told him to. The check keeps
that guard and puts it on what would actually leave.

## What it costs

- A search of his own is refused for a word that only the house's material
  used, even an innocent one ("helmet", when a memory said it and the person
  did not). He is told which word and can search without it.
- The check is on words. A private fact restated entirely in common words,
  or a one- or two-digit number, can still go. The old rules refused every
  search of his own instead; this is the price of letting memory and
  research work in one turn.
- On owner chat, a fact in the notes files or an earlier conversation written
  all in small letters can now go in a search of his own; the old
  letter-for-letter rule stopped it there. And his own past replies make the
  product and shop names in them held words the next day ("Pinlock"), until
  the person says them again.
- Three independent reviews shaped it: the first found the name-shaped version
  leaked a memory's subject, JSON values and anything in small letters; the
  second found that holding every word of the notes refused the very visor
  search it was meant to fix; the third found nothing serious, and the one
  spelling allowance it questioned ("pastel" freeing "Patel") was narrowed to
  model numbers, plurals and long words. `douglas/test_search_baseline.py` holds the
  failed conversations of 2026-12-06 and 07 and each case the reviews named.

Replaces the "exfiltration guard" described in
[acquisitions](../../acquisitions/README.md) before December 2026.
