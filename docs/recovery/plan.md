# Retro Lab: the plan

Douglas as a digital archaeologist: old drives, floppies and cartridges are
read once into an archive that is never changed afterwards, what is on them
is identified, recovered, converted and indexed, and the machines they came
from are brought back in emulators. Douglas is the operator, the owner is
the curator, Retro Lab is the museum.

This is the plan for building it inside this repository. The decisions it
rests on are in `docs/architecture/decisions/`. What is built so far, and what is only
planned, is said at the end and kept current: nothing in this document
counts as working because it is described here.

## What was already here, and is used

Retro Lab adds one service and one tool. Everything else it needs was in
the repository already.

| Need | What is used | Where |
|---|---|---|
| Agent runtime, tool registry | the voice pipeline's `TOOLS` / `offer_tools()` / `run_tool()` | `douglas/douglas-voice.py` |
| A tool the owner can switch off | `douglas-switch` and `TOOL_FACTS` | `douglas/douglas-switch.py` |
| A yes before something that cannot be undone | the pipeline's held change (`CONVO["pending"]`, `/approval`), and hold-to-arm on the owner's screens | `douglas-voice.py`, `pi/deck-ui/js/ui.js` |
| A service with a door for him and a door for the owner | the pattern of `douglas-memory`: two sockets, told apart by group | `douglas/douglas-memory*.socket` |
| Long work that outlasts a turn | the pattern of `douglas-work`: a manager that keeps jobs, answers at once | `douglas/douglas-work.py` |
| Mission Control's hands on Douglas | `douglas-agent` (:9111), relayed by `deck-api` on the Pi | `douglas/douglas-agent.py`, `pi/deck-api/deck_api.py` |
| Notifications, with one notice a thing | the agent's watch (`findings()`, `Watch`), notices kept by `douglas-memory`, pushed to the phone by `deck-api` | same files, `push_watch()` |
| Record of what was done | `audit()` into the memory's log, plus Retro Lab's own history | `douglas-voice.py` |
| Vitals, disk, service health | `AGENT_UNITS`, `AGENT_DISKS` in `douglas-agent` | `douglas/setup.sh` |
| Vision | the eyes model (`EYES_URL`, `see()`), for emulator screenshots later | `douglas-voice.py` |
| Semantic search | `douglas-embed`, the CPU embedding model the memory uses | `douglas/douglas-embed.service` |
| Web panel, phone page | ES modules, one view shared by both (`memory.js`, `notices.js`) | `pi/deck-ui/js/` |
| iOS app | the Expo app; a page per part of the deck | `phone/` |
| Private networking, authentication | the tailnet, the deck token, the agent token | unchanged |
| Tests, CI | standalone `test_*.py`, `tests/test_*.sh`, one workflow | `.github/workflows/tests.yml` |
| Install and update | one installer a service, `update.sh` runs those that are installed | `douglas/*-setup.sh` |

Not introduced: a second agent runtime, a second memory, a second
notification path, a second approval mechanism, a job queue product, a web
framework, a Python dependency.

One correction to the brief: the phone app is Expo (React Native), not
Capacitor. The Retro Lab page is built in the Expo app.

## The shape of it

```
 phone app / phone page / panel
        │  deck token
        ▼
 deck-api (Pi)  ── /api/douglas/retro ──►  douglas-agent (:9111, Douglas)
                                                  │ owner.sock
 "what drives are connected?"                     ▼
 douglas-voice ── retro tool ── assistant.sock ► douglas-retro ──► /srv/retro-lab
                                                  │                 originals/ (masters, read-only)
                                                  │ jobs            catalog/retro.db
                                                  ▼                 recovery-maps/ ...
                                    ddrescue, and later: filesystem
                                    readers, converters, emulators
```

`douglas-retro` is one program, stdlib only, like the others. It keeps the
archive, the catalogue (SQLite) and the jobs, and answers one line of JSON
with one line of JSON. Each answer has `text`, in plain words for Douglas
to answer from, and the same facts as fields for the screens.

Adapters are entries in tables inside it (what is recognised, what images a
drive, and later what reads a filesystem, converts a document, runs a
machine). Each says for itself whether it is ready, and if not, why: the
software is not installed, the hardware is not connected, the service may
not read the device, or the part is not built yet. Douglas's account of
what Retro Lab can do is that report, read at the time he is asked.

## Milestones

Each is a set of changes that can be reviewed alone. Earlier ones do not
wait for hardware; what needs hardware is built behind an adapter and
tested with a stand-in, and is said to be unverified until it has met the
real thing.

