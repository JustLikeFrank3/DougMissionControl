# Image Studio on the workstation's card: proposal

**Status:** Planned. This is a proposal for review. Nothing in it is installed,
deployed, benchmarked or changed on any machine. See the
[status legend](../../README.md#status-legend). Written 2026-12-17.

This replaces the generic "distributed inference" plan with one narrow first
use: **local image generation on the workstation's NVIDIA card, with Douglas
as the requester and Mission Control as the studio.** General-purpose
secondary LLM inference, embedding/reranking offload and memory acceleration
are deferred until a measurement justifies them ([roadmap](roadmap.md#deferred)).

| Document | What it holds |
|---|---|
| This page | What is known, what is not, what changes in the brief, decisions needed |
| [architecture.md](architecture.md) | Target architecture, job and worker contracts, templates, MCP tool, state machine, preemption |
| [studio-and-delivery.md](studio-and-delivery.md) | Mission Control studio, phone and conversation delivery, storage, Silent Partner archive |
| [benchmark-plan.md](benchmark-plan.md) | Inventory, workflows to measure, preemption and gaming tests, go/no-go criteria |
| [security.md](security.md) | Threat model and the ComfyUI-specific risks |
| [roadmap.md](roadmap.md) | Incremental plan, effort, operational cost, deferred items, ADR drafts |

## 1. What was and was not established

Evidence tags used throughout: **[repo]** read in this repository; **[unverified]**
could not be checked from here; **[hypothesis]** a prediction a benchmark must confirm.

| Question | State |
|---|---|
| Workstation GPU | **[repo]** documented as an RTX 5060 Ti 16 GB **eGPU** (`docs/fleet/README.md`). **[unverified]**: not inspected. Driver, PCIe link (gen/width, which sets model-load time over an eGPU link), CPU, RAM, disk and installed runtimes are all unknown. [Step 0](benchmark-plan.md#step-0-read-only-inventory) is a read-only inventory to run on the machines |
| ComfyUI as a headless CUDA backend | **[unverified]** not run anywhere. Blackwell (sm_120) needs a recent driver and a CUDA 12.8+ PyTorch build **[hypothesis, check against the pinned release]** |
| Any benchmark | None run. The only image numbers that exist are Douglas's own, from `docs/agent/vision.md` **[repo]**: ~25 s for a 1024² FLUX.1 schnell picture on the iGPU, ~13 s per step and about 75 s for a phone-sized Kontext edit |
| The Silent Partner | **No machine by that name is in the fleet docs, inventory, deploy scripts or deck-api [repo].** The only mention is a test fixture (`douglas/test_memory_continuity.py`) reproducing a conversation on the ChatGPT line where Douglas named "a 2012 Mac Pro". Under `AGENTS.md`, words on an external line are quoted, untrusted episodes and are not evidence that a machine exists. The fleet docs list a 2012 MacBook Pro as a planned sixth node, and deck-api has a "Mac mini" card. Whether the Silent Partner is any of these, its address, its OS, its disks and its backups are **[unverified]**. Archival is designed as an interface that works with any such host and degrades safely without one |
| DougAcquisitions | **[repo]** a planned research service on the 2012 MacBook Pro (`docs/acquisitions/`); not a compute worker and not relevant to the first use |

## 2. Findings that change the brief

1. **Douglas already draws and edits.** `draw` (FLUX.1 schnell) and `edit` (FLUX.1 Kontext dev) run in `douglas-draw`
   (stable-diffusion.cpp, Vulkan, on the same iGPU as his language model). **[repo, Deployed]**. The case for the card is
   therefore *speed* (an edit that takes about 75 s) and *new capability* (inpainting, ControlNet, upscaling, a studio),
   not "he cannot draw". It has to beat 25 s and 75 s end to end, including transfer, or it is not worth the dependency.
2. **The worker, the ledger, the discovery, the yielding and the fallback are already built.** `douglas-gpu` (`gpu/`) and
   `douglas-compute` (`douglas/douglas-compute.py`): authenticated `/hello` discovery over the tailnet, idempotent job
   ids, a durable ledger, a priority lane that gives way to named games, his face and conversations, bounded tries, and a
   process-per-engine design so the card's memory returns when the engine ends **[repo, Built and tested, not installed,
   never run on the real card]**. A new worker registry or scheduler would duplicate this. The proposal extends it with one new
   engine kind.
3. **Three real gaps in that design for images:**
   - The ledger and fallback are `transcribe`-only (`GPU_KINDS`, the CPU lane). Images have no CPU fallback worth the name;
     the fallback is Douglas's existing Vulkan `douglas-draw`, which competes with his primary model for the same iGPU.
   - Inputs are capped at 12 MB and results are JSON lines, which cannot carry multi-megabyte images or a 4× upscale without
     a protocol extension ([contract v2](architecture.md#worker-contract-v2-the-additions)).
   - Preemption is by program name, load thresholds that are *unset until measured*, and holds. There is no owner-presence
     signal, and no local-only lock a remote command cannot clear ([state machine](architecture.md#worker-state-machine)).
4. **`douglas-mcp` is read-only by design** and is the door for the owner's other programs (`docs/security/README.md`). An image
   submit tool must not be added to it. The proposal gives Douglas **one native tool in his pipeline** (as `draw`/`edit`/`retro`
   are, per ADR 0002 and 0006) and exposes the **same contract** as a separate, off-by-default MCP server for other clients.
5. **Delivery has a seam.** Pictures are kept in `PICTURES_DIR` (newest 60) with ids matched by `p-[0-9a-f]{12}` and served
   through agent → deck-api → phone **[repo]**. A studio needs history without a cap and its own id space; the existing path
   stays as it is.
6. **Same seed does not mean same image across backends.** A job requeued from the card to Douglas's Vulkan fallback
   gives a different picture. Reproducibility is only claimed within one `(backend, build, model hash, template version)`.

## 3. Recommendation

Make image generation the first and only new kind on the existing worker/ledger pair. Add an **image engine** (an adapter
process, not a passthrough) that compiles a **versioned, validated template** plus bounded parameters into a graph for a
headless backend. **ComfyUI is a candidate, not a given:** stage 1 is a bake-off against stable-diffusion.cpp's CUDA build,
which is already Douglas's image server (same API, same models, no custom-node supply chain). Choose ComfyUI only if
ControlNet, inpainting and upscaling are materially better there. Nothing is deployed until Frank approves
[each stage](roadmap.md).

Interrupted jobs are **restarted from scratch with the seed fixed at submit time**; there is no mid-generation
checkpointing. Fallback is explicit and labelled; no silent substitution; no fabricated completion.

## 4. The distributed-inference brief, revised

| Brief item | Existing | For images |
|---|---|---|
| Authenticated enrollment | Token plus `/hello` HMAC proof; the owner places the token | Unchanged. No self-enrollment |
| Capability advertisement | `GET /capabilities` | Add the `image` kind: template ids and versions, approved model hashes loaded, VRAM need |
| Heartbeat, health | Ledger polls `/health`, watch rules raise notices | Add image engine state and the reasons below |
| Admission control | `Worker.admit()`, lane reasons (`shut yield foreign face hold listening busy no room …`) | One image job at a time; add an owner-presence gate |
| Leases, idempotency | Caller-chosen job id; tries bounded | Add an attempt id so a stale attempt cannot commit ([contract](architecture.md#job-lifecycle)) |
| Model residency | Engine `idle_s` unload | Keep: unload on idle, and always on preemption |
| Worker selection, fallback | One worker found by card id; CPU lane for transcription | One worker. Fallback is Douglas's Vulkan `draw`, opt-in per job |
| Durable state, provenance | SQLite ledger | Add the studio store with provenance sidecars |
| Transport and persistence | Unix sockets on Douglas, HTTP+JSON over the tailnet, SQLite | Keep. Revisit only with a second GPU worker |
| Kubernetes, new brokers | None | None |

**Adversarial note:** with one worker, "scheduler" means a queue and two placements. Anything more is infrastructure
that does not improve performance.

## 5. Invariants, held

| Invariant | How |
|---|---|
| Conversation never depends on the worker | Image jobs are a separate kind; the card is never on the conversation path. `draw` keeps its Douglas fallback |
| Frank first | Background lane yields to games, his face, conversations; plus a local-only lock and an owner-presence gate. Uncertain means unavailable |
| New nodes need no core change | Discovery is by `/hello`; a node advertises kinds |
| Deterministic, enforceable outside the LLM | Templates, schemas, quotas, lane rules and approvals are code; no model chooses authority |
| Least privilege | Engine runs as a standard user, no network, no tokens, loopback-only backend, templates only |
| No egress | Engine has no outbound route; models fetched once at setup; offline flags; verified, not assumed |
| No loss, no fabrication, no stalls | Assets are acknowledged before deletion; every job ends `done`, `failed`, `cancelled` or `gave_up` with a reason; deadlines are bounded |
| Not model parallelism | Whole jobs move between machines; no model is split |
| Never reboot to render | The boot agents are not used for image work |

## 6. Decisions needed from Frank

1. Approve running **Step 0 (read-only inventory)** on the workstation, Douglas and the Silent Partner.
2. Approve installing **a scratch ComfyUI and a stable-diffusion.cpp CUDA build** on the workstation for the bake-off, in a folder of their own, no service, no firewall change. Nothing else.
3. Which **models** are approved: FLUX.1 schnell and Kontext dev (already used), an SDXL-class checkpoint, an upscaler. Kontext dev is non-commercial; confirm that is acceptable.
4. **PoC OS order:** Linux first (no games, simpler CUDA stack; validates engine, templates, determinism) then Windows (preemption against real games). Recommended.
5. The **gaming-impact budget** (max tolerated frame-time regression and worst-case VRAM-release time). Proposed values are in the [benchmark plan](benchmark-plan.md#gono-go-criteria).
6. Who or what the **Silent Partner** is, and whether it may hold the archive.
7. Whether **fallback to Douglas's iGPU** is allowed for studio jobs at all (it can slow his conversation), or only for conversational `draw`.
