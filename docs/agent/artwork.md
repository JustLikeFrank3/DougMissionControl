# Vector artwork: Douglas's drawing board

**Status:** Deployed on Douglas and on the panel since 21 December 2026. Not yet tried in the phone's chat or on a real iPhone. See the [status legend](../README.md#status-legend).

Douglas can write a picture as SVG. Before this, a drawing he wrote went
into his reply as code: the person saw raw XML, and a reply has room for
about two thousand characters of it. The first Christmas card he wrote that
way stopped in the middle of a shape and could never be shown.

Now a drawing has its own way in, and comes out as a finished artwork: a
picture in the conversation and in PhotoLab, with the SVG he wrote kept
beside it for the next revision, and a television-sized PNG on request. No
image model is loaded and no graphics card is used: an SVG is written by the
language model that is already running and drawn by `rsvg-convert` on the
processor in a fraction of a second.

The decision is [0026](../architecture/decisions/0026-vector-artwork.md).

## The parts

| Part | File | What it does |
|---|---|---|
| The check | `douglas/douglas_svg.py` | Says whether a text is one complete, inert SVG drawing, and draws one to PNG. Stdlib only. |
| The keeping | `douglas/douglas-gallery.py` | Checks again at its door, draws the picture, keeps the source beside it, hands out source and 4K. |
| The tool | `artwork`, in `douglas/douglas-voice.py` | How Douglas submits a drawing, revises one, recovers one, and learns what became of it. |
| The screens | `pi/deck-api/deck_api.py`, `pi/deck-ui/js/gallery.js` | Full screen, DOWNLOAD SVG, DOWNLOAD 4K PNG. |
| Recovery | `douglas/artwork-recover.py` | Files the whole drawings he once wrote into a conversation, unaltered. |

## What is accepted

`douglas_svg.checked()` is a strict allowlist, and it never rewrites. A
drawing is either taken exactly as it was written or refused with the
reason, in words Douglas can act on. Nothing is removed, repaired or
completed for him, so what is stored is what he wrote, and what he wrote
holds only constructs on the list.

Refused, each with its own code:

- **`cut_off`**: the text starts a drawing and never closes it. This is
  what running out of output tokens produces, and it is the case the whole
  design turns on: a cut-off drawing is never accepted, never padded out,
  and is always said to be cut off.
- **`unsafe`**: anything that could run, load or link: `script`,
  `foreignObject`, event handlers (`on…`), `javascript:`, any `href` or
  `url()` that is not `#an-id-in-this-drawing`, `@import`, `@font-face`,
  `image-set(`, DOCTYPE and entity declarations, processing instructions,
  `animate` and `set` (they can rewrite an attribute after the check).
- **`not_allowed`**: what is not a static vector drawing: `image` and
  `feImage` (no embedded or outside pictures), `a`, the other animation
  elements, unknown elements and attributes.
- **`not_xml`**, **`not_svg`**, **`no_namespace`**, **`no_size`**,
  **`too_big`** (300 KB), **`too_complex`** (20,000 elements, depth 64),
  **`empty`**.

Allowed: shapes, paths, text, groups, `defs`, `symbol`/`use`, gradients,
patterns, clip paths, masks, markers, the filter primitives, a `<style>`
block, presentation attributes, `data-*` and `aria-*`.

The check is made twice: by the pipeline before a drawing leaves it (so a
cut-off one is caught where it can be asked for again), and by the gallery
at its door, whoever sent it. The gallery's is the one that counts.

## Drawing it

`douglas_svg.rendered()` runs `rsvg-convert` (librsvg, from the
distribution) as a child process with the source on its standard input, an
empty working folder, a bare environment, limits on processor time, address
space, file size and open files, a wall-clock timeout that kills the whole
process group, and a cap on what it may write. It runs inside
`douglas-gallery`'s unit, which has no network at all, so a drawing could
not fetch anything even if the check had missed a reference. The result
must be a PNG, on a white background, with its long side at most 3840.

- The picture that is **kept** has its long side at 1920
  (`GALLERY_VECTOR_SIDE`). It is the artwork's picture: thumbnail, full
  view, the conversation.
- The **4K** picture is drawn from the source each time it is asked for
  (0.3 s for a card) and is not kept.

## The gallery

Database version 3 adds three columns to an artwork: `vector` (the sha256
of the source), `vector_bytes` and `canvas`. The source is
`vectors/<aa>/<sha256>.svg`, written once, read back against its hash,
copied by the backup, and removed by a purge unless another artwork was
drawn from the same source. An artwork with a source has origin `svg` and
`"vector": true`; that is decided by the door, not by what a caller says.

