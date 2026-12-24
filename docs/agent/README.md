# Douglas: agent orchestration

**Status:** Deployed. See the [status legend](../README.md#status-legend).

Douglas is not a model with a tool list. He is a program
(`douglas/douglas-voice.py`, the "pipeline") that decides what a message
needs, does that itself, and then has the model answer from what was done.

## How a turn is orchestrated

```mermaid
flowchart TD
    M[Message from any line:<br/>voice, phone, panel, Open WebUI,<br/>editor, ChatGPT] --> N[Turn note: time, device, line]
    N --> R{Routing questions<br/>one word each, ~0.5 s}
    R -- weather / news --> W[Program runs the lookup]
    R -- needs a web search --> S[Program searches,<br/>in the person's words]
    R -- repository --> K[Workshop: clone, read,<br/>job, push]
    R -- memory --> Q[Recall / note / forget]
    R -- picture --> V[Look again, closer,<br/>or edit]
    R -- none --> P
    W & S & K & Q & V --> P[Model answers from the results,<br/>handed over as his own calls]
    P --> C{Checks}
    C -- claims a lookup he didn't make,<br/>promises an unstarted picture,<br/>answers records without looking --> P
    C -- change to the world --> Y[Read back, wait for a yes<br/>on the owner's screens]
    C -- ok --> O[Reply: spoken, shown, or both]
```

Why it is built this way: the model picked the right tool only six to nine
times in ten when choosing freely, but answers a narrow one-word question
almost perfectly. Each routing question was measured: for example 358 of 360
for the workshop, 143 of 143 messages twice each for "does this need a web
search", and 72 of 72 for memory requests. The figures are on each page.

## Capabilities

| Capability | What it does | Status | Page |
|---|---|---|---|
| Conversations | Several kept conversations, resumed after restarts, summarised past the context window | Deployed | [conversations](conversations.md) |
| Lookups and search | Weather, news, Wikipedia, read a page, Brave web search, Reddit | Deployed; Reddit awaiting API approval | [research](../acquisitions/research.md) |
| Research handed to a worker | Owner-only product, listing, price and fit research with jobs and watches, done by Old Man Doug, the laptop | Deployed; a study asked of Douglas does not reach the worker yet | [Doug Shopping](../acquisitions/shopping.md), [sources](../acquisitions/sources.md) |
| Owner's records | Read the owner's jobContext MCP server; writes only on a yes | Deployed | [owner records](owner-records.md) |
| Workshop | Clone GitHub repos, answer from code, fix issues as fenced jobs, push on a yes | Deployed; no real push made yet | [workshop](workshop.md) |
| PhotoLab gallery | Every picture he makes kept for good with how it was made; found and shown again without redrawing | Deployed | [gallery](photolab-gallery.md) |
| Card studio | A greeting card from a photograph: the people and animals stay as they are, a scene is painted around them, the words are set as type | Deployed | [card studio](studio.md) |
| Drawing board | A drawing written as SVG: checked, never repaired, kept with its source | Deployed; not yet tried in the phone's chat | [drawing board](artwork.md) |
| Vision | See photos, zoom into the part asked about, draw (FLUX.1 schnell, or FLUX.1 Krea on the workstation's card), edit (FLUX.1 Kontext) | Deployed | [vision](vision.md), [the card](../inference/workstation-gpu.md) |
| Cameras | Look through Ring cameras on demand; nothing kept | Deployed | [DougRing](dougring.md) |
| The vacuum | Five narrow tools for WALL-E (status, rooms, clean, pause, dock), a yes in front of every clean | Deployed, not validated: every switch is off | [WALL-E](walle.md), [design](../fleet/walle.md) |
| Lines | Open WebUI, VS Code (Continue, including agent mode), MCP, ChatGPT | Deployed | [lines](lines.md) |
| Self-knowledge | A live capability list with five readings each | Deployed | [capabilities](capabilities.md) |
| Fleet sight and notices | Reads the fleet and his own vitals; rule-based notices | Deployed | [observability](../operations/observability.md) |
| Approvals and switches | A yes on the owner's screens; per-tool off-switches; a page to the phone | Deployed | [approvals](../security/approvals.md) |
| Memory | Persistent, attributed, owner-correctable | Deployed | [memory](../memory/README.md) |
| Retro Lab | Legacy media archive through one `retro` tool | Deployed, not validated on real hardware | [recovery](../recovery/README.md) |

## What he cannot do

Whoever asks, he cannot run a command on any machine, log in anywhere,
restart or shut down anything, control anything in the house, change his own
permissions, or see a password. He can't approve his own pending actions, and
nothing he reads can approve one for him. These limits are enforced by the
program and the operating system, and he is told them so that he describes
them accurately.

## In this section

- [Conversations](conversations.md)
- [Lines into Douglas](lines.md): Open WebUI, editor, MCP, ChatGPT
- [The workshop](workshop.md)
- [Vision](vision.md)
- [The PhotoLab gallery](photolab-gallery.md)
- [The card studio](studio.md)
- [The drawing board](artwork.md)
- [WALL-E: the interfaces](walle.md)
- [Owner's records](owner-records.md)
- [DougRing](dougring.md)
- [Capabilities, as found](capabilities.md)
