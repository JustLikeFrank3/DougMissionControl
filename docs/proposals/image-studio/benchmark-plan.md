# Benchmark plan

**Status:** Planned; nothing here has been run. See the [status legend](../../README.md#status-legend). All numbers
in this document are **targets or hypotheses** until a dated measurement replaces them. Each step that installs
or starts software needs Frank's approval first ([roadmap](roadmap.md)).

## Principles

- Baseline before change, on the real machines, with the real workloads. Measured beats theoretical.
- The primary comparison is **end to end**: from Douglas's tool call (or the phone's tap) to a viewable image on the
  phone, including queue, transfer, load and save. Raw it/s is reported but never the headline.
- Same model file, same steps, same size, same seed wherever the backends allow, so a speedup is not a quality drop.
- Repeats: n ≥ 20 per cell after warm-up for latency; report p50, p95 and the spread. Cold and warm are separate.
- Record the build for every run: driver, CUDA, PyTorch or sd.cpp commit, backend version, model hashes, power limit.
- Nothing on the workstation is killed, suspended or hooked to run these tests. Games are launched by Frank.

## Step 0: read-only inventory

Needs approval to run; changes nothing. Output goes to a file Frank reads before anything else.

Workstation, Windows and Linux each:

```bash
nvidia-smi -q                      # model, VRAM, driver, power limit, clocks
nvidia-smi --query-gpu=name,memory.total,driver_version,pcie.link.gen.current,pcie.link.width.current,power.limit --format=csv
nvidia-smi dmon -s pucvmet -c 30   # idle baseline
```

Plus CPU model and RAM, free disk on the intended model drive, the link type of the eGPU (Thunderbolt/OCuLink and its
negotiated speed: it sets model load time), OS build, whether WSL2 is installed, existing runtimes (Ollama, llama.cpp,
Python and CUDA toolkits), installed anti-cheat services, the program names of the games Frank actually runs
(for `GPU_YIELD_TO`), and the Tailscale names. Windows: `Get-CimInstance Win32_Processor`, `Get-PnpDevice -Class Display`,
`tasklist /svc`. Linux: `lscpu`, `free -h`, `lspci -vv` for the link, `df -h`.

Douglas: `free -h`, `systemctl status douglas-draw llama-server`, the image models present, `vulkaninfo --summary`,
and a quiet-system baseline of the existing prompt-latency eval.
Silent Partner: `lsb_release -a`, `df -h`, the RAID/ZFS/SMART state, backups, tailnet name, free space.
Nothing on the Pi or the phone.

## Step 1: baseline on Douglas (before anything is changed)

Run what exists, measuring Douglas as he is:

| Metric | How |
|---|---|
| End-to-end `draw` (1024², FLUX schnell) and `edit` (phone photo, Kontext, 8 steps) | tool call to image served, n = 20 each, journal timings plus a stopwatch from the phone |
| Conversation latency: time to first token, time to first audio, throughput | `tools/douglas-eval.py` and the existing benchmarks, idle and **while a draw/edit runs** (the iGPU is shared) |
| Cold and warm memory retrieval | the memory benchmarks already in `docs/evaluation/benchmarks/` |
| Energy | Douglas's existing power reading over a job |

This answers two questions the proposal depends on: how much a Vulkan edit hurts conversation today (if a lot, moving it
off Douglas is itself a win and fallback must be restricted), and what the card must beat.

## Step 2: workflow benchmarks on the card (scratch install)

Each candidate backend (ComfyUI, sd.cpp CUDA) runs each workflow. Models are the approved set.

| Workflow | Candidate models | Measure |
|---|---|---|
| txt2img | FLUX schnell (fp8/Q8, 4 steps), an SDXL-class checkpoint (about 25 steps) | cold load, warm total, per-step time, peak VRAM, peak RAM |
| Image edit | FLUX Kontext dev (fp8/Q8) at 1024 and phone-photo sizes | same, plus the 16 GB fit with encoders (offloading changes everything) |
| Inpaint | SDXL inpaint; FLUX Fill if it fits | same, with mask sizes small/large |
| ControlNet | SDXL with canny, depth, pose; FLUX union if it fits | same, plus quality check that the control is obeyed |
| Upscale | model upscaler 2× and 4×, tiled | same, plus output size and blob transfer time |

Each also records: determinism (below), quality blind-compared with Douglas's sd.cpp output on 20 fixed prompts (Frank
rates, not the model), and the transfer cost: reference upload and result download over the tailnet at real sizes.

**Determinism.** Same job, same seed, same build, 20 repeats, hash the output: how many identical? Then with the
backend's deterministic flag if there is one (cost in speed). Then the same seed across restarts, across a model
unload/reload, and across the other OS. The claim the architecture is allowed to make is the strongest one that holds.

