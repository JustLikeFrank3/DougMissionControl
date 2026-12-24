# Repository layout

```
pi/setup.sh              installs fauxmo + the orchestrator on the Pi, mints the ssh key
pi/flightsim-boot.sh     the orchestrator itself (→ /usr/local/bin on the Pi)
windows/setup.ps1        WOL, Fast Startup, logon task, boot agent, firewall, token
windows/jarvis-greeting.ps1   the spoken greeting + launch profiles (logon task)
windows/boot-agent.ps1        token-guarded :9107 endpoint (SYSTEM startup task)
windows/efi-entry.ps1         finds the GRUB firmware entry, so /reboot can
                         hand back to Linux without writing to ext4
windows/set-primary-display.ps1  makes one monitor primary, so a profile can
                         say which screen its game opens on (`-List` to look)
linux/setup.sh           GRUB saved-default, boot-to-windows helper, WOL, greeting, media-agent
linux/set-boot-order.sh  points the UEFI boot order at Windows, so a COLD
                         power-on lands in the sim in one boot, not two
linux/boot-agent.py      token-guarded :9108 endpoint (the mirror of the Windows one)
linux/grub_utils.sh      finds the Windows menuentry (single- or double-quoted)
linux/efi_utils.sh       finds the Windows and GRUB entries in `efibootmgr`
linux/ssh_utils.sh       installs the Pi's forced-command authorized_keys line
linux/scarlett-reset.py  USB-replug for the Focusrite after a warm dual-boot
linux/seamless-displays.sh  pins EDID + forces connectors on, so a SCREENS input
                         switch does not tear the desktop down (--revert undoes it)
linux/media-agent.py     :9110 — now-playing (MPRIS), monitor input switching
                         (DDC) and the output spectrum (parec + numpy), the
                         Linux twin of the sim-agent's /media, /monitor, /audio
                         plus /speak: Douglas's voice on this machine's speakers
douglas/douglas-agent.py :9111 on Douglas — metrics, voice state, transcript and
                         push-to-talk relay for the DOUGLAS surface (douglas/setup.sh)
douglas/provision.sh     fresh Ubuntu 24.04 → Douglas: tailnet, GTT limit, llama.cpp
                         (Vulkan) :8081, Open WebUI :8080, Wyoming STT/TTS, voice
douglas/douglas-voice.py :10800 — DougVoice's pipeline: satellite → STT → Douglas → TTS
douglas/update.sh        after a `git pull` on Douglas: his own programs brought up to the
                         checkout and restarted, without the whole build
douglas/douglas-work.py  Douglas's workshop: repositories he may clone from GitHub, read
                         the code of and have a job done on, the job fenced in
                         (douglas/work-setup.sh installs it)
douglas/fetch-work.sh    run here: brings what a job changed from Douglas into a checkout
douglas/douglas-memory.py  what Douglas remembers from one conversation to the next: a
                         service of its own, with one door for him and one for the
                         owner (douglas/memory-setup.sh installs it)
douglas/webui-setup.sh   Douglas as a model in Open WebUI, beside the bare one, and
                         Open WebUI under a user of its own (webui-connect.py is
                         the part that writes the connection)
douglas/douglas-mcp.py   :9112 — what he remembers, sees and can do, for the owner's
                         other programs to read: eleven readings, nothing that writes
                         unless the owner switches one note on
                         (douglas/mcp-setup.sh installs it)
douglas/douglas_capabilities.py  the list of what he can do, as it is found: a module the
                         pipeline loads, which keeps the list, what changed in it and
                         the words he is given about it (docs/agent/capabilities.md)
douglas/douglas-switch.py  the owner's off-switches for his tools: the one program
                         that writes them down (douglas/switch-setup.sh installs it)
douglas/douglas-retro.py Retro Lab: the archive of old drives, floppies and cartridges,
                         each read once into an image that is never changed, and what
                         is known of them (douglas/retro-setup.sh installs it;
                         docs/recovery/plan.md is where it is going)
douglas/chatgpt-line.sh  has ChatGPT's connector talk to Douglas himself, on a line
                         that reads his memory and does nothing else
douglas/douglas-compute.py  work that wants the workstation's graphics card, kept track
                         of on Douglas: the ledger, the retries, finding the worker
                         under either system, and his own CPU when the card is not
                         to be had (douglas/compute-setup.sh installs it;
                         douglas_compute.py is the rules, by themselves)
douglas/douglas-secretary.py  Secretary Mode: a meeting recorded when the owner asks,
                         kept on Douglas under a user of its own, written down through
                         douglas-compute, summarized by the model he has loaded, and
                         kept apart from his memory (douglas/secretary-setup.sh
                         installs it; douglas_secretary.py is the rules, by themselves:
                         the timeline, the check every note has to pass, and what a
                         meeting is as a document)
douglas/douglas_pdf.py   a document of words written out as a PDF, with nothing but
                         the Python that ships with Ubuntu: how a meeting is saved
douglas/douglas_audio.py what the house's microphone may be used for at any moment,
                         by itself: who has it, what is refused, when a wake word
                         counts, where an utterance ends. The pipeline loads it
                         from beside itself
douglas/douglas-wake.py  the wake word's detector: openWakeWord behind a small
                         Wyoming server on loopback, in a Python of its own, that
                         keeps no sound (douglas/wake-setup.sh installs it)
pi/deck-ui/js/secretary.js   the meetings' screens, one file for the panel and the phone
                         page; the phone page is what records
gpu/douglas-gpu.py       :9113 on the workstation, the same file under Windows and
                         Linux: the card behind one door, for the whole fleet. It
                         keeps nothing, gives way to the owner's own use of the
                         machine, and watches his face without starting or stopping it
gpu/douglas_engine.py    how a piece of model work is run: a process of its own, so the
                         card's memory comes back when it ends
gpu/engines/transcribe.py   speech into words with their times (faster-whisper); the
                         same file is what Douglas's CPU runs as the fallback
gpu/setup-linux.sh       the worker under Linux: a user, a unit, a token, its engine
gpu/setup-windows.ps1    the worker under Windows: an account of its own, a task at
                         startup, the firewall rule; no automatic sign-in
dougbeacon/dougbeacon.py the lamp's driver on node1: reads Douglas's state, decides which
                         state holds, keeps the lamp at it; the owner's door for the deck
dougbeacon/wled.py       a WLED lamp over its JSON API: a look, health, snapshot; knows
                         nothing of Douglas, so another light is another file like it
dougbeacon/setup.sh      installs it on node1: user, unit, the two addresses it may reach
dougring/dougring.py     the camera broker on node1: Ring's official platform, a look on
                         request, nothing kept (dougring/setup.sh installs it)
walle/walle.py           Mission Control's one door to WALL-E, the robot vacuum: listens to
                         what the bridge reports, and is asked over a Unix socket
walle/bridge.py          runs shark2mqtt (walle/upstream/, one commit, unchanged) inside
                         Mission Control's rules
walle/egress.py          the bridge's only way out of the machine
walle/discover.py        read-only: the robot's record at its maker, run by the owner
walle/setup.sh           installs his services on node1, every command switch off
dougacq/install.sh       the 2012 MacBook Pro's two systems (docs/DOUGACQUISITIONS-PLAN.md);
                         dougacq/wifi.sh joins it to a network, the password asked for
dougvoice/setup.sh       Pi Zero 2 W + Whisplay HAT → DougVoice, Douglas's satellite
dougvoice/dougvoice.py   :10700 Wyoming satellite launcher, and the LCD/LED/button face
tests/                   shell tests for the above —
                         `for t in tests/test_*.sh; do bash "$t"; done`
phone/                   the deck as an iOS app (Expo, TypeScript) — phone/README.md
pi/push-setup.sh         gives deck-api the key for Apple's push service, for the app's notifications

Flight Deck — the touchscreen front-end (v0.1):
pi/display-check.sh      read-only: is the XENEON Edge's video + touch sound?
pi/setup-display.sh      cage + chromium kiosk on the Edge, mode pinning
pi/setup-deck.sh         installs deck-api, repoints fauxmo at it
pi/pin-fleet.sh          pins Douglas and DougVoice in the Pi's hosts file, so the
                         deck finds them without DNS
pi/fleet-read.sh         makes the token that lets Douglas see the fleet and touch nothing
pi/deck-api/deck_api.py  one entry point for every trigger; state + SSE
pi/deck-api/test_phases.py   phase mapping vs the orchestrator's real log lines
pi/deck-ui/              the panel itself — index.html, deck.css, deck.js, selftest.html
pi/deck-ui/js/           the panel as ES modules — deck.js is now just wiring:
                           format, geo, series   pure logic, unit-tested in node
                           ui                    $, rows, hold-to-arm, POST
                           track, spark, gauges  drawing, given the state to draw
                           nav, sim, screens, media   a surface each, owning its
                                                 own state and its own listeners
                           retro                 Retro Lab: the archive, the drives
                                                 connected to Douglas, the jobs
                           memory, fleet, notices   what Douglas remembers, what the
                                                 machines report (the workstation's
                                                 card among them) and what the watch
                                                 raised, for panel and phone
                           owner                 a yes to what is waiting for one, the
                                                 switches for what he may use, and
                                                 the two for the card
                           convo                 the conversation, and looking back
                                                 through the record of it
tools/retro-acquire.py   run on the machine an old drive is connected to: reads it there and
                         sends it to Retro Lab through the deck, saying how far it is
tools/retro-eval.py      run on Douglas after Retro Lab is deployed: what his own model
                         does with it, measured, and whether to switch its router on
tools/douglas-eval.py    does he know himself: fresh conversations on each of his lines,
                         asked what he can do and what he remembers, and his answers held
                         against what is so (--bench anywhere, --live on Douglas)
tools/gpu-bench.py       run on the workstation, under each system: measures the card
                         idle, transcribing, with his face and with the simulator, and
                         prints the worker's thresholds. Nothing sets them otherwise
avatar/export-ditto-patch.ps1  run on Windows: writes the changes made to Ditto there
                         into avatar/patches/, so that Linux can apply the same ones
avatar/setup-linux.sh    his face on the workstation under Linux: a user, Python 3.10,
                         the packages, Ditto with those changes, its checkpoints, the
                         engines built there, and a unit that is not started at boot
avatar/douglas-avatar.service   that unit: reached from the workstation itself and the
                         tailnet, and from nowhere else
avatar/bench/frames.py   keeps what his face draws for a WAV and says how far apart two
                         such drawings are: how Linux is held against Windows
avatar/requirements-ditto-linux.lock.txt   package versions from the installed Linux renderer
tools/make-mac-fixtures.sh  run on a Macintosh: makes the HFS+, APFS and FileVault disks
                         only a Macintosh can, for Retro Lab's tests to read
tools/screenshots.mjs    renders every surface at 2560x720 for the images above
                         (node + any installed Chrome + internet for map tiles;
                          `npm install playwright-core` first, `npm.cmd` on
                          Windows if PowerShell blocks the npm wrapper)

The Windows sim agent (docs/flight-deck/sim-agent-brief.md):
windows/sim-agent/       flightdeck-sim-agent — SimConnect, media, DDC, GPU
                         telemetry and the output spectrum, all on :9109
windows/setup-sim-agent.ps1   build, token, firewall, logon task
windows/scarlett-power.ps1    keep the Scarlett on the bus (power mgmt + ghosts)
```
