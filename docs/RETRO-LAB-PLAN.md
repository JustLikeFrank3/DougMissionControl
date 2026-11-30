# Retro Lab: the plan

Douglas as a digital archaeologist: old drives, floppies and cartridges are
read once into an archive that is never changed afterwards, what is on them
is identified, recovered, converted and indexed, and the machines they came
from are brought back in emulators. Douglas is the operator, the owner is
the curator, Retro Lab is the museum.

This is the plan for building it inside this repository. The decisions it
rests on are in `docs/adr/`. What is built so far, and what is only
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

### 2. Macintosh and legacy drive recovery

- Listing and extracting files, read-only, from HFS and HFS+ (hfsutils,
  libhfsp or The Sleuth Kit: whichever reads the test images correctly is
  chosen and the choice recorded), FAT, NTFS and ext (The Sleuth Kit or the
  kernel's read-only loop mounts), APFS where libfsapfs manages.
- Resource forks, Finder information, type and creator codes and dates
  kept as AppleDouble beside each data fork.
- `recovered/` with provenance for every file; damaged files reported.
- Conversion (LibreOffice, libmwaw, Pandoc, ImageMagick, FFmpeg,
  Tesseract) in fenced, resource-limited workers: the fence of
  `douglas-work` is reused. Originals are kept whatever conversion does.
- The searchable archive: full text (FTS5) and sense (`douglas-embed`),
  with filters for machine, date and type. Search results are the owner's
  own files: from here on, reading them marks the conversation private,
  as reading the owner's records does.

### 3. Amiga

- ADF and HDF listing and extraction with amitools; RDB partitions (already
  identified in milestone 1).
- A floppy adapter interface for Greaseweazle and FluxEngine. A USB floppy
  drive is not assumed to read Amiga disks: it cannot.
- IFF, MOD and MIDI indexing.

### 4. Emulation

- Machine profiles; FS-UAE for the Amiga, Basilisk II, SheepShaver and QEMU
  for the Macintosh, chosen by what actually boots the recovered images.
- Writable overlays over read-only masters; snapshots.
- A remote display; screenshots handed to the eyes model, so Douglas can
  say what is on the screen. Networking off by default.

### 5. Games

- Cartridge reader adapters (Sanni reader, GB Operator, Retrode), each
  probed for what it really is on the bus.
- ROM and save acquisition, repeat-read verification, No-Intro matching.
- The game library, save versions, RetroArch. Writing back to a cartridge
  is a separate operation behind a yes.

### 6. Distributed acquisition

- An acquisition agent for the workstation, the MacBooks and a Pi, on the
  upload protocol of milestone 1 (resumable, checksummed end to end).
- NAS storage backends.

### 7. Maturity

- Advanced search, the pre-turn router for the `retro` tool (measured on
  the real model, as the others were), resource tuning, full documentation.

## How it is tested

- `douglas/test_douglas_retro.py`: the service against synthetic disk
  images it builds itself (every partition scheme and filesystem it claims
  to recognise, and malformed ones), a stand-in `lsblk`, and a stand-in
  ddrescue that reads, fails and resumes on command.
- The tool, the agent's relay, the Pi's relay and the views in the test
  files that already cover their neighbours.
- Each capability is one of: implemented, simulated (works against a
  stand-in, has not met the hardware) or physically verified. The table
  below says which.

## State

| Part | State |
|---|---|
| Archive storage, checksums, deduplication, quota | implemented |
| Persistent jobs, restart recovery, cancel, retry | implemented |
| Import from incoming, resumable upload | implemented |
| Integrity verification, scheduled | implemented |
| Partition and filesystem identification | implemented, on synthetic images |
| Device discovery | simulated (stand-in `lsblk`); not yet run on Douglas |
| Imaging with ddrescue | simulated (stand-in ddrescue); not yet run on a drive |
| Douglas's tool, relays, notices | implemented |
| Web view, app page | implemented |
| Everything in milestones 2 to 7 | not built; reported as such by `capabilities` |

After the first deployment Douglas is asked to evaluate Retro Lab himself,
with the tools he then has, and what he finds missing goes into
`docs/DOUGLAS-BACKLOG.md`.
