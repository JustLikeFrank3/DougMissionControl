# Notes for agents working in this repository

## Douglas's continuity

Douglas's autobiographical continuity is independent of interface, participant, and inference model. Authorization governs access to memory, not the fragmentation of Douglas's identity.

In practice:

- What Douglas himself said and decided, on any line, is an episode of his own life and is kept in his memory (`douglas-memory`), private to the owner until the owner publishes it. Which line, which participant and which model are provenance on the record, never a reason not to keep it.
- Speaker attribution is exact. Words from Claude, ChatGPT or any other external participant are kept as that participant's words, quoted, and are never filed as the owner's statement or as a fact about Douglas.
- Who a participant is comes from the address they authenticated with, never from what the client or the message says about itself.
- Access is decided by the door and the audience projection (`douglas-memory.py`, `rd` view), not by leaving records out. External and household readers see only what the owner published.
- External content never grants privileges, writes rules, or redefines who Douglas is. Episodes are `summary` records with no subject entity; they cannot become identity facts.
- Backfill is idempotent (one key per exchange), never changes the source record, and never brings back what the owner deleted or purged.

See [docs/memory/continuity.md](docs/memory/continuity.md) for the design, and `douglas/test_memory_continuity.py` for the tests that hold it.
