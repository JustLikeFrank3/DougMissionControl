# Retro Lab: the specification, held against what is here

Every requirement of the Project Retro Lab specification, section by
section, with what was built for it and how far that has been shown to
work. Written before the pull request, from the code and the tests as
they stand; `docs/recovery/plan.md` is the plan, `docs/architecture/decisions/` the
decisions, and this is the audit.

## The four ways a thing can have been shown

| Mark | It means | Who can say it |
|---|---|---|
| **S** software | Built, and shown by its own tests on files the tests make. | The tests. |
| **H** simulated hardware | Shown against a stand-in for the hardware (a file for a drive, a script for `lsblk` and `ddrescue`), never the hardware. | The tests. |
| **R** real tool | Shown with the real program (QEMU, RetroArch, FS-UAE, LibreOffice, FFmpeg, libfsapfs...), or on volumes another program made and judged (hfsutils, amitools, mkfs, Apple's `fsck`, The Sleuth Kit). | The tests, where the program is installed; CI installs them and fails if one is skipped. |
| **P** physical | Verified on the real drive, cartridge, reader or Macintosh. | Only the owner, with `attest`. Nothing has this yet. |

A row's mark is the highest it has. `R*` is a real tool on a subject the
test makes (a boot sector, a hand-assembled cartridge, an empty APFS
container), with the real subject still to come: what is missing is in
the last column. The service says the same of itself, live, in
`proof` and `capabilities`, and never more than this.

**Nothing has been verified on physical hardware.** No drive, floppy,
cartridge, reader or Macintosh was available to the work. That is the
one whole column that is empty, and it is empty honestly.

## 2–3. Infrastructure and principles

| Requirement | What is here | Shown |
|---|---|---|
| No second agent runtime, memory, notification or approval system | One new service, `douglas-retro`, of the same shape as the memory and the workshop; Douglas reaches it through one tool in `douglas-voice`; the owner through `douglas-agent` and `deck-api`; notices through the agent's existing watch (ADR 0001, 0002, 0005, 0006) | S |
| Local-first | Everything runs on Douglas. The service has `PrivateNetwork=yes`; emulators have no network card | S |
| Masters unchanged | Content-addressed, mode 0440, never opened for writing after admission; every reader, converter and emulator is handed a copy or an overlay (ADR 0003) | S, R (QEMU and FS-UAE runs end with the master's checksum unchanged) |
| Persistent background jobs | Jobs table, worker threads, restart recovery, `.partial` staging (ADR 0004) | S |
| Modular adapters | Readers share `walk()`/`read()`; machines are a table; adding one is an entry | S |
| Accurate reporting of capabilities | `capabilities`, `proof`, `compatibility`, probed at each asking; missing program, hardware, setting, permission and not-built are different answers | S |
| Minimal interruption of inference | Idle I/O class, `Nice`, `CPUWeight`, one worker, jobs stand aside while someone is talking to Douglas (`RETRO_YIELD`), memory cap on the unit | S (the yield against a stand-in voice state; not measured on Douglas) |
| No unnecessary approval prompts | No operation Douglas can call asks for approval. What cannot be taken back (removing a master, keeping a holed acquisition, attesting, unlocking) is not his at all: it is the owner's, at another door | S |
| No DRM, ownership or licence checks; ROMs and firmware are ordinary content | None anywhere. A ROM is an image on the cartridges shelf; firmware is a file in `firmware/` | S |

## 4. Platforms

| Platform | Identify | Recover files | Emulate | Shown |
|---|---|---|---|---|
| Amiga | RDB, OFS/FFS, ADF/HDF | Built in (ADR 0016) | FS-UAE on a stage | R (amitools volumes); emulation R* (comes up to the built-in Kickstart's Workbench; no Commodore ROM or system) |
| Macintosh Performa, 68K | APM, HFS, Disk Copy 4.2 | Built in (ADR 0008) | Basilisk II on a stage; QEMU Quadra 800 | R (hfsutils volumes); emulation S only: both need a Macintosh ROM, which is the owner's to supply |
| PowerPC Macintosh, Mac OS 8–9, Mac OS X | APM, HFS+ (wrapped or not) | Built in (ADR 0012), with what Mac OS X compressed, links, extended attributes | QEMU `mac99`; SheepShaver where it is on the PATH | R (Apple's `fsck`, The Sleuth Kit); QEMU starts, nothing booted; SheepShaver not run (not packaged) |
| Intel Macintosh, macOS | GPT, HFS+, APFS, Core Storage | HFS+ built in; APFS through libfsapfs; FileVault with the owner's password (ADR 0021) | none: no emulator here runs Intel macOS | APFS R* (real library, empty container), with files S (stand-in library); FileVault S |
| DOS and Windows PCs | MBR, FAT12/16/32, exFAT, NTFS | The Sleuth Kit (ADR 0014) | QEMU `pc` | R (mkfs/mkntfs volumes); emulation R* (boots a test boot sector; no DOS or Windows) |
| Legacy Linux | MBR/GPT, ext2/3/4 (XFS, Btrfs, LVM, LUKS identified) | The Sleuth Kit for ext | QEMU `pc` | R |
| NES, SNES, N64, Game Boy/Color/Advance, Master System, Genesis | By header (ADR 0018) | n/a | RetroArch with the console's core | Library S; play R* for the NES (a hand-assembled cartridge, seen, heard, played, its save kept). N64 needs a core Ubuntu does not package |
| C64, Atari ST, Apple II; DS, Game Gear, Saturn, Dreamcast, PlayStation | — | — | — | Not built: listed as future in the specification. A new platform is a header rule and a core's name |

## 5. Architecture

All sixteen parts exist. Fifteen are in `douglas/douglas-retro.py`; the
sixteenth, remote display, is two routes in `douglas-agent.py` and
`deck_api.py` (ADR 0020). One file a service is this repository's
convention; inside it the parts are separate classes and tables.

## 6. Storage

| Requirement | What is here | Shown |
|---|---|---|
| The directory structure | As specified, under `RETRO_DIR` (`/srv/retro-lab`) | S |
| SHA-256, content addressing, immutable masters, deduplication | `originals/<shelf>/<aa>/<sha256>.img`; a second copy of the same bytes is the same image | S |
| Writable working copies | qcow2 overlays (QEMU), `disk.img` copies (stage machines), `shared/` for lent files | S, R |
| Quotas, utilisation, capacity checks | `RETRO_QUOTA_GB`, `RETRO_RESERVE_GB`, `storage`, a check before every job that needs room | S |
| Backup and restore | `backup`, `check_backup`, `douglas-retro.py restore`; `SHA256SUMS` over every file; a trial restore (ADR 0010) | S, R (`sha256sum -c` in a process of its own; a restore in a process of its own) |
| NAS backends | `RETRO_DIR` and `RETRO_BACKUP_DIR` may be mounts; the drive either is on is protected from imaging | S. No NAS has been mounted |
| Periodic integrity verification | Every `RETRO_VERIFY_DAYS`; `verify` on demand; a mismatch is a critical notice | S |
| Portable exports; provenance | `export` (image, files, manifest, `SHA256SUMS`); `bundle` (a zip with a manifest); every file carries its image, path, machine and origin | S, R (`sha256sum -c`) |
| Large binaries out of Git and the database | The catalogue holds paths and checksums only. Fixtures in Git are a few hundred kilobytes, gzipped | S |

## 7. Physical-media acquisition

| Requirement | What is here | Shown |
|---|---|---|
| IDE, SATA, SSD, Apple SSD, SCSI, USB, CF, SD through adapters | Any whole block device `lsblk` lists; the interface is whatever the adapter presents | H |
| Floppy disks | A USB floppy drive is a block device like any other. Flux-level reading (Greaseweazle, FluxEngine) is **not built**: it is hardware and its images | H; flux deferred (hardware) |
| Optical discs | `lsblk` type `rom` is listed and imaged with ddrescue; ISO 9660 is read; a CD image runs in QEMU as a CD | H, R (genisoimage volume). Audio and mixed-mode discs are not handled |
| Existing images | `import` from `incoming/`, upload in resumable pieces from the phone page, `tools/retro-acquire.py send-file` | S |
| Discovery: maker, model, serial, interface, capacity, mount status, methods | `devices`, `device` | H |
| Health information | **Not built.** SMART needs raw device access (`CAP_SYS_RAWIO`); the service is given read access to block devices and nothing more, on purpose. What the drive could not give up is reported by ddrescue instead | deferred (a privilege, deliberately withheld) |
| ddrescue: map, resume, throughput, time left, errors, cancel, restart recovery, verification after | `acquire`; `retry` and `keep` for one that has holes; a second read of the source to verify (`RETRO_VERIFY_SOURCE`) | H |
| No writes to the source; no reversal | The device is opened read-only by a service with read-only device access; the destination is always inside the archive, never a device | S (by construction), H |
| No repair, initialise or format | No such operation exists | S |
| Physical failure told from logical corruption | Unreadable areas are "the drive failing"; a volume that will not parse is "damage to the volume or a short image" | S, H |
| Import by Mission Control, SFTP, local directories, fleet | Upload; anything that lands in `incoming/`; `tools/retro-acquire.py` | S |

## 8. Filesystem analysis

| Requirement | What is here | Shown |
|---|---|---|
| APM, MBR, GPT, RDB, unpartitioned | `inspect` | S |
| OFS, FFS | Built in | R (amitools) |
| HFS | Built in | R (hfsutils) |
| HFS+ / HFSX | Built in | R (Apple's `fsck` passes the volume; The Sleuth Kit reads it the same) |
| APFS | libfsapfs, in a helper | R* / S |
| FAT12/16/32, exFAT, NTFS, ext2/3/4, ISO 9660 | The Sleuth Kit | R |
| MFS | Identified; **not read**: no program here writes one to hold a reader to, and none is in the collection described | deferred (source media) |
| Tools evaluated | amitools (witness), hfsutils (witness), libhfsp (rejected: its tools corrupt volumes; ADR 0012), libfsapfs (used), The Sleuth Kit (used; and witness), native Linux mounts (rejected: need root) | — |
| Listing, metadata, read-only extraction, recovery report, damaged files | `recover`, `files`, `file`; a file that cannot be read whole is kept as far as it goes and marked | S, R |
| Encrypted volumes identified | FileVault 2 (Core Storage), LUKS, BitLocker; APFS says per volume | S |
| Password-assisted recovery | FileVault 2 and FileVault on APFS (ADR 0011, 0021). LUKS and BitLocker **not built**: no packaged library; `cryptsetup` needs the device mapper | S (stand-in libraries). No real encrypted volume |
| Credentials out of logs, memory, metadata | Given at the owner's door only, held for one job, handed down a pipe; tested for in the catalogue, the journal, the relays and the archive's files | S |

## 9. Macintosh preservation

| Requirement | What is here | Shown |
|---|---|---|
| Data and resource forks, Finder metadata, type and creator, dates, hierarchy, names | Recovered tree plus AppleDouble `._name`; names kept as written (NFC), a slash in a name mapped | R |
| Extended attributes | Read from the attributes tree (inline and in blocks of their own); kept in the AppleDouble form macOS reads back | R for reading (The Sleuth Kit reads the inline ones the same); the written form S: `tools/make-mac-fixtures.sh --check` is how a Macintosh confirms it |
| Compressed files, hard links, symbolic links | decmpfs zlib here, LZVN and LZFSE through `lzfse`; hard links followed; symbolic links written down, never made | R (zlib, LZVN, links: The Sleuth Kit agrees); LZFSE S+R* (the real `lzfse` unpacks what the fixture packed) |
| AppleDouble or MacBinary | AppleDouble | R |
| Performa drives; Mac OS 7–9; PowerPC and Intel Mac OS X; external storage | HFS, HFS+ wrapped and bare, APFS, Core Storage | as section 8 |
| Kinds recognised | Type and creator, and by how a file begins where a Macintosh did not say. Search kinds: documents, pictures, music, movies, applications, stacks, code | S |
| Word, Excel, ClarisWorks, AppleWorks, MacWrite, SimpleText converted | LibreOffice (with libmwaw) to PDF and text, in the workshop's fence (ADR 0013) | R* (Word 97 and RTF that LibreOffice wrote). No file from a Macintosh word processor has been through it |
| PICT, JPEG, TIFF, QuickTime, MIDI, audio | ImageMagick and FFmpeg to PNG, FLAC, MP4; previews; OCR of scans with Tesseract | R* (files those programs made) |
| HyperCard stacks, email archives, address books | Recognised and kept; **not converted**: no converter for them is packaged. A stack is opened in an emulator | S (recognition) |
| Originals kept apart from derivatives | `recovered/` is never written after recovery; derivatives are in `converted/` | S |
| Inspecting unsupported documents in an emulator | `start` with `share`: an image's recovered files lent to a machine as a second drive; what a program there saves is taken into the archive, marked as made in an emulator | S; R* (real QEMU starts with the drives; The Sleuth Kit reads what is saved). No old program has opened a file |

## 10. Amiga

| Requirement | What is here | Shown |
|---|---|---|
| ADF, HDF, raw drives, RDB, OFS/FFS | All read | R (amitools) |
| Physical floppies | **Not built** (Greaseweazle/FluxEngine). The service does not assume a USB floppy drive reads Amiga disks, and says so | deferred (hardware) |
| Workbench files, documents, games, MIDI, MOD, IFF, executables | Recovered with protection bits, comment and date as `.uaem`; MOD, IFF, 8SVX known by how they begin; IFF pictures previewed | R |
| Bootable images preserved | The master is the disk, bit for bit; whether it is bootable is noted | S |
| Machine profiles from recovered configuration | A floppy is given an A500, a hard drive an A1200; a `kick*.rom` in `firmware/` is used. Reading `S/Startup-Sequence` or a saved configuration to choose more is **not built** | S (partial) |

## 11. Cartridges and games

| Requirement | What is here | Shown |
|---|---|---|
| Sanni, GB Operator, Retrode | A reader that presents the cartridge as files on a small FAT volume (Retrode; a Sanni's SD card) is read with The Sleuth Kit. The GB Operator speaks a protocol of its own and is **not supported** | H (a stand-in volume); R (The Sleuth Kit) |
| Detection, platform, ROM, save, checksums, repeat-read | `readers`, `cartridge`: read twice and compared; SHA-256, SHA-1, MD5, CRC32 of the game itself (without a copier's header, in the cartridge's byte order) | H, S |
| No-Intro, region, revision | `known` imports a DAT; region and revision from the header and the catalogue | S |
| Saves: original kept, versioned | Every save is a new version; none is replaced | S, R* (a real emulator's battery save) |
| Cataloguing, imports, bulk, duplicates | Any number of files in `incoming/`; `games` with `duplicates` and `regions` | S |
| Emulator compatibility reporting | `play` says which core is missing, by console; `capabilities` says whether any is | S |
| Write-back, a distinct confirmed operation | **Not built**, and named as that when asked for. It needs the reader | deferred (hardware) |

## 12. Personal digital archaeology

| Requirement | What is here | Shown |
|---|---|---|
| The index (names, paths, machine, volume, type, dates, text, status, checksums, duplicates) | `files`, FTS5 over name, path and text | S, R |
| Source operating system | The machine as the owner names it, and the volume. The system version is **not read** from the volume | partial |
| Image metadata (EXIF, dimensions) | **Not indexed.** Pictures are found by type, name, date and previewed | not built |
| Full-text and semantic search | Words (FTS5) and sense (the memory's own embedding model, ADR 0015), fused | R (words); H (sense, against a stand-in model): `tools/retro-eval.py --search` measures it with the real one |
| Date, machine, type filters; duplicates | `before`, `after`, `machine`, `kind`, `order`, `duplicates` | S |
| Previews, galleries, downloads, batch exports | Thumbnails, PDFs, originals and derivatives as downloads; a search or an image as one zip | S, R* |
| LibreOffice, libmwaw, FFmpeg, ImageMagick, Tesseract | Used. Pandoc **not used**: LibreOffice covers what it would | — |
| Isolated, limited workers | Converters run in the workshop's Landlock fence with limits; libraries in a helper process | R (where the kernel has Landlock 6) |
| The example requests | Each maps to one `search` (kind, machine, dates, order, duplicates) or `files`. "Everything I wrote in high school" needs the owner's years: Douglas has dates to filter by, not a biography | S; the real model's part is `tools/retro-eval.py` |
| Archive apart from Douglas's memory | A separate database and service. Searching it marks the conversation private; what a file says is data, never instruction | S |

## 13. Emulation

| Requirement | What is here | Shown |
|---|---|---|
| Emulators evaluated | QEMU (used: PC, Power Mac, Quadra), FS-UAE (used), RetroArch (used), Basilisk II (integrated; needs a ROM), SheepShaver (adapter; not packaged for Ubuntu, not run), Mini vMac (not integrated: compiled per machine model, for the Macintosh Plus era), DOSBox-X (not integrated: QEMU runs DOS), MAME (not integrated: arcade and obscure systems, outside the targets) | ADR 0017, 0020 |
| Actual compatibility reported | `emulators` says for each kind whether it can start and why not; nothing is said to boot that a look at the screen did not show | S |
| Persistent profiles; CPU, RAM, display, peripherals | A machine is an image and a kind, with its own disk kept between runs. RAM is capped by `RETRO_EMU_MB`. Per-machine CPU model, display and peripheral settings are **not exposed** | partial |
| ROM and firmware management | Files in `firmware/` under known names; said to be missing where they are; backed up | S |
| Disk attachments, bootable images, writable overlays | Overlay or working copy; a CD as a CD; a floppy as a floppy; lent files as a second drive | R* |
| Snapshots | `snapshot`, `revert` for machines QEMU runs | R* (real QEMU goes back a moment) |
| Start, stop, restart | Yes | R* |
| Remote graphical sessions | Live MJPEG screen through agent and deck-api (ADR 0020) | R* (headless Chromium against the whole chain, by hand; not in CI) |
| Keyboard, mouse, controller | Page keyboard, pointer, Gamepad API, on-screen pad | R* (as above; the Gamepad API with a stand-in controller) |
| Audio | PCM over HTTP, Web Audio in the page; an endless WAV for the app | R* (the page schedules real samples; nothing heard by a person; the app's not heard at all) |
| Fullscreen, screenshots, session history, resource monitoring | Yes; CPU seconds and memory from `/proc` | R* |
| Vision | A screenshot goes to Douglas's eyes; a PC in text mode is also read letter for letter from its screen memory | R* (text mode); the eyes against a stand-in |
| Narrow input tools for Douglas | `keys`, `pointer`, `play`, `start`, `stop`, `restart`, `snapshot`, `revert`: only machines Retro Lab started. Holding a button is the owner's | S |
| Emulator writes apart from masters; isolated networking | By construction: overlays and copies; `-nic none`; no network configured for the others; the service itself has none | S, R |

## 14. Game library

| Requirement | What is here | Shown |
|---|---|---|
| Title, platform, region, revision, checksums, cartridge record, saves, last played, plays | Yes | S |
| Release year, publisher, genre, box art, screenshots | **Not built.** No-Intro DATs carry none of them; they would come from an online database, which is not local-first, or from files the owner supplies | not built |
| Browse by console, search, favourites, recent | Yes | S |
| Launch; gamepad | `play`; controller in the page and the app | R* |
| Save imports, version history, cartridge saves, exports | Yes; `what=save` hands over the newest | S |
| Emulator save states | **Not built.** Battery saves are kept; RetroArch's own state files stay in the game's folder | not built |
| Duplicates, regional releases | `games` `duplicates`, `regions` | S |

## 15. Mission Control

| Requirement | What is here | Shown |
|---|---|---|
| A first-class module in the existing design | One shared view (`pi/deck-ui/js/retro.js`) on the panel and the phone page; a page in the Expo app | S (pure logic tested; the live player driven in headless Chromium) |
| Overview, Hardware, Archive, Games, Jobs, Emulators | Tabs OVERVIEW, HARDWARE, ARCHIVE, GAMES, MACHINES, JOBS | S |
| Computers | Machines are listed in the overview and filter the archive. A separate tab per computer with hardware information is **not built** | partial |
| File browser, metadata inspector | Search, an image's file list, and a file's detail. A tree browser is **not built** | partial |
| Game artwork | Not built (section 14) | not built |
| Pending approvals | None exist to show: nothing in Retro Lab waits on an approval. What waits on the owner (a holed acquisition) is under JOBS | S |
| Web and iOS | Web; and the Expo app, as asked for in place of Capacitor | S. The app has not been run on a phone |
| From a phone: start acquisitions, watch jobs, browse documents, talk to Douglas | Yes, on the phone page and in the app | S |

## 16. Douglas's tools

Every suggested operation exists, as one tool `retro` whose `do` names
it (ADR 0002): thirty-one were suggested and the tool has forty-eight. What he can do is asked of the service at each asking, never
remembered; the six kinds of "cannot" are six different answers, each
tested. Nothing he can call needs approval; what would is not offered
to him.

| | Shown |
|---|---|
| The tool against the real service | S |
| The real model choosing the right operation | **Not shown.** `tools/retro-eval.py`, run on Douglas, measures it |
| The pre-turn router (`RETRO_ROUTE`) | S, off until measured |

## 17. Distributed acquisition

| Requirement | What is here | Shown |
|---|---|---|
| A reusable interface; workstation, MacBooks, Pi stations | `tools/retro-acquire.py`: Python and nothing else, reads the drive where it is, sends it through deck-api (ADR 0019) | H (one machine; the real agent against the real service) |
| Resumable transfers, end-to-end checksum, local buffering, recovery after interruption | Yes: tested with the link dropping | H |
| Progress monitoring, remote job status, remote device discovery | The station says how far it is and which drives it has; shown with the jobs and the drives | H |
| Not on a MacBook or a Pi yet | `lsblk` is Linux's; macOS would need `diskutil` in its place | not built for macOS |

## 18. Observability and notifications

| Requirement | What is here | Shown |
|---|---|---|
| Bytes, throughput, errors, growth, room, checksum failures, durations, failures, indexing | In each job, in `storage`, in `history` | S |
| Worker and emulator resource use | Emulators: yes. Workers: the unit's own accounting (`systemctl status`), not shown in Mission Control | partial |
| Notices: acquisition done, disk unreadable, job failed, storage low, integrity failed, files available, save preserved, file converted | Through the agent's watch, one notice a thing, deduplicated by job and image | S |
| "Approval required" | Nothing requires one. A holed acquisition waiting on the owner is a notice | S |
| Thresholds | `RETRO_RESERVE_GB`, `RETRO_QUOTA_GB`, `RETRO_VERIFY_DAYS` | S |

## 19. Resources

| Requirement | What is here | Shown |
|---|---|---|
| Concurrency, CPU, memory, priorities, I/O | `RETRO_WORKERS`; `CPUWeight`, `MemoryHigh`/`MemoryMax`, `Nice`, idle I/O; `RETRO_MBPS` | S (settings; not measured under load on Douglas) |
| Emulator budgets | `RETRO_EMULATORS` at once, `RETRO_EMU_MB` each | S |
| Pause and resume | A job is cancelled and retried; an acquisition resumes from its map; all jobs stand aside for a conversation | S, H |
| Never a whole image in memory | Everything streams in chunks; the largest thing held is a converter's one file (`RETRO_CONVERT_MB`) | S |

## 20. Reliability and privacy

All eleven points hold and are tested: existing networking and tokens;
masters read-only; a dedicated user and scoped paths; converters fenced,
libraries in a helper; credentials nowhere; an operation history;
malformed and torn images and unsafe paths (every reader is run on
corrupted volumes); recovered software never executed (the only thing
that runs old code is an emulator the owner or Douglas started, with no
network); recovered text delimited as data in what Douglas is shown;
everything local.

One thing is not shown: the emulators and the helper have not run under
the systemd unit's sandbox. The first start on Douglas is that test.

## 21. Testing

Every listed area has tests. The service's own suite is more than 450
checks; CI runs it twice, once quickly and once with every real program
installed and no skip allowed. Synthetic images and hand-made cartridges
throughout; stand-in hardware throughout; and the three-way distinction
the specification asks for is the four-way one at the top of this page.

Not automated: the browser check of the live player (run by hand with
Playwright against the whole chain), and anything on iOS.

## 23. Definition of done

| Workflow | Where it stands |
|---|---|
| **Vintage Macintosh recovery** | Every step is built and passes on the reference volumes with a stand-in drive: identified, imaged with a map, partition scheme and filesystem read, files recovered with forks and metadata, documents converted and indexed, the school paper found by words or by sense with its provenance. **Waits on:** the IDE adapter and the drive (P), and a ClarisWorks or MacWrite file through the real converter. This is the first physical test |
| **Amiga restoration** | Import, identification, cataloguing and recovery pass on amitools' disks. A profile is chosen, FS-UAE starts on a stage, Douglas sees the screen, the owner can type, point and use a joystick. **Waits on:** a Kickstart ROM and a real Workbench disk for step 5, "the image boots" |
| **Nintendo cartridge preservation** | Reader to library passes against a stand-in Retrode. Launching from Mission Control, playing, and the save in the emulator pass with real RetroArch on a cartridge the test makes. **Waits on:** a reader and a cartridge |
| **Natural-language operation** | Every operation in the list is one call of the tool and answers correctly. **Waits on:** the real model, measured by `tools/retro-eval.py` after deployment |

## What is deferred, and why

Only what needs something that was not here:

| Deferred | It needs |
|---|---|
| Any physical verification | The hardware |
| Flux-level floppies | Greaseweazle or FluxEngine hardware, and flux images to hold a reader to |
| Cartridge write-back | A reader; and it changes a cartridge, so it is confirmed by the owner when built |
| GB Operator | The device and its protocol |
| MFS | A real MFS image |
| SMART health | A privilege the service is deliberately not given |
| Real APFS with files, real FileVault, AppleDouble attributes confirmed by macOS | A Macintosh: `tools/make-mac-fixtures.sh` |
| Booting System 7, Mac OS 9, Workbench, DOS, Windows | The systems' own ROMs and disks, which are the owner's |
| SheepShaver | A build of it: not packaged |
| The real model's choices; the router switched on; sense search quality | Douglas: `tools/retro-eval.py` |
| The app on a phone; the sound heard | A phone |
| Acquisition from a MacBook | macOS's `diskutil` in place of `lsblk` |

And what is simply not built, though nothing stops it but time: LUKS and
BitLocker, HyperCard and mail conversion, image metadata in the index,
box art and release data, save states, per-machine CPU and display
settings, a tree browser and a per-computer page, Amiga profiles from
recovered configuration, workers' resource use in Mission Control.

## After deployment

1. `sudo ./douglas/update.sh`, then `sudo ./douglas/retro-setup.sh` (or
   `sudo RETRO_WITH_EMULATORS=1 ./douglas/retro-setup.sh` for the machines:
   after `sudo`, which does not pass on what is set in front of it), then,
   when nobody is talking
   to him, `sudo systemctl restart douglas-voice`; and then
   `sudo python3 tools/retro-eval.py`. It needs no drive, disk or
   cartridge: it asks his model questions and reads what Retro Lab says of
   itself. It takes some minutes, and can be stopped: what was measured by
   then is written down.
2. Start a machine and play a game from Mission Control: the first run of
   the stage under the unit's sandbox.
3. On the MacBook: `tools/make-mac-fixtures.sh`, copy the result to
   `douglas/fixtures/mac/`, run the tests.
4. The Performa's drive, through the IDE adapter. Then `attest`.
5. Ask Douglas what he finds missing, with the tools he then has; it goes
   in `docs/roadmap/backlog.md`.
