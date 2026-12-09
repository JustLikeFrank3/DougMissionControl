# Flight Deck: the touchscreen

**Status:** Deployed. See the [status legend](../README.md#status-legend).

A Corsair XENEON Edge (2560 × 720, HDMI + USB HID touch) on the Pi, giving
the same four triggers a physical panel — plus the thing voice cannot: a
live picture of the ninety seconds after you ask. It hangs off the Pi rather
than the workstation, because the workstation is the subject of every
control on it.

```
./pi/display-check.sh          # prove video + touch; fix every ✗ before continuing
sudo ./pi/setup-display.sh     # cage + chromium kiosk, opens the touch self-test
sudo ./pi/setup-deck.sh        # deck-api on :8088, repoints fauxmo, real UI
```

`flightsim-boot.sh` is **not modified**. `deck-api` triggers it exactly as
fauxmo always has and derives boot phases by following the script's own
`journalctl -t flightsim-boot` output, so a boot started by voice, by touch,
or by hand all show up the same way.

| | |
|---|---|
| `GET /api/state` | everything the panel renders |
| `GET /api/events` | the same, streamed over SSE |
| `POST /api/boot` | `{"intent":"sim\|squadrons\|plain\|code"}` |
| `POST /api/launch` | target already up — fire greeting + profile |
| `POST /api/abort` | kill an in-flight run |
| `POST /api/hook/greeting` | for the Windows callback; not wired in v0.1 |

Loopback needs no token; anything else needs `DECK_TOKEN` from
`/etc/flightsim/boot.env`. Phases 6–7 (LOGON, LAUNCHED) stay dark until
`jarvis-greeting.ps1` gains a callback — nothing on the Windows side is
touched, so a run completes at **OS UP**.

## In this section

- [Surfaces](surfaces.md): DECK, NAV, SIM, SCREENS, AUDIO, DOUGLAS, IDLE
- [On a phone](phone.md): the `/m` page, HTTPS microphone, the iOS app
- [Design notes](design.md) and the [dashboard sketch](dashboard-sketch.html)
- [Sim agent brief](sim-agent-brief.md), and the [A330 heading validation](a330-heading-validation.md)
- [Pi wallboard findings](pi-wallboard-findings.md)
- Live telemetry: [operations/observability.md](../operations/observability.md)