### 1. Foundation (this change)

- Plan and decision records.
- `douglas-retro`: the archive layout, content-addressed masters with
  SHA-256, the catalogue, jobs that survive a restart, import from the
  incoming directory, resumable upload, integrity verification (asked for,
  and by itself on a schedule), storage figures with a reserve and a quota.
- Device discovery, and imaging a drive with GNU ddrescue: capacity
  checked first, a recovery map kept, resumable, cancellable, with
  throughput, time left and read errors. (This is the first part of
  milestone 2, brought forward because everything after depends on it.)
- Identification: container format, partition scheme (Apple Partition Map,
  MBR, GPT, Amiga RDB, none) and filesystem (HFS, HFS+, APFS, MFS, FAT,
  exFAT, NTFS, ext2/3/4, Amiga OFS/FFS and kin, ISO 9660), and whether a
  volume is encrypted where its header says so.
- Douglas's `retro` tool; the agent's and deck-api's relay; notices.
- The Retro Lab view on the phone page and the panel, and a page in the app.

### 2. Recovery, conversion and search

Built:

- Classic HFS, and HFS+ and HFSX with or without an HFS wrapper, read by
  `douglas-retro` itself: every file with its resource fork, Finder
  information, type, creator and dates beside it as AppleDouble. ADRs
  0008 and 0012.
- FAT, exFAT, NTFS, ext2/3/4 and ISO 9660 through The Sleuth Kit, held to
  volumes the usual `mkfs` tools made. A folder it passes over without a
  word is found out and said. ADR 0014.
- Old documents converted with LibreOffice, on a copy, in the workshop's
  fence. ADR 0013.
- Search by words (FTS5) and, where `douglas-embed` is installed, by what a
  file is about. ADR 0015.
- Backup, restore, export; the compatibility table; drives that are never
  imaged; jobs standing aside for a conversation; how far each part is
  proven. ADRs 0009 and 0010.

Built since, each with its own decision record or section:

- **On HFS+: what Mac OS X compressed, links, extended attributes.** Held
  to a second reference volume, of the Mac OS X kind, that Apple's `fsck`
  passes and The Sleuth Kit reads (ADR 0012).
- **APFS, and FileVault.** Through libfsapfs and libfvde in a helper
  process, with nothing mounted and no decrypted copy written; what
  unlocks a volume is given on the owner's screens and kept nowhere
  (ADRs 0011, 0021). Shown against stand-ins for the libraries, and the
  real libfsapfs on an empty container: no real volume with files, and no
  real FileVault volume, has been read.
- **Pictures, sound and video converted; the words in a scanned page.**
  ImageMagick, FFmpeg and Tesseract, in the fence.
- **Downloads.** One file, its PDF, its preview, an image, a game's save,
  or a search's worth as one zip, through both relays as they are read.
- **Backup checked by something else.** `SHA256SUMS` over every file, and
  `check_backup`, which reads it back and tries the restore (ADR 0010).
- **Source code and duplicates** as things to search for.

Not built: LUKS and BitLocker (identified, not opened), MFS (identified,
not read), conversion of HyperCard stacks and mail archives, image
metadata in the index. `tools/make-mac-fixtures.sh`, run on a Macintosh,
makes the real HFS+, APFS and FileVault volumes that the tests then read.

### 3. Amiga

Built: OFS and FFS, with or without international names, on floppies and in
hard-drive partitions, read by `douglas-retro` and held to disks amitools
made; protection bits, comments and dates kept as `.uaem`; IFF pictures,
MOD and MIDI known by how they begin. ADR 0016.

Not built: reading a floppy at the flux level (Greaseweazle, FluxEngine).
It is an adapter for hardware that is not here, and a USB floppy drive
cannot stand in for it: it does not read Amiga disks at all.

### 4. Emulation

Built: an image run in QEMU with no window, as a PC, a Power Macintosh G4
or (with its ROM in `firmware/`) a Quadra 800. Its disk is an overlay over
the master; it has no network; so many at once, each with so much memory.
Its screen as a picture, and for a PC in text mode letter for letter; typed
on and pointed at. For Douglas through `retro` (`start`, `screenshot`,
`keys`, `pointer`, `stop`), with what his eyes see of the screen; for the
owner on the MACHINES tab, where a touch on the picture is a click. ADR 0017.

Run for real on a boot disk the test makes. **No old system has been booted
in it, and no Macintosh at all**: whether System 7 starts in the Quadra 800
with the Performa's image is the next thing to find out, and may well be
no (the Performa is not a Quadra).

Built since (ADR 0020):

