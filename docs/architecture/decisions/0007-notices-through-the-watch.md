# 0007: Notifications go through the watch that is already there

## Decision

`douglas-retro` raises nothing itself. `douglas-agent`'s watch asks it
(`watch`, at the owner's door) what holds now, and turns that into
findings beside its own: a master that no longer matches its checksum, a
job that failed, an acquisition with unreadable areas waiting for a
decision, the archive's disk nearly full or over its quota, and (as
information) an acquisition or import that has finished.

From there it is the path every notice takes: raised once for as long as
it holds, kept by `douglas-memory`, mentioned by Douglas, shown on the
screens, pushed to the phone by `deck-api`, and sent where the owner's
settings for that severity say.

## Why

Deduplication, quiet hours, acknowledgement, the phone push and the
severity settings exist and are tested. A second path would need all of
them again.

## Cost

A notice is at most one look late (`WATCH_EVERY_S`, twenty seconds).
