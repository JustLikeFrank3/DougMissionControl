# Retro Lab: legacy media recovery

**Status:** Deployed: `douglas-retro` is running on Douglas. Not yet validated on real legacy drives, readers or disks (see "What has and has not been proven"). See the [status legend](../README.md#status-legend).

Old hard drives, floppies and cartridges, read once into an archive that is
never changed afterwards, so that what is on them can be identified,
recovered and, later, run again. `douglas-retro` keeps it; Douglas works it
through one tool, `retro`; the owner sees it on the panel (DOUGLAS, RETRO
LAB), on the phone page and in the app. Where it is going is
`docs/recovery/plan.md`; why it is built this way is `docs/architecture/decisions/`; and
every requirement it was asked to meet, with how far each has been shown,
is `docs/recovery/reconciliation.md`.

### On the panel today

Live captures of the RETRO LAB tab on the running panel, 8 December 2026.
Drive serial numbers are covered; nothing from inside an image is shown.

![RETRO LAB, OVERVIEW: the archive holds one image of 368 GB with 1.1 TB free, buttons to check the archive, back it up and check the backup, and the last measurement of how well Douglas routes Retro Lab questions](../assets/recovery/retro-lab-overview.png)

*OVERVIEW. The measurement under DOUGLAS, MEASURED is the one that keeps
`RETRO_ROUTE` off: the router was right on 50 of 60 questions.*

![RETRO LAB, HARDWARE: three drives connected to Douglas, the backup drive that cannot be imaged, a 932 GB Samsung laptop drive that can be, and Douglas's own NVMe disk, each with size, bus, partition count and a covered serial number](../assets/recovery/retro-lab-hardware.png)

*HARDWARE. The backup drive and the system disk are refused as sources; only
the old Samsung drive offers IMAGE THIS DRIVE.*

![RETRO LAB, JOBS: a finished import of an APFS partition image, and a running job imaging the Samsung drive, 268 of 932 GB read at 10.6 MB/s with about 18 hours to go, with a STOP button](../assets/recovery/retro-lab-jobs.png)

*JOBS. The first real legacy drive being read into the archive. Until it
finishes and its image is checked, Retro Lab stays "not yet validated on real
legacy drives".*

![RETRO LAB, ARCHIVE: a recovered-file search with picture, sound, film and document filters, a file waiting in incoming that is already archived as image 1, and image 1, an APFS partition from a 2012 MacBook Pro](../assets/recovery/retro-lab-archive.png)

*ARCHIVE. Image metadata only. Its files are not shown here or anywhere else
in these docs.*

![RETRO LAB, MACHINES: the emulators an image can run in (PC, PowerPC Mac, Amiga, console can start; two 68k Macs need their ROMs, and SheepShaver is not packaged)](../assets/recovery/retro-lab-machines.png)

*MACHINES. Each emulator says whether it can start, and if not, exactly what is
missing.*

### Earlier captures

Taken on 30 November 2026 against a real `douglas-retro` holding the
reference images, with a real FS-UAE. The Workbench screen is the one
FS-UAE's built-in Kickstart comes up to. The MacBook image is a megabyte
holding an APFS container's first block and nothing behind it: enough to be
offered the password field, not enough to unlock.

![RETRO LAB on the panel: an Amiga floppy image running live in FS-UAE, its screen shown in the panel](../assets/recovery/retro-lab-amiga.png)

*An Amiga floppy running in FS-UAE, on the panel. This was a test machine
running `douglas-retro` alone, which is why DOUGLAS reads offline with no model
on the right.*

<img src="../assets/recovery/retro-lab-phone.png" alt="RETRO LAB, MACHINES on the phone page: the running Amiga's Workbench screen with a direction pad, A and B buttons, a typing field and keys such as Enter, Esc and Ctrl+Alt+Delete" width="398">

*The same machine on the phone page: the screen is live and there is a
controller under it.*

<img src="../assets/recovery/retro-lab-unlock.png" alt="RETRO LAB, ARCHIVE on the phone page: an APFS image's details and SHA-256, two download buttons, and a field for its FileVault password or recovery key" width="398">

*Under an image that FileVault may have locked, the field where what unlocks
it is typed. It is used for the one recovery and kept nowhere.*

```
sudo ./douglas/update.sh               # on Douglas, after a pull: his own programs, the voice pipeline among them
sudo ./douglas/retro-setup.sh          # on Douglas; `off` takes it away again, and leaves the archive
sudo RETRO_WITH_EMULATORS=1 ./douglas/retro-setup.sh   # the same, with QEMU, FS-UAE, RetroArch, Basilisk II and their stage
                                       # (after sudo, not before it: sudo does not pass on what is set in front of it)
sudo systemctl restart douglas-voice   # when nobody is talking to him: that is how he learns of the tool
sudo ./pi/setup-deck.sh                # on the Pi: the panel and the phone page
```

What works now (see `docs/recovery/plan.md` for each milestone, and what of it is not built):

| | |
|---|---|
| the archive | `/srv/retro-lab`. A master is `originals/<shelf>/<aa>/<sha256>.img`, read-only; its name, where it came from and which computer it belongs to are in `catalog/retro.db`. The same image brought in twice is kept once |
| bringing an image in | copy it to `/srv/retro-lab/incoming` (whoever ran the installer is in the group that may, after logging in again), or choose a file on the phone page: it is sent in pieces and goes on from where it was after a dropped connection |
| imaging a drive | GNU ddrescue, with a recovery map, into a file the service names itself: nobody who asks can say where an image goes, so source and destination cannot be swapped. It can be stopped and gone on with. The unit may read block devices and the kernel refuses it anything else (`DeviceAllow=block-* r`). The system's disk is never imaged; a mounted drive is not imaged, and is not unmounted for you |
| a drive that is failing | what could not be read is counted, and said to be the drive and not the filesystem. The image is not made a master by itself: the owner says to try again (only what is missing is read) or to keep it as it is |
| a drive that goes away | unplugged, or dropped by its USB connection part of the way through: what was not reached is counted as not tried, never as unreadable, and the drive is not said to be failing. It waits like a failing one: connect it again and the owner says to try again (only what is missing is read) |
| what is on an image | Apple Partition Map, MBR, GPT and Amiga RDB; HFS, HFS+, HFSX, MFS, APFS, Core Storage (FileVault 2), FAT12/16/32, exFAT, NTFS, ext2/3/4, XFS, Btrfs, Amiga OFS/FFS, ISO 9660; Disk Copy 4.2 and ADF; cartridge images by their headers; LUKS and BitLocker as encrypted. By hand: `python3 douglas/douglas-retro.py inspect FILE` |
| recovering files | from a Macintosh HFS or HFS+ volume (with or without the HFS wrapper Mac OS 8.1 to 9 put round one) and an Amiga OFS or FFS one, read by `douglas-retro` itself, and from FAT, exFAT, NTFS, ext2/3/4 and ISO 9660 through The Sleuth Kit; never written. An Amiga file keeps its protection bits, comment and date beside it as `.uaem`. From a Macintosh: each file under `recovered/`, with its resource fork, Finder information, type, creator and dates beside it as AppleDouble (`._name`), so that copied to a Macintosh it is one file again. A file that cannot be read whole is marked damaged, and why |
| Mac OS X and macOS disks | on HFS+: a file Mac OS X compressed is given back as it was (zlib here; LZVN and LZFSE through `lzfse`), a hard link is followed, a symbolic link is written down and never made, and extended attributes are kept beside the file in the form macOS reads back. APFS is read through libfsapfs, every volume in the container. Neither library is loaded into the service: a helper process loads it, and nothing is mounted |
| a volume FileVault locked | FileVault 2 (Core Storage, through libfvde) and FileVault on APFS. The password or recovery key is typed under the image on the owner's screens, used for the one recovery and kept nowhere: not in the catalogue, a job, a log or a relay's journal. Douglas is never told it and never asks. No decrypted copy of a volume is written: only the recovered files |
| converting | old documents (Word, RTF, WordPerfect, and through libmwaw the Macintosh word processors) with LibreOffice, to a PDF under `converted/` and to text that a search then finds. The original stays as it is. The converter is handed a copy in a directory of its own and, where the workshop is installed, is shut in there by its fence: it cannot read the archive. What it reads as noise is not kept. Old pictures (PICT, TIFF, IFF), sound and film are made into PNG, FLAC and MP4 with ImageMagick and FFmpeg, with a small preview; the words on a scanned page are read with Tesseract so that it can be searched |
| downloads | on the phone page and in the app: a recovered file, its PDF, its converted picture or sound, an image, a game's newest save; and everything a search finds, or all of an image's files, as one zip with a manifest. Passed through both relays as it is read, never held whole |
| searching | by the words in a file, its name and path, by computer, kind (documents, pictures, music, movies, applications, stacks, code; and duplicates) and year; and, where `douglas-embed` is installed, by what a file is about, so that "what I wrote about censorship" finds an essay with no such word in it. A text file is read as the Macintosh wrote it (MacRoman); a word processor's file has its runs of words salvaged from among its bytes, and is said to be salvaged, not converted. What a search finds is the owner's own old writing: once Douglas has read any, he fetches nothing from the web for the rest of that conversation |
| backing up, exporting | `RETRO_BACKUP_DIR` names a place (another disk, a mounted NAS); `backup` copies the archive there with `SHA256SUMS` over every file, so that `sha256sum -c` checks it without this program; `check_backup` reads it all back, and where there is room restores it whole into an empty place as a trial; `douglas-retro.py restore DIR` brings it back into an empty archive, every file checked on the way. `export` writes one image with its files, a manifest of where everything came from, and `SHA256SUMS` |
| which drives are never imaged | the system's, the one the archive is on, the one its backup is on (found by what the directory is kept on, mounted under its name or not), and any named in `RETRO_PROTECT` |
| standing aside | a job waits while someone is talking to Douglas: a copy between pieces, ddrescue stopped and continued |
| what is proven | every working part says how it was shown to work (`proof`): by its own tests, against a stand-in for hardware, with the real programs, or on real hardware. The last only on the owner's word (`attest`). The table of filesystems (`compatibility`) says for each what is identified, recovered, kept and opened |
| games | every cartridge image is a game in the library: its console, title, region and revision from its own header, its checksums as No-Intro takes them, and its name from a No-Intro catalogue where one is brought in (`known`). Saves are kept as versions, never replaced. A cartridge in a reader that shows it as a small drive (Retrode, GB Operator) is read without mounting it: the game twice, compared, and its save |
| running an old machine | an image started as a PC, a Power Macintosh G4 or a Quadra 800 (QEMU, with no window), an Amiga (FS-UAE), a 68k Macintosh (Basilisk II, with its ROM in `firmware/`) or Mac OS 9 (SheepShaver, where it is installed). No network; its disk is an overlay or a working copy, never the master. One that draws in a window is given a screen nobody sits at, a sound card that plays to nobody, and a keyboard worked from here. Douglas starts it, looks, types and points a step at a time, and is told what his eyes see |
| seeing, hearing and playing it | on the MACHINES tab the screen is live and the sound can be switched on; the page's keyboard can be the machine's, a click lands where it would on its screen, a controller plugged in to the phone or computer works, and there is one drawn under the picture for fingers. A game in the library has PLAY IT: RetroArch with the console's core and a copy of its newest save, and what it saves is kept as a new version when it is stopped |
| a document no converter reads | LEND ITS FILES TO THE NEXT MACHINE, then RUN IT on the machine that is to open them: the image's recovered files are before it as a second drive (copies), and what a program there saves is taken into the archive, marked as made in an emulator. A machine QEMU runs can be kept as it stands under a name and put back |
| a drive on another machine | `tools/retro-acquire.py`, run there: reads the drive, takes its checksum, sends it through the deck in pieces, and goes on from where it was after an interruption. While it works it says how far it is, and that is shown with the jobs here; `drives` tells Retro Lab what is connected there |
| checking | every master against its SHA-256, when asked and by itself every `RETRO_VERIFY_DAYS` |
| notices | through the watch that was already there: a master that no longer matches, a job that failed, a drive not read whole, the archive nearly full, an acquisition finished |

What Douglas may do and what is the owner's: he looks, brings an image in,
has a drive imaged, checks and stops a job, none of which asks for a yes,
because none of it can lose anything. Removing a master, and deciding what
becomes of a drive that was not read whole, are done on the owner's screens
with a hold, through a door he has no key to.

Asked what he can do with old disks, he asks Retro Lab, which probes: a
program that is not installed, hardware that is not connected, a drive the
service may not read and a part that is not built yet are four different
answers, and none of them is "this machine cannot".

Asking for it: "what drives are connected", "image sdb, it is from the
Performa", "what is on image 3", "recover its files", "convert its
documents", "find my paper on Fahrenheit 451", "what is the oldest thing I
wrote", "find documents that mention a teacher by name", "show me my Game Boy
games", "play Tetris", "read the cartridge in the reader", "run image 4 and
tell me what is on its screen", "type dir and press enter", "find duplicate
pictures", "show me my old source code", "check the backup", "how was that
tested".

**What is not there yet.** Floppies read at the flux level and writing a
save back to a cartridge, which need their hardware; LUKS and BitLocker;
MFS; box art and release data; emulator save states. `retro` says of each
that it is a part not built, and the reconciliation says why.

**After it is deployed.** HOLD TO MEASURE DOUGLAS, under RETRO LAB, OVERVIEW,
on the panel, the phone page or the app; or `sudo python3 tools/retro-eval.py`
on Douglas. Either way it is run once the way his voice pipeline is run (only
that has his settings and the groups that open Retro Lab's door): by hand,
sudo has systemd do it; from a screen, Retro Lab writes a file in its archive
and a unit of its own, `douglas-retro-eval`, sees it written and does the
measuring. Retro Lab itself can start nothing. The screen shows how far it
is and what it came to. It puts seventy-eight questions to his real model, with what each
should lead to written down: through the router that settles what a message
needs looked up before he answers (`RETRO_ROUTE`, off until this says to
switch it on), and to the model by itself. It also asks every lookup through
his own socket and tries search by sense with the embedding service the
machine has. On a Macintosh, `tools/make-mac-fixtures.sh` makes real HFS+,
APFS and FileVault disks for the tests to read.

**What has and has not been proven.** Nothing here has met a real drive, a
real cartridge reader, or a disk a Macintosh, an Amiga or a PC wrote. The
readers agree with other programs on volumes those programs made (hfsutils,
amitools, the `mkfs` tools), and for HFS+ on volumes Apple's checker passes.
The real libfsapfs has opened an empty APFS container; APFS with files in
it, and FileVault, have only met stand-ins for their libraries. LibreOffice
has converted Word and RTF, and no Macintosh word processor's file. A real
QEMU has booted a test disk, been typed on, kept as it stood and put back;
a real FS-UAE has come up to its built-in Kickstart; a real RetroArch has
played a cartridge the test assembles, seen, heard and with its save kept.
No old system has been booted in any of them, nothing has been played on a
phone, and Douglas's own model has not been asked a thing. The
reconciliation says which is which, and so does Douglas when asked. The plan
has the steps for the first test on hardware.

## In this section

- [Retro Lab plan](plan.md): milestones, and the first hardware test
- [Requirements reconciliation](reconciliation.md): each requirement and how far it is shown
- [Design decisions](../architecture/decisions/README.md): ADRs 0001–0021
- [Retro Lab benchmarks](../evaluation/benchmarks/README.md)
- Acquiring from another machine: [acquisitions](../acquisitions/README.md)