- **A stage** for emulators that draw in a window: a screen in memory
  (Xvfb), a sound card that plays to nobody (PulseAudio), a keyboard,
  mouse and controller worked by xdotool. FS-UAE runs an Amiga on one,
  RetroArch a console, Basilisk II a 68k Macintosh once its ROM is in
  `firmware/`, SheepShaver where it is installed.
- **The screen live, and the sound**, as plain pictures and samples
  through the agent and the deck; **the page's keyboard, a mouse, a
  controller (Gamepad API) and an on-screen pad** as the machine's. WebRTC,
  VNC and HLS were weighed and not chosen; the delays are measured.
- **Snapshots by name** for machines QEMU runs; restart; what a machine
  has used of the processor and of memory.
- **A document opened in the program that made it**: an image's recovered
  files lent to a machine as a second drive, and what a program there
  saves taken into the archive, marked as made in an emulator.

Run for real: FS-UAE comes up to its built-in Kickstart's Workbench
screen; a real QEMU is kept as it stands and put back. **No old system
has been booted in any of them**: that needs the systems' own ROMs and
disks.

Not built: per-machine CPU, display and peripheral settings; Mini vMac,
DOSBox-X and MAME (weighed in the reconciliation, not integrated).

### 5. Games

Built: every cartridge image known for its console, title, region and
revision by its own header, with checksums of the game itself, and by a
No-Intro catalogue where one is brought in; saves kept as versions; a
cartridge read from a reader that shows it as a small drive (Retrode, GB
Operator), the game twice and compared, with its save. ADR 0018.

Built since: a game played in RetroArch from the library, with a copy of
its newest save, seen and heard live and played with a controller; what
it saves kept as a new version when it stops; a save handed over as a
download. Run for real on a NES cartridge the test assembles by hand.

Not built: artwork and release data (no local source for them), emulator
save states, and writing a save back to a cartridge, which needs the
reader and will sit behind a yes. No reader has been connected: that it
shows the cartridge as a FAT volume with the game as a file is what its
makers say, and is what the stand-in does. The GB Operator speaks a
protocol of its own and is not supported.

### 6. Distributed acquisition

Built: `tools/retro-acquire.py`, run on the machine the drive is connected
to (Linux or macOS): it reads the drive there, takes its checksum, and
sends it through the deck in pieces, resumably. ADR 0019. A mounted NAS
serves as the backup place.

Built since: the station says how far it is as it reads and sends, and
which drives it has connected; that is shown with the jobs and the drives
in Mission Control and said to Douglas.

Not built: the agent as an installed service, and `diskutil` in place of
`lsblk` for a MacBook. Not yet run on a second machine.

### 7. Maturity

Built: notices, scheduled integrity checks, budgets, the account of what
works kept short enough to reach Douglas whole.

Built since: the pre-turn router for the `retro` tool (`RETRO_ROUTE`),
and `tools/retro-eval.py`, which measures it and Douglas's own choice of
tool against his real model, checks every lookup through his own socket,
and tries search by sense with the embedding service the machine has.
The router is off until that has been run on Douglas and says to switch
it on. CI installs the real emulators, converters and libraries in a
second job in which a skipped real-tool test is a failure.

`docs/recovery/reconciliation.md` holds every requirement of the
specification against what is here.

## Budgets

Retro Lab stands behind Douglas's answers, and is held there four ways:

| | |
|---|---|
| the unit | idle I/O class, `Nice=10`, `CPUWeight=20`, `MemoryHigh=3G`, `MemoryMax=4G` |
| the work | a megabyte at a time; what was copied is written out and dropped from the page cache every 64 MB, so a 500 GB drive does not fill unified memory |
| a conversation | a job stands aside while someone is talking to Douglas (`RETRO_YIELD`): a copy waits between pieces, ddrescue is stopped and continued; for at most three minutes at a stretch |
| the count | `RETRO_WORKERS` jobs at once (1), `RETRO_MBPS` if a ceiling is wanted, `RETRO_RESERVE_GB` and `RETRO_QUOTA_GB` for the disk |

A converter is given one file of at most `RETRO_CONVERT_MB` for at most
`RETRO_CONVERT_S`; `RETRO_EMULATORS` machines run at once (1), each with
at most `RETRO_EMU_MB`; a library that reads a volume has a helper of its
own with a cap on its memory.

## The first test on hardware

When the IDE adapter arrives. The aim is not to identify the disk: it is
to end with the old documents recovered, kept, and found by asking Douglas.

