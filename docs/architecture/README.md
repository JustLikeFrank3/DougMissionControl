# Architecture

DougMissionControl is a small distributed system on a home tailnet: five
machines, about thirty systemd units, and one rule that shapes all of it:
**broad visibility, narrow authority.** Douglas can see and remember a great
deal. What he may change is decided by programs, sockets and file
permissions, never by what a model says.

## Topology

```mermaid
flowchart LR
    subgraph Clients
        Alexa["Echo / Alexa routines"]
        Phone["Phone: /m page + iOS app"]
        ChatGPT["ChatGPT connector"]
        Editor["VS Code (Continue)"]
    end

    subgraph node1["node1 · Raspberry Pi 4B · Mission Control"]
        fauxmo["fauxmo (virtual Wemo plugs)"]
        boot["flightsim-boot.sh"]
        deck["deck-api :8088 + deck-ui"]
        ring["dougring (Ring cameras)"]
        beacon["dougbeacon (the lamp's driver)"]
    end

    subgraph douglas["douglas · GEEKOM A9 Mega · Ryzen AI Max+ 395 · 128 GB"]
        voice["douglas-voice :10800 (pipeline)"]
        agent["douglas-agent :9111 (+ watch)"]
        llm["llama-server :8081 (Vulkan)"]
        mem[("douglas-memory (SQLite, no network)")]
        work["douglas-work / douglas-job (fenced)"]
        retro["douglas-retro (Retro Lab)"]
        sec["douglas-secretary"]
        gal[("douglas-gallery (pictures kept, SVG drawn on the CPU, no network)")]
        comp["douglas-compute"]
        mcp["douglas-mcp :9112 (read-only)"]
        cgpt["douglas-chatgpt :9120 → Funnel :443"]
        speech["whisper :10300 · piper :10200 · kokoro :10210"]
        draw["douglas-draw :8083 (FLUX)"]
    end

    subgraph ws["workstation · dual boot · RTX 5060 Ti"]
        bootag["boot-agent :9107 (Win) / :9108 (Linux)"]
        sim["sim-agent :9109 (SimConnect, DDC, audio)"]
        media["media-agent :9110 (Linux)"]
        face["douglas-avatar (face renderer)"]
        gpu["douglas-gpu :9113 (planned install)"]
    end

    dv["dougvoice · Pi Zero 2 W · Wyoming satellite :10700"]
    lamp(("dougbeacon · WLED lamp"))

    Alexa --> fauxmo --> boot
    deck --> boot
    boot -- "WOL / token / ssh" --> bootag
    deck -- "token" --> sim & media
    Phone -- "DECK_TOKEN" --> deck
    deck -- "agent token" --> agent
    agent -- "owner socket" --> mem
    voice -- "assistant socket" --> mem
    voice --> llm & speech & draw & work & retro
    voice -. "satellite" .- dv
    dv -- "PTT" --> agent
    beacon -- "agent token, reads /voice" --> agent
    beacon -- "WLED JSON API" --> lamp
    deck -- "owner socket" --> beacon
    ChatGPT --> cgpt --> voice
    Editor --> voice
    agent -- "read token" --> deck
    deck --> face
    comp --> gpu
    sec --> comp
```

## Service boundaries

Each capability is its own service with its own Unix user, and talks to the
others through a narrow door:

| Boundary | Mechanism | Why |
|---|---|---|
| Douglas ↔ his memory | Two Unix sockets, each opened by a group that only one unit is given: `assistant.sock` (the pipeline) and `owner.sock` (`douglas-agent`); plus a read-only `reader.sock` for MCP | Douglas can't list, reword, restore or purge memories; the owner's screens can |
| Model ↔ actions | The pipeline routes each message with a one-word question to the model, then runs the tool itself; anything that changes the world is read back and waits for a **yes** on the owner's screens | A model can't approve its own action, and text it reads can't trigger one |
| Douglas ↔ the pictures he made | Two Unix sockets on `douglas-gallery`, each opened by a group one unit is given: `assistant.sock` (the pipeline: hand in, and read household artwork) and `owner.sock` (`douglas-agent`) | Nothing said on the house line can reach, change or delete what was made in the owner's conversation ([ADR 0024](decisions/0024-photolab-gallery.md)) |
| Workshop jobs | `douglas-job` runs as another user in a unit with an empty network namespace, a read-only system and Landlock on every command | Code from GitHub runs next to the owner's keys |
| Internet-facing line | `douglas-chatgpt` behind Tailscale Funnel: a secret path, a throwaway user, memory reads only | The only published endpoint |
| Fleet visibility | `DECK_READ_TOKEN` opens `GET /api/fleet` and nothing else | Douglas sees the machines and can't boot or shut them down |
| The lamp | `dougbeacon` reads Douglas's state and drives one WLED lamp; it may talk to those two addresses and nothing else, and its socket opens to `deck-api` as the owner | The lamp follows Douglas without his calling anything, and a lamp or its driver that fails can't touch inference, voice or recording ([DougBeacon](../fleet/dougbeacon.md)) |
| Off-switches | `douglas-switch` is the only writer of the capability file, and its door opens only to `douglas-agent` | Nothing said to Douglas can switch a tool back on |

The full model, threat by threat, is in [security](../security/README.md).

## Ports

| Host | Port | Service |
|---|---|---|
| node1 | 8088 | `deck-api`: panel, phone page, every relay (token-guarded except from loopback) |
| node1 | 49915–49918 | fauxmo virtual plugs |
| douglas | 8080 / 8443 | Open WebUI (8443 tailnet-only once the ChatGPT line exists) |
| douglas | 8081 | `llama-server`, the model |
| douglas | 8082 | `llama-eyes`, an optional separate vision model (off: the main model sees) |
| douglas | 8083 | `douglas-draw`, image generation and editing (loopback) |
| douglas | 9111 | `douglas-agent`: meters, PTT relay, owner's memory door, the watch |
| douglas | 9112 | `douglas-mcp`: read-only MCP (tailnet only) |
| douglas | 9120 | `douglas-chatgpt` (loopback; published as :443 through Funnel) |
| douglas | 10200 / 10210 / 10300 | Piper TTS / Kokoro TTS / Whisper STT (Wyoming) |
| douglas | 10400 | `douglas-wake` (loopback; not installed) |
| douglas | 10800 | `douglas-voice`, the pipeline, including its `/v1` line for other programs |
| workstation | 9107 / 9108 | boot agent (Windows / Linux) |
| workstation | 9109 | `flightdeck-sim-agent` (Windows) |
| workstation | 9110 | `media-agent.py` (Linux) |
| workstation | 9112 | `douglas-avatar` (face; tailnet) |
| workstation | 9113 | `douglas-gpu` worker (built, not installed) |
| dougvoice | 10700 | Wyoming satellite |

## Design principles, as practised

- **Live, not historical.** The panel shows the latest reading. There is no
  Prometheus or Grafana of this project's own, and nothing writes in a loop
  to the Pi's flash ([observability](../operations/observability.md)).
- **Observed, never commanded.** A control shows PENDING over the last
  *observed* value. A missing reading shows "—", never 0.
- **The program decides, the model words it.** Routing, safety and
  approvals are code paths. The model is asked narrow questions it answers
  reliably, each measured (see [evaluation](../evaluation/README.md)).
- **Say what is proven.** Every subsystem records whether it was shown by
  tests, against stand-ins, or on real hardware ([ADR 0009](decisions/0009-what-is-proven.md)).

## In this section

- [Repository layout](repository-layout.md): every script and service, file by file
- [Design decisions](decisions/README.md): ADRs 0001–0021, mostly Retro Lab
- [Origin](origin.md)
