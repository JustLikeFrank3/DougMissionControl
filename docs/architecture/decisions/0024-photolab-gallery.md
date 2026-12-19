# 0024: A picture he makes is an artwork, kept by a service of its own

Status: **proposed**

## Decision

Every picture Douglas makes is handed to `douglas/douglas-gallery.py`: one
stdlib-only program, run by systemd as its own user, with no network and
two doors. It keeps the picture under the sha256 of its bytes, and a row
about it in a versioned SQLite database: what was asked, what was given to
the image model, the model, the engine (the workstation's card or Douglas's
own), why that engine, the times, the conversation. A field that was not
recorded is NULL and is shown as "not recorded".

The folders a picture first lands in, and their newest-sixty rule, are left
exactly as they were. They are now a cache for the screens. The gallery has
no cap and no expiry, and deletes nothing by itself.

The hand-in happens in `keep_picture`, after the picture is in its folder,
and nothing waits on it: a gallery that is off, absent or failing costs a
line in the journal and a note beside the picture, which goes in later.

Who may see an artwork is the door it came in by. The house line's door
makes household artwork and reads only that; the owner's door, which
`douglas-agent` alone can open, has everything. Mission Control asks
through `douglas-agent` and the deck's owner-only route.

Delete, restore and purge mean what they mean in his memory. A purge
leaves the picture's hash behind, and neither the import nor a later
hand-in nor a restore from backup brings it back.

## Why

On 2026-12-17 two portraits were drawn, kept on disk, and shown nowhere,
because the only way to a picture was the conversation it was made in and
the exchange had no id on it. A picture was a file with a random name in a
folder that drops its sixty-first. Nothing about how it was made was
written anywhere: the card's ledger forgets a picture job the moment it is
fetched, by design, because it must not keep words.

Its own service, and not a table in his memory or a folder of the agent's,
because it is three services' pictures (the pipeline's, the owner's
conversation's, and the import's) and none of them should be able to read
the others' folders to get at them. Content addressing, as Retro Lab's
masters are, because the same picture arrives more than once: from both
folders, from a retry, from an import run twice.

Not a seed, because no engine is given one or returns one. Adding it
changes what is sent to the image model and is its own decision.

## Cost

A picture is stored twice while it is among a folder's newest sixty. The
words of a request, which the card's ledger and every journal refuse to
keep, are now kept here: in a database only this user can read, shown to
the owner, and to Douglas for household artwork only. Pictures from a
guest's conversation are not handed in at all, and from a conversation the
owner asked not to be kept the picture is handed in without a word.

Thumbnails need Pillow, which `provision.sh` installs; without it the
screens are given the original.

The backup writes to a folder. There is no link from Douglas to the
archive machine yet, so until one is mounted the gallery lives on one disk.

## Checked by something else

`douglas/test_douglas_gallery.py`, `test_gallery_migration.py`,
`test_gallery_import.py`, `test_gallery_pictures.py`,
`test_gallery_agent.py`, `pi/deck-api/test_gallery_route.py`,
`tests/test_gallery_setup.sh`. See [the gallery](../../agent/photolab-gallery.md).
