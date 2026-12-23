# Operation Cheese Whiz, phase 0: the Creative Studio

**Status:** Proposal, 2026-12-20. Discovery only: nothing on any machine was
installed, changed or restarted to write this, and nothing is built. See the
[status legend](../README.md#status-legend).

The first job is one card: the family photograph, turned into a 1980s holiday
blockbuster, with four subjects who are still themselves, lettering that says
what it was meant to say, and a 5 × 7 in export at 300 DPI. The person who
asked for it approves it. Christmas Day is five days off.

Two things about how this was written:

- **The photograph and last night's results were not looked at by the session
  that wrote this.** Opening them here would send them to Anthropic, and
  the brief says no family photograph leaves the house without a yes. What is
  said below about those pictures comes from the gallery's records and from
  Douglas's own model, asked on Douglas.
- **No copy of the photograph is kept anywhere on the fleet** (see 1.3). It
  has to be supplied again before anything can be made.

## The short of it

1. The gap is the shape of the pipeline, not the wording of the prompt and
   not the size of the model. One whole-picture edit is being asked to restyle
   a room, keep four identities, and letter a card, at 1024 × 560 in 8 steps,
   with nothing checking the result.
2. **Recommended: the four are kept from the photograph, not redrawn.** The
   image model paints the world around them. Their faces, the dog and the cat
   are the photograph's own pixels in the finished card, so identity, markings
   and the count of subjects hold by construction rather than by luck. A
   program sets the lettering.
3. That runs on what is already installed: the same image server, on the same
   card, through the same job ledger. One new model file (FLUX.1 Fill, 12.7 GB)
   and one small segmenter. No new runtime.
4. Around it, a small service of its own, `douglas-studio`: projects,
   reference photographs, recipes, jobs, checks, export. Douglas directs it
   through one tool and is told by the program, not by himself, whether a
   picture was proposed, submitted or made.
5. Rendering backends sit behind one interface. An outside one is not
   installed, and could only ever be reached on a yes to that photograph.

## 1. Current state

### 1.1 What makes his pictures today

| Part | What it is | Where |
|---|---|---|
| `draw` | FLUX.1 Krea [dev] Q8, 20 steps, on the card (34 s); FLUX.1 schnell on Douglas when the card is not to be had (25 s) | `douglas-voice.py` `draw()`, `gpu/engines/image.py` |
| `edit` | FLUX.1 Kontext [dev] Q8, **8 steps**, the picture **reduced to 1024 px** on its long side; card 24 to 34 s, Douglas about 72 s | `edit()`, `IMAGE_EDIT_STEPS`, `IMAGE_EDIT_SIDE` |
| Image server | stable-diffusion.cpp `sd-server`, commit 0d71f96, CUDA on the workstation and Vulkan on Douglas, one model held at a time | `douglas-draw`, the worker's own child |
| Jobs | `douglas-compute`: ids, priority, cancel, progress, fallback; the card gives way to a game within seconds | [the GPU as a fleet resource](../inference/workstation-gpu.md) |
| Keeping | `douglas-gallery`: content-addressed, what was asked and what was given to the model, engine, times | [ADR 0024](../architecture/decisions/0024-photolab-gallery.md) |
| Honesty | `PICTURE_PROMISE`: a reply that promises a picture no tool was called for is caught and redone | `douglas-voice.py` |

Both pipelines draw this way: the house line (`douglas-voice`) and the owner's
conversation (`douglas-agent`, its own copy).

### 1.2 What happened on 19 December

Four attempts at the card, all in the owner's conversation, all one Kontext
edit each, all 1024 × 560, 8 steps, on the card, 18 to 30 s. From the gallery's
rows, and from Douglas's own model asked to count what is in each (about 10 s a
picture, on Douglas):

