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

Built:

- Classic HFS read by `douglas-retro` itself, read-only: every file with
  its data fork, and its resource fork, Finder information, type, creator
  and dates beside it as AppleDouble (`._name`). Held to a volume hfsutils
  made (`douglas/fixtures`), fork for fork. See ADR 0008.
- HFS+ and HFSX the same way, with or without the HFS wrapper Mac OS 8.1 to
  9 put round them. Held to The Sleuth Kit's reading of a volume that
  Apple's own `fsck_hfs` passes. Not read yet, and said so file by file:
  what Mac OS X compressed, links, extended attributes. See ADR 0012.
- Old documents converted with LibreOffice (Word, RTF, WordPerfect, and
  through libmwaw the Macintosh word processors) to a PDF under
  `converted/` and to text, which then takes the place of the salvaged
  words in the index. Each on a copy, inside the workshop's fence where
  that is installed; what a converter reads as noise is not kept. See
  ADR 0013.
- `recovered/<image>/<partition>-<volume>/...`, a row for every file with
  where it was, and damaged files marked with why.
- Words indexed (FTS5): a text file as the Macintosh wrote it, and for a
  word processor's file the runs of words found among its bytes, said to
  be salvaged and not converted. Search by words, name, path, computer,
  kind and year; what it finds makes the conversation private.
- Backup to a place the archive restores from by itself, and export of an
  image with its files, a manifest and `SHA256SUMS`. See ADR 0010.
- The compatibility table, the drives that are never imaged, jobs standing
  aside for a conversation, and how far each part is proven (ADR 0009).

Still to build, in this order:

1. Conversion held to real files from Macintosh word processors
   (ClarisWorks, MacWrite, Word 5): none has been through it. The first
   drive recovered supplies them; what LibreOffice cannot read goes to the
   emulator (milestone 4, `emulator_export`).
2. Pictures, sound and video (ImageMagick, FFmpeg) and the words in a
   scanned page (Tesseract), the same way.
3. Search by sense (`douglas-embed`), beside search by words.
4. On HFS+: what Mac OS X compressed, links, extended attributes.
5. FAT, NTFS and ext (The Sleuth Kit); APFS (libfsapfs).
6. FileVault, with what the owner supplies: FileVault 2 on Core Storage
   (libfvde, with the password or the recovery key), APFS volumes
   (libfsapfs, with the password), and the sparse bundles of the first
   FileVault. Where a tool cannot open a volume, the table says so. A
   password is the owner's to give on the owner's screens, is handed to the
   one job that needs it, and is never written down: ADR 0011.
7. Downloading a recovered file or its PDF, and a gallery of recovered pictures, on
   the owner's screens.

### 3. Amiga

- ADF and HDF listing and extraction with amitools; RDB partitions (already
  identified in milestone 1).
- A floppy adapter interface for Greaseweazle and FluxEngine. A USB floppy
  drive is not assumed to read Amiga disks: it cannot.
- IFF, MOD and MIDI indexing.

### 4. Emulation

- Machine profiles; FS-UAE for the Amiga, Basilisk II, SheepShaver and QEMU
  for the Macintosh, chosen by what actually boots the recovered images,
  and what does not boot said so.
- Writable overlays over read-only masters; snapshots. Networking off.
- A remote display on the owner's screens, with keyboard, mouse and
  game-controller input, full screen, and sound where the emulator and the
  link can carry it.
- A budget for each machine (processor, memory) inside Retro Lab's own, so
  that a running Macintosh does not slow Douglas's answers.
- For Douglas, through the same `retro` tool: `screenshot` (what is on the
  screen, put into words by his eyes), and two narrow ways to act on a
  machine that is running: `keys` (type this, press that) and `pointer`
  (click here). They reach the emulator and nothing else, only a machine
  Retro Lab started, and every use is in the history.
- Inspecting old programs and exporting what no converter reads: Douglas
  opens the document in the program that made it, inside the emulator, and
  saves it out in a form that can be read (`emulator_export`), looking at
  the screen between steps. The original stays as it was.

### 5. Games

- Cartridge reader adapters (Sanni reader, GB Operator, Retrode), each
  probed for what it really is on the bus.
- ROM and save acquisition, repeat-read verification, No-Intro matching.
- The game library, save versions, RetroArch. Writing back to a cartridge
  is a separate operation behind a yes.

### 6. Distributed acquisition

- An acquisition agent for the workstation, the MacBooks and a Pi, on the
  upload protocol of milestone 1 (resumable, checksummed end to end).
- NAS storage backends (a NAS that is mounted already serves as the backup
  place).

### 7. Maturity

- The pre-turn router for the `retro` tool (measured on the real model, as
  the others were), resource tuning, full documentation.

## Budgets

Retro Lab stands behind Douglas's answers, and is held there four ways:

| | |
|---|---|
| the unit | idle I/O class, `Nice=10`, `CPUWeight=20`, `MemoryHigh=1G`, `MemoryMax=2G` |
| the work | a megabyte at a time; what was copied is written out and dropped from the page cache every 64 MB, so a 500 GB drive does not fill unified memory |
| a conversation | a job stands aside while someone is talking to Douglas (`RETRO_YIELD`): a copy waits between pieces, ddrescue is stopped and continued; for at most three minutes at a stretch |
| the count | `RETRO_WORKERS` jobs at once (1), `RETRO_MBPS` if a ceiling is wanted, `RETRO_RESERVE_GB` and `RETRO_QUOTA_GB` for the disk |

Conversion and indexing (milestone 2) and each emulator (milestone 4) get
budgets of their own under the same ceiling when they are built.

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

Each part is one of: implemented and tested on images the tests make
themselves (synthetic); tested on a volume another implementation made
(reference); tested against a stand-in for hardware or a program
(simulated); or verified on real hardware. The service reports the same
four, and the last only on the owner's word (`attest`).

| Part | State |
|---|---|
| Archive storage, checksums, deduplication, quota | synthetic |
| Persistent jobs, restart recovery, cancel, retry | synthetic |
| Import from incoming, resumable upload | synthetic |
| Integrity verification, scheduled | synthetic |
| Partition and filesystem identification | synthetic |
| Device discovery; the system's, the archive's and the backup's drives kept out | simulated (stand-in `lsblk`) |
| Imaging with ddrescue | simulated (stand-in ddrescue) |
| HFS recovery with resource forks and Finder information | reference (hfsutils) |
| HFS+ recovery, wrapped and bare | checked (Apple's fsck passes the volume; The Sleuth Kit reads it the same) |
| Document conversion | partly: real LibreOffice, in the fence, on Word 97 and RTF files LibreOffice made; no Macintosh word processor's file yet |
| Text indexing and search | reference |
| Backup, restore, export | synthetic |
| Standing aside for a conversation | synthetic |
| Douglas's tool, relays, notices, web view, app page | implemented |
| Search by sense, other filesystems, FileVault, pictures and sound | not built |
| Milestones 3 to 7 | not built; reported as such by `capabilities` |
| Anything at all on real hardware | not yet |

After the first deployment Douglas is asked to evaluate Retro Lab himself,
with the tools he then has, and what he finds missing goes into
`docs/DOUGLAS-BACKLOG.md`.
