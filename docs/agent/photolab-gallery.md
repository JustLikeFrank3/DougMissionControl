# The PhotoLab gallery

**Status:** Deployed: `douglas-gallery` has run on Douglas since 18 December 2026, and its pages are on the panel. See the [status legend](../README.md#status-legend).

A picture Douglas makes is kept for good, with what is known about how it
was made, in a store of its own. It does not depend on the conversation it
was made in, on the sixty-picture folder the screens fetch from, or on
anything being in memory. The decision is recorded in
[ADR 0024](../architecture/decisions/0024-photolab-gallery.md).

## What was there before

Read from the code and from Douglas on 2026-12-18, before anything was
changed.

- **A picture was a file and an id, and nothing else.** `keep_picture` in
  `douglas-voice.py` writes `p-<12 hex>.jpg` into a folder and returns the
  id. The id is random. No prompt, model, size, backend or timing is written
  anywhere.
- **Two folders, each keeping its newest sixty.** The house line's pictures
  are in `/var/lib/douglas/pictures`; the owner's conversation, which runs
  its own copy of the pipeline inside `douglas-agent`, keeps its own in
  `/var/lib/douglas-owner-chat/pictures`. Past sixty (`PICTURES_KEEP`), the
  oldest file is removed when the next one is kept.
- **A picture was reachable only through its conversation.** The owner's
  screens draw a picture from the id on a kept exchange. An exchange with no
  id, or a conversation that was deleted, leaves the file with no way to it.
  This happened on 2026-12-17: two portraits were drawn before the id was
  recorded on the exchange, and were on disk with nothing pointing at them.
- **The card's ledger forgets a picture job at once.** `douglas-compute`
  erases the job row as soon as the picture is fetched. What survives is
  three lines in its `events` table (submitted, done, forgotten), and of
  those only the last 500 of every kind.
- **No seed is chosen anywhere.** Neither engine is given one, and neither
  returns one.
- **Nothing copies anything to the Silent Partner.** The only link to it is
  node1's read-only health collector. Retro Lab's backup writes to a local
  path that may be a mounted disk.

### What existed to recover

Eight pictures, all on Douglas, none anywhere else.

| Made (UTC) | Folder | Picture |
|---|---|---|
| 2026-12-18 01:15 | house | A lighthouse at dusk |
| 01:16 | house | The same lighthouse, edited to night |
| 01:18 | house | A sailboat on calm water |
| 02:14 | house | A red barn in snow |
| 04:05 | owner | Old Man Doug at his procurement desk |
| 04:07 | owner | Old Man Doug at his procurement desk, again |
| 05:13 | owner | The Silent Partner among archive shelves |
| 05:17 | owner | Douglas painting in his studio |

For these, what can still be established is: the file, its size and
dimensions, when it was written, which folder (so which line and audience),
and for the owner's four, the conversation, the words asked and the time,
from the kept exchange. The compute ledger's events still say that each ran
on the card and when it was submitted and finished, for as long as they are
among its last 500 lines. The model, steps, effective prompt and any split
of the time were never written down and are shown as not recorded.

## What is built

### One service, two doors

`douglas/douglas-gallery.py`: one stdlib-only program, run by systemd as its
own user `douglas-gallery`, with no network at all. It is the pattern of
`douglas-memory` and `douglas-retro`, not a new one.

- **Data:** `/var/lib/douglas-gallery`, mode 0700.
  - `gallery.db`: SQLite, WAL, `synchronous=FULL`, `secure_delete=ON`.
  - `originals/<aa>/<sha256>.<jpg|png>`: the pictures, named by their
    content, written once and made read-only.
  - `thumbs/<aa>/<sha256>.jpg`: a smaller copy, made with Pillow when it is
    installed (`provision.sh` installs it). Without it there is none, and
    the screens are given the original.
- **Doors** (sockets systemd makes; who may open which is their group):
  - `assistant` (`douglas-gallery-assistant`, given to `douglas-voice`):
    hand in a picture made on the house line; find and fetch artwork whose
    audience is the household. Nothing else.
  - `owner` (`douglas-gallery-owner`, given to `douglas-agent`): everything.
    The owner's conversation hands its pictures in here, and Mission
    Control's requests arrive here.
- **Audience:** every artwork is `owner` or `household`, from the door it
  came in by and never from what the caller says. The house line cannot see
  what was made in the owner's conversation.
- **The journal** has ids, sizes, counts and timings, and never a word of a
  prompt or a caption.

### The record

Schema version 2, by `PRAGMA user_version`, applied in steps exactly as
`douglas-memory` does it. A database newer than the code is refused.

| Table | What it holds |
|---|---|
| `artworks` | One row a picture: id (`g-` and the first 16 hex of its sha256), sha256, kind, bytes, width, height, when made, when registered, audience, origin (`draw`, `edit`, `import`), status, favorite, featured, title, caption, and the generation record below |
| `aliases` | Every `p-…` id a picture has been known by on the screens |
| `gone` | The sha256 of every purged picture, so nothing brings it back |
| `events` | What was done, by id: registered, imported, deleted, restored, purged, backed up |
| `collections`, `collection_items` | Collections and what is in them. `Fleet Portraits` is made by the migration |

The generation record, each field NULL when it was not recorded:

| Field | From |
|---|---|
| `prompt_original` | The person's own words in the turn |
| `prompt_effective` | What Douglas gave the image model (the tool argument, as sent) |
| `model`, `steps`, `guidance`, `seed`, `size` | The engine's own report. `seed` is always NULL today: no engine is given or returns one |
| `backend` | `card` (the workstation's RTX eGPU) or `local` (Douglas's own engine) |
| `device` | The engine's device name |
| `decision` | Why that backend: `card`, `card off`, `card not offered`, `card did not make it` |
| `fallback` | The reason the card did not make it, when it did not |
| `queue_s`, `load_s`, `infer_s`, `total_s` | Waiting for the card, loading the model, making the picture, all of it |
| `conversation`, `line` | The kept conversation's id, and which line (`phone`, `voice`, …) |
| `parent` | For an edit, the artwork it was made from, when that is known |
| `source` | `recorded` at the time, or `recovered` by the import |

### How a picture gets in

`keep_picture` hands every picture it keeps to the gallery, with the record
of how it was made. This is the one place both engines and both lines pass
through, so it covers the card and the local engine alike.

- The picture is kept in its folder exactly as before, first. The gallery is
  never in the way of a picture: if it is off, not installed or not
  answering, the picture is drawn and shown as it always was.
- A picture the gallery did not take is noted in
  `<pictures>/.gallery-pending/<id>.json` with its record, and handed in
  with the next picture or by the import.
- Two kinds of conversation are not kept, and their pictures follow them. A
  guest's picture is shown and not handed in at all. A picture from a
  conversation the owner asked not to be kept is handed in as a picture,
  with the engine and the times and not a word of what was said.
- The card's availability checks, gaming priority, preemption, the local
  fallback and the idle release are not touched. The card path now reads the
  times and the model that `douglas-compute` already returns with a job, and
  `douglas-compute` keeps the numbers the worker sends with a finished job
  (`took_s`, `work_s`, `load_s`, `infer_s`, `steps`) in one new column,
  `detail`, until the job is forgotten. Numbers only.

### Fleet Portraits

A picture is filed under `Fleet Portraits` when it is handed in, by what
was asked. Both the person's own words and the words Douglas gave the image
model are read, because either may be the one that says it.

- **It names one of the fleet.** Any name with "doug" in it (Douglas,
  DougVoice, MiniDoug, Old Man Doug, and whichever is named next), or one
  of the names in `GALLERY_FLEET` for those that have none (the Silent
  Partner, Mission Control, The Stomach, PhotoLab, Retro Lab). The name he
  is called by ("Douglas, draw…", "…a cat, Douglas?") is not a subject.
- **Or it says it is one**: "of your fleet", "the fleet's switch", "the
  existing fleet portraits", a self-portrait.
- **Or it is another go at one.** A picture that names nobody follows the
  picture made just before it in the same conversation, when that one is a
  fleet portrait no more than half an hour old and what was asked is a bare
  yes ("Ok.", "Yes please") or a robot described again without his name.

It is decided once, when the picture comes in, and never again: what the
owner puts in or takes out by hand stays as he left it. A second go that
went wrong is filed with the portrait it was a go at; taking it out is one
tap on the artwork.

Found on 2026-12-18, a day after the first import: eleven of twenty-one
pictures of the fleet had been left out. The rule then read one list of
names, and only the model's words where there were any, so Mission Control,
The Stomach, DougGate and the mesh triplets were not on it, and every second
go ("Yes please", or the switch described again as a robot with eight
sockets) named nobody.

### Sameness

A picture is its sha256. Handing in the same bytes twice gives the same
artwork: the second id becomes another alias, and a record that was empty is
filled from the new one. Nothing is stored twice.

### Deleting

The same three words as his memory, meaning the same things.

- **Delete** takes an artwork out of the gallery and out of Douglas's reach.
  It is kept, and can be restored. A tap.
- **Restore** puts it back.
- **Purge** removes the row, the original, the thumbnail and its aliases,
  and leaves its sha256 in `gone`. Only a deleted artwork can be purged. A
  hold. Neither the import nor a later hand-in brings a purged picture back.

The gallery deletes nothing on its own: there is no cap and no expiry. The
sixty-picture folders go on as they were; they are now a cache for the
screens, and the gallery puts a picture back in one when it is asked for.

### The import

`sudo ./douglas/gallery-setup.sh import` inventories what exists and hands
it in through the owner's door. It can be run any number of times.

- Reads both picture folders, the owner's kept conversations (for the words
  asked, the time and the conversation), and the compute ledger's events
  (for the card and the elapsed time), all read-only. It changes none of
  them and deletes nothing.
