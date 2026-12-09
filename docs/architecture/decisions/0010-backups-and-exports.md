# 0010: A backup restores by itself; an export stands by itself

## Decision

`backup` copies to `RETRO_BACKUP_DIR` the masters (each hashed on the way,
and refused if it no longer matches), the recovery maps, what was
recovered and converted, the saves, a snapshot of the catalogue taken with
SQLite's own backup, and `MANIFEST.json`. It copies only what is not there
already. `douglas-retro.py restore DIR` brings it back into an empty
archive, checking every master against its name, and refuses to write over
an archive that exists.

`export` writes one image under its own name with its recovery map, its
recovered files (with their AppleDouble halves), `manifest.json` (what the
catalogue knows: checksums, where it came from, every file's original
path, type, creator and dates) and `SHA256SUMS`, checkable with
`sha256sum -c` and nothing of Retro Lab's.

The drive the backup is on is never offered for imaging.

## Why

A preservation archive on one SSD is one failure from gone. The backup
has to be usable without the machine it was made on, and the export
without Retro Lab at all: in twenty years the file names and the manifest
should be enough.

## Cost

A backup is a second copy at full size; there is no compression and no
history of earlier states. Snapshots of the backup are the backup disk's
business (a NAS does that well).

## Checked by something else

A backup carries `SHA256SUMS`: every file in it with its checksum, in the
form `sha256sum -c` reads. So the backup, and an archive restored from
it, can be checked with a program that is not this one.

`check_backup` reads every file of the backup back against that list,
opens the catalogue in it, says which images were brought in since, and,
where there is room, restores the whole backup into an empty place with
the same command the owner would use (`douglas-retro.py restore`), looks
over what came back, and removes it. A restore holds every file, not only
the masters, to the backup's list, and names any that does not match.

The firmware directory (ROMs the owner supplied, which are to be had
from nowhere else) is backed up with the rest. A machine's working disks
are not: they are copies of masters with what an emulator wrote to them.

The tests restore into an empty directory in a process of its own and
check the result with `sha256sum`, then let a file rot in the backup and
expect it found and named.

