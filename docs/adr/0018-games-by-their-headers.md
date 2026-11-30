# 0018: A game is known by its own header, and by a catalogue where there is one

## Decision

A cartridge image in the archive is a game in the library: its console,
title, region and revision from the header the cartridge itself carries,
and three checksums of the game as No-Intro takes them (without a copier's
header, without the NES's own, in the cartridge's byte order however the
image was written). A No-Intro DAT brought in from the incoming directory
names the games it knows; one it knows is a good copy.

Saves are versions: a new save never replaces an older one, and the same
bytes are not kept twice.

A reader that shows the cartridge as a small drive is read through The
Sleuth Kit, without mounting it: the game twice, compared, and its save. A
cartridge that reads differently the second time is not kept.

ROMs are archive content like any other: nothing asks whose they are.

## Cost

The catalogue is the owner's to fetch: none is bundled. Writing a save back
is not built, and when it is it will sit behind a yes.
