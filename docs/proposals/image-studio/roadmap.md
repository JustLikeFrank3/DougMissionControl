# Roadmap, effort and decisions to record

**Status:** Planned. Nothing here is approved. See the [status legend](../../README.md#status-legend).
Each stage has an entry that needs Frank's yes and an exit that is a measurement or a passing test. Stages stop on a
failed exit; no stage's work is required to keep what runs today.

| Stage | Work | Needs approval | Exit |
|---|---|---|---|
| 0 | Read-only inventory (workstation both systems, Douglas, Silent Partner); this proposal reviewed | Run Step 0 | A report Frank has read; the GPU, link, drivers, anti-cheat and archive host are facts, not claims |
| 1 | Baseline on Douglas ([Step 1](benchmark-plan.md#step-1-baseline-on-douglas-before-anything-is-changed)) | Run read-only evals while a draw/edit runs | Baseline numbers on file |
| 2 | **Bake-off** on the workstation, Linux first: scratch installs of ComfyUI and sd.cpp CUDA in their own folders, no service, no firewall change; all workflows; determinism | Install into a scratch folder; fetch approved models | Decision on the backend, with G1, G2 and G5 measured |
| 3 | Engine adapter, template compiler, manifest, contract v2 in the repo, behind `GPU_ENGINES`; tests with a scripted card; nothing installed | Merge the code (no deploy) | Security and failure tests pass in the repo suites |
| 4 | `douglas-studio` on Douglas, a new kind in the ledger, owner ops through the agent and deck-api | Install on Douglas | Idle-safe; `draw`/`edit` unchanged; rollback by stopping one unit |
| 5 | Worker install on Linux; one end-to-end job; progress, cancel, requeue, same seed | Install the engine and worker | G4 and G5 on the real card |
| 6 | **Windows preemption**: presence gate, local lock, game launch tests with real games, frame-time capture | Install under Windows; launch games | G3 |
| 7 | Phone STUDIO page, Compute section, alerts | Release a phone build | Frank opens it: New, Queue, History, Assets |
| 8 | Native `image` tool and async delivery into the conversation | Enable on owner lines | Douglas submits and reports truthfully; no promise without a job |
| 9 | Archive to the Silent Partner | Confirm the host and its role | Acknowledged copy, verify, offline behaviour |
| 10 | PoC review against all go/no-go criteria | Frank's call | Continue, narrow, or stop |

Stage 2 is the cheapest place to stop if the card does not beat Douglas by enough. Stages 3 to 4 need no hardware and no
change to a running machine.

## Effort and operational complexity

**Estimates, low confidence**, in engineer-days of focused work, excluding waiting on hardware and Frank:
stage 0–2: 4–6; stage 3: 6–9; stage 4: 4–6; stage 5: 3–4; stage 6: 4–7 (the presence helper and game testing are the
unknowns); stage 7: 5–7; stage 8: 3–4; stage 9: 3–5; total about 32–48 days. The repo's conventions (scripted-hardware
tests, docs, status lines) are part of that.

Added operational load, if it proceeds: one service on Douglas (`douglas-studio`); one engine and a model tree on each OS
of the workstation (tens of GB each, **[unverified]** free disk); one pinned backend to update deliberately; one archive
job. Not added: Kubernetes, a message broker, a second scheduler, a new database server, or a cloud account.

## Deferred

Each returns only when a measurement justifies it. None is started by this proposal.

| Deferred | Trigger |
|---|---|
| General-purpose secondary LLM inference on the card | A measured need that the primary model on Douglas cannot meet; GPT-OSS-120B stays his primary, with no silent substitution |
| Embedding, reranking, memory consolidation offload | Memory benchmarks showing a latency or throughput problem that a card would fix end to end (current retrieval and reranking figures are in `docs/memory` and the backlog and do not show one) |
| Batch transcription on the card | Already built in the existing worker; its install and measurement are a separate decision |
| A second GPU worker, a real scheduler, a registry service | A second worker exists and queueing is measured to hurt |
| Hardware purchases | Only if G1 to G9 show an unmet requirement the existing card cannot meet |

## Open questions

- Silent Partner: what it is, its address, OS, storage, redundancy, and who maintains it.
- GPU, link type and speed, and the model disk: inventory.
- Owner-presence signal on Windows, from a service with nobody signed in.
- The ledger's schema and tries accounting: whether an attempt id fits the current rows or needs a migration.
- Result transport: the worker stream as JSON lines needs a blob message; confirm the ledger's piece storage handles it.
- Whether the two OS installs share models.
- Whether studio jobs may ever fall back to Douglas's iGPU.

## ADR drafts

These are drafts for the decisions directory, numbered from the next free number (0023 is taken). They are not accepted.

**0024: Images are the first use of the workstation's card, and extend the worker and ledger that exist.**
Decision: add one kind, `image`, to `douglas-gpu` and `douglas-compute`; build no registry, scheduler or broker.
Why: discovery, authentication, lanes, retries and the ledger exist and are tested. Cost: the ledger and fallback become
less transcription-specific; the contract grows (v2).

**0025: A generation request is a template and bounded parameters, never a workflow.**
Decision: versioned templates in the repo, an approved model manifest with hashes, a compiler in the engine; the backend's
own API is unreachable from outside the engine. Why: arbitrary graph execution is arbitrary code and file access.
Cost: new capability needs a reviewed template; some ComfyUI features are unavailable.

**0026: A job's seed is fixed at submit; an interrupted job restarts, and reproducibility is scoped to a build.**
Decision: no mid-generation checkpointing; requeue with the same job id, seed and template version; a result records
backend, build and hashes; a Vulkan fallback result is labelled as not the card's image for that seed. Why: diffusion has
no safe checkpoint contract and backends differ. Cost: lost seconds on each preemption.

**0027: The studio keeps assets by hash; an archive copy is acknowledged before an original may go.**
Decision: content-addressed immutable assets with provenance sidecars; archive push, acknowledged by hash; refuse new jobs
rather than lose or fabricate; deletes are tombstoned. Why: the same principle as masters (0003) and backups (0010).
Cost: a refusal when the archive is down and the disk is full.

**0028: Douglas has one native `image` tool; the same contract is offered over MCP separately and off by default.**
Decision: not added to `douglas-mcp`, which stays read-only. Why: its guarantee and token scope. Cost: a second small
server if other programs are to use it.