| At the door | Fields | Answer |
|---|---|---|
| `register` with `svg` | the source, `record`, `at` | `id`, `new`, the PNG (`picture`, `width`, `height`), `canvas`, `vector_bytes`; or `ok: false` with `text` and `code` |
| `image` with `size: "svg"` | `id` | the source, `image/svg+xml` |
| `image` with `size: "4k"` | `id` | a PNG, long side 3840 |
| `source` | `id` | `svg`, `title`, `canvas` (his own door: household artwork only on the house line) |
| `vector` | | `ready`, `fonts` |

Everything else about an artwork is as it was: title, caption, favourite,
collections, delete, restore, purge, audience by door, provenance
(`conversation`, `line`, `parent`, `source`).

## The tool

`artwork`, on both lines, switchable by the owner like his others, on when
`ARTWORK=1` and there is a gallery.

- `do=make` with a `brief`: the drawing is **written at the drawing board**,
  a call to the model that is for nothing else and has room for a whole
  drawing (`ARTWORK_TOKENS`, 8000), on its own thread. The tool answers at
  once: *submitted, not made*. When the drawing is written, checked and
  kept, it arrives in the conversation as a picture, with a line of his.
- `do=make` with `svg`: a short complete drawing handed in as it is, in the
  turn.
- `do=revise` with `change`: the stored source of the artwork (by id, or
  the conversation's newest) is put in front of him with the change, and
  the result is a new artwork whose `parent` is the old one. The old one is
  untouched.
- `do=recover`: complete SVG in this conversation's kept history is filed
  as artwork exactly as it was written, marked `recovered`.
- `do=status`.

Three states, never blurred: **submitted** (being written; it does not
exist), **made** (kept and shown), **not made** (with the reason). The
lines that say so are the program's, built from what happened.

### Cut off

A reply or a drawing that runs out of room ends in the middle of an
element. Wherever that can happen it is handled out loud:

- At the drawing board the model's stop reason is read. A try that ran out
  of room, or has no closing tag, is not handed in. It is written once more,
  told how far it got and to draw more simply. If the second try is not a
  whole, accepted drawing either, the person is told that nothing was
  published, and so is Douglas.
- A drawing submitted in a tool call that is cut off is refused with
  `NOTHING WAS PUBLISHED`, and he is pointed at the drawing board.
- SVG that he writes into a reply anyway is never shown as code. A whole
  one is handed in for him, exactly as written; a cut-off one is asked for
  again through the tool; and if that fails the reply says in plain words
  that there is no picture yet.

He is told of less room than there is (he writes about two characters to a
token and a third more than he is told), and the measured numbers are in
the code beside the setting.

## The screens

- **The conversation** shows the artwork's picture like any picture he
  made; tapping it fills the screen.
- **PhotoLab** marks a vector artwork `VECTOR`, and its view has
  `FULLSCREEN`, `DOWNLOAD SVG` and `DOWNLOAD 4K PNG`.
- `GET /api/douglas/gallery/image?id=&size=svg` answers with
  `Content-Disposition: attachment`, `Content-Security-Policy: sandbox;
  default-src 'none'` and `nosniff`, always. The source is only ever saved:
  the pages never put it in the document, so the browser never parses it as
  part of Mission Control. What the screens display is the PNG.

The iOS app shows the picture; its PhotoLab page has no SVG or 4K buttons
until the app is built again.

## Recovering what was written before

`sudo python3 -I /opt/douglas/artwork-recover.py scan` lists every reply of
his with SVG in it, whole or cut off; `file` hands the whole ones to the
gallery. Only his own words are read, the source records are never written,
nothing is printed of what a drawing shows, and a drawing the owner deleted
or purged is not brought back. A cut-off drawing cannot be recovered: there
is no whole source, and none is invented.

## Putting it in

On Douglas, with this branch's `douglas-gallery.py`, `douglas-voice.py` and
`douglas-switch.py` in place:

    sudo ./douglas/artwork-setup.sh

It installs `librsvg2-bin`, `douglas_svg.py` and `artwork-recover.py`, and
writes `ARTWORK=1` for `douglas-voice` and `douglas-agent`. Then restart
`douglas-gallery`, `douglas-switch`, `douglas-voice` and `douglas-agent`
when nobody is talking to him. On node1: `deck_api.py`, `deck-ui/js/gallery.js`
and `deck-ui/gallery.css`, and a reload of the panel.

Taking it out: `sudo ./douglas/artwork-setup.sh off` and a restart. Artwork
already kept stays in the gallery, with its sources.

## Tests

- `douglas/test_douglas_svg.py`: the check (every refusal, every cut
  length of a card) and the drawing (stand-in renderers everywhere, the
  real one where it is installed).
- `douglas/test_artwork_tool.py`: the gallery's keeping of a source, the
  tool's states, cut-off handling, revision, recovery, and the recovery
  script, against the real gallery at its real doors.
- `douglas/test_gallery_migration.py`: version 2 to 3.
- `pi/deck-api/test_gallery_route.py`, `tests/test_gallery_ui.mjs`: the
  route's headers and the screens.
