# 0012: HFS+ is read here too, and The Sleuth Kit is the witness

Changes the last paragraph of [0008](0008-hfs-is-read-here.md), which sent
HFS+ to The Sleuth Kit.

## Decision

HFS+ and HFSX are read by code in `douglas-retro.py`, from Apple's
Technical Note TN1150, with the same face as the HFS reader (`walk`,
`read`), so that recovery, AppleDouble and indexing are one path for both.
A volume inside an HFS wrapper is found inside it.

It is held to a volume in `douglas/fixtures`, of which two other programs
are asked: Apple's own checker (`fsck.hfsplus`, from hfsprogs) has to find
it sound, and The Sleuth Kit's reading of it (`fls`, `istat`, `icat`) is
what is written down as expected: every file's forks, type, creator and
dates.

## Why not The Sleuth Kit as the reader

It was tried as the witness first, and that showed what it would be like
as the engine:

- It refused two folders of a volume Apple's checker passes: it takes
  every thread record to be as long as the longest there could be, and
  rejects one that lies in the last 520 bytes of its tree node
  ("nodesize value out of bounds", 4.12.1). On a real drive that is
  folders silently missing from a recovery.
- Recovering through it is three programs started for every file (`fls`,
  `istat`, `icat`), each parsing the whole volume again, as a C program
  reading a damaged disk.
- It does not read classic HFS, so there would be two paths anyway.

## Why the volume is written here

Nothing on a Linux machine writes files into an HFS+ volume and leaves it
sound: libhfsp's tools (`hpcopy`, `hpmkdir`) refuse a bare volume and
corrupt a wrapped one, and there is no kernel driver in this environment.
So `make-hfsplus.py` writes it. A reader held to a volume its own author
wrote proves only consistency, which is why two programs by other hands
are asked, and why this is called `checked` and not `reference`: nothing
here was written by a Macintosh.

## What is not read

A file Mac OS X compressed (decmpfs: 10.6 and later, mostly the system's
own files), a hard link, a symbolic link, and extended attributes. Each
such file is a row in the catalogue with why it was not read, and the
table says so. None of them can be tested without a volume that has them.

## Cost

A second reader to keep. Journal replay is not done: a volume that was not
unmounted cleanly is read as it lies, which is what a forensic reader does.