| | What the image model was given | What his own eyes count in the result |
|---|---|---|
| 1 | Keep everything as it is, add the year | 2 people, 1 dog, 1 cat, "2026", legible |
| 2 | Victorian royal portrait, crowns and robes, two lines of lettering | **4 people, 0 dogs, 4 cats**; the lettering garbled ("Holiday Porveit") and dated 2025 |
| 3 | The same portrait, told twice to keep everyone, no lettering | 2 people (read as two men), **0 dogs**, 1 cat |
| 4 | 1980s blockbuster card | 2 people; the animals read as two dogs and no cat; lettering nobody asked for |

These counts are a model's, not a person's, and row 4's animals may be his
eyes mistaking the cat. They do agree with what the owner said of rows 2 and 3
at the time. Row 1 is the useful one: asked for little, Kontext kept everyone.

### 1.3 Why

In order of how much each costs:

1. **One pass is asked for everything.** Kontext keeps a subject when the
   change is small and local. Told to turn the whole room into something
   else, it draws every pixel again, faces included, from an instruction.
2. **The subjects are too small to survive it.** The photograph is cut to
   1024 px before the model sees it, though the phone sends 3072. In a wide
   frame of two people standing, a face is on the order of 60 px (an estimate:
   it was not measured), which is under ten cells of the model's working grid.
   There is not enough of a face there to keep.
3. **Eight steps.** Chosen in November for Douglas's own chip, where a step
   took 13 s. The card does twenty in about a minute.
4. **There is no reference.** The photograph is held in the process's memory
   as "the last picture" (`SEEN`, one for the whole process, not one a
   conversation), is replaced by whatever he makes next, and is gone at a
   restart. A revision edits whichever picture was last: the photograph only
   if it was sent again. Nothing durable exists to compare a result against.
5. **No seed, no lineage.** No engine is given a seed (ADR 0024 says so), and
   all four rows have no parent. A good result could not be made again, and a
   second try is a different picture.
6. **The image model is asked to letter.** Two attempts carried lettering
   longer than a year: one garbled, one invented.
7. **Nothing looks before it is shown.** He is told "you have not seen it"
   and the picture goes to the screen. His eyes can count subjects in ten
   seconds and are not asked to.
8. **One picture a turn, one at a time.** There is no way to make three
   candidates and choose.

None of this is fixed by a bigger model alone. A better editor would raise
the odds on item 1 and leave 4 to 8 as they are.

### 1.4 What is already right, and is reused

- The job ledger: idempotent ids, interactive and background ranks, cancel,
  progress, a private flag, rows on Mission Control, notices through the watch.
- The card's manners: gives way to a named game in 4 s, never ends anyone
  else's program, falls back to Douglas.
- The image server as installed. Read from its source at the installed
  commit: a request's own settings carry `seed`, `strength`, steps, tiling,
  an `init_image` and a `mask_image`; `/v1/images/edits` takes several
  `image[]` as references (they are not the picture to be filled in, so a
  fill goes by the request's own settings or the server's native route);
  recipes for FLUX.1 Fill and FLUX.2 dev are in it.
- The gallery: its schema already has `seed`, `parent`, `steps`, `guidance`
  and collections, unused so far.
- Read-back-and-yes, `douglas-switch`, the egress check of
  [ADR 0022](../architecture/decisions/0022-what-may-leave-is-the-words.md).
- His eyes (Nemotron VL, with the zoom), and the one-word-question technique.
- The "later" line that puts a finished edit on the screens by itself.

## 2. Recommended architecture

### 2.1 Who does what

```mermaid
flowchart LR
    P["Person: a photograph and an ask"] --> D["Douglas: concept, brief, review, the words"]
    D -- "studio tool" --> S["douglas-studio: projects, references, recipes, jobs, checks, export"]
    S -- "draw / edit / fill, seeded" --> C["douglas-compute (ledger)"]
    C --> W["workstation card: image engine"]
    C --> L["douglas-draw: when the card is away"]
    S -- "hand in, with lineage" --> G[("douglas-gallery")]
    S --> M["Mission Control: jobs, candidates, approve, cancel"]
    S -. "only on a yes to that photograph; not installed" .-> X["outside provider unit"]
```

