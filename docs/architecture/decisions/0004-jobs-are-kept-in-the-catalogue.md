# 0004: Jobs are rows in the catalogue, run by the service itself

## Decision

A job (import, acquire, verify) is a row in the catalogue's `jobs` table,
run by a worker thread of `douglas-retro`. Asking for one returns at once
with its id. Progress is kept in the row. When the service starts, a job
that was running is put back in the queue and picked up where its kind
allows: an acquisition goes on from its recovery map, a copy starts again.

How many run at once is `RETRO_WORKERS` (1). The unit runs at idle I/O
priority and low CPU weight with a memory ceiling, files are read a
megabyte at a time, and what has been copied is dropped from the page
cache as it goes, so that imaging a 500 GB drive does not push the model
out of unified memory.

## Why

`douglas-work` keeps its jobs in files it passes to a fenced runner,
because its jobs run commands a model chose. These jobs run ddrescue and
`hashlib` with arguments the service made itself; there is nothing to
fence yet. Conversion of recovered documents (milestone 2) is different:
that parses hostile old files, and will run in the workshop's fence.

No queue product: one table and a condition variable are enough for one
machine, and survive a restart.

## Cost

Workers share the service's process, so a job cannot use more than the
unit's memory ceiling.
