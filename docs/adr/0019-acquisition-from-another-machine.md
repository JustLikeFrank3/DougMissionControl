# 0019: A drive elsewhere is read where it is, and sent as an upload

## Decision

`tools/retro-acquire.py` runs on the machine the drive is connected to. It
images the drive into a local buffer (ddrescue with its map where
installed, a plain read where not), takes the SHA-256 there, and sends the
image through deck-api with the upload operations milestone 1 already had:
begun with the checksum, sent in pieces, each answered with how much has
arrived, ended into an import that refuses what does not match. It holds
the deck token like the phone does, from a file, never an argument.

## Why

The path, its resume, its authentication and its end-to-end check existed
and are tested. A second protocol, or a daemon on every machine, would be
more to secure for no more than this does. Reading into a buffer first
means a dropped link never has a failing drive read twice.

## Cost

The image exists twice until it has arrived. Progress is said where the
agent runs, not in Mission Control, until the upload begins.