- **Douglas owns the idea.** He writes a brief: the concept, the scene to be
  painted, the effects, the layout, the inscription. He looks at what comes
  back and asks for corrections. He words everything said to the person.
- **The studio owns the facts.** Which photograph is the reference, who is in
  it, what was submitted, what exists, what passed which check. It is a
  program: it cannot be talked into a state.
- **A provider only renders.** It is handed pixels, a mask, words and a seed,
  and hands back pixels. It has no say in what the card is.

### 2.2 The recipe (`card.v1`)

| Step | What happens | Done by |
|---|---|---|
| 0 Intake | The photograph is kept whole, at full size, under its sha256. The subjects in it are found and outlined. The person confirms the cast once: "two people, one dog, one cat: is that everyone?" | studio, segmenter, a human |
| 1 Brief | Concept, scene, effects, layout, inscription, as fields, not one paragraph | Douglas |
| 2 Plate | A canvas at the card's shape. The four are placed in it at their own resolution. The image model paints everything outside their outline, seeded | FLUX.1 Fill, card |
| 3 Light | One pass over the whole for light and atmosphere. Then the faces and the two animals are put back from the photograph through soft-edged masks: the **identity lock** | FLUX.1 Kontext, card; studio |
| 4 Effects | Lens flare, snowfall, tinsel, grain, as layers made by program and seeded | studio (Pillow) |
| 5 Checks | See section 8 | studio, his eyes |
| 6 Lettering | The inscription and the year are strings, set in a bundled font by layout rules. What is printed is what was typed | studio (Pillow) |
| 7 Export | 1500 × 2100 px (5 × 7 in at 300 DPI), and 1575 × 2175 with an eighth-inch bleed; PNG and PDF, sRGB; a small proof for the screens | studio |

What the lock buys: the diffusion model may relight pajamas, throw tinsel
about and build a fireplace the size of a castle, and it never owns a face or
a coat. Row 1 of the table in 1.2 already shows Kontext leaving the four alone
when asked for little; the lock makes that a guarantee instead of a habit.

What it costs: **every candidate has the pose of the photograph.** Candidates
differ in scene, framing, layout, effects and lettering, not in what the four
are doing. New poses or costumes are generative work, and belong to another
provider (2.5, option E).

### 2.3 Providers

One interface, probed as [ADR 0005](../architecture/decisions/0005-capabilities-are-probed.md)
has it: each provider says which of `draw`, `edit`, `fill`, `segment`,
`upscale` it can do now, where it runs (`card`, `douglas`, `outside`), and
why not when it cannot. The studio chooses; the model never names one.

- `card` and `douglas`: the two that exist, through `douglas-compute`.
- `outside`: a unit of its own, the only thing with a route out, not
  installed. The studio's own unit has no network at all. A photograph goes
  to it only on a read-back-and-yes that names that photograph and that
  provider, on the owner's screens, behind a switch that is off.

### 2.4 Proposed, submitted, made

Three words he must not blur, kept by the program:

| State | What exists | What he may say |
|---|---|---|
| proposed | a brief | what he would make |
| submitted | a job id in the ledger | that it is being made, and nothing of how it looks |
| made | a picture, by its sha256, in the gallery | that it is ready; the program puts it on the screen |

Also `failed` and `cancelled`, each with the program's own reason. A render
never holds a turn: the tool answers at once with the job, the picture arrives
as its own line, and the watch raises a notice for a failure. His own
corrective rounds are bounded (two a candidate); after that the candidate goes
to the person with what he is unsure of said plainly.

### 2.5 Alternatives