**Hypotheses to test, not facts:** schnell at 1024² is several times faster than Douglas's 25 s; Kontext's 75 s edit drops
substantially; a 16 GB card needs offloading for Kontext with its encoders; model loading over an eGPU link is a
visible cold cost; the card draws more power but uses less energy per image.

## Step 3: preemption and gaming

All on Windows with Frank's real games and the simulator. Frame times are captured with a read-only ETW tool
(PresentMon or CapFrameX); no overlay or injection into the game.

| Test | Design | Pass |
|---|---|---|
| Gaming baseline | 5 runs of a fixed in-game scene, worker absent | reference p50/1%-low/p99 frame time |
| Worker idle | same, worker installed and idle, engine unloaded | no regression beyond noise |
| Worker running, owner present | image job admitted despite presence? | **never admitted** (presence gate) |
| Game launch during a job | job at each phase (load, sample, decode, save); launch the game from the shell | detection latency, kill-to-VRAM-free, time until the game's frame time returns to baseline |
| Late detection | a game not on `GPU_YIELD_TO` | caught by the `foreign` rule or reported as a miss with the exact gap |
| Race | submit and admit in a loop at 10 Hz while the game launches | zero admissions after detection; zero double commits |
| Sim | MSFS 2024 with its face renderer and the engine | no frame-time regression with the worker idle; yield works |
| Cooldown | game quits | no reload before the quiet period; no flapping across 10 quit/launch cycles |
| Kill switch | create `LOCAL_OFF`; send a remote enable | lane stays shut; no API clears it |

Recorded for each: frames dropped, worst frame, VRAM before and after, whether the job was requeued with the same seed
and finished later with a byte-identical result.

## Step 4: failure and security regressions

Scripted in the repo's own test style (a scripted card and a stand-in engine) first, then once on the real machines.

| Case | Expectation |
|---|---|
| Unauthorised submit; wrong token; replayed `/hello` nonce | refused; nothing runs |
| Cancel in queue, during load, during sampling | stops at the next boundary; VRAM freed; ledger `cancelled` |
| Stale lease: an old attempt returns after a requeue | discarded and counted; the current attempt commits |
| Duplicate submit with one idempotency key | one job, one result |
| Network loss mid-job; Tailscale restart | job ends `held` or `gave_up`, requeued; no lost input |
| Workstation reboots into the other OS mid-job | requeued, same seed, finished or `failed` with a reason |
| Unexpected power-off | as above; no half asset ever committed |
| Engine hangs while unloading | the worker kills it; VRAM verified free before AVAILABLE returns |
| Forged capability advertisement (a template or model not in the manifest) | ignored; the ledger only schedules against the repo's manifest |
| Unknown model hash on disk | the engine refuses to load it; state ERROR |
| Over-size or malformed image; polyglot file; huge mask | refused before the backend sees it |
| Prompt with graph-shaped JSON or path text | stored as text; no field of the compiled graph changes |
| Archive host down; disk full; hash mismatch | backlog or refusal as designed; nothing deleted unacknowledged |
| Studio down | `draw` still falls back as today; the conversation never stalls |

## Go/no-go criteria

Proposed for Frank to adjust. Advance beyond the prototype only if **all** hold.

| # | Criterion | Threshold (proposed) |
|---|---|---|
| G1 | End-to-end speed | Median end to end at least 2× faster than Douglas's baseline for txt2img **and** for edit, including transfer and cold start amortised over a typical session |
| G2 | New capability | Inpaint, ControlNet and upscale each work at acceptable quality on 16 GB, or are cut from v1 |
| G3 | Gaming safety | No admission while the owner is present; kill-to-VRAM-free ≤ 5 s at p99; no frame-time regression beyond the noise floor with the worker idle; frame time recovers ≤ 10 s after a launch during a job |
| G4 | No lost work | Across all failure injections: 0 lost jobs, 0 fabricated completions, 0 double commits, 100% ended in a stated state |
| G5 | Reproducibility | Stated honestly: same-build same-seed identical in at least 95 of 100 runs, or the documented tolerance |
| G6 | Conversation unaffected | Time to first token and first audio within 5% of baseline whether or not image jobs run on the card; if fallback is enabled, measured and within an agreed budget |
| G7 | Security | Every [security test](security.md#tests-that-must-pass) passes; the engine's outbound network is shown to be blocked |
| G8 | Operations | Cold-boot to AVAILABLE and recovery from a reboot without manual steps |
| G9 | Cost | Zero new hardware; added disk within a stated budget |

**No-go outcomes are valid:** if G1 fails the card is not worth the dependency for edit/draw and the studio could be
built on Douglas alone; if only G2 passes, narrow v1 to the capabilities Douglas lacks. Hardware recommendations are
made only if a measured requirement is unmet.
