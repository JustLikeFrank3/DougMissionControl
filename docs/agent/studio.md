# The card studio

**Status:** Deployed: `douglas-studio` has run on Douglas since 21 December 2026, with the workstation's worker painting for it under Linux. The Windows side is built and has not been run. See the [status legend](../README.md#status-legend).

Douglas makes a greeting card from a photograph: the people and animals in
it stay exactly as they are, a scene of his own is painted around them, and
the words are set as type. He is the creative director. The program keeps
the facts.

This is the contract: what each part may do, what a card's states mean, and
what is checked. The recipe's measurements and how it was arrived at are in
[the phase 0 note](../roadmap/cheese-whiz-phase-0.md).

## Why it is not an edit

Asked for a card with the household on it, an editing model redraws the
photograph: faces drift, an animal goes missing, a third person appears,
and the lettering spells nothing. So the studio never asks a model to draw
anybody. It cuts the cast out of the photograph, has a model paint only
what is outside their outline, and then puts their own pixels back over
whatever the model made of them. The inscription is typeset by the program
from the text given, so it is spelled as it was typed.

## The parts

| Part | Where | What it does |
|---|---|---|
| `studio` tool, in `douglas-voice.py` | Douglas, in both pipelines | His hand on the studio: the steps below, and the watcher that brings a finished round to the person's screens |
| `douglas-studio` (`douglas-studio.py`, `douglas_card.py`) | Douglas, its own user, no network | Projects, the cast, candidates and their states, finishing, lettering, export, checks, provenance |
| `douglas-compute` | Douglas | The one way to the workstation's card, as for every other piece of work |
| `fill` (`gpu/engines/image.py`) | The workstation's card | FLUX.1 Fill paints where a mask is white |
| `outline`, `count` (`gpu/engines/outline.py`) | The workstation's processor | Who is in a photograph, an outline each; and who a detector finds in a finished card |

Rendering is behind `douglas-compute` kinds, so another provider is another
engine that answers `fill`, and nothing above it changes. No picture leaves
the house: the studio has no network, and the worker is reached over the
tailnet only.

## A card's states

A card is in exactly one, kept by `douglas-studio`, and Douglas is told
which in the tool's answer:

- **proposed**: words of his, in the conversation. The studio knows nothing of it.
- **submitted**: the studio has it and it is not made. Nothing is known of how it looks.
- **made**: its files exist, with the checks it passed. It is on the person's screens only once the program has put it there.
- **failed**, **cancelled**: it does not exist, and why, in the program's words.

He is never handed a picture he has not been shown, and the tool's answers
say so in as many words. A reply that promises a picture when nothing was
submitted is caught by the same check that catches it for drawings.

## The steps

Each is one call of `studio` with `do`:

1. `start` takes the photograph that came with the message. The outliner
   finds the people, dogs and cats, and a copy of the photograph with each
   outlined in colour goes under his reply.
2. `cast`: the person says that is everyone (how many people, dogs, cats).
   **No card can be made before this.** A count that differs has the
   photograph outlined again for that many.
3. `make`: one to three cards, each a scene of his. Each is submitted and
   painted in turn, about two minutes a card (and as long again for each
   time one is painted again, see below). The round arrives by itself as
   one picture, the cards side by side with a letter under each.
4. `revise`: only what is given changes. A change to the lettering, snow,
   flare or layout reuses the plate already painted (seconds); another
   scene, shape or `new_look` paints a new one. A revision is a new
   candidate that names its parent.
5. `status`, `show`, `cancel`.
6. `final`: the person has chosen. The print files are set apart.

Where a photograph comes with a message that asks for a card in so many
words and he does not call the studio, the program starts the project
itself; and `edit` refuses such a request and points at the studio.

## What is checked, and what a check is worth