| | Likeness | Fits the machines | Stands with the house rules | Verdict |
|---|---|---|---|---|
| **A. Kept from the photograph** (above) | By construction | Yes, as installed plus one file | Yes | **Recommended** |
| B. A stronger local editor: FLUX.2 dev, several references | Better odds than Kontext, still odds, for four subjects at once | Not well: see section 3 | Yes (Mistral encoder) | Try after Christmas |
| C. Identity adapters: PuLID, InstantID, IP-Adapter, PhotoMaker | Faces only; nothing for a dog or a cat | Yes | No: each is of Chinese origin or leans on a face model that is | Out |
| D. A small trained model for each subject | Good, after hours of training each | Tight on 16 GB | Yes | Deferred by the brief |
| E. An outside provider | Probably the best redrawn likeness available | Nothing to run | Only with a yes: the photograph leaves the house | Kept as the provider slot, and the fallback if A looks pasted on |
| F. Move to ComfyUI or diffusers | Whatever its nodes give | A second runtime on the card to guard | Most of what it adds is C | Not now |

### 2.6 Models looked at

As found on 2026-12-20. "Second-hand" is a fact read from a page and not
checked on these machines.

| Model | From | Text encoder | For this |
|---|---|---|---|
| FLUX.1 Kontext [dev] | Black Forest Labs, Germany | T5-XXL, CLIP-L | Installed. The light pass. Keeps subjects when asked for little |
| FLUX.1 Krea [dev] | Black Forest Labs and Krea | the same | Installed. Draws from words; no reference |
| **FLUX.1 Fill [dev]** | Black Forest Labs | the same parts already on disk | **To add.** Paints inside a mask and leaves the rest alone. Q8, 12.73 GB |
| FLUX.2 [dev] | Black Forest Labs | Mistral Small 3.2 24B, France | The one strong open editor that passes the rule; up to six references. Too big for now (section 3) |
| FLUX.2 klein, FLUX.3 Klein, Ideogram 4, Fibo 2.0, Krea 2 | various | Qwen3 or Qwen3-VL | Out by the rule: nearly every open editor of 2026 leans on a Qwen encoder |
| Fibo-Edit | Bria, Israel | SmolLM3 | Out: Alibaba's VAE (second-hand) |
| Qwen-Image-Edit, Z-Image, HiDream, OmniGen | China | | Out |
| Lens | Microsoft | GPT-OSS 20B | Draws from words only; not tried |

For outlining and checking, none of them a drawing model: torchvision's Mask
R-CNN (Meta, BSD) to find and count people, dogs and cats; SAM 2.1 (Meta,
Apache 2.0, 0.9 GB, not gated) to outline from its boxes; IS-Net (University
of Alberta, Apache 2.0) if fur edges need it; dlib's face model (United
States, public domain) and DINOv2 (Meta, Apache 2.0) for the likeness
measures of section 8. Left out by the rule: InsightFace, BiRefNet and what is
built on it, Real-ESRGAN, GFPGAN, CodeFormer. No enlarger is needed: the plate
is made near print size and resampled.

## 3. Hardware and resources

Read on 2026-12-20.

| | Workstation | Douglas |
|---|---|---|
| Graphics | RTX 5060 Ti, 16,311 MiB, driver 595.112; 14.6 GB free with the desktop up | Radeon 8060S, shared memory: 90.8 of 118 GB in use |
| Memory | 29 GB, 14 available | 124 GB, 27 available with his model loaded |
| Disk | 1.1 TB free | 252 GB free (86% used); the backup drive has 1.7 TB |
| Image models | Krea, Kontext, schnell (Q8), encoders, VAE: 41 GB | Kontext, schnell, the same parts: 30 GB |
| Worker | `douglas-gpu` running since 17 December, pictures only | `douglas-draw`, `douglas-compute`, `douglas-gallery` running |

- **What a candidate costs** (an estimate from the measured 34 s for twenty
  steps at one megapixel; to be measured in the spike): the plate about 60 to
  90 s at 1.5 megapixels, the light pass about 60 s, everything else seconds
  of CPU. Three candidates: six to eight minutes of the card.
