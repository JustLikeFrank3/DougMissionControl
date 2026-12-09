# 0008: HFS is read by Retro Lab itself, and held to hfsutils

## Decision

Classic HFS volumes are read by code in `douglas-retro.py`: the master
directory block, the two B-trees by their leaves, and each fork by its
extents. It is read-only by construction (there is no write path), and it
is tested against a volume made by hfsutils, with hfsutils' own reading of
every fork, type, creator and date as what is expected
(`douglas/fixtures/make-hfs.sh`).

## Why

The brief asks that tools be evaluated and the most reliable chosen.

- **hfsutils** reads HFS well, but through a mounted-volume state it keeps
  in the caller's home directory, and it opens the image for writing where
  it can. It hands a file out as MacBinary, which then has to be taken
  apart again. It is the right thing to check against, and an awkward
  thing to run inside a service that must never write to a master.
- **The Sleuth Kit** does not read classic HFS at all (HFS+ only).
- **The kernel's `hfs` driver** needs a mount, so root, and parses a
  forty-year-old on-disk format from a possibly damaged disk in the kernel.
- **Reading it here** is some three hundred lines for a format that has not
  changed since 1985, runs as the service's unprivileged user, bounds every
  number against the volume's size, and gives the resource fork and Finder
  information directly, to be written as AppleDouble.

A reader tested only on volumes its own author constructed proves that the
author is consistent, not that he is right. So the fixture is somebody
else's: a nested volume with a resource fork, a name with a slash in it,
MacRoman text, and a file in thirteen fragments whose extents run into the
overflow tree.

## Cost

HFS+ is a different format and gets no benefit from this: it goes to The
Sleuth Kit, behind the same interface and with a reference volume of its
own. This reader has not met a volume written by a real Macintosh; the
first test on hardware is that.
