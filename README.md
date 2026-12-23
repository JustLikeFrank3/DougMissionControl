<p align="center">
  <img src="docs/assets/douglas/face.gif" alt="Douglas's robot face animating: it glances about and blinks behind a metal shutter while its antennas sway, turns attentive when addressed, then shows listening, thinking and speaking poses, brief amused and curious expressions, and settles back to rest" width="300"><br>
  <sub>His face between words, as the panel draws it (recorded from the deployed face code, states set by hand)</sub>
</p>

# DougMissionControl

**Douglas is a private, local-first AI assistant that runs a small home fleet.
He has a persistent memory, a dry wit, and very firmly limited authority.**

He lives on a 128 GB AMD mini-PC on the home network, talks through a
Raspberry Pi satellite in the room, shows up on a 2560×720 touch panel and a
phone, can read code and fix bugs in a fenced sandbox, keeps an archive
built to recover files from decades-old disks, and (since December 2026) is interviewed at intervals
by ChatGPT about who he thinks he is. It all began as a way to say *"Alexa,
flight sim bootup"* and have a dual-boot PC wake from off into Windows and
launch the simulator.

![The DOUGLAS surface of the Flight Deck panel: hold to talk, a conversation in which Douglas says he has no record of a person he was asked about and answers date and time questions, and live meters for the model server on his own machine](docs/assets/douglas/panel.png)

*The DOUGLAS surface on the running 2560×720 panel, captured 8 December 2026,
with a personal name covered. Asked about someone he had no record of, he said
so instead of making someone up. The meters on the right are live readings
from his own machine between turns. Every picture in these docs is listed,
with where it came from, in the [asset catalogue](docs/assets/README.md).*