- **Memory on the card is the tight part.** The models peak at 15.3 of 16 GB
  at one megapixel. At 1.5 the decoder has to work in tiles; that is a setting
  the server has, untried here.
- **FLUX.2 dev does not fit comfortably anywhere.** It is the best open
  editor that passes the house rule, and its own text encoder is a 24B
  language model. At a middling cut (Q4) the model is 19.3 GB and its encoder
  14.3 GB: 34 GB to hold, on a workstation with 30 GB of memory and a 16 GB
  card, so it would run only cut down further and swapped in and out. On
  Douglas it would want memory his own model is using. Sizes are from the
  files' listings; whether it runs here, and how fast, is untried. Not for
  this week.
- **Arbitration is the existing kind.** A picture is asked for; if a game has
  the card it is made on Douglas, slower. Nothing is ever ended to make room.
  `GPU_ENGINE_IMAGE_NEEDS_MIB` is still unmeasured.
- **Under Windows the card does not draw** (the Windows worker was staged and
  never run), so a render there falls to Douglas: several minutes a pass. For
  the Christmas run the workstation should be in Linux.
- Noticed in passing: the worker's unit shows its `nvidia-modprobe` pre-step
  failing to start (status 203) while the worker itself runs. Not looked into.

## 4. Proposed decision records and architecture changes

| | Decision |
|---|---|
| 0025 | The studio is a service of its own: projects, references and recipes, two doors, no network |
| 0026 | Subjects are kept from the photograph and locked, not redrawn |
| 0027 | Lettering is set by a program; the image model is told to write nothing |
| 0028 | Rendering is behind one interface; a photograph leaves the house only on a yes to that photograph |
| 0029 | Proposed, submitted, made: the program keeps the state and he words it |
| 0030 | A render can be made again: seed, model files by hash, recipe version, reference, parent |

0030 changes one line of ADR 0024 ("Not a seed"): a seed is now chosen, by
the studio, and recorded.

Architecture document: `douglas-studio` in the topology and the boundary
table (its doors and who opens them); no new port. `workstation-gpu.md`: the
`fill` kind, and seed, steps and size as job parameters the worker bounds.
`capabilities.md`: the `studio` tool. `security/README.md`: the outside
provider as a threat, and how it is shut. `evaluation/`: the suite of
section 8. Each page marked with how far it is proven
([ADR 0009](../architecture/decisions/0009-what-is-proven.md)).

## 5. Phases

Effort is building time for an agent session with the owner at hand, and is an
estimate. The owner's own time is mostly answering and looking.

| | What | Effort | Changes a machine |
|---|---|---|---|
| 1 | **Spike, by hand, on the workstation.** The recipe as a script, on the real photograph: outline, plate, light, lock, lettering, export. Three candidates. A go or no-go on the look before anything is built around it | 3 to 4 h | Workstation: two downloads, a folder |
| 2 | Engine: a `fill` kind; seed, steps and size per job; the same on Douglas's fallback | 2 to 3 h | Worker and pipeline |
| 3 | `douglas-studio`: store, recipe runner, jobs as rows, lettering, export, provenance into the gallery; tests | 5 to 7 h | Douglas: a new unit and user |
| 4 | Douglas's `studio` tool, the three states, his review loop, the delivery line | 3 to 4 h | Both pipelines |
| 5 | Mission Control: candidates, job state, cancel, approve | 2 to 3 h | node1's deck |
| 6 | The evaluation suite, with last night's pipeline as its baseline | 2 to 3 h | None |
| 7 | After Christmas: the outside-provider unit, a FLUX.2 dev trial, pictures under Windows, the records above written out | open | |

About three days of building for 1 to 6. It does not all fit before the 25th
with room for her revisions, which is what section 6 is for.

## 6. The Christmas path

