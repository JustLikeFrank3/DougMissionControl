# Boot orchestration

**Status:** Deployed. See the [status legend](../README.md#status-legend).

Voice-controlled boot orchestration for a dual-boot workstation. Say
*"Alexa, flight sim bootup"* and the machine wakes from off, or reboots
out of Linux, lands in Windows, greets you in a neural British voice, and
launches the sim — no keyboard.

The Alexa side needs no cloud account, no skill, and no subscription: a
Raspberry Pi pretends to be a handful of Wemo smart plugs, and Alexa
routines "turn them on."

```
"Alexa, flight sim bootup"
        │
        ├─ Alexa Speaks (routine): "Right away, sir. Bringing the flight deck online."
        └─ turns on virtual device "flight sim"
                │  (fauxmo Wemo emulator on the Pi)
                ▼
        flightsim-boot.sh on the Pi probes the workstation:
                │
                ├─ Windows up   → fire greeting + launch via boot-agent /launch
                ├─ Linux up     → ssh forced-command key → firmware BootNext
                │                 → reboot
                └─ no answer    → WOL magic packet; the firmware boot order
                                  is pointed at Windows, so it lands there
                ▼
        Windows logs on → JarvisGreeting task reads the recorded intent,
        speaks the welcome, launches the matching game.
```

## The voice commands

| Phrase (yours to choose) | Virtual device | Port | Result |
|---|---|---|---|
| "flight sim bootup" | flight sim | 49915 | Windows + MSFS 2024 |
| "boot into Windows" | pc | 49917 | Windows, greeting only |
| "squadron bootup" | squadrons | 49918 | Windows + STAR WARS Squadrons |
| "workstation bootup" | workstation | 49916 | Linux + VS Code |

Each Windows device records *why* it booted (`FLIGHT_INTENT`) to
`/tmp/flightsim-intent` on the Pi. At logon, `jarvis-greeting.ps1` reads
that back over ssh and runs the matching entry in its `$LaunchProfiles`
table — so one greeting script serves every launch profile, and a
power-button boot (no intent recorded, or one older than 30 minutes)
launches nothing.

## Test matrix

| Starting state | Expect |
|---|---|
| Target OS already up | greeting + launch fire immediately, no reboot |
| Other OS up | reboot into the target in ~30 s, greeting on logon |
| Powered off, target Windows | WOL powers on straight into Windows (~1 min) |
| Powered off, target Linux | WOL powers on into Windows, then one chained reboot (~2 min) |

WOL cannot pick a boot target, so from full-off the machine lands wherever
the firmware boot order points — Windows, once `set-boot-order.sh` has run.
See [Which OS a cold boot lands in](cold-boot.md).

## In this section

- [One-time setup](setup.md)
- [Configuration, adding a game, choosing a screen](configuration.md)
- [Which OS a cold boot lands in](cold-boot.md)
- Troubleshooting: [operations/troubleshooting.md](../operations/troubleshooting.md)
