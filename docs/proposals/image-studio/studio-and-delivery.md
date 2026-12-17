# Studio, delivery and archive

**Status:** Planned. See the [status legend](../../README.md#status-legend).

## Mission Control studio

Follows the pattern PR #39 used for DOUGLAS PAPERS: owner-only ops added in three places (the service, `douglas-agent`'s
owner door, `deck-api`), then a page in the phone app and later a panel surface. The studio reads and writes through the
agent and deck tokens the phone already holds; it adds no new credential for the phone.

**Phone page: STUDIO** (burger menu), four views:

| View | Content |
|---|---|
| New | Template picker (templates the worker advertises right now), model picker limited to the approved manifest with its licence line, prompt, size, steps, **seed** (fixed number, "new random" resolves immediately and shows the number), references from the camera roll or an earlier asset, placement (card only / any) |
| Queue | Each job: state, phase, step n of N, where it runs (card or Douglas), why it is held ("a game is running"), cancel. No ETA unless measured for that template |
| History | Grid of thumbnails, newest first, no 60-picture cap, filters by template, model, tag, archive state. Detail shows the full parameters, seed, template version, backend, build, model hashes, timings |
| Assets | Pin, tag, rename, "rerun with the same seed" (exact request), "vary seed", compare two, save to Photos or share (the owner's own action), delete |

Rerun and "same image" claims are shown honestly: the detail view says *reproducible on the card build X* or *made on
Douglas's Vulkan; a rerun on the card will differ*.

**Panel (later):** a STUDIO tile on the DOUGLAS surface: queue length, current job's phase, last thumbnail.

**Compute section** (extends the existing THE CARD page and Prometheus/Grafana, which already read GPU temperature,
utilisation and VRAM; no new stack):

| Metric | Source |
|---|---|
| Worker `state`, heartbeat age, system (Windows/Linux), presence, local lock | `/health` |
| Engine and loaded model hashes, load and unload ms, `last_release_ms` | engine messages |
| Queue depth, running job, step rate, jobs per hour, p50/p95 total time by template | ledger |
| Preemptions by reason, requeues, fallbacks, stale results discarded, hash mismatches | ledger and worker counters |
| GPU util, VRAM, temperature, power; energy per image = ∫P dt over the job | NVML via the existing exporter |
| Archive backlog, last acknowledgement age | studio |

Alerts distinguish **shortage** from **scheduling failure**, using the watch's existing rules (rules only, no model):

| Alert | Meaning | Severity |
|---|---|---|
| Queue older than N min while worker is `PREEMPTED`/`COOLDOWN` | Waiting for Frank. **Not a fault** | none, shown as info |
| Queue older than N min while worker is `AVAILABLE` | Scheduling failure | warning |
| Job `failed` twice on the same template | Engine or template bug | warning |
| `last_release_ms` over budget, or VRAM not freed after kill | Preemption safety | critical |
| Stale result discarded, hash mismatch, unknown model hash | Integrity | critical |
| Archive unacknowledged for 24 h or store over 80% | Storage | warning |

## Delivery

**Conversation.** One existing precedent, reused: an edit already runs behind the conversation. Douglas answers at once
with the real job id, and the picture arrives later as a line of his own on the same screens (`edit`'s flow in
`docs/agent/vision.md`). The tool result tells him the truth about state, so he cannot say "on its way" without a job.
The program's existing check that catches a promised picture with no tool call stays on.

**Phone.** Ids are `s-<12 hex>`, a new id space; the existing `p-…` regex and `/api/douglas/picture` are not loosened.
New owner-only route `GET /api/douglas/studio/asset?id=&size=thumb|view|original` through the agent to the studio, with
the same body-size and type checks as the picture relay. A finished job also uses the existing push path (page text is
fixed and carries no prompt); whether it fires is an owner switch, off by default.

**DougVoice** has no screen: he says where to look, as today.

**Existing draw/edit stay as they are** until the studio's [go/no-go](benchmark-plan.md#gono-go-criteria) passes. Then
`draw` may call the studio with `placement: any` so there is one path, and the Douglas Vulkan server remains the fallback.

## Storage

`douglas-studio` is a user of its own; its folder is `0700`; the pipeline cannot read it.

- **Assets:** content-addressed by SHA-256, immutable (the ADR 0003 pattern for masters); thumbnails derived.
- **Provenance sidecar** per asset, JSON: job id, attempt, principal and line (attributed exactly, never conflated with
  words from Claude, ChatGPT or others), tool or UI origin, template and version, parameters, seed, model and LoRA ids and
  hashes, backend and build (engine version, driver, CUDA, PyTorch or sd.cpp commit), worker id and start id, timings,
  placement and whether it fell back, input asset hashes, output hash, created time. Prompts are stored here (needed to
  reproduce) and are **not** written to the journal; journals keep ids, sizes and timings, as the rest of the house does.
- **History** in SQLite beside it (queries, tags, pins, archive state). A deleted asset is purged and **never comes
  back**, including from a restore or an archive sync; a tombstone keeps the hash so a sync cannot resurrect it.
- **Embedded metadata:** the delivered file carries none of the backend's embedded workflow or prompt (stripped in the
  engine); the sidecar is the record.
- **Retention:** reference images and intermediates are deleted with the job's inputs (72 h, the ledger's existing
  keep), unless the owner pins the reference. Outputs are kept until the owner deletes them. The budget is a byte count
  with its own allowance, so studio assets never crowd out other data and are not crowded out by it (the same principle
  AGENTS.md applies to episodes).
- **Memory:** studio assets and prompts are *not* memories. What the owner said to Douglas in the conversation stays an
  episode as `AGENTS.md` describes; the studio does not write facts about Frank from his prompts.

## Archival on the Silent Partner

**First, the host is unverified** ([README](README.md#1-what-was-and-was-not-established)). The design assumes only:
an always-reachable Linux host on the tailnet with spare disk. If it is not, nothing else in this proposal depends on it.

| Aspect | Design |
|---|---|
| Direction | Douglas pushes. The archive host holds no credential into Douglas and runs nothing of ours but a receiver |
| Protocol | Reuse ADR 0019's upload (begun with the checksum, sent in pieces, each answered with how much arrived, ended into a check that refuses a mismatch), or `rsync` over a key restricted to one directory (`restrict,command=`), whichever the host supports. No new daemon on Douglas |
| Unit | Asset file plus sidecar, SHA-256 manifest per day |
| Acknowledgement | Archive host returns the hash it computed on the stored bytes. Douglas marks the asset `archived` only on a match |
| Deletion | Douglas never deletes an original that is not acknowledged. After acknowledgement, originals may be evicted from Douglas oldest-first when over budget, keeping thumbnails and sidecars |
| Offline archive | Backlog grows to the budget; then **new studio jobs are refused with a stated reason** rather than evicting unarchived work or lying about completion |
| Integrity | Periodic verify (re-hash a sample); manifest signed with a studio key so tampering on the archive host is detectable |
| Privacy | Archive stays on the tailnet. Reference photos are not archived unless pinned. Nothing is sent outside the house, including to any cloud storage |
| Authorization | Only the owner's screens browse the archive; household and external readers see only what the owner published |
| Restore | A "restore asset" op re-fetches by hash and verifies; deleted (tombstoned) hashes are refused |
| Failure | Archive host down, disk full or hash mismatch raises a watch notice; none blocks conversation |

**Adversarial:** an archive is a second copy of private images on another machine. If the Silent Partner's disks are
not redundant or backed up, "archived" means "copied once". The inventory step records its storage layout; the owner
decides whether one copy counts.