| Check | By | Means |
|---|---|---|
| lock | arithmetic | Every pixel of the cast, a little way inside their outline, is the photograph's own. 0 difference or a fault |
| count | a detector (Mask R-CNN) | Each of the cast is found where they stand, and nobody else anywhere. It takes a fluffy cat for a dog, which is allowed for where the cat stands; a figure painted into the scene is an extra, and has the plate painted again (below) |
| lettering | comparison | The text set is the text asked for (typewriter quotes become printer's) |
| export | measurement | 1500 x 2100 px trimmed, 1575 x 2175 with bleed, 300 dots to the inch |
| unasked lettering | his eyes, one word | Whether the model painted writing of its own into the plate. A yes has the plate painted again from the next seed, three paintings of a candidate at most |

The first, third and fourth are facts. The second and fifth are a model's
opinion: they are recorded as that, said to the person as that ("his eyes
think"), and never stop a card from being made. A count that could not be
run is said to be not run, not passed. The person looking at the proof is
the acceptance.

## Nobody else on a card

A card shows who is in the photograph and nobody else. Two things hold
that, and neither is his to remember.

**At the door.** The image model paints whoever a scene names. So the parts
of a scene that name other people (a crowd, onlookers, shoppers, figures)
are taken out before the model is given it: a sentence that begins with
them goes whole, otherwise the part that names them and what is said of
them straight after it; a place called bustling keeps the place. Nothing is
written in their stead. The brief keeps both (`scene_asked`, `scene`) and
what went (`left_out`), the tool tells him which parts those were, and a
scene that is only other people is refused. The list is plain nouns for
people: a character a scene is about (a snowman, Father Christmas) is not
on it, and is the count's to find.

**After the count.** A painting the count finds somebody else in is painted
again by the studio itself: from the next seed, with one sentence added to
the scene saying that nobody else is there.

- Where those found are a small part of the painting (their places, each
  taken a little larger, no more than about an eighth of it), only those
  places are painted over, on the painting with the fewest of them so far.
  The rest of that painting stays as it is.
- Where they are more of it than that, all of it is painted again.

Three paintings of a candidate at most, counting any his eyes asked for;
the card is made of the painting with the fewest others in it, and
`provenance.json` has every painting with its seed, how many were found in
it, why it was painted, what it was painted over, and which was kept.
While that goes on the candidate is still submitted (`painting again`).

- A plate kept from the candidate a revision came from is never painted
  again: the person has seen it.
- If the graphics card is not to be had for the second painting, it is not
  waited for: the first painting stands, and the card's notes say so.
- A card that passes after a second painting has passed: that it was
  painted twice is told to him as a fact (`repainted`), not as a note
  against the card.
- A card the detector still finds somebody in after three is made all the
  same, with that said. The detector can be wrong both ways: a far-off
  silhouette counts with it, and a figure it does not know does not.

Measured on the workstation, 2026-12-21, one painting each, so a direction
and not a rate:

- A premiere scene that asked for "a crowd of onlookers and paparazzi" (8
  found) passed with that part left out.
- A city avenue that asked for "crowds bundled in scarves" (10 found) still
  had 14 small pedestrians with the part left out, and none with the
  sentence added.
- One stray figure in an avenue painted without the crowd: gone after one
  more painting, and the card passed (through the installed studio).
- A Christmas market square is a place the model will not paint empty.
  Whole paintings had 13, 10 and 17 small figures, sentence or no. In a
  painting where they stood few and apart, painting over the 10 found
  (3.4% of the plate) left 3 and the picture otherwise as it was; in one
  where they stood in groups, painting over 14 (6.3%) left 14, then 13:
  what stands beside a place painted over is what the model goes on from.

So: a stray figure is dealt with; a scene that is a gathering place by its
nature is not, in three paintings. That card is made, says who was found,
and another scene is the answer.

## What is kept

`/var/lib/douglas-studio/p/<project>/`: the photograph as it came and its
sha256, each outline, and for every candidate the plate, the proof, the
print files and `provenance.json`: the recipe's version, the brief as
asked and as used, the seed, the model, steps and guidance, where the cast
was placed, every painting attempted, and each check's result. A made card
that is shown goes to the gallery with the same record, and a revision's
record names the picture it came from.

The journal has ids, letters, sizes and timings. Never a scene, a title or
an inscription.

## Doors

- `assistant.sock` (the house line): its own projects. No print files, no
  deleting.
- `owner.sock` (the owner's conversation): every project, the print files
  (`export`), deleting a project (`forget`, with a yes), and outlines made
  by hand in place of the outliner's (`adopt`).

A guest's conversation, or one the owner asked not to be kept, starts no
project: a project keeps the photograph.

## The workstation's card

`fill`, `outline` and `count` are interactive work: taken at once or
refused, never started and then stopped for a conversation. While a game
has the card, or the machine is in its other system without the worker, a
card waits (ten minutes by default) and then fails with that reason. There
is no fallback to Douglas's own chip: the fill model does not fit it.

The image server holds about 13 GB of the workstation's own memory beside
the card's 15 GB, and the outliner 2 GB. The worker never has both loaded:
the one with no job is ended before the other starts
(`GPU_ENGINE_<NAME>_APART`), and neither is started where the machine has
not the memory for it (`GPU_ENGINE_<NAME>_NEEDS_RAM_MIB`). That costs about
fifteen seconds a card in reloading, and is why a card takes two minutes.

## Installing, and switching off

- Workstation, Linux: `sudo STUDIO_FROM=... STUDIO_DETECTOR=... ./gpu/studio-setup.sh`; `off` puts the worker back.
- Workstation, Windows: `gpu/setup-windows.ps1 -ImageModels <models> -Studio <folder>`. The model that fills is one of the picture models (`diffusion_models` under `-ImageModels`). The outliner's Python is made from the folder `-Studio` names and from nowhere else: `gpu/studio-stage-windows.sh FROM TO` makes that folder under Linux (the packages as built for Windows, a list of each file's SHA-256 that the installer holds them to, SAM 2, the two weight files). Written and read through, never yet run under Windows: there is no PowerShell on the Linux side to try it with.
- Douglas: `sudo ./douglas/studio-setup.sh`; `off` takes the tool away and keeps the projects. It installs the service and its doors, not the pipeline: `douglas-voice.py` and `douglas-switch.py` come with `douglas/update.sh`. Where it has to install numpy or the fonts it keeps the package manager from restarting his services by itself.
- The tool can be switched off by itself from Mission Control, as `studio`.

## Tests

`douglas/test_douglas_studio.py` (the service: states, checks, doors,
restart, the journal), `douglas/test_studio_tool.py` (the tool and the
watcher), `gpu/test_image_engine.py` (fill), `gpu/test_outline_engine.py`,
`gpu/test_douglas_gpu.py` (one heavy engine at a time, room in memory),
`tests/test_gpu_setup.sh` (both systems' installers write the same lines,
and the Windows one fetches nothing for the studio).
The first two need numpy and Pillow and say SKIP without them.

## Not here

Video, animation, layers, training a model on anybody, an outside
rendering provider, sending anything to a printer.