- A picture already in the gallery is left as it is. One that was purged is
  skipped.
- `--feature <id>` marks one as the featured artwork.
- A fleet portrait goes into `Fleet Portraits`: see below.

### The Silent Partner

There is no path from Douglas to the Silent Partner today, so the gallery
does not pretend to one. It has what Retro Lab has: a backup that stands by
itself.

- `douglas-gallery.py backup [DIR]` writes the originals (hash-checked), a
  snapshot of the database, `MANIFEST.json` and `SHA256SUMS`, and can be
  restored into an empty gallery with `restore DIR`.
- `GALLERY_BACKUP_DIR` in `/etc/douglas/gallery.env` names where. Set to a
  mount of the Silent Partner, `douglas-gallery-backup.timer` copies to it
  nightly. Unset, or not mounted, the timer does nothing and says so in the
  gallery's health; nothing about making or showing a picture waits on it.
- Mounting the Silent Partner on Douglas is its own piece of work and is not
  in this change.

### Douglas

A tool, `gallery`, on both lines, switchable by the owner like his others.

- `gallery(find="…")` lists earlier artwork by what was asked for, its
  caption or its collection.
- `gallery(show="<id>")` puts that picture on the screen again and in front
  of him, so that he can look at it or edit it. It is fetched, never drawn
  again.

