# Operations

How the fleet is deployed, watched and repaired.

## Deployment

Nothing deploys itself. Each machine has a checkout, and a script run there
with `sudo` copies its programs into place.

| Machine | After `git pull` | First install |
|---|---|---|
| douglas | `sudo ./douglas/update.sh`: reinstalls his programs, reruns the installers of what is already installed, brings old defaults up to date, restarts `douglas-voice` once. It refuses while a job runs or someone is talking, unless `FORCE=1` | `sudo ./douglas/provision.sh` ([provisioning](../fleet/douglas.md)) |
| node1 | `sudo ./pi/setup-deck.sh` (panel, phone page, deck-api) | `pi/setup.sh`, `pi/setup-display.sh`, `pi/setup-deck.sh` ([boot setup](../boot/setup.md), [Flight Deck](../flight-deck/README.md)) |
| workstation | rerun `windows\setup.ps1` / `sudo ./linux/setup.sh`; `avatar/setup-linux.sh` | [boot setup](../boot/setup.md), [avatar](../avatar/README.md) |
| dougvoice | `sudo ./dougvoice/setup.sh` | [DougVoice](../voice/dougvoice.md) |

Each optional subsystem has its own installer with an `off` that removes it
and keeps its data: `memory-setup.sh`, `work-setup.sh`, `mcp-setup.sh`,
`switch-setup.sh`, `retro-setup.sh`, `compute-setup.sh`,
`secretary-setup.sh`, `gallery-setup.sh`, `wake-setup.sh`, `webui-setup.sh`, `editor-line.sh`,
`chatgpt-line.sh`, `voice-user.sh`.

## Monitoring

There is deliberately no metrics stack. The panel shows live readings,
Douglas's watch raises rule-based notices, and every service writes to the
journal without the words of conversations
([observability](observability.md)).

| Look at | Command |
|---|---|
| A boot in progress | `journalctl -t flightsim-boot` on node1 |
| The deck and phone relays | `journalctl -u deck-api` on node1 |
| His pipeline | `journalctl -u douglas-voice -o cat` on Douglas; the first line lists what is switched on |
| Memory, workshop, notices | `journalctl -u douglas-memory`, `-u douglas-work -u douglas-job`, `-u douglas-agent` |
| What the model server read | `journalctl -u llama-server \| grep 'prompt eval time'` |

## In this section

- [Observability](observability.md): fleet readings, notices, "is it up?", telemetry
- [Troubleshooting](troubleshooting.md): the boot chain, the deck, Douglas's services, DNS
