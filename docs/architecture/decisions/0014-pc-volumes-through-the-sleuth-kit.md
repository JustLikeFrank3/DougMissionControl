# 0014: PC, Linux and CD volumes are read through The Sleuth Kit

## Decision

FAT, exFAT, NTFS, ext2/3/4 and ISO 9660 are listed with `fls` and read with
`icat`, behind the same face (`walk`, `read`) as the readers Retro Lab has
of its own. Held to volumes made by `mkfs.fat` and `mcopy`, `mke2fs -d`,
`mkntfs` and `ntfscp`, and `genisoimage`, from one tree of files: what is
expected is that tree.

## Why here and not for HFS+

ADR 0012 turned The Sleuth Kit down for HFS+, where it failed on a sound
volume. For these filesystems it is the reference implementation of a
forensic reader, they are five formats with many variants each (three FATs,
long names, NTFS's resident and non-resident data, ext's extents), and it
read every fixture right. Writing five readers to avoid a dependency would
be the wrong trade.

## What had to be added

On a short image it passes over a folder it cannot read and exits with
nothing said. A folder with nothing in it is therefore asked for again by
itself, where the failure does show, and the recovery says it is short of
folders. Deleted files, which it can see, are left alone for now.

## Cost

A program started for every file. Without it installed these volumes are
identified and not read, and the table says a program is missing.
