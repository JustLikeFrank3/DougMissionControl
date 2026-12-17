# Security assessment

**Status:** Planned (a design review, not an audit of running code). See the [status legend](../../README.md#status-legend).
It extends [docs/security/README.md](../../security/README.md); nothing here weakens a rule there.

## Trust boundaries

```mermaid
flowchart LR
    O["Owner screens (deck + agent tokens)"] --> S["douglas-studio (own user)"]
    D["Douglas pipeline: native tool, per-line table"] --> S
    X["Optional image MCP: own token"] -.-> S
    S --> C["douglas-compute ledger"]
    C -- "tailnet + worker token" --> W["douglas-gpu (standard user)"]
    W --> E["image engine (no network, no tokens)"]
    E --> B["backend on loopback"]
    S --> A[("Archive host")]
```

Authority lives in code at each arrow, never in a model's output. Who a principal is comes from the socket or token that
authenticated, not from what a message or client says about itself.

## Threats

| Threat | Mitigation | Residual |
|---|---|---|
| Rogue worker enrollment | Enrollment is the owner placing a token; `/hello` proof; a machine is known by its card id; no self-registration | A stolen token enrolls an impostor; revoke by rotating |
| Forged capability advertisement | The ledger schedules only templates, versions and model hashes present in the repo's manifest; the advertisement is data, bounded and never read for where it may run | An impostor can advertise and then drop work; bounded tries and deadlines contain it |
| Unauthorised job submission | Studio doors are sockets and tokens; the native tool is in the per-line table; the ChatGPT and household lines get no tool; per-principal quotas | Owner token compromise is owner compromise |
| Arbitrary workflow execution | Not offered. No field takes a graph, node, class, path or URL; the backend's own `/prompt` is reachable only from the engine on loopback | Any local process can reach a loopback port. See "workstation compromise" |
| Persistent prompt injection via worker results | Results are images and numbers. Any text from an image (vision words, OCR) is handed to the model as "what was seen", marked untrusted, and never raises a tool, a yes, a rule or an identity. Provenance is not memory | A generated image can carry text that is visibly instruction-like; the same as any picture today |
| Stale or replayed results | Attempt id, worker start id and job state checked at commit; result hash checked | None known if the tests pass |
| Cross-participant exposure | History and assets are per principal; owner-only studio ops; household and external readers see only what the owner published; provenance records line and speaker exactly | A shared device |
| Unauthorised archive access | Archive host holds nothing that reaches Douglas; the owner's screens only; restricted key | Disk theft; assets are not encrypted at rest (as with Secretary's folder) |
| Workstation compromise | The worker is a standard user, holds none of Douglas's tokens, keeps nothing, may only reach this ledger; the ledger treats results as data and never trusts a worker's statement about itself | Whoever owns the workstation sees the prompts and references sent to the card. Mark sensitive jobs private (below) |
| Worker impersonation, credential theft | HMAC proof of the token without showing it; tokens in root-only files; rotation | Token on a compromised workstation |
| DoS against primary inference | Images are a separate kind; one job at a time; the lane gives way to conversation; quotas; fallback to Douglas off for studio jobs by default; measure iGPU contention | Conversational `draw` on the iGPU already shares the card with the language model; baseline measured first |
| Accidental external transmission | No cloud inference, no hub downloads at run time; outbound blocked for the engine and **tested**; PNG metadata stripped; archive on the tailnet only | A mistake in a host firewall rule; hence the test, not the rule, is the evidence |
| Egress by prompt (ADR 0022) | Image prompts are never used to compose a web lookup; the studio has no lookups. A prompt typed by the owner is the owner's | None new |

## Backend-specific risks (ComfyUI, if chosen)

| Risk | Control |
|---|---|
| `/prompt` accepts any graph | Loopback only, random port per start, reachable by the engine; users and tokens never see it |
| Custom nodes are code | `--disable-all-custom-nodes`; no Manager; the node set is the core set at a pinned release; any later node is a reviewed addition, hashed |
| Pickle checkpoints execute code | safetensors only; the manifest lists hashes; the engine refuses anything else |
| Embedded workflow and prompt in output PNG | Stripped in the engine before the file leaves it; the sidecar is the record |
| Filename and path handling in load/save nodes | The compiler writes the filenames; user text never reaches one; directories are separate and per job; emptied after every job (as the worker already does for its temp folder) |
| Network on first run (model or template fetch, update checks) | Offline environment flags, no outbound route for the engine user, verified once with a packet capture and repeatedly by a test (the ORT telemetry check in the security notes is the precedent) |
| Dependency drift | Pinned versions and lock file; install only by a script in this repo, run by the owner |
| Safety filter on outputs | Not a security control. Out of scope unless the owner wants one |

## Privacy classes

| Class | Examples | Where it may run |
|---|---|---|
| Open | A typed prompt, no reference | Card or Douglas |
| Reference from the owner's phone | A photo the owner chose | Card by default, owner can mark private |
| **Private** | Camera frames, anything from memory or records, a person's recording | **Douglas only**, via `douglas-draw`. The ledger's existing rule: a private job never leaves Douglas |

Reference images are kept only as long as the job unless pinned; the card keeps nothing after a job (its temp folder is
emptied and the engine process exits). The studio's own history is owner-only.

## Egress

The existing requirement stands: nothing leaves the house except what ADR 0022 already allows, and nothing in this
design needs it to. Image work makes no lookups. Any future feature that wants a web reference image, a model download
or a cloud upscaler is outside this proposal and would need its own ADR and the owner's yes.

## Tests that must pass

Authorization (each door, each principal); no graph accepted; schema bounds; model hash enforcement; unknown
model refusal; outbound-blocked proof from the engine user; PNG metadata stripped; stale attempt discarded; idempotent
submit; cancel at each phase; local lock not clearable remotely; presence gate refuses; private job never reaches the
card; archive acknowledgement before deletion; tombstone prevents resurrection; fallback labelled; every failure ends
in a stated state; journal has no prompt text. Written in the existing style (scripted card, scripted engine, real
ledger and installers) so they run in `tests/` and the suites that already gate merges.
