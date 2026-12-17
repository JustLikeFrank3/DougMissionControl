# Target architecture

**Status:** Planned. See the [status legend](../../README.md#status-legend). Evidence tags as in the
[README](README.md#1-what-was-and-was-not-established).

## Topology

```mermaid
flowchart LR
    subgraph clients["Requesters"]
        P["Phone: studio page, conversation"]
        D["Douglas: native 'image' tool in the pipeline"]
        M["Other programs: optional image MCP server (off by default)"]
    end
    subgraph douglas["douglas"]
        AG["douglas-agent (owner door)"]
        ST["douglas-studio (NEW): templates, quotas, history, provenance, assets"]
        CO["douglas-compute: ledger, leases, retries"]
        DR["douglas-draw: Vulkan fallback (exists)"]
        LLM["llama-server (primary model)"]
    end
    subgraph ws["workstation (dual boot)"]
        GW["douglas-gpu :9113 (exists)"]
        IE["image engine (NEW): adapter process"]
        BE["backend: ComfyUI or sd.cpp CUDA, loopback, no network"]
    end
    SP[("Silent Partner: archive copy (unverified host)")]
    P --> AG --> ST
    D --> ST
    M -. token .-> ST
    ST --> CO
    CO -- "tailnet, token, /hello proof" --> GW --> IE --> BE
    CO -. "only if the job allows it" .-> DR
    DR --- LLM
    ST -- "checksummed copy, acknowledged" --> SP
```

New: `douglas-studio` (one service on Douglas), one engine on the worker, one deck-api/phone page. Not new: the
worker door, the ledger, discovery, the lane, the watch, Prometheus and Grafana, the upload protocol of ADR 0019.

**Why a service of its own** and not more code in `douglas-voice`: the studio holds prompts and reference photos, so like
Secretary and Retro Lab it is a user of its own with its own sockets and holds none of the pipeline's keys. The pipeline
gets a door that submits and reads; it cannot read other principals' history or purge.

## Backend choice: a bake-off, not an assumption

| | ComfyUI (headless) | stable-diffusion.cpp, CUDA build | diffusers in a custom engine |
|---|---|---|---|
| Fits today's stack | New runtime, big Python/torch tree | **Already Douglas's image server**, same API and model files | New runtime |
| FLUX, Kontext, SDXL | Yes | Yes (in use) | Yes |
| ControlNet, inpaint, upscale | Strong ecosystem **[hypothesis]** | Present; quality and speed to verify **[hypothesis]** | Yes, more code |
| Attack surface | `/prompt` runs **any** graph; custom nodes are code; PNG metadata embeds the whole graph | Smaller, no node ecosystem | Ours |
| Same templates for fallback | No | **Yes**: one template contract for card and Douglas | No |
| Preemption hook | WebSocket step progress, `/interrupt`, `/free` | Process kill; per-step hook to verify | In-process |

ComfyUI is evaluated as asked, but the default if it does not clearly win on ControlNet/inpaint/upscale is
stable-diffusion.cpp: it removes a dependency, keeps the fallback in step with the card, and shrinks the security
assessment. The engine adapter hides the choice from everything above it.

If ComfyUI is chosen, it is held to: its own user; loopback on a random port per start; `--disable-all-custom-nodes` and no
Manager; **safetensors only** (no pickle checkpoints); model and input/output/temp directories pinned and separate; offline
flags set (`HF_HUB_OFFLINE`, `TRANSFORMERS_OFFLINE`); metadata embedding off or stripped before an image leaves the engine
(flag names to be checked against the pinned release); an outbound firewall rule by program, then *tested* not assumed.

## Templates, not workflows

Douglas, the phone and any MCP client never send a graph. They send `template` + `version` + parameters. A template is a
file in this repository: the graph for the backend, a JSON Schema for its parameters, and the model classes it accepts.

| Template (v1) | Backend work | Parameters (all bounded) |
|---|---|---|
| `txt2img` | FLUX schnell or SDXL-class | prompt, negative, seed, steps, cfg, size from an allow-list, model id, LoRA ids with strength |
| `edit` | Kontext dev | prompt, 1 reference image, seed, steps, size cap |
| `inpaint` | SDXL inpaint or FLUX Fill (VRAM permitting) | prompt, image, mask, denoise, seed |
| `controlnet` | SDXL + a ControlNet | prompt, control image, control type (enum), strength, seed |
| `upscale` | model-based upscaler (core node, tiled) | image, factor (2 or 4), model id |

Validation (in the studio, again in the adapter, and again by the backend's own limits):

- Prompts: length-capped, control characters removed, treated as data.
- Seed fixed at submit as an int in range; "random" is resolved **by the studio at submit** and stored, never at run time.
- Steps, cfg, denoise, LoRA strength, size (megapixel cap, multiples of 16) clamped by template. Out of range is refused, not clamped silently.
- Images: sniffed, decoded and **re-encoded** with Pillow (already a dependency), EXIF dropped, pixel and byte caps; masks must match.
- `model id` and `lora id` are keys into the **approved asset manifest**, never paths.
- No field carries a node id, class name, path, URL or filename; the compiler cannot be asked for one.

**Approved asset manifest** (`studio-models.json`, in the repo, reviewed like code): id, type (checkpoint, text encoder, VAE,
LoRA, ControlNet, upscaler), file name, SHA-256, size, licence, source, compatible templates, VRAM estimate (measured), status.
The engine refuses to load any file whose hash is not in the manifest; hashes are verified at setup and on first load after a
change. Models are fetched once by the owner at setup (the precedent set by the transcription model), never by the engine.

## Job lifecycle

The studio is the caller of the existing ledger. A job is one row in `douglas-compute`, kind `image`, id chosen by the
studio (so asking twice is asking once).

```mermaid
stateDiagram-v2
    [*] --> queued: submit (validated, seed fixed)
    queued --> leased: worker admits, attempt id issued
    leased --> running: engine loaded
    running --> done: result committed by the current attempt
    running --> held: lane closes (game, face, conversation, owner)
    held --> gave_up: lasting reason or hold too long
    gave_up --> queued: requeue, same job id, same seed (not a try)
    running --> failed: engine error (a try)
    failed --> queued: tries left
    failed --> [*]: tries spent
    queued --> cancelled: owner or Douglas cancels
    running --> cancelled: cancel at next step boundary
    queued --> fallback: owner allowed it, or deadline passed and the job said any
    fallback --> done: finished on Douglas, labelled with its backend
    done --> [*]
```

Rules, each with a test ([roadmap](roadmap.md#tests-that-must-exist)):

1. **Seed and template version are part of the job.** A restart reuses both. It does not resume.
2. **Only the current attempt commits.** The ledger issues an attempt id with each lease; a result from an older attempt, an
   older worker start id, or a job already `done` is discarded and counted (`stale_result`).
3. **Being told to wait is not a try** (existing behaviour); a game is not a failure.
4. **Placement is explicit per job:** `card_only` (default for studio jobs: waits up to a deadline, then asks the owner)
   or `any` (conversational `draw`, as today: Douglas does it at once if the card will not). A fallback result carries
   `backend: vulkan` and is never presented as the same image as the seed would give on the card.
5. **No job waits forever and none completes silently:** deadline per placement, then `failed: no place` with a reason the
   owner sees. Douglas is told the truth by the tool result, never "it is on its way" without a job id.
6. **Idempotency and dedup:** the studio derives the job id from `(principal, idempotency key)` for tool calls and from a
   client token for the phone; a double tap is one job.

## Worker contract (v2, the additions)

The existing contract (`V = 1`: `/hello`, `/health`, `/capabilities`, `POST /jobs`, `/jobs/cancel`, `/hold`, `/engines`,
`/metrics`; engines speak JSON lines with `boundary`/`go`/`stop`) is kept. Additions, all backwards compatible:

| Addition | Why | Notes |
|---|---|---|
| Kind `image` in `/capabilities` with `templates: {id: [versions]}` and `models: [{id, sha256}]` loaded or loadable | Discovery of capability without a core change | Advertised by the engine's `hello`, treated as data |
| `X-Params` carries `template`, `version`, bounded params, `seed`; the body is the reference image (or a small container of image+mask) | One job one body | Larger `MAX_BYTES` for kind `image` only (proposed 32 MB) |
| Result messages: `{"t":"progress","step":n,"of":N,"phase":"loading|sampling|decoding|saving"}` | Progress bar | Phase and step counts only; no ETA unless measured |
| Result messages: `{"t":"blob","name","bytes":N,"sha256"}` followed by raw bytes, or chunks with offsets | Images do not fit a JSON line | Hash checked by the ledger before commit |
| Optional `{"t":"preview"}` blobs (256 px JPEG, every N steps) | Previews | Off by default, owner switch, capped rate |
| Engine asks `boundary` **every denoising step**, not only per piece | Step-granular preemption | `stop` means interrupt then exit |
| `/health` gains `state` (below), `presence`, `local_lock`, `vram_free_mib`, `last_release_ms` | Compute UI and alerts | |
| `gave_up` and `held` reasons add `presence`, `local_lock` | | Both are "lasting" |

**Engine process rule (unchanged and important):** the only sure way to get VRAM back is for the process to end. Preemption
by a game is **kill**, not a graceful `/free`; user cancel and ordinary completion are graceful.

## Worker state machine

The worker's own lane reasons already exist (`shut yield foreign face hold listening busy no engine no room too large engine`).
The brief's named states are a **derived view** of them, added to `/health` as `state`; they are not a second mechanism
(mapping to be confirmed against `lane_state()` when implemented).

| State | Meaning here | Existing reason(s) |
|---|---|---|
| OFFLINE | No `/hello` (powered off, other OS, tailscale down) | not found by the ledger |
| AVAILABLE | Lane open, engine idle or unloaded | none |
| RESTRICTED | Open only for what the owner allowed (for example no previews, small sizes) or presence unknown | owner switch, new `presence` |
| BUSY | A job running | `busy` |
| DRAINING | Owner/Mission Control "drain": finish the job, take no more | `shut` (batch closed) |
| PREEMPTED | Gave way: stop, kill engine, VRAM freed | `yield`, `foreign`, `face`, `hold` |
| COOLDOWN | Quiet period after preemption before reloading | `listening` (`GPU_QUIET_FOR_S`, `GPU_LISTEN_S`) |
| ERROR | Engine will not start, driver fault, VRAM not released, hash mismatch | `engine`, `no engine` |

Gaps to close (design only):

- **Owner presence.** Starting a game needs the owner at the machine. Admit image work only when the owner has been idle
  for `IMAGE_AWAY_MIN` (proposal: 10 min) *and* no yield program is running. Windows idle time is not visible to a
  service in session 0; the existing worker runs with nobody signed in, so this needs either a tiny helper in the user's
  session that reports idle seconds (read-only, no hooks, no injection) or the WTS session API. **Unresolved, needs a spike.**
  If presence cannot be read, the state is RESTRICTED and image jobs wait. Uncertain means unavailable.
- **A local-only lock.** A file `LOCAL_OFF` beside `gpu.env` (and a desktop shortcut that creates it). While it exists the
  lane is shut and **no API, token or Mission Control command removes it**. The existing owner switch (`/engines`) stays;
  it can close the lane remotely but cannot override the lock. A remote "enable" is therefore never stronger than a local
  restriction.
- **Yield list and thresholds.** `GPU_YIELD_TO` is by program name (a game not on the list is missed) and the utilisation
  thresholds are unset until `tools/gpu-bench.py` measures them. For images the fail-safe is stricter: any process that
  holds the GPU and is not on a short *allow* list (our engine, his face, the desktop compositor) makes the lane
  `foreign`. Measure false positives before relying on it.
- **VRAM reserve.** Image engines can use most of 16 GB. `GPU_RESERVE_MIB` must leave room for the desktop and the
  game's first allocations, but a game launch while a 14 GB job is running is still contention for the detection
  latency. The presence gate, not the reserve, is the real protection; the reserve limits the damage.
- **Never touch his programs.** Detection is enumeration of process names and read-only NVML/`nvidia-smi`; nothing
  suspends, injects, hooks or lowers the priority of another process; no overlay, no driver tool beyond reads. This keeps
  clear of anti-cheat. The inventory step records which anti-cheat services are installed.

## Native Windows or WSL2

Native, **[hypothesis]**: WSL2 adds a second kernel, GPU-PV memory accounting that obscures VRAM release, a second
network edge and a path from a game-time hiccup into a VM. The worker is already Windows-native with a scheduled task.
Both systems of the dual boot need an install of the engine and the models (tens of GB each); Linux first for the bake-off
and Windows for the preemption proof. Whether the two installs share a model partition is an open decision (NTFS from Linux
is slower and fragile).

## MCP tool and Douglas's tool

One contract, two faces, both thin clients of the studio service:

| | Native `image` tool (Douglas) | Image MCP server (other programs) |
|---|---|---|
| Who | His pipeline on owner lines | A program the owner gives a token (none by default) |
| Gate | The pipeline's tool table per line; refused on lines without it (the ChatGPT line gets none) | Bearer token; origin-bearing requests refused; tailnet only |
| Identity | The line and speaker the pipeline authenticated | The token's principal; a token is never the owner |
| Ops | one tool, `op` = templates, submit, status, cancel, result, list (ADR 0002 style) | the same ops as MCP tools |
| Writes? | Submit and cancel only | Submit and cancel only |

**It is not added to `douglas-mcp`.** That server's guarantee is "nothing here writes" and its token is described as
"as good as reading what Douglas remembers". Merging would silently widen every holder of that token.

Tool ops (shape, not final):

- `templates()` returns approved templates, schemas and approved model ids, with limits. A reading.
- `submit(template, version, params, refs?, placement, idempotency_key)` returns `{job, state, seed}`. Refused with the
  reason if invalid, over quota, or the principal may not.
- `status(job)` returns `{state, phase, step, of, where: card|douglas, held_why?, attempt}`. No fabricated ETA.
- `cancel(job)` cancels at the next boundary and says so.
- `result(job)` returns metadata, asset ids and thumbnail ids. **Image bytes do not enter the model's context** (as today:
  he has not seen what he made unless he looks). Text read from an image, if he looks, is "what was seen", untrusted.
- `list(limit, cursor)` returns that principal's own jobs only.

Quotas: queued jobs per principal, jobs and megapixels per day, reference bytes per job, one running job on the card,
one on Douglas. Approvals ([ADR 0006](../../architecture/decisions/0006-what-needs-a-yes.md)): making a picture needs no
yes (as `draw` today); **deleting, purging, exporting off the house, or changing the approved model list** are owner-only
on the owner's screens and are never reachable from a tool.
