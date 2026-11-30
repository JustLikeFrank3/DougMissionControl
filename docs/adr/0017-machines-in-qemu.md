# 0017: An old machine is run in QEMU, with no window

## Decision

One emulator, QEMU, for a PC, a Power Macintosh and a Quadra 800, driven
through its control socket (QMP): started, stopped, asked for a picture of
its screen, typed on, pointed at. No display server, no VNC port. A
machine's disk is a qcow2 overlay whose backing file is the master, so the
master is opened read-only by construction; a CD is attached read-only. A
machine has no network card.

For a PC in text mode the screen is also read from the machine's own screen
memory, letter for letter: Douglas needs no eyes to read a DOS prompt, and
cannot misread one.

Douglas's `keys` and `pointer` reach a machine Retro Lab started, by its
id, and nothing else: there is no path from them to the host's keyboard, a
shell, or another program's socket.

## Why QEMU first

Basilisk II, SheepShaver, FS-UAE and RetroArch each draw on a screen and
take input from one. Running them headless means a display server, a way to
see it and a way to reach it, per emulator. QEMU has all three built in and
covers the three machines the first drives are from. The others come with
the stream they need.

## What is not known

Whether any old system boots. A Performa is not a Quadra 800; its System 7
may not start there, and Mac OS 9 on the G4 is particular about its
machine. What the screen shows is reported; nothing is said to work that a
look has not shown.

## Cost

The screen is a picture every couple of seconds: enough to read and click,
not to play. No sound.

## Since

ADR 0020 is "the stream they need": FS-UAE, RetroArch, Basilisk II and
SheepShaver each run on a stage, with the screen live and sound. QEMU
machines are as described here, and gained snapshots by name (`savevm`,
`loadvm`), restart, and files lent to them as a second drive.