1. Connect the Performa's drive through the adapter. Do not mount it.
2. "Douglas, what drives are connected?" The drive is there, with its
   model and serial, and can be imaged. (If not: `capabilities` says
   whether it is the program, the hardware or a permission.)
3. "Image it. It is from the Performa." Watch the job on the phone. A
   drive of that age may have unreadable areas: the job then ends as NOT
   WHOLE, and TRY AGAIN reads only what is missing. Let the drive cool
   between tries. Keep it as it is only when trying again reads no more.
4. Put the drive away. Everything from here is done on the image.
5. "What is on it?" Apple Partition Map and an HFS volume are expected, or
   HFS+ if a later system was installed. Both are read.
6. "Recover its files." Then "convert its documents." Then "find my paper
   on ..." with two or three words of it.
6a. "Run it." A System 7 volume asks for the Quadra 800, which needs its
   ROM in `firmware/`; whether the Performa's own system starts in it is
   not known. What the screen shows is the answer either way.
7. In Mission Control, under RETRO LAB: back the archive up, and export the
   image.
8. Tell Retro Lab what was seen, so that it stops saying "simulated":
   `attest` for `devices`, `acquire`, `recover_hfs` and `fs:HFS` (on the
   owner's door), and `convert` once a ClarisWorks or MacWrite file has
   come out right.

What to write down for the next change: the drive's partition map as
`image` prints it, any file that came out damaged, and for each kind of
document (by the type and creator `file` prints) whether the PDF is right,
wrong, or was not made. Those last are the first for the emulator.

## How it is tested

- `douglas/test_douglas_retro.py`: the service against synthetic disk
  images it builds itself (every partition scheme and filesystem it claims
  to recognise, and malformed ones), a stand-in `lsblk`, a stand-in
  ddrescue that reads, fails and resumes on command, and a Macintosh
  volume made by hfsutils, whose own reading of it is what the recovery is
  held to.
- The tool, the agent's relay, the Pi's relay and the views in the test
  files that already cover their neighbours.
- Each capability is one of: implemented, simulated (works against a
  stand-in, has not met the hardware) or physically verified. The table
  below says which.

## State

Each part has been shown one of four ways: by its own tests on files they
make; against a stand-in for hardware; with the real programs, or on
volumes other programs made and judged; or on real hardware. The service
reports the same (`proof`), and the last only on the owner's word
(`attest`). `docs/recovery/reconciliation.md` has every requirement.

| Part | Shown by |
|---|---|
| Archive, checksums, deduplication, quota, jobs, import, upload, integrity checks, downloads | its own tests |
| Partition and filesystem identification | its own tests |
| Device discovery; protected drives; imaging with ddrescue; a cartridge reader; a station elsewhere | a stand-in for the hardware |
| HFS recovery | real tools (hfsutils) |
| HFS+ recovery, with what Mac OS X compressed, links, attributes | real tools (Apple's fsck, The Sleuth Kit, lzfse) |
| Amiga OFS/FFS recovery | real tools (amitools) |
| FAT, NTFS, ext, ISO 9660 recovery | real tools (mkfs.fat, mke2fs, mkntfs, genisoimage) |
| APFS | the real libfsapfs on an empty container; with files, a stand-in for the library |
| FileVault | stand-ins for the libraries only |
| Search by words | real tools |
| Search by sense | a stand-in for the embedding model |
| Document conversion | real LibreOffice on Word 97 and RTF; no Macintosh word processor's file yet |
| Pictures, sound, film, OCR | the real programs, on files those programs made |
| Backup, restore, export | its own tests, and `sha256sum` |
| Game library, saves | its own tests (made-up cartridges with real headers) |
| Playing a game | real RetroArch on a cartridge the test makes |
| Emulation: PC | real QEMU on a test boot disk, with snapshots; no old system booted |
| Emulation: Amiga | real FS-UAE as far as its built-in Kickstart; no Commodore system booted |
| Emulation: Macintosh | QEMU starts, nothing booted; Basilisk II and SheepShaver against a stand-in |
| Live screen, sound, keyboard, mouse, controller | real, in headless Chromium, by hand; nothing on a phone |
| Douglas's tool, relays, notices, web view, app page | their own tests; the app not run on a phone |
| The router; Douglas's own choice of tool | stand-ins for the model: `tools/retro-eval.py` measures the real one |
| Flux floppies, cartridge write-back | not built: they need the hardware |
| Anything at all on real hardware | not yet |

After the first deployment Douglas is asked to evaluate Retro Lab himself,
with the tools he then has, and what he finds missing goes into
`docs/roadmap/backlog.md`.