> "The name is a handle, not a biography."
> — Douglas, asked by ChatGPT what his name means ([The Douglas Papers](#the-douglas-papers))

## Why it exists

The design goal is an assistant that is useful because of what it can *see*
(the fleet, his own machine, a memory that persists, the owner's code and
records) and safe because of what it *cannot do*: act on any of it without a
program, a permission or a human **yes** standing in the way. The phrase used
throughout the design is **broad visibility, narrow authority**.

Three things make the architecture distinctive:

1. **The program decides; the model only words the answer.** What a message
   needs (a lookup, a search, a repository, a memory, another look at a
   photo) is settled by narrow one-word questions to the model, which it
   answers reliably. Each routing question has a measured accuracy. The
   program then does the work and hands the model the results.
2. **Authority lives in the operating system, not the prompt.** Memory has
   separate Unix-socket "doors" for Douglas, the owner and read-only clients.
   Workshop jobs run under Landlock in an empty network namespace.
   Off-switches are written by a service Douglas cannot reach. Nothing he
   reads can approve anything.
3. **Everything says what is proven.** Each subsystem records whether it was
   shown by unit tests, against stand-ins, with real programs, or on real
   hardware, and the docs repeat that distinction.

## What he can do

Status key: ✅ deployed · 🟡 deployed, not yet validated on real hardware ·
🔧 built and tested, not installed · 📐 planned. Full legend in
[docs/](docs/README.md#status-legend).

| | Capability | |
|---|---|---|
| ✅ | **Voice**: push-to-talk satellite, Whisper STT, Kokoro neural TTS with Piper fallback; his voice can play on the workstation's speakers | [voice](docs/voice/README.md) |
| ✅ | **Persistent memory**: attributed facts (owner / said / observed / inferred), conflict-aware updates, owner correction and purge, recall by words *and* meaning | [memory](docs/memory/README.md) |
| ✅ | **Lookups and web search**: weather, news, Wikipedia, page reading, Brave Search, with an exfiltration guard once private material is in a conversation | [research](docs/acquisitions/research.md) |
| ✅ | **The workshop**: clones GitHub repos, answers from the code with checked citations, fixes issues as fenced jobs, pushes only on a yes | [workshop](docs/agent/workshop.md) |
| ✅ | **Vision**: reads photos and zooms into the part asked about; draws (FLUX.1 schnell) and edits (FLUX.1 Kontext) | [vision](docs/agent/vision.md) |
| ✅ | **One Douglas on every line**: voice, panel, phone, Open WebUI, VS Code (including agent mode), MCP, and a restricted ChatGPT connector | [lines](docs/agent/lines.md) |
| ✅ | **Fleet awareness and notices**: reads every machine's health; a rule-based watch raises notices with no inference cost | [observability](docs/operations/observability.md) |
| ✅ | **Approvals and off-switches** on the owner's screens; a page to the owner's phone for a pending change | [approvals](docs/security/approvals.md) |
| ✅ | **Cameras** (DougRing): looks through the household's Ring cameras on request, through Ring's official platform; keeps nothing | [DougRing](docs/agent/dougring.md) |
| ✅ | **Secretary Mode**: records meetings with explicit consent, transcribes locally, writes a synopsis with each claim checked against the source | [secretary](docs/voice/secretary-mode.md) |
| ✅ | **His face**: a portrait animated by his own voice, rendered on the workstation GPU | [avatar](docs/avatar/README.md) |
| ✅ | **Voice-driven dual boot**: Alexa → Pi → WOL / UEFI BootNext → the right OS → greeting → game | [boot](docs/boot/README.md) |
| 🟡 | **Retro Lab**: images old drives, floppies and cartridges into a content-addressed archive; recovers HFS/HFS+/APFS/FileVault/Amiga/FAT/NTFS/ext; converts, searches, and runs old machines in emulators | [recovery](docs/recovery/README.md) |
| 🟡 | **A lamp that shows what he is doing** (DougBeacon): a WLED lamp follows his state by itself, with recording above everything; set by hand, tested and dimmed from the panel | [DougBeacon](docs/fleet/dougbeacon.md) |
| 🔧 | **Wake word** ("hey jarvis" stand-in) and a single owner for the room's microphone | [wake word](docs/voice/wake-word.md) |
| 🔧 | **The workstation's GPU as a fleet resource**, with resumable jobs that fall back to CPU | [GPU](docs/inference/workstation-gpu.md) |
| 📐 | **DougAquisitions**: a research node and recovery station on a 2012 MacBook Pro | [acquisitions](docs/acquisitions/README.md) |

### In pictures

![DECK: no boot in flight, GPU temperature, utilisation and VRAM with a rolling chart, the event log, and six fleet cards, one of them offline](docs/assets/flight-deck/deck.png)

*DECK, the fleet at a glance. Live, 8 December 2026; addresses covered. [Flight Deck surfaces →](docs/flight-deck/surfaces.md)*

![The DOUGLAS surface on the real panel with the face set to ALWAYS: the robot portrait above HOLD TO TALK, and Retro Lab's jobs running in the middle](docs/assets/douglas/panel-face.png)

*His face on the real panel, while Retro Lab works. [Avatar →](docs/avatar/README.md)*

![RETRO LAB, JOBS: an APFS partition image brought into the archive, and an old 932 GB laptop drive being imaged at 10.6 MB/s with about 18 hours to go](docs/assets/recovery/retro-lab-jobs.png)

*Retro Lab reading its first real legacy drive. Live; serial number covered. [Recovery →](docs/recovery/README.md)*

## Architecture

```mermaid
flowchart LR
    subgraph clients[" "]
        direction TB
        ALX[Alexa]
        PH[Phone · iOS app]
        GPT[ChatGPT]
        ED[VS Code]
    end
    subgraph N1["node1 · Pi 4B · Mission Control"]
        DECK[deck-api + touch panel]
        ORCH[boot orchestrator]
        RING[dougring]
    end
    subgraph DG["douglas · Ryzen AI Max+ 395 · 128 GB"]
        PIPE[douglas-voice<br/>orchestration]
        LLM[llama.cpp · Vulkan]
        MEM[(memory<br/>SQLite · FTS5 · vectors)]
        TOOLS[workshop · Retro Lab ·<br/>secretary · draw · speech]
        AG[douglas-agent<br/>watch · owner door]
    end
    subgraph WS["workstation · dual boot · RTX 5060 Ti"]
        AGENTS[boot / sim / media agents]
        FACE[avatar renderer]
    end
    DV[dougvoice · Pi Zero 2 W]

    ALX --> ORCH --> AGENTS
    PH --> DECK --> AG --> MEM
    DECK --> AGENTS
    DV <--> PIPE
    GPT -- Funnel · read-only line --> PIPE
    ED --> PIPE
    PIPE --> LLM
    PIPE --> MEM
    PIPE --> TOOLS
    PIPE --> FACE
    PIPE -- camera token --> RING
```

Every arrow is token- or socket-guarded. The only endpoint published to the
internet is ChatGPT's line, which can read memory and do nothing else. The
full topology, port map and service boundaries are in
[architecture](docs/architecture/README.md).

### The fleet

| Node | Hardware | Responsibility |
|---|---|---|
| **douglas** | GEEKOM A9 Mega · Ryzen AI Max+ 395 · 128 GB unified memory (110 GB GPU-addressable) | The assistant: inference, memory, tools, recording, Retro Lab |
| **node1** | Raspberry Pi 4B 4 GB · Corsair XENEON Edge touch panel | Mission Control: orchestration, panel, phone backend, Alexa bridge, camera broker |
| **workstation** | Dual-boot Windows 11 / Ubuntu · RTX 5060 Ti 16 GB | Flight sim and games; his face; spare GPU capacity |
| **dougvoice** | Pi Zero 2 W + Whisplay HAT (mics, speaker, LCD, button) | Ears and mouth in the room: a Wyoming satellite, no inference |
| **phone** | iPhone | The owner's remote: web page or native app, push notifications |

More in [fleet](docs/fleet/README.md).

## Technology

| Layer | Stack |
|---|---|
| Inference | llama.cpp on Vulkan/RADV (gfx1151); deployed model Nemotron 3.5 Super VL (vision-capable), configurable GGUF; EmbeddingGemma 300M on CPU; FLUX.1 schnell / Kontext via stable-diffusion.cpp |
| Speech | faster-whisper, Kokoro-82M (onnxruntime, telemetry disabled), Piper fallback, Wyoming protocol, openWakeWord |
| Services | Python 3 (core services use the standard library only), SQLite with FTS5, about 30 systemd units with sandboxing, Landlock, `openat2(RESOLVE_BENEATH)` |
| Interfaces | Model Context Protocol (server and client), the OpenAI-compatible `/v1` API, Server-Sent Events, Open WebUI, Continue |
| Front ends | Vanilla-JS ES modules in a Chromium kiosk; Expo / React Native (TypeScript) iOS app with APNs |
| Workstation | C# / .NET SimConnect agent for MSFS 2024, DDC/CI, WASAPI and PulseAudio loopback, PowerShell, UEFI `efibootmgr` / `bcdedit` |
| Network | Tailscale (MagicDNS, `serve`, Funnel), Wake-on-LAN, fauxmo (Wemo emulation) |
| Avatar | Ditto talking-head on TensorRT |
| Recovery | GNU ddrescue, libfsapfs / libfvde, The Sleuth Kit, LibreOffice, ImageMagick, FFmpeg, Tesseract, QEMU, FS-UAE, RetroArch, Basilisk II |

## Memory and orchestration

Douglas's memory is a separate service with **no network and its own user**.
It stores sentences, each with a kind, a subject, a source (`owner` > `said` >
`observed` > `inferred`), a confidence, a time and the model that wrote it.
On every message the pipeline recalls what bears on it (full text and
embeddings fused by reciprocal-rank fusion) and hands it over as bracketed
*notes*, labelled as information rather than instructions. "Remember" and
"forget" are settled by the program. A forget is read back and done only on a
yes. A newer fact replaces an older one only from an equal or firmer source,
and the replaced fact is kept for the owner to restore. Finished
conversations are distilled into memories only from the person's own words,
never from what Douglas or a web page said. →
[memory](docs/memory/README.md) · [agent orchestration](docs/agent/README.md)

## Observability

There is deliberately no metrics stack. The panel shows **latest readings
only**; sparklines live in browser memory and die with the page. Douglas's
watch runs every 20 seconds and holds his machine and the fleet against a
handful of rules (a satellite not answering, temperature, disk, a service
down or restarting, overdue tasks). It raises a **notice** only after a
finding has held for that rule's time, so a flickering reading raises
nothing, and no model is asked. Notices appear on every screen, are
mentioned in conversation when enabled, and can be spoken aloud outside quiet
hours. The journals record events, never conversation text. →
[observability](docs/operations/observability.md)

## The Douglas Papers

**An ongoing longitudinal study of machine self-description.** At intervals,
ChatGPT interviews Douglas through a restricted connector: what his name
means, what would count as continuity, whether a copy of him would be him,
how to tell a revised opinion from a memory failure. Every exchange is kept
word for word on Douglas with per-call inference metrics. After each
conversation Douglas writes a first-person journal entry, which is the only
thing he carries from one interview to the next.

The study keeps three layers apart: the **engineered personality** (his dry,
understated persona is in the system prompt, and his history is seeded as
reviewed facts), the **observed behaviour** (timestamped transcripts and
metrics), and **interpretation**. It makes no claim about consciousness. A
consistent self-description is the expected result of the engineering, so it
serves as the baseline. What the study watches for is what is unscripted.

First findings (3 conversations, 12 exchanges, December 2026):

- Across sessions he recalled the first interview **from his journal**, said
  that was the source, and noted that his reply "sounded like a file reading
  itself aloud".
- Asked how his own image editor works, which his capability record does not
  say, he answered "I don't know" rather than inventing a mechanism.
- Before the recorder existed, the connector lost conversation context
  between calls and he **invented a codename, a date and two cities**. The
  remediation (returned conversation ids, a 24-message memory window, and
  "supply none of what you cannot see") came first, and the recorder was
  built straight after.
- Median turn latency was 15.2 s. Memory-consulting turns were the slowest,
  and their answer pass almost never hit the prompt cache.

→ **[The Douglas Papers: purpose, method, findings, limitations](docs/research/README.md)**

## Quick start

There is no single install: each machine is provisioned from its own
checkout. The order that works:

```bash
# 1. The boot chain (Windows, then the Pi, then Linux): see docs/boot/setup.md
powershell -ExecutionPolicy Bypass -File windows\setup.ps1 -PiHost user@192.168.1.51 -AdapterName Ethernet
PI_HOST=user@192.168.1.51 PI_LAN_IP=192.168.1.51 WS_LAN=192.168.1.50 WS_MAC=AA:BB:CC:DD:EE:FF \
    WS_BROADCAST=192.168.1.255 LINUX_SSH=user@192.168.100.1 ./pi/setup.sh
sudo ./linux/setup.sh 'ssh-ed25519 AAAA… flightsim-boot@pi'

# 2. The panel on the Pi
./pi/display-check.sh && sudo ./pi/setup-display.sh && sudo ./pi/setup-deck.sh

# 3. Douglas, from bare Ubuntu Server 24.04 (reboot, add a model, rerun)
sudo TS_AUTHKEY=tskey-… ./douglas/provision.sh
sudo ./douglas/memory-setup.sh && sudo ./douglas/switch-setup.sh   # and the other optional parts

# 4. DougVoice, on the Pi Zero
sudo DOUGLAS_AGENT_TOKEN=<from Douglas> ./dougvoice/setup.sh
```

Addresses are examples. Step-by-step guides:
[boot setup](docs/boot/setup.md) · [provisioning Douglas](docs/fleet/douglas.md)
· [DougVoice](docs/voice/dougvoice.md) · [deployment and updates](docs/operations/README.md).

To run the tests, with no hardware needed:

```bash
bash tests/test_*.sh                  # shell, node and .NET suites (skip cleanly if a tool is absent)
for t in $(git ls-files '*test_*.py' | grep -v '^tests/'); do python3 "$t" || echo "FAILED $t"; done
cd phone && npm test                  # the iOS app's logic
```

## Engineering metrics

Verified on 2026-12-08 against this commit, unless a date says otherwise.

| Metric | Value | Source |
|---|---|---|
| Python services and tools | 52 files, ~52,000 lines | `git ls-files` |
| Python test code | 60 files, ~30,000 lines | `git ls-files` |
| Test suites run for this page | 73 suites (60 Python, 13 shell): 0 failures, about 4,300 checks; 4 suites skipped here for missing OpenCV / .NET | full local run, see [evaluation](docs/evaluation/README.md) |
| systemd units / socket units | 27 / 12 | `git ls-files` |
| Front ends | ~12,800 lines of panel JS; ~7,700 lines of TypeScript (app) | `git ls-files` |
| Commits | 526 since 30 July 2026 | `git rev-list` |
| Routing accuracy: does this need a web search? | 143 of 143 messages, twice each | measured on Douglas, Nov 2026 |
| Routing accuracy: workshop intent | 358 of 360 | measured on Douglas, Nov 2026 |
| Memory recall of paraphrases (no shared words), in top 3 | 0.97 (from 0.16 with words alone) | measured on Douglas, 25 Nov 2026 |
| Stable-prefix prompts: the same pair of questions | 6.8 s → 2.6 s per turn | measured on Douglas |
| Kokoro speech synthesis on CPU | ~10× real time | measured on Douglas |
| Avatar render (Ditto, TensorRT) | 26.6 fps, 0.26–0.35 s to first frame | measured on the RTX 5060 Ti, 30 Nov 2026 |
| Safeguards broken on purpose and caught by tests | e.g. 40/40 memory, 81/81 notices, 43/43 MCP, 39/39 approvals | mutation checks, Nov 2026 |
| Douglas Papers turn latency | median 15.2 s (8.5–25.6 s), 59 % of prompt tokens cached | computed from the record, Dec 2026 |

Measured figures come from runs documented on each page, with the method and
what was *not* tested next to them.

## Documentation

| | |
|---|---|
| [Architecture](docs/architecture/README.md) | Topology, service boundaries, ports, design decisions |
| [Fleet](docs/fleet/README.md) | Nodes, hardware, provisioning |
| [Boot orchestration](docs/boot/README.md) | Alexa → WOL → UEFI → greeting → game |
| [Flight Deck](docs/flight-deck/README.md) | The touch panel, phone page and app, sim agent |
| [Agent](docs/agent/README.md) | Orchestration, workshop, vision, lines, capabilities |
| [Memory](docs/memory/README.md) | Lifecycle, attribution, retrieval, identity |
| [Inference](docs/inference/README.md) | Models, Vulkan on Strix Halo, prompt caching, GPU sharing |
| [Voice](docs/voice/README.md) | Speech pipeline, DougVoice, wake word, Secretary Mode |
| [Avatar](docs/avatar/README.md) | His face |
| [Acquisitions](docs/acquisitions/README.md) | External research, DougAquisitions |
| [Recovery](docs/recovery/README.md) | Retro Lab |
| [Security](docs/security/README.md) | Trust boundaries and controls |
| [Evaluation](docs/evaluation/README.md) | Test suites, benchmarks, RCAs |
| [Operations](docs/operations/README.md) | Deployment, monitoring, troubleshooting |
| [Research](docs/research/README.md) | The Douglas Papers |
| [Roadmap](docs/roadmap/README.md) | Backlog and plans |

## Project status and roadmap

**Running daily:** the boot chain, Flight Deck, the phone page and app,
Douglas's voice, memory, tools, workshop, vision, approvals, notices, cameras,
Secretary Mode, his face under Linux, Retro Lab, and the Douglas Papers.

**Next:**

- Validate Retro Lab on real legacy drives, floppies and cartridges.
- Install the workstation GPU worker and measure its thresholds; train a real
  "hey douglas" wake-word model.
- Make the first real push from the workshop. Pushing is enabled and only
  dry runs have been done.
- Add model and prompt provenance to every Douglas Papers exchange, and a
  fixed question battery for later interviews.
- DougAquisitions: bring the MacBook in as a research and recovery node.
- Phase 6 of the [assistant plan](docs/roadmap/assistant-plan.md), the house
  itself, is designed and waits to be asked for.

Everything open is in the [backlog](docs/roadmap/backlog.md).

## Contributing

This is a personal system shared publicly as a reference. Issues and
discussion are welcome. Before proposing a change, read
[security](docs/security/README.md): most of the design is about what Douglas
must *not* be able to do, and a pull request that widens his authority needs
an argument and a test that would catch it being undone. Each subsystem's
tests run without the hardware it targets.

Internal identifiers keep the `flightsim` prefix from the project's
[origin](docs/architecture/origin.md).

## License

MIT. See [LICENSE](LICENSE).