| When | What | Needs |
|---|---|---|
| Sun 20, evening | Decisions of section 7. The photograph, at full size, in a folder on the workstation. Downloads | The owner |
| Mon 21 | Phase 1. Three candidates by hand, from Douglas's own brief. First look | The owner and the commissioner, to look |
| Mon 21 to Tue 22 | Phases 2 and 4, thin: Douglas submits a render through the ledger and is told its state. Phase 3 as a library with the recipe in it; the service around it only if the day allows | |
| Tue 22 | Her revisions, in conversation. A final. Export | The commissioner |
| Wed 23 | Printed. Thursday is the spare day | The owner |

**The smallest thing that satisfies the request** is phase 1 with Douglas's
brief and a human running the script. If everything after it slips, there is
still a card, made of the right four, with the right words on it, at print
size. Everything after phase 1 is what makes it his rather than a script's.

The home printer is a black-and-white laser. A colour card means a print
shop, and sending the finished card to one is the owner's own act.

## 7. Risks, dependencies, and what needs a yes

### Needs the owner's yes

1. **May this session look at the photograph and the results?** That sends
   them to Anthropic. Without it the work is done blind: Douglas's eyes and
   the checks say what they can, and people judge the look.
2. **The photograph, supplied again**, at full size.
3. **Downloads to the workstation**, into a bench folder, nothing installed
   system-wide:
   - `flux1-fill-dev-Q8_0.gguf`, 12.73 GB, from `YarvixPA/FLUX.1-Fill-dev-GGUF`
     on Hugging Face (sha256 `345ffd7a…7952d`, checked after fetching). The
     FLUX.1 [dev] non-commercial licence, as Kontext and Krea have; a card
     for the family is within it.
   - `sam2.1_hiera_large.pt`, 0.90 GB, from `facebook/sam2.1-hiera-large`
     (Apache 2.0), and PyTorch with torchvision in a virtual environment of
     its own (about 3 to 5 GB).
4. **A new unit and user on Douglas** (`douglas-studio`), when phase 3 comes.
5. **Whether an outside provider may ever be the fallback**, for which
   photograph, and which one. The default is no. As their terms read on
   2026-12-20 (second-hand): OpenAI's image API does not train on what it is
   sent and offers zero retention; Google's paid tier does not train on it
   and logs it for a while; Black Forest Labs' standard terms let it train on
   what it is sent unless asked not to.
6. **Whose project it is.** The commissioner's line into Douglas, and whether
   a card made from a family photograph is household artwork or the owner's.
7. **Print:** where, and the shop's own size and bleed.

### Risks

| Risk | What is done about it |
|---|---|
| The four look pasted on | The plate is painted around them in their own surroundings; a light pass; effects over the seams; the concept is not subtle. Judged in phase 1, before anything is built |
| Hair and fur edges | A generous outline, and the painter blends up to it. The cat is the hard case |
| One pose for every candidate | Said in 2.2. Three candidates differ in everything else |
| The card is in a game, or in Windows | Falls back to Douglas, minutes a pass. Linux for the run |
| 16 GB at print-sized plates | Tiled decoding; or a plate at one megapixel, enlarged |
| His eyes are wrong | They advise. A detector counts. A person approves |
| Douglas's live pipeline is not `main` | A patch laid on the live file with a backup, as on 17 December, until the merge is decided |
| Five days | Section 6: the card does not wait for the service |

Not touched by any of this: the kernel patch (nothing here goes near the
Silent Partner) and the vacuum (no change to its services, tools or pull
request).

## 8. The evaluation suite

Small, run by one command, with its results kept by date. The family
photograph is never a fixture in this repository: the tests here use stand-in
pictures, and the real case lives on Douglas and is run there.

