# Documentation

The root [README](../README.md) is the 60-second tour. Everything below is
the full record: how each part works, what was measured, and what is still
open.

## Status legend

Every page opens with a status line:

| Status | Meaning |
|---|---|
| **Deployed** | Installed and running on the fleet, and used. |
| **Deployed, not validated** | Running, but not yet proven against the real hardware or data it is meant for. The page says which part is unproven. |
| **Built and tested** | The code and its tests are in this repository, but it is not installed on the machines. |
| **Planned** | Designed or proposed. Nothing runs. |

"Tested" means the repository's own suites, which use stand-ins for hardware
and services ([evaluation](evaluation/README.md)). "Measured" means a number
taken on the real machines, with its date where known.

## Sections

| Section | What is in it |
|---|---|
| [architecture/](architecture/README.md) | System design, service boundaries, ports, topology, [design decisions](architecture/decisions/README.md), [repository layout](architecture/repository-layout.md) |
| [fleet/](fleet/README.md) | The machines, what each one does, and how to provision them; the lamp and the vacuum |
| [boot/](boot/README.md) | Voice-triggered dual-boot orchestration: Alexa, WOL, UEFI boot order, launch profiles |
| [flight-deck/](flight-deck/README.md) | The touchscreen, its surfaces, the phone page and app, and the sim agent |
| [agent/](agent/README.md) | Douglas's tools and orchestration: conversations, the workshop, vision, the card studio, the drawing board and the gallery, the lines into him, capabilities |
| [memory/](memory/README.md) | Persistent memory: lifecycle, attribution, retrieval, search by sense, identity |
| [inference/](inference/README.md) | Local models, hardware acceleration, prompt caching, the workstation GPU |
| [voice/](voice/README.md) | The speech pipeline, DougVoice, the wake word, Secretary Mode |
| [avatar/](avatar/README.md) | His face: rendering, animation and expression |
| [acquisitions/](acquisitions/README.md) | External research (lookups, web search), the research worker on the laptop, which sources may be asked, and DougAcquisitions |
| [recovery/](recovery/README.md) | Retro Lab: legacy media imaging, recovery, conversion and emulation |
| [security/](security/README.md) | Trust boundaries, authentication, approvals and off-switches |
| [evaluation/](evaluation/README.md) | Test suites, benchmarks, behavioural regression, root-cause analyses |
| [operations/](operations/README.md) | Deployment, observability, troubleshooting |
| [research/](research/README.md) | The Douglas Papers: the longitudinal conversational study |
| [roadmap/](roadmap/README.md) | Plans, backlog, audits and handoffs |
| [assets/](assets/README.md) | Every screenshot and animation, where it came from and what was covered |

Component manuals stay beside their code: [avatar/README.md](../avatar/README.md),
[phone/README.md](../phone/README.md),
[windows/sim-agent/README.md](../windows/sim-agent/README.md).

## Conventions

- Addresses such as `192.168.1.50` are examples. Substitute your own.
- Host names are the fleet's tailnet names: `node1`, `douglas`, `dougvoice`,
  `dougacq`.
- A setting written as `FOO` lives in the env file named on that page, which
  is usually `/etc/douglas/*.env` on Douglas or `/etc/flightsim/boot.env` on
  node1.
- Much of the prose is in the project's own plain register: short words,
  and what was measured next to what was claimed. It was moved here
  unchanged from the old monolithic README.
