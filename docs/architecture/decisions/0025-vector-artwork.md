# 0025: A drawing he writes is checked, never repaired, and kept with its source

Status: **proposed**

## Decision

SVG that Douglas writes is artwork only after `douglas/douglas_svg.py` has
accepted it: one complete XML document, in the SVG namespace, made only of
static drawing constructs on an allowlist, with every reference pointing
inside itself. An accepted drawing is stored exactly as he wrote it. A
drawing that is not accepted is refused with a reason and nothing of it is
kept. The program never removes, repairs or completes anything in a
drawing.

It reaches the check through a tool of its own, `artwork`, not through his
reply. A long drawing is written by a call to the model that is for
nothing else and has room for it, on its own thread, and arrives when it
is done.

It is drawn to PNG by `rsvg-convert` on the processor, inside
`douglas-gallery`, which has no network. The gallery keeps the PNG as the
artwork's picture and the source beside it (database version 3).

The browser is never given the source to display. The screens show the
PNG; the source leaves only as a download, with `attachment` and a sandbox
policy.

## Why

- **A sanitiser that rewrites has to be right about every construct it
  lets through in altered form.** One that refuses has to be right only
  about what is on its list. And "the original source is preserved for
  revisions" is then simply true: there is one source, his.
- **A reply is the wrong container.** At 800 tokens a reply holds a
  quarter of a card. The first card written that way was cut off and is
  unrecoverable. Raising the limit for every reply would slow every reply.
- **Cut off is the common failure, so it has a name.** It is detected from
  the model's stop reason and from the text, refused with its own code, and
  said to the person. Nothing is published in part.
- **Two checks, one authority.** The pipeline checks so that it can ask
  again; the gallery checks because it is the door.
- **PNG on the screens.** Mission Control's pages carry the owner's
  credential. An SVG parsed as part of such a page is a script surface
  whatever the check says; a PNG is not.

## Consequences

- Vector artwork needs `librsvg2-bin` on Douglas. Without it the tool says
  it is not set up and writes nothing.
- No graphics card, no image model: it works while a game has the card.
- A drawing takes the language model four to six minutes to write, on a
  slot of its own; the conversation goes on meanwhile.
- The allowlist will refuse some harmless drawings (an `<image>`, an
  animation). That is the price, and the refusal says which construct.
