# 0006: What needs a yes, and what does not

## Decision

No yes is asked for: listing, inspecting, importing, uploading, imaging a
drive, verifying, cancelling and retrying a job. Imaging only reads its
source, and the service chooses the destination itself, inside the
archive: source and destination cannot be swapped, because the caller
never names a destination.

Refused outright, whoever asks: imaging the disk the system or the archive
is on; imaging a drive that is mounted (it is not unmounted for you);
anything that formats, repairs or initialises a drive (there is no such
operation).

The owner's alone, at the owner's door, behind hold-to-arm on the screens:
removing a master from the archive; keeping an acquisition that has
unreadable areas as it is.

Reserved for the pipeline's read-back-and-yes (the mechanism `repo push`
and `memory forget` use) when they are built: writing to a cartridge
(milestone 5), and anything that changes the host's configuration.

## Why

"No unnecessary approval prompts", and "prevent accidental writes to
source media". The first is met by asking for nothing where nothing can be
lost; the second by there being no way to say where an image goes.

What is on a recovered disk is somebody's old text and may say anything.
It comes back to Douglas marked as a lookup's result, which is information
and not instructions, and the operations that destroy are not at his door.

## Cost

Douglas cannot remove an image on request; he says that it is done in
Mission Control.
