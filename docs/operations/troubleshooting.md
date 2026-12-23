# Troubleshooting

- **Alexa: "device isn't responding" / nothing reaches the Pi.** Check the
  Echo is on the same subnet as the Pi — a roaming Echo that rejoined a
  different SSID is the usual cause. `journalctl -u fauxmo` shows whether
  any probe arrived at all.
- **Alexa: "encountered a hardware malfunction".** Alexa polls device
  state right after turning it on; a boot takes minutes. The `state_cmd`
  therefore also reports ON while the boot lock is held.
- **Echo won't discover the devices.** fauxmo must answer on the Echo's
  subnet; retry discovery, and note newer Echo firmware can be picky about
  Wemo emulation. There is no "Wemo" entry under *Add device → Other* on
  current app versions — plain "discover devices" is the reliable path.
- **`cannot execute: required file not found` on the Pi.** A CRLF checkout
  broke the shebang. `.gitattributes` pins `*.sh` to LF and `pi/setup.sh`
  strips CR on install; if you hit it anyway, `sed -i 's/\r$//'`.
- **The Pi can't reach `:9107`.** The firewall rule must cover the profile
  Windows assigns your LAN — it is often *Public*, not *Private*, and a
  Private-only rule fails silently.
- **WOL does nothing from full off.** BIOS PME disabled, ErP deep-off
  enabled, or the last shutdown was from Linux without
  `flightsim-wol.service` armed. A lit link LED while off means standby
  power is present.
- **WOL does nothing from sleep**, though it works from full off. A
  different problem with the same symptom, and the one that silently
  breaks scheduled boots. On Windows check `powercfg /a`: "Standby (S0 Low
  Power Idle)" means Modern Standby, where wake-on-magic-packet is
  unreliable by design — switch the BIOS to S3 if it offers the choice, or
  set sleep to Never on a machine whose whole job is being summonable.
  `powercfg -devicequery wake_armed` must list the NIC; if it does not,
  the `powercfg /deviceenablewake` grant did not stick. Under Linux,
  `ethtool <iface>` should report `Wake-on: g`.
- **A cold "boot Windows" shows GRUB counting down to Ubuntu.** The
  firmware boot order still puts GRUB first. `sudo ./linux/set-boot-order.sh`
  from the Linux boot; `--print` first if you want to see the entry numbers
  before anything changes.
- **…and it comes back after a power cycle**, `efibootmgr` having reported
  success. Many consumer boards keep their own boot priority list in NVRAM
  and re-sync `BootOrder` from it at POST; this one does. Nothing in
  software can win that argument — set **Boot Option #1 = Windows Boot
  Manager** in the BIOS itself. `BootNext` is honoured regardless, so the
  Linux→Windows and Windows→Linux legs keep working while the cold default
  is wrong, which is what makes this look like a partial fix rather than a
  reverted one.
- **A cold "boot Windows" now works, but "boot Linux" ends up in
  Windows.** The Windows leg could not find the GRUB firmware entry, so it
  fell back to a plain reboot. `C:\ProgramData\dualboot\boot-agent.log`
  records exactly that; `bcdedit /enum firmware` shows what the firmware
  actually offers. Re-running `windows\setup.ps1` re-derives and caches it.
- **Alexa acknowledges, the Pi logs the trigger, and nothing boots.** Read
  past the generic `WARN: reboot request failed` — it covers ssh auth
  failure, an unreachable host, and a token rejection alike. Run the
  reboot leg by hand from the Pi and read the real error. A `Permission
  denied (publickey)` here usually means `LINUX_SSH` names the wrong
  account: it must be the *workstation's* username, which is easy to
  confuse with the Pi's own.
- **Machine wakes but nothing is spoken.** Nobody logged on — the greeting
  is a logon task. See auto sign-in, step 6 of [boot setup](../boot/setup.md).
- **SCREENS reads NO LINK under Linux, and the monitors are fine.** It is
  the network, not the monitors or the graphics driver. The panel asks the
  workstation's media agent on the workstation's LAN address (`WS_LAN`).
  When that address stops answering (its cable is out, or it was a lease
  that moved), deck-api asks over the point-to-point link from `LINUX_SSH`
  instead, from its next probe on, and goes back the cycle after the LAN
  address answers again; the track, the bars and the off button go the same
  way. With no such link, or the agent's port closed on it, NO LINK stays.
  On the workstation, `python3 media-agent.py --monitors` shows what DDC
  reaches. Waking the workstation still needs its wired LAN port.
