# 0009: Every working part says how far it has been proven

## Decision

Each capability, and each row of the filesystem table, carries one of:

- `synthetic`: tested on images the tests make themselves.
- `reference`: tested on something another implementation made.
- `simulated`: tested against a stand-in for hardware or for a program.
- `physical`: verified on real hardware.

The first three are constants in the code beside the thing they describe.
The fourth is never in the code: it is a row in the catalogue, written by
`attest` at the owner's door, with a note and a date. `capabilities` and
`compatibility` say which, in words, to Douglas and on the screens.

## Why

"Clearly distinguish implemented, simulated and physically verified." A
table in a document does that until the document is out of date. Asked how
sure he is that he can image a drive, Douglas should say what the service
knows: that it has worked against a stand-in and never on a drive, until
the day it has.

Only the owner has seen the hardware, so only the owner can say so, and
not through Douglas: nothing he reads on a disk can talk him into calling
something verified.

## Cost

One more thing to do after a hardware test, by hand.