A second tool, `artwork`, is how a drawing he writes himself (SVG) gets
in: see [artwork.md](artwork.md). Such an artwork has its source kept
beside its picture, and is `"vector": true`.

### Mission Control

- **Routes** (deck-api), owner only: the bearer token or a paired panel,
  exactly as for his conversation.
  - `POST /api/douglas/gallery` with an `op`, relayed to `douglas-agent`'s
    `POST /gallery` and from there to the owner's door.
  - `GET /api/douglas/gallery/image?id=&size=thumb|full|svg|4k[&download=1]`.
- **Screens:** a PHOTOLAB tab on the DOUGLAS surface of the panel, a
  PhotoLab section on the phone page, and a PhotoLab page in the app.
- **Health:** `photolab` in `douglas-agent`'s `/status`, so it is on
  `/api/douglas` with everything else of his, and a notice when the gallery
  is not answering or pictures are waiting to be handed in.

## The contract

### `POST /api/douglas/gallery`

Every answer is JSON with `ok`. A refusal is `{"ok": false, "text": "…"}`.

| `op` | Fields | Answer |
|---|---|---|
| `list` | `q`, `sort` (`newest`, `oldest`, `largest`, `title`), `collection`, `favorites`, `deleted`, `limit` (1–200, default 60), `offset` | `total`, `items`, `collections`, `featured`, `stats` |
| `get` | `id` | `item` with `meta` |
| `update` | `id`, any of `title` (≤120), `caption` (≤500), `favorite`, `featured` | `item` |
| `collect` | `id`, `collection`, `on` | `item` |
| `collection_new` | `name` (≤60) | `collection` |
| `collection_rename` | `collection`, `name` | `collection` |
| `collection_delete` | `collection` | — (the artwork stays) |
| `delete`, `restore` | `id` | `item` |
| `purge` | `id`, `confirm: true` | — |
| `stats` | | `stats`, `health` |

An **item**: `id`, `at` (when made, or null), `registered`, `kind`, `bytes`,
`width`, `height`, `title`, `caption`, `favorite`, `featured`, `deleted`,
`audience`, `origin`, `thumb` (whether there is a smaller copy),
`collections` (ids), `pids`, `vector` (whether the SVG it was drawn from is
kept). With `get`, also `meta`: every field of the generation record, null
when not recorded, and for a vector artwork `canvas` and `vector_bytes`.

A **collection**: `id`, `name`, `count`, `system`.

**stats**: `count`, `favorites`, `deleted`, `bytes`, `newest`.
**health**: `ok`, `version`, `thumbnails`, `backup` (`configured`, `last`,
`why`). `photolab` in `/api/douglas` is the two together in numbers, with
`pending` (pictures from the owner's conversation still waiting to be
handed in), `made_24h`, and how many were made on the card and here and
how long each takes on average.