- **Douglas says the workshop is not answering, or a job fails at once.**
  On Douglas: `systemctl status douglas-work douglas-job`
  and `journalctl -u douglas-work -u douglas-job -o cat -n 40` (which names
  the repository and how a job ended, never what was asked). A runner that
  that says "cannot fence a job in" is on a kernel without Landlock 6
  (Linux 6.12): nothing runs unfenced, so nothing runs. "He has no repo tool" after an install means `douglas-voice` has
  not been restarted since `WORK_SOCKET` went into `voice.env`. To ask the
  workshop something by hand, the way the pipeline does:
  `echo '{"op": "repos"}' | sudo -u douglas nc -U -N /run/douglas-work.sock`.
  `sudo ./douglas/work-setup.sh off` takes it all away again and leaves the
  clones.
- **Douglas remembers nothing, or says his memory is not answering.** On
  Douglas: `systemctl status douglas-memory` and
  `journalctl -u douglas-memory -o cat -n 20` (which door asked for what,
  never the words). "He has no memory tool" after an install means
  `douglas-voice` has not been restarted since `MEMORY_SOCKET` went into
  `voice.env`; its first line in the journal ends `memory on` when it has.
  Nothing appears after a conversation: it is gone through only once it has
  been quiet for the idle time (five minutes) and a little more, and only if
  the person said something in it worth another day; the journal then says
  how many things were noted, never which. The MEMORY card says "Douglas has
  no memory installed": `MEMORY_OWNER_SOCKET` is not in `agent.env`, which is
  `memory-setup.sh`'s to add.
- **A notice that should be there is not, or the NOTICES card says they
  could not be read.** The watch is in `douglas-agent`: its first line in the
  journal ends `watch on, with the fleet` (`watch off` means `WATCH=0` or no
  `MEMORY_OWNER_SOCKET` in `agent.env`; without `, with the fleet` it has no
  `FLEET_URL` and `FLEET_TOKEN` and looks at Douglas alone: run
  `sudo ./douglas/setup.sh` again after the pipeline has them). It writes
  `notice raised: <which> (<how bad>)` and `notice over: <which>`, never the
  sentence. A notice appears only after it has held for as long as its rule
  asks and goes only after it has been gone that long; SEEN does not clear
  it. "douglas-agent did not answer" on the card is the agent itself:
  `systemctl status douglas-agent` on Douglas, and the deck's events will say
  `the watch on DOUGLAS: not answering`. Douglas did not mention one: it is
  information (not mentioned unless switched on under WHERE THEY GO), it was
  marked as seen first, or the message came from the operator's line.
