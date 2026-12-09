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

## Since: what Mac OS X added

The reader now also reads the attributes tree, gives back what Mac OS X
compressed (decmpfs: zlib here, LZVN and LZFSE through the `lzfse`
program, which is handed the blocks in a process of its own), follows
hard links through the private data folder, writes symbolic links down
without making them, and keeps extended attributes in the AppleDouble
form macOS itself writes on disks that cannot hold them.

It is held to a second volume, `macosx.hfsplus.gz`, written by the same
fixture maker with an attributes tree, the seven ways of compressing, a
hard-link chain and a symbolic link. Apple's `fsck` passes it. The Sleuth
Kit reads the zlib and LZVN files and the links the same way, and is the
witness for those; it reads neither LZFSE nor a file that has an
attribute in blocks of its own, so for those the manifest holds what was
put in and says so. A volume a Macintosh wrote is still to come
(`tools/make-mac-fixtures.sh`).