### `GET /api/douglas/gallery/image`

The bytes, with their `Content-Type`, and `Cache-Control: no-store` like
everything else the deck sends: the owner's pictures are not left in a
browser's cache. The screens keep what they fetched while they are open.
`download=1` adds `Content-Disposition: attachment` with a name of
`photolab-<id>.<ext>`.

For a vector artwork two more sizes: `svg` is the source exactly as it was
written (`photolab-<id>.svg`), always an attachment and always with
`Content-Security-Policy: sandbox; default-src 'none'`, so that no browser
shows it as a page of Mission Control; `4k` is a PNG drawn from the source
with its long side at 3840 (`photolab-<id>-4k.png`). Both are 404 for an
artwork that is a picture and nothing else.

## Putting it in

Nothing here is installed by merging. Each step is run by hand, on its
machine, from a checkout of the merged revision.

**Before:** write down the revision each machine runs (`cat
/opt/douglas/BUILD`, and `version` in `/api/state`).

1. **Douglas:** `sudo ./douglas/gallery-setup.sh`. Makes the user, the two
   groups, the units and `/etc/douglas/gallery.env`; gives `douglas-voice`
   and `douglas-agent` their groups; starts the service; checks each door
   opens to its unit and not the other. `douglas-agent` is restarted.
2. **Douglas:** `sudo ./douglas/update.sh` when nobody is talking to him,
   for the new `douglas-voice.py`, `douglas-compute.py` and the rest.
3. **Douglas:** `sudo ./douglas/gallery-setup.sh import --feature
   p-cbc11cb9a373`, then read what it says it found.
4. **node1:** `sudo ./pi/setup-deck.sh`.
5. **Workstation:** nothing is needed. `gpu/engines/image.py` reports the
   time a model took to load; reinstalling the worker with its own setup
   script brings that in, and without it that one number is not recorded.
6. **Phone:** build and install the app.

**Checking:** the PHOTOLAB tab lists eight artworks with the studio picture
featured; `Fleet Portraits` holds the three portraits; a new picture asked
for on the phone appears in the gallery with its record; `journalctl -u
douglas-gallery` shows ids and sizes and no words.

## Taking it out

- **Stop using it, keep everything:** `sudo ./douglas/gallery-setup.sh off`.
  The service and doors are stopped and disabled, the two groups' drop-ins
  and the settings are removed, and Douglas makes and shows pictures exactly
  as before. `/var/lib/douglas-gallery` is left where it is.
- **Go back a revision:** redeploy the revision written down above
  (`update.sh` on Douglas, `setup-deck.sh` on node1). The older
  `douglas-voice.py` does not know the gallery and ignores `GALLERY_SOCKET`.
  The older `douglas-compute.py` ignores the one column this adds to its
  ledger.
- **The database:** `douglas-gallery.py backup DIR` before an upgrade. To put one back: stop the service, copy it in, remove the `-wal`
  and `-shm` files, start. A database from a newer version is refused, not
  opened.
- Nothing in any of this deletes a picture.

## Tests

| Command | What it holds |
|---|---|
| `python3 douglas/test_douglas_gallery.py` | The store: hand-in, sameness, the record, audiences by door, search, sorting, collections, delete, restore, purge and its tombstone, thumbnails, backup and restore |
| `python3 douglas/test_gallery_migration.py` | A version-1 database is brought to version 2 and loses nothing; a newer one is refused |
| `python3 douglas/test_gallery_import.py` | The inventory: both folders, the kept exchanges, the ledger's events; run twice; a purged picture stays gone |
| `python3 douglas/test_gallery_pictures.py` | `keep_picture` hands in on both engines with the record; the gallery off, absent or failing never stops a picture; pending ones are handed in later; Douglas's `gallery` tool |
| `python3 douglas/test_gallery_agent.py` | The agent's list of what may be asked; the status; the notices |
| `python3 pi/deck-api/test_gallery_route.py` | Owner only; the op list; the picture and its headers |
| `bash tests/test_gallery_setup.sh` | The installer, and `off` |
| `node tests/test_gallery_ui.mjs` | The screen's own logic, and a stand-in page |
| `npm test` in `phone/` | The app's |

## Not in this change

- A seed. No engine takes or returns one; adding one changes what is sent to
  the image model and is left for its own change.
- A link to the Silent Partner. The backup is ready for a mount of it.
- Putting an artwork on the house's screens from the gallery. The gallery is
  the owner's.
