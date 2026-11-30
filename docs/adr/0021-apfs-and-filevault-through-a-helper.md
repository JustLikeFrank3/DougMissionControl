# 0021: APFS and FileVault are read by a library, in a helper, with nothing mounted

## Decision

APFS is read with libfsapfs and a FileVault 2 (Core Storage) volume is
opened with libfvde, each through its Python binding (`python3-fsapfs`,
`python3-libfvde`). Neither library is loaded into `douglas-retro`. The
service runs itself again as `helper`; the helper loads the one library it
is asked for, opens the volume through a window onto the master (read
only), and answers on a pipe: list a volume, read a file, read an
attribute, read a block.

- **APFS**: every volume in the container is walked. A file comes back
  with its dates, its Finder information, its resource fork and its other
  extended attributes; what APFS compressed is given back as written (the
  library does that). A symbolic link is written down, never made.
- **FileVault on APFS**: a locked volume is unlocked in the helper with
  what the owner gave. Without it, or with something that does not fit,
  the volumes that are open are still read, and the locked one is said to
  be locked, by name.
- **FileVault 2**: the helper unlocks the Core Storage volume and serves
  its decrypted blocks; Retro Lab's own HFS+ reader (ADR 0012) reads them
  as it reads any image. No decrypted copy of the volume is written
  anywhere: only the recovered files are.

## Why a helper, and why not mount

`fsapfsmount` and `fvdemount` are FUSE. The service has no `/dev/fuse`,
no privileges and `NoNewPrivileges`, on purpose, and a mount is a second
place for the owner's files to be. The bindings read without one.

A library that parses a stranger's disk is the likeliest thing here to be
tripped by one. In a helper it holds nothing else: not the catalogue, not
the other images, not a socket. It runs at low priority with a cap on its
memory, and if it dies the file being read is marked damaged and the job
goes on or ends.

The helper is not shut in the workshop's fence (ADR 0013): it needs the
master, which is outside any working directory. It opens nothing for
writing.

## What is not known

- Real APFS: the real libfsapfs opens an empty container made here by
  `mkapfs` and reads its one empty volume. Nothing on Linux writes files
  into APFS, so a container with files in it has only been read through a
  stand-in for the library. `tools/make-mac-fixtures.sh` makes real ones
  on a Macintosh; the tests read them when they are in
  `douglas/fixtures/mac/`.
- Real FileVault: nothing on Linux makes a FileVault volume. Both paths
  are tested against stand-ins only, and say so (`proof`).
- libfvde in Ubuntu 24.04 is from 2019. Volumes from macOS 10.13 and
  later that kept Core Storage may want `EncryptedRoot.plist.wipekey`,
  which the helper accepts (`plist`) and nothing supplies yet.

## Not built

LUKS and BitLocker (no packaged binding; `cryptsetup` needs the device
mapper, which this service is denied), the first FileVault's sparse
bundles, APFS snapshots.
