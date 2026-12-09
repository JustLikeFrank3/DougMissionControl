# 0003: Masters are content-addressed and never changed

## Decision

What comes off a drive or out of the incoming directory is written first
to `originals/.partial/`, and becomes a master only when it is whole: it
is then renamed to `originals/<kind>/<first two of the hash>/<sha256>.img`
and made read-only. The name a person knows it by, where it came from and
which machine it belongs to are in the catalogue, not in the file name.

Nothing in Retro Lab opens a master for writing. Analysis reads it;
anything that needs to write (an emulator, a repair) works on a copy or an
overlay under `working/`.

The catalogue is `catalog/retro.db` (SQLite). Images are never in it and
never in Git.

## Why

- The same image imported twice is found by its hash and kept once.
- Verification needs nothing but the file: its name is what it should
  hash to.
- A master cannot be half-written: it has that name only once it is whole.
- A label can be corrected without touching the file.

## Cost

The files have no readable names on the disk; an export (milestone 2)
writes them out again under their labels, with a manifest. Read-only
permission bits are a guard against accidents, not against root.

An acquisition that ended with unreadable areas is not made a master by
itself. It stays in `.partial/` with its recovery map until the owner says
to try again or to keep it as it is: a later pass may read more, and that
would be a different file with a different hash.