| What | How | Kind |
|---|---|---|
| Human identity | Each face in the result against the same face in the reference, by a face-embedding distance; under the lock this is a check that the lock held | automated, advisory |
| Animal identity | The dog's and the cat's region against the reference, by an image-embedding distance | automated, advisory |
| Subject count | A detector's count of people, dogs and cats against the confirmed cast | automated, **blocks** |
| Reference adherence | Locked regions compared pixel for pixel with the reference | automated, blocks |
| Prompt adherence | His eyes, asked one-word questions built from the brief ("is there a fireplace?") | model-judged, advisory |
| Lettering | The strings set equal the strings asked; the export read back by OCR | automated, blocks |
| Revision consistency | The same reference hash, the same cast, the lock intact, a parent on every revision | automated, blocks |
| Latency and load | Seconds a step, peak card memory, which machine, from the ledger | recorded |
| Failure handling | Card away, card taken mid-render, job cancelled, server gone: each ends in a state and a reason, never a picture that does not exist | automated, with a scripted card |
| No egress | The studio's unit has no route out; a render makes no connection; the outside provider is absent | automated, blocks |
| The look | Is it a good card | **the commissioner** |

Last night's four results are the baseline the first run is compared with.

The likeness measures were made for photographs. On a painted or stylised
face they miss faces and misjudge them, so their thresholds are set on this
project's own results, they compare crops and never whole pictures, and they
advise. Under the lock they are mostly a check that the lock held; they earn
their place when a provider that redraws is tried.

## 9. What the spike showed (2026-12-20)

Phase 1 was run the same evening, by hand, on the workstation, on the real
photograph (the owner sent it in the conversation, 1536 × 1320). Nothing was
installed outside one bench folder, and no service was touched. Proven on real
hardware for the recipe; nothing here is Douglas's doing yet.

| | Measured |
|---|---|
| Finding and outlining the four | 2.7 s and 4.6 s, on the processor. The detector's boxes missed the cat's tail and the dog's hind legs; six points a person gave put them right. The "is that everyone?" step is needed, not a courtesy |
| A plate, FLUX.1 Fill Q8, 1008 × 1392, 28 steps | 69 to 72 s on the card, 11.4 to 11.8 GB of its 16. No tiling needed |
| Lock, effects, lettering, export, checks | 13 s, on the processor |
| Three candidates, start to print files | under five minutes |
| The lock | Every pixel a little way inside the outline equals the photograph's: largest difference 0, on 340,000 to 510,000 pixels a card |
| Lettering | Set as typed, on all three |
| Export | 1500 × 2100 at 300 DPI, 1575 × 2175 with bleed, a one-page PDF of 5 × 7 in |

What it taught:

- **The model letters unasked.** Four of the eleven pictures painted (ten
  plates and one repaint) came back with made-up lettering, always in an
  empty foreground under the cast.
  Painting that patch again did not cure it (it lettered again); putting the
  cast lower in the frame and taking "movie" out of the words did. A plate
  has to be looked at for lettering before it goes any further.
- **This cat is taken for a dog** by the detector, every time, as it was by
  Douglas's eyes on the 19th. The count now asks whether each of the cast is
  found where they stand, and whether anything is found anywhere else; which
  animal is only noted.
- **A gap between two who touch belongs to nobody**, and the model paints it
  grey: a faint outline round the cast. The outline of everyone together is
  closed before it is used.
- **How far inside the outline the model may repaint matters.** One pixel,
  and it carries the old room's fringe outward; seven, and thin things (a
  paw, a muzzle) go soft. Three, with the lock starting just inside, is
  clean at print size.
- **The cast are lit by their own room**, not by the scene. It reads as a
  portrait studio's backdrop, which suits the idea, and it is a look.
- **The copy of the photograph matters.** At this size a face is about a
  third of an inch wide in print, enlarged very slightly. The phone's
  original would be sharper.
- SAM 2 needs one line of help on the newest PyTorch (TorchScript is gone).
  Besides what was asked for, torchvision fetched its detector's weights
  (177 MB) and SAM 2's library came from Meta's repository.

Estimates in section 3 that this replaces: a candidate costs about 85 s
(there was no separate light pass), so three take under five minutes of the
card, not six to eight.
