# The fleet

Six machines on one tailnet. Each machine has a checkout of this repository,
and its programs are installed from that checkout by a script run there.
Nothing deploys itself.

| Node | Hardware | Role | Runs | Provisioning |
|---|---|---|---|---|
| **node1**: Mission Control | Raspberry Pi 4B, 4 GB, USB flash; Corsair XENEON Edge 2560×720 touch panel | Orchestrator, panel, phone backend, camera broker | fauxmo, `flightsim-boot.sh`, `deck-api`, deck UI kiosk, `dougring`, `dougbeacon`, `walle` and `shark2mqtt`, k3s (another project's) | [boot setup](../boot/setup.md), [Flight Deck](../flight-deck/README.md), `pi/setup-deck.sh` |
| **douglas**: inference and assistant | GEEKOM A9 Mega: Ryzen AI Max+ 395, 128 GB unified memory, Radeon 8060S iGPU | The assistant: models, memory, tools, recording | llama.cpp (Vulkan), speech, the pipeline, memory, workshop, Retro Lab, Secretary, the card studio, the gallery, MCP, ChatGPT line | [provisioning Douglas](douglas.md) |
| **workstation** | Dual-boot Windows 11 / Ubuntu; RTX 5060 Ti 16 GB eGPU | Gaming and simulation; his face; his pictures, when no game has the card | Boot agents, sim agent (MSFS 2024, SimConnect), media agent, `douglas-avatar`, `douglas-gpu` (pictures, under Linux) | [boot setup](../boot/setup.md), [workstation](workstation.md), [avatar](../avatar/README.md), [GPU worker](../inference/workstation-gpu.md) |
| **dougvoice** | Raspberry Pi Zero 2 W + PiSugar Whisplay HAT (2 mics, speaker, LCD, LED, button) | Douglas's ears and mouth in the room | Wyoming satellite, face/LED/button | [DougVoice](../voice/dougvoice.md) |
| **dougacq**: Old Man Doug | 2012 MacBook Pro, Ubuntu 24.04 | The research worker: finds, compares and prices, and nothing else | `doug-shopping` (the worker), `deck-acq` (his job counts, for the deck) | [Doug Shopping](../acquisitions/shopping.md), [the plan and the installer](../DOUGACQUISITIONS-PLAN.md) |
| **phone** | iPhone | Owner's remote: Mission Control page or the iOS app | `/m` page, `phone/` (Expo) app | [phone](../flight-deck/phone.md), [phone/README.md](../../phone/README.md) |

Two peripherals, which are not machines and have no checkout:

| Peripheral | Hardware | Role | Driven by | Provisioning |
|---|---|---|---|---|
| **dougbeacon** | GitHub Universe Octolamp: Adafruit Sparkle Motion Mini (ESP32), 110 LEDs, stock WLED | A lamp in the room that shows what Douglas is doing | `dougbeacon` on node1, over WLED's JSON API on the house network | [DougBeacon](dougbeacon.md) |
| **WALL-E** | Shark Matrix robot vacuum (UR26503CUS) | The household's vacuum: his state on the fleet dashboard, and five narrow tools for Douglas | `walle` and `shark2mqtt` on node1, through SharkNinja's cloud | [WALL-E](walle.md) |

The laptop is also planned as a recovery station, reading old media into
Retro Lab ([DougAcquisitions](../acquisitions/README.md)).

## Naming and reachability

The Pi reaches `douglas` and `dougvoice` by tailnet name.
`sudo ./pi/pin-fleet.sh` pins both in node1's hosts file, so the deck keeps
working when Wi-Fi rejoins overwrite `resolv.conf`
([troubleshooting](../operations/troubleshooting.md)). The workstation has one
tailnet identity per boot, and clients that need it, such as `AVATAR_URL`,
list both names.

## In this section

- [Provisioning Douglas](douglas.md): from bare Ubuntu 24.04, every env file, and `update.sh`
- [The workstation](workstation.md): Docker at boot
- Boot-chain setup for node1, Windows and Linux: [boot/setup.md](../boot/setup.md)
- DougVoice: [voice/dougvoice.md](../voice/dougvoice.md)
- [DougBeacon](dougbeacon.md): the lamp, what each colour means, how it is installed and put right
- [WALL-E](walle.md): the vacuum, what his record showed, what is built and what has not been tried
- Old Man Doug, the research laptop: [Doug Shopping](../acquisitions/shopping.md)