- **`douglas` is not among Open WebUI's models, or answers with an error.**
  The pipeline's first line in the journal ends `a model for other programs
  as douglas` when it knows its token; `off` there means `douglas-voice` has
  not been restarted since `webui-setup.sh` made one. The script's last lines
  say whether the line answers. Open WebUI lists a connection's models only
  while that connection answers, so with the pipeline down the bare model is
  there alone. "Douglas is busy" is him in the middle of a turn on another
  line. A title or tags that read oddly are the bare model's: those errands
  never were his. After an Open WebUI upgrade that changes how it keeps its
  settings, `webui-connect.py` says so and how to add the connection by hand.
- **Nothing appears to approve, or a switch does nothing.** What waits for
  a yes is shown only while it waits, three minutes, and only while the
  DOUGLAS card or surface is on a screen; a message on any line in between
  that is not a yes drops it, as it always did. "That is no longer waiting"
  is a yes to something that was dropped, replaced or already answered. The
  switches "could not be read": the pipeline is not answering, or is older
  than the switches. "The switches are not installed on Douglas":
  `sudo ./douglas/switch-setup.sh`. A switch that seems to do nothing takes
  effect at his next turn, and that turn is slow; `journalctl -u
  douglas-switch -u douglas-voice -o cat | grep switch` has each change and
  when he took it up.
- **Douglas waited and the phone stayed quiet.** In order: is he set up to
  page (`DOUGLAS_PAGE=1` in `/etc/douglas/voice.env`, and "paging you" ON
  under WHAT HE MAY USE)? Was he asked on the chat page or in the code
  editor? Elsewhere he pages only if he thinks of it himself. `journalctl -u
  douglas-voice -o cat | grep -i page` says whether he was asked, what he
  said, and whether a limit refused it. Then the Pi: the card on the screens
  says "IT REACHED NO PHONE" or "NOT DELIVERED TO A PHONE YET", `/api/push`
  has `pages.why`, and `journalctl -u deck-api -o cat | grep -i page` has
  each sending. No phone registered, no push key, and Apple not reached are
  the three there are. A change still waits only three minutes: a page
  that arrives after that opens on "not answered in time".
- **A program cannot reach `douglas-mcp`.** It answers on the tailnet and on
  Douglas itself, not on the home network: use the machine's tailnet name. 401
  is the token (`sudo ./douglas/mcp-setup.sh show`), 403 is a request that
  carries an `Origin`, which is a browser's. Its journal has which reading
  was asked for and how long it took. A reading that "could not be read" is
  what it reads from: `systemctl status douglas-memory douglas-agent`, and
  the fleet's read token.
- **Douglas says Mission Control would not show the machines.** His read
  token is not the Pi's any more: on the Pi, `sudo ./pi/fleet-read.sh show`
  prints the two lines that belong in `/etc/douglas/voice.env`. "Did not
  answer" is the Pi itself, or its name: from Douglas,
  `curl -s -o /dev/null -w '%{http_code}' http://node1:8088/api/fleet` says
  403 when it is reachable. He says his own machine's readings could not be
  taken: `systemctl status douglas-agent douglas-agent-vitals.socket`.
- **Douglas and DougVoice both read OFFLINE, and both are up.** The Pi has
  lost their names, not the machines. On the Pi, `getent hosts douglas`
  finds nothing while `tailscale ping douglas` answers, and
  `/etc/resolv.conf` begins `# Generated by NetworkManager`. The Wi-Fi
  dropped and rejoined; NetworkManager rewrites that file on every rejoin and
  Tailscale writes its own lines back, but after several rejoins in a row it
  can lose the last round (`journalctl -u tailscaled | grep trample` shows
  each one). `sudo tailscale set --accept-dns=false`, then
  `--accept-dns=true`, has Tailscale write the file again, and the deck shows
  both within seconds. `sudo ./pi/pin-fleet.sh` takes DNS out of it: the two
  names go into `/etc/hosts`, and into cloud-init's template where cloud-init
  rebuilds that file at every boot. With the pins in place, a machine that
  reads OFFLINE after it was added to the tailnet again has a stale pin: run
  the script once more.
- **The panel shows its frame, "connecting…", an empty page, and takes no
  touch; the phone page and every other browser are fine.** The page's
  scripts never started on the panel. Its browser has a content blocker
  (uBlock Origin Lite comes with Raspberry Pi OS's Chromium), the lists block
  requests by name, and the page is one graph of modules: one module that is
  blocked, or missing, stops all of it. It happened on 2026-12-20, when the
  lamp's card went in as `js/beacon.js`, a name EasyPrivacy blocks. Nothing
  restarts the panel for this: its watchdog asks whether `deck-api` answers,
  not whether the page started. On the Pi,
  `python3 pi/deck-api/test_ui_names.py --ui /opt/flightdeck/deck-ui` holds
  the installed page against the blocker's own rules and names the file or
  route; run it before a page file or a route gets a new name. What the panel
  shows can be read without standing at it
  (`XDG_RUNTIME_DIR=/run/user/1000 WAYLAND_DISPLAY=wayland-0 grim panel.png`
  over SSH), and `deck-api`'s journal has no `sse: open` from the panel after
  a reload when the page is dead. The browser's own console is closed in
  kiosk mode. A second Chromium started on the Pi to try something needs
  `--password-store=basic`, or the keyring asks for a password on the panel.
- Logs: `journalctl -t flightsim-boot` on the Pi (plus
  `~/flightsim-boot.log` for detached runs).
