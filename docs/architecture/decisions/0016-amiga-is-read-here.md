# 0016: The Amiga's filesystems are read here, and held to amitools

## Decision

OFS and FFS, with or without international names, are read by code in
`douglas-retro.py`, held to floppies and a hard-drive partition that
amitools' `xdftool` made and to its own listing of them. Protection bits,
comment and date are written beside each file as `name.uaem`, the form
FS-UAE reads.

## Why

amitools is a Python package from PyPI, not something Ubuntu ships, and the
format is small: a hash table of names, a chain of header and extension
blocks, data blocks with or without a header of their own. Read here it is
bounded, unprivileged and has no write path, like the Macintosh readers,
and amitools is the witness.

## Cost

The directory-cache and long-name variants are identified and not read.
Block sizes other than 512 are not read.
