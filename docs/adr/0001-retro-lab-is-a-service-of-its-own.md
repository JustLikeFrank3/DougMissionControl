# 0001: Retro Lab is a service of its own, with two doors

## Decision

Retro Lab is `douglas/douglas-retro.py`: one stdlib-only program, run as
its own user by systemd, answering one line of JSON with one line of JSON
at two Unix sockets. `assistant.sock` is for the voice pipeline (Douglas);
`owner.sock` is for `douglas-agent` (Mission Control). Which caller is
which is decided by which socket its group lets it open.

## Why

This is how the repository already does it. `douglas-memory` has the two
doors; `douglas-work` has the manager that keeps jobs and answers in plain
words. Putting Retro Lab inside the voice pipeline would tie hours of disk
reading to a program that is restarted whenever Douglas is updated, and
would give the program that reads the web the permission to read raw
drives.

The two doors are the permission model. What only the owner may do
(removing a master, uploading, deciding what becomes of a damaged
acquisition) is not asked at Douglas's door at all, so nothing he reads on
a recovered disk can talk him into it.

## Cost

One more unit, one more installer (`douglas/retro-setup.sh`), and a hop
through `douglas-agent` and `deck-api` for the screens.
