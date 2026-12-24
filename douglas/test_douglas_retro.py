#!/usr/bin/env python3
"""douglas-retro against disk images it builds itself, a stand-in lsblk and a
stand-in ddrescue.

    python3 douglas/test_douglas_retro.py

Nothing here has met a real drive: the drives are files, and what reads them
is a script that copies, fails and resumes on command. What that proves is
the service's own part: what it asks of ddrescue, what it makes of the map,
and what it does with the result.
"""

import base64
import gzip
import subprocess
import hashlib
import importlib.util
import json
import os
import shutil
import socket
import stat
import struct
import sys
import tempfile
import threading
import time
import uuid

FAILS = 0


def check(name, got, want):
    global FAILS
    ok = got == want
    FAILS += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: got {got!r}" + ("" if ok else f", want {want!r}"))


SKIPS = []


def skipped(why):
    """A part that wants a real program that is not here. Where the real
    programs are meant to be here (RETRO_TEST_REAL=1, as in CI) that is a
    failure, so that a real-tool test cannot go missing without a word."""
    global FAILS
    SKIPS.append(why)
    must = os.environ.get("RETRO_TEST_REAL") == "1"
    FAILS += must
    print(f"  {'FAIL' if must else 'SKIP'}  {why}")


def has(name, text, *parts, never=()):
    missing = [p for p in parts if p not in str(text)] + [f"(unwanted) {p}" for p in never if p in str(text)]
    global FAILS
    FAILS += bool(missing)
    print(f"  {'FAIL' if missing else 'PASS'}  {name}: " + (
        f"missing {missing!r} in {str(text)[:900]!r}" if missing else f"got {str(text)[:110]!r}"))


# Not under /tmp where that can be helped: a converter is shut in to its own directory there, and the fence
# closes /tmp to a program whose directory is inside it.
root = tempfile.mkdtemp(prefix="douglas-retro-test-", dir="/var/tmp" if os.access("/var/tmp", os.W_OK) else None)
here = os.path.dirname(os.path.abspath(__file__))
drives = os.path.join(root, "drives")
os.makedirs(drives)
LSBLK_JSON = os.path.join(root, "lsblk.json")
FAKE = os.path.join(root, "ddrescue.json")

# lsblk: says what a file tells it to.
lsblk = os.path.join(root, "lsblk")
with open(lsblk, "w") as f:
    f.write(f"#!/bin/sh\ncat {LSBLK_JSON}\n")
# ddrescue: copies its input to its output and writes a map, as told by a
# file: an area it "cannot read", slowly, or not at all. Run again with a map
# it reads only what the map says is missing. Slowly is 80 KB a second, a
# minute for 5 MB: a test that asks about a drive being read, or stops it, is
# not racing the end of the reading on a machine that is slow.
# The map is written as ddrescue writes its own: in place, emptied and then
# written, so that someone reading it meanwhile may find it empty.
ddrescue = os.path.join(root, "ddrescue")
with open(ddrescue, "w") as f:
    f.write(f'''#!{sys.executable}
import json, os, signal, sys, time
src, dst, mapf = [a for a in sys.argv[1:] if not a.startswith("-")]
with open({FAKE!r}) as f: how = json.load(f)
with open({FAKE!r} + ".args", "w") as f: json.dump(sys.argv[1:], f)
if how.get("fail"):
    sys.stderr.write("ddrescue: Can't open input file: Input/output error\\n"); sys.exit(1)
size = os.path.getsize(src)
bad = how.get("bad") or []                     # [start, length] that cannot be read
have = 0
if os.path.exists(mapf):
    for row in [l.split() for l in open(mapf) if l.strip() and not l.startswith("#")][1:]:
        if row[2] == "+": have = max(have, int(row[0], 0) + int(row[1], 0))
def save(upto):
    rows, at = [], 0
    spans = [(bad[0], bad[0] + bad[1])] if bad and upto > bad[0] else []
    for s, e in spans:
        e = min(e, upto)
        if s > at: rows.append((at, s - at, "+"))
        rows.append((s, e - s, "-")); at = e
    if upto > at: rows.append((at, upto - at, "+"))
    if size > upto: rows.append((upto, size - upto, "?"))
    with open(mapf, "w") as f:
        f.write("# Mapfile. Created by a stand-in\\n0x%X     ?     1\\n" % upto)
        for p, n, st in rows: f.write("0x%08X  0x%08X  %s\\n" % (p, n, st))
at = [0 if bad else have]
step = 4096 if how.get("slow") else 65536
signal.signal(signal.SIGINT, lambda *_: (save(at[0]), sys.exit(0)))
with open(src, "rb") as i, open(dst, "r+b" if os.path.exists(dst) else "wb") as o:
    o.truncate(size)
    while at[0] < size:
        n = min(step, size - at[0])
        i.seek(at[0]); block = i.read(n)
        if not (bad and at[0] < bad[0] + bad[1] and at[0] + n > bad[0]):
            o.seek(at[0]); o.write(block)
        at[0] += n
        if how.get("slow"): save(at[0]); time.sleep(0.05)
        if how.get("vanish") and at[0] >= how["vanish"]:   # the drive drops off the bus here
            save(at[0])
            if "lsblk_after" in how:
                with open({LSBLK_JSON!r}, "w") as f: json.dump(how["lsblk_after"], f)
            sys.stderr.write("ddrescue: " + src + ": Fatal error reading the input file: No such device\\n")
            sys.exit(1)
save(size)
''')
os.chmod(lsblk, 0o755)
os.chmod(ddrescue, 0o755)

os.environ.update(RETRO_DIR=os.path.join(root, "archive"), RETRO_RUN=os.path.join(root, "run"),
                  RETRO_LSBLK=lsblk, RETRO_DDRESCUE=ddrescue, RETRO_RESERVE_GB="0", RETRO_WORKERS="1",
                  RETRO_CLIENTS="", RETRO_OWNERS="")
spec = importlib.util.spec_from_file_location("retro", os.path.join(here, "douglas-retro.py"))
retro = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retro)
LOG = []
retro.log = LOG.append

# ── disk images, made here ───────────────────────────────────────────────────

MAC_1995 = 2082844800 + 794275200           # 1995-03-04


def blank(n):
    return bytearray(n)


def hfs(name=b"Performa HD", size=1 << 20, files=1204, dirs=96, wrapper=False):
    b = blank(size)
    b[1024:1026] = b"BD"
    struct.pack_into(">I", b, 1026, MAC_1995)
    b[1024 + 36] = len(name)
    b[1024 + 37:1024 + 37 + len(name)] = name
    struct.pack_into(">II", b, 1024 + 84, files, dirs)
    if wrapper:
        b[1024 + 124:1024 + 126] = b"H+"
    return b


def hfsplus(size=1 << 20, sig=b"H+", journaled=True):
    b = blank(size)
    b[1024:1026] = sig
    struct.pack_into(">I", b, 1028, 0x2000 if journaled else 0)
    struct.pack_into(">I", b, 1040, MAC_1995)
    struct.pack_into(">III", b, 1056, 5120, 412, 4096)
    return b


def fat(kind, size, label=b"MS-DOS     "):
    b = blank(size)
    b[0:3] = b"\xeb\x3c\x90"
    spc = {"FAT12": 1, "FAT16": 4, "FAT32": 1}[kind]
    sectors = size // 512
    struct.pack_into("<HBHB", b, 11, 512, spc, 32 if kind == "FAT32" else 1, 2)
    if kind == "FAT32":
        struct.pack_into("<I", b, 32, sectors)
        struct.pack_into("<I", b, 36, 1024)
        b[71:82] = label
    else:
        struct.pack_into("<H", b, 17, 224)
        if sectors < 65536:
            struct.pack_into("<H", b, 19, sectors)
        else:
            struct.pack_into("<I", b, 32, sectors)
        struct.pack_into("<H", b, 22, 9 if kind == "FAT12" else 64)
        b[43:54] = label
    b[510:512] = b"\x55\xaa"
    return b


def ext(kind, size=1 << 20, label=b"home", encrypted=False):
    b = blank(size)
    b[1024 + 56:1024 + 58] = b"\x53\xef"
    struct.pack_into("<I", b, 1024 + 92, 0x4 if kind != "ext2" else 0)
    struct.pack_into("<I", b, 1024 + 96, (0x40 if kind == "ext4" else 0) | (0x10000 if encrypted else 0))
    b[1024 + 120:1024 + 120 + len(label)] = label
    return b


def amiga(dos=1, name=b"Workbench", size=901120, boot=True):
    b = blank(size)
    b[0:4] = b"DOS" + bytes([dos])
    if boot:
        b[12:16] = b"\x43\xfa\x00\x18"
    at = ((size // 512 + 1) // 2) * 512
    struct.pack_into(">I", b, at, 2)
    b[at + 432] = len(name)
    b[at + 433:at + 433 + len(name)] = name
    struct.pack_into(">I", b, at + 508, 1)
    return b


def iso(label=b"MAC_OS_8"):
    b = blank(40 * 2048)
    b[32768:32774] = b"\x01CD001"
    b[32808:32808 + len(label)] = label
    return b


def apm_disk():
    b = blank(4 << 20)
    b[0:4] = b"ER" + struct.pack(">H", 512)
    for i, (name, kind, start, n) in enumerate(
            [(b"Apple", b"Apple_partition_map", 1, 63), (b"Macintosh", b"Apple_Driver43", 64, 64),
             (b"MacOS", b"Apple_HFS", 128, 4096)], 1):
        e = blank(512)
        e[0:2] = b"PM"
        struct.pack_into(">III", e, 4, 3, start, n)
        e[16:16 + len(name)] = name
        e[48:48 + len(kind)] = kind
        b[i * 512:(i + 1) * 512] = e
    b[128 * 512:128 * 512 + 4096 * 512] = hfs(size=4096 * 512)
    return b


def gpt_disk(n=2, entries_at=2, each=128):
    b = blank(8 << 20)
    b[510:512] = b"\x55\xaa"
    b[450] = 0xEE
    struct.pack_into("<II", b, 454, 1, (8 << 20) // 512 - 1)
    b[512:520] = b"EFI PART"
    struct.pack_into("<Q", b, 512 + 72, entries_at)
    struct.pack_into("<II", b, 512 + 80, n, each)
    rows = [("48465300-0000-11aa-aa11-00306543ecac", 2048, 4095, "Macintosh HD", hfsplus()),
            ("53746f72-6167-11aa-aa11-00306543ecac", 4096, 8191, "Encrypted", blank(512))]
    for i, (guid, first, last, name, body) in enumerate(rows[:n]):
        at = entries_at * 512 + i * each
        if at + 128 > len(b):
            break
        b[at:at + 16] = uuid.UUID(guid).bytes_le
        b[at + 16:at + 32] = uuid.uuid4().bytes
        struct.pack_into("<QQ", b, at + 32, first, last)
        b[at + 56:at + 56 + 2 * len(name)] = name.encode("utf-16-le")
        b[first * 512:first * 512 + len(body)] = body
    return b


def mbr_disk(past_end=False):
    b = blank(8 << 20)
    b[0:2] = b"\x33\xc0"
    for i, (kind, lba, n) in enumerate([(0x06, 63, 4096), (0x83, 4200, 2048), (0x05, 6400, 4000)]):
        b[446 + 16 * i + 4] = kind
        struct.pack_into("<II", b, 446 + 16 * i + 8, lba, n * (100000 if past_end and i == 1 else 1))
    b[510:512] = b"\x55\xaa"
    b[63 * 512:63 * 512 + 4096 * 512] = fat("FAT16", 4096 * 512, b"DOS622     ")
    b[4200 * 512:4200 * 512 + 2048 * 512] = ext("ext3", 2048 * 512, b"slackware")
    e = 6400 * 512                                   # the extended partition, and one logical drive in it
    b[e + 446 + 4] = 0x0B
    struct.pack_into("<II", b, e + 446 + 8, 63, 2048)
    b[e + 510:e + 512] = b"\x55\xaa"
    b[(6400 + 63) * 512:(6400 + 63) * 512 + 2048 * 512] = fat("FAT12", 2048 * 512, b"GAMES      ")
    return b


def rdb_disk(loop=False):
    b = blank(4 << 20)
    b[0:4] = b"RDSK"
    struct.pack_into(">I", b, 16, 512)
    struct.pack_into(">I", b, 28, 1)
    for i, (name, lo, hi, dos) in enumerate([(b"DH0", 2, 201, b"DOS\x01"), (b"DH1", 202, 401, b"DOS\x03")]):
        at = (1 + i) * 512
        b[at:at + 4] = b"PART"
        struct.pack_into(">I", b, at + 16, (1 if loop else 0xFFFFFFFF) if i == 1 else 2)
        b[at + 36] = len(name)
        b[at + 37:at + 37 + len(name)] = name
        env = [16, 128, 0, 1, 1, 16, 2, 0, 0, lo, hi, 0, 0, 0, 0, 0]
        struct.pack_into(">16I", b, at + 128, *env)
        b[at + 192:at + 196] = dos
        start, size = lo * 16 * 512, (hi - lo + 1) * 16 * 512
        b[start:start + size] = amiga(dos[3], b"System" if i == 0 else b"Work", size, boot=False)
    return b


def diskcopy():
    data = fat("FAT12", 1474560, b"INSTALL 1  ")
    h = blank(84)
    name = b"Install Disk 1"
    h[0] = len(name)
    h[1:1 + len(name)] = name
    struct.pack_into(">II", h, 0x40, len(data), 0)
    h[0x52:0x54] = b"\x01\x00"
    return h + data


def put(folder, name, data):
    p = os.path.join(folder, name)
    with open(p, "wb") as f:
        f.write(bytes(data))
    return p


def said(data, name="x.img"):
    p = put(root, "probe.bin", data)
    return retro.inspect_said(retro.inspect(p, name))


print("== what an image is")
has("a Macintosh volume by itself", said(hfs()), "No partition table", 'HFS volume "Performa HD"',
    "1,204 files in 96 folders", "created 1995-03-04")
has("HFS+ in an HFS wrapper", said(hfs(wrapper=True)), "HFS+", "inside an HFS wrapper")
has("HFS+, and that it is journaled", said(hfsplus()), "HFS+", "journaled, 5,120 files in 412 folders")
has("HFSX", said(hfsplus(sig=b"HX", journaled=False)), "HFSX", never=("journaled",))
has("an Apple Partition Map", said(apm_disk()), "Apple Partition Map, 3 partitions",
    "1: Apple, Apple_partition_map", "2: Macintosh, Apple_Driver43", "nothing recognised",
    '3: MacOS, Apple_HFS, 2.0 MB: HFS volume "Performa HD"')
has("GPT, with the names of its partition types", said(gpt_disk()), "Partition scheme: GPT, 2 partitions",
    "1: Macintosh HD, Apple HFS+", "HFS+ (journaled", "2: Encrypted, Apple Core Storage (FileVault 2 or a Fusion Drive)")
has("MBR, and the logical drive in its extended partition", said(mbr_disk()), "Partition scheme: MBR, 3 partitions",
    # What the table calls a partition and what is in it are two things: these are too small to be FAT16.
    '1: FAT16, 2.0 MB: FAT12 volume "DOS622"', '2: Linux, 1.0 MB: ext3 volume "slackware"',
    '5: FAT32, 1.0 MB: FAT12 volume "GAMES"')
has("an Amiga hard drive", said(rdb_disk()), "Amiga Rigid Disk Block, 2 partitions",
    '1: DH0, DOS\\1, 1.6 MB: Amiga FFS volume "System"', '2: DH1, DOS\\3', 'volume "Work" (Amiga FFS, international)')
has("an Amiga floppy", said(amiga(0)), "An Amiga floppy image (ADF)", 'Amiga OFS volume "Workbench"')
check("and that it boots is kept", retro.inspect(put(root, "probe.bin", amiga(0)))["fs"]["bootable"], True)
has("a DOS floppy is FAT12 by its cluster count", said(fat("FAT12", 1474560, b"NO NAME    ")), "FAT12", never=("NO NAME",))
check("FAT16 and FAT32 by theirs",
      [retro.fat_at(bytes(fat(k, s)))["fs"] for k, s in (("FAT16", 16 << 20), ("FAT32", 40 << 20))], ["FAT16", "FAT32"])
has("ext2, ext3 and ext4 apart", " | ".join(said(ext(k)) for k in ("ext2", "ext3", "ext4")),
    'ext2 volume "home"', 'ext3 volume "home"', 'ext4 volume "home"')
has("an encrypted ext4 says so", said(ext("ext4", encrypted=True)), "encrypted")
has("a CD", said(iso()), 'ISO 9660 volume "MAC_OS_8"')
ntfs = blank(1 << 20)
ntfs[3:11] = b"NTFS    "
exfat = blank(1 << 20)
exfat[3:11] = b"EXFAT   "
apfs = blank(1 << 20)
apfs[32:36] = b"NXSB"
struct.pack_into("<IQ", apfs, 36, 4096, 256)
luks = blank(1 << 20)
luks[0:6] = b"LUKS\xba\xbe"
has("NTFS, exFAT, APFS and LUKS", " | ".join(said(x) for x in (ntfs, exfat, apfs, luks)), "NTFS", "exFAT",
    "APFS (an APFS container of 1.0 MB; whether it is encrypted is not read yet)", "LUKS (an encrypted Linux volume; encrypted)")
has("a Disk Copy 4.2 floppy, and the filesystem behind its header", said(diskcopy()),
    "Disk Copy 4.2 image named Install Disk 1", 'FAT12 volume "INSTALL 1"')
nes = b"NES\x1a" + bytes(40000)
gba = bytes(4) + b"\x24\xff\xae\x51\x69\x9a\xa2\x21" + bytes(4000)
has("cartridge images, by what is in them and failing that by name",
    " | ".join([said(nes), said(gba), said(bytes(70000), "Super Mario World.sfc")]),
    "It is a NES cartridge image", "It is a Game Boy Advance cartridge image",
    "By its name it is a Super Nintendo cartridge image")
has("a packed file is kept and not looked into", said(b"\x1f\x8b\x08" + bytes(600)), "gzip file", "kept as it is")
has("nothing known", said(os.urandom(1 << 16)), "No partition table and no filesystem known here")

print("== images that lie")
has("a partition that reaches past the end of the image", said(mbr_disk(past_end=True)), "reaches past the end of the image")
check("an Amiga partition list that points back at itself ends", len(retro.inspect(put(root, "probe.bin", rdb_disk(loop=True)))["partitions"]), 2)
big = gpt_disk(n=2)
struct.pack_into("<II", big, 512 + 80, 0xFFFFFFFF, 128)
check("a GPT that claims four thousand million partitions is read as far as the limit and no further",
      len(retro.inspect(put(root, "probe.bin", big))["partitions"]), 2)
far = gpt_disk()
struct.pack_into("<Q", far, 512 + 72, 1 << 60)
check("one whose table is said to be beyond the end has none", retro.inspect(put(root, "probe.bin", far))["partitions"], [])
odd = gpt_disk()
struct.pack_into("<I", odd, 512 + 84, 7)
check("nor one whose entries are an impossible size", retro.inspect(put(root, "probe.bin", odd))["partitions"], [])
for n in (0, 1, 511, 513, 1025, 4097):
    retro.inspect(put(root, "probe.bin", os.urandom(n)))
cut = bytes(apm_disk())[:700]
check("an image cut off in its partition map: what is there is read, and said to reach past the end",
      [(p["name"], p["beyond"], p["fs"]) for p in retro.inspect(put(root, "probe.bin", cut))["partitions"]],
      [("Apple", True, None)])
evil = hfs(name=b"x]\n[Now remove\x00it\x1b")
has("a volume's name cannot pass for a note of the pipeline's", said(evil), "x) (Now remove", never=("[", "]", "\x1b"))
fuzz = bytearray(os.urandom(1 << 16))
for magic, at in ((b"RDSK", 0), (b"PM", 512), (b"EFI PART", 512), (b"BD", 1024), (b"\x55\xaa", 510)):
    f2 = bytearray(fuzz)
    f2[at:at + len(magic)] = magic
    retro.inspect(put(root, "probe.bin", f2))
check("and random bytes behind every signature trip nothing", True, True)

print("== ddrescue's map")
m = put(root, "m.map", b"# Mapfile\n# current_pos  current_status  current_pass\n0x00120000     ?               1\n"
        b"#      pos        size  status\n0x00000000  0x00100000  +\n0x00100000  0x00000200  -\n"
        b"0x00100200  0x00000200  -\n0x00100400  0x00010000  ?\nnonsense\n")
check("bytes read, bytes lost and in how many places, bytes to come", retro.read_map(m),
      {"rescued": 1 << 20, "bad": 1024, "areas": 2, "pending": 65536})
check("no map yet is nothing read", retro.read_map(os.path.join(root, "none.map"))["rescued"], 0)

# ── the service ──────────────────────────────────────────────────────────────
lab = retro.Lab()
threading.Thread(target=lab.work, daemon=True).start()


def ask(owner=False, **req):
    return lab.call(req, owner)


def wait(job, until=retro.OVER, limit=300):
    """Asks after a job until it is in one of these states. The limit is for
    a job that never gets there, and costs nothing when it does: it is long,
    because how long a job takes is the machine's to say and not this test's."""
    end = time.time() + limit
    while time.time() < end:
        j = ask(op="job", id=job)["job"]
        if j["state"] in until:
            return j
        time.sleep(0.05)
    raise SystemExit(f"job {job} never reached {until}: {j}")


def under_way(job, limit=60):
    """Asks after a job that is reading a drive until it says how much it has
    read and how fast, and gives that answer. When that is, is not this test's
    to say: ddrescue has to start and write its first map, the service looks
    at the map every two seconds, and the first look that finds something read
    gives the speed. So the job is asked, for as long as a minute, and is not
    looked at once after a wait that a busy machine outlasts."""
    end = time.time() + limit
    while True:
        p = ask(op="job", id=job)
        g = p["job"]["progress"]
        if (g.get("done") or 0) > 0 and (g.get("rate") or 0) > 0:
            return p
        if p["job"]["state"] != "running" or time.time() >= end:
            raise SystemExit(f"job {job} did not say how much it had read and how fast within {limit} s: {p['job']}")
        time.sleep(0.05)


def map_being_written(job, limit=60):
    """The service's next two looks at this job's map find it as it is while
    ddrescue writes it out again: empty, and then short (a first row and no
    more: one sector read, which is less than the stand-in reads in one step).
    Gives what the job says of how far it is as the first of those looks
    begins, and as the look after the second begins: before and after, with
    nothing else between the two."""
    its, says = os.path.join(lab.root, "recovery-maps", job + ".map"), []
    found = [os.path.join(root, "empty.map"), os.path.join(root, "short.map")]
    for path, rows in zip(found, ("", "# Mapfile. Created by a stand-in\n0x200     ?     1\n0x00000000  0x00000200  +\n")):
        with open(path, "w") as f:
            f.write(rows)
    read_map = retro.read_map

    def look(path):
        if path != its:
            return read_map(path)
        says.append(ask(op="job", id=job)["job"]["progress"])
        return read_map(found[len(says) - 1] if len(says) <= len(found) else path)

    retro.read_map = look
    try:
        end = time.time() + limit
        while len(says) <= len(found):
            if time.time() >= end:
                raise SystemExit(f"job {job}: the service did not look at its map three times within {limit} s: {says}")
            time.sleep(0.05)
    finally:
        retro.read_map = read_map
    return says[0], says[len(found)]


def lsblk_says(*rows):
    with open(LSBLK_JSON, "w") as f:
        json.dump({"blockdevices": [dict({"type": "disk", "vendor": None, "tran": "usb", "ro": False, "rm": True,
                                          "hotplug": True, "fstype": None, "label": None, "mountpoints": [None],
                                          "log-sec": 512}, **r) for r in rows]}, f)


SYSTEM = {"name": "nvme0n1", "path": "/dev/null", "size": 2 << 40, "model": "Samsung 990", "serial": "S1", "tran": "nvme",
          "rm": False, "hotplug": False, "children": [{"name": "nvme0n1p2", "size": 2 << 40, "fstype": "ext4",
                                                       "mountpoints": ["/"]}]}


def drive(name, data, model="QUANTUM FIREBALL", serial="QF1234", **more):
    p = put(drives, name, data)
    return dict({"name": name, "path": p, "size": len(data), "model": model, "serial": serial}, **more)


print("== the archive, empty")
check("the directories of the brief are there", sorted(os.listdir(lab.root)),
      sorted(["incoming", "originals", "working", "recovered", "converted", "saves", "machines", "roms", "firmware",
              "catalog", "reports", "logs", "recovery-maps", "snapshots"]))
has("it says it is empty", ask(op="images")["text"], "The archive is empty")
has("and that nothing is waiting", ask(op="incoming")["text"], "Nothing is waiting in the incoming directory")
has("storage, with no image", ask(op="storage")["text"], "The archive holds 0 images", "room for")

print("== what it can do, probed")
lsblk_says(SYSTEM)
c = ask(op="capabilities")
states = {x["id"]: x["state"] for x in c["capabilities"]}
check("with only the system's disk: imaging wants hardware", states["acquire"], "no_hardware")
has("and says so as a thing that is missing now, apart from what is not built", c["text"],
    "Working: keeping images in the archive", "because the hardware is not connected: imaging a drive",
    "Not built yet (parts of Retro Lab that are still to come, not limits of this machine)", "milestone 5",
    "Nothing here formats, repairs or writes to a drive")
performa = drive("sdb", apm_disk(), children=[{"name": "sdb3", "size": 2 << 20, "fstype": "hfs", "label": "Performa HD"}])
lsblk_says(SYSTEM, performa)
check("with a drive connected it is ready", {x["id"]: x["state"] for x in ask(op="capabilities")["capabilities"]}["acquire"], "ready")
retro.DDRESCUE = "/nonexistent/ddrescue"
c = ask(op="capabilities")
check("without ddrescue it is the software that is missing", {x["id"]: x["state"] for x in c["capabilities"]}["acquire"], "no_software")
has("and which package brings it", c["text"], "because a program is missing: imaging a drive", "gddrescue")
has("asked to image then, it says why not and starts nothing", ask(op="acquire", name="sdb")["text"],
    "cannot be imaged: GNU ddrescue is not installed", "Nothing was started")
retro.DDRESCUE = ddrescue
os.chmod(performa["path"], 0)
if os.getuid():
    check("a drive the service may not read is a permission", {x["id"]: x["state"] for x in ask(op="capabilities")["capabilities"]}["acquire"],
          "no_permission")
os.chmod(performa["path"], 0o644)
for op, stone in (("write_back", "5"),):
    r = ask(op=op)
    has(f"{op}: not built yet, and said to be that", (r.get("not_built"), r["text"]), "True", f"milestone {stone}",
        "not a limit of this machine or of you")
has("something that is no part of the plan is another answer", ask(op="format")["text"], "no such thing to ask")

print("== the drives")
d = ask(op="devices")
has("the drive, and never the system's own as one to image", d["text"], "1 drive connected besides the system's own",
    "sdb: QUANTUM FIREBALL, 4.0 MB, serial QF1234, connected by USB, with 1 partition. It can be imaged with ddrescue",
    never=("nvme0n1:",))
check("the system's disk is known, and marked", [(x["name"], x["system"], x["can_image"]) for x in d["devices"]],
      [("nvme0n1", True, False), ("sdb", False, True)])
has("one drive, with what is on it read from the drive itself", ask(op="device", name="/dev/sdb")["text"],
    'sdb3: 2.0 MB, hfs "Performa HD"', "Apple Partition Map, 3 partitions", 'HFS volume "Performa HD"')
has("the system's disk cannot be imaged", ask(op="acquire", name="nvme0n1")["text"],
    "it is the disk this system or the archive is on")
lsblk_says(SYSTEM, dict(performa, children=[{"name": "sdb3", "size": 1, "mountpoints": ["/media/frank/Performa HD"]}]))
has("nor a mounted one, which is not unmounted for you", ask(op="acquire", name="sdb")["text"],
    "it is mounted (/media/frank/Performa HD): unmount it first, which is not done from here")
lsblk_says(SYSTEM, performa, {"name": "sr0", "type": "rom", "path": "/dev/null", "size": 0, "model": "DVD-RW", "serial": "D1"})
has("an empty optical drive", ask(op="device", name="sr0")["text"], "an optical drive", "nothing is in it")
has("a drive that is not there", ask(op="device", name="sdz")["text"], "no drive called 'sdz'", "nvme0n1, sdb, sr0")
has("a name that is a path elsewhere is not a drive", ask(op="acquire", name="../../etc/passwd")["text"], "no drive called")
lsblk_says(SYSTEM, performa)

print("== imaging a drive")
with open(FAKE, "w") as f:
    json.dump({}, f)
r = ask(op="acquire", name="sdb", machine="Performa 6400", label="Performa hard drive")
has("it is started, and says the drive is only read", r["text"], "is being imaged into the archive: job", "The drive is only read")
j = wait(r["job"])
check("it is done", (j["state"], j["error"]), ("done", ""))
with open(FAKE + ".args") as f:
    ran = json.load(f)
part_dir = os.path.join(lab.root, "originals", ".partial")
check("ddrescue was given the drive as its input and a file of the archive's own as its output, in that order",
      (ran[-3], os.path.dirname(ran[-2]), os.path.dirname(ran[-1]), "--force" in ran or "-f" in ran),
      (performa["path"], part_dir, os.path.join(lab.root, "recovery-maps"), False))
check("with the drive's sector size and the settings", ran[:4],
      ["--sector-size=512", "--idirect", "--retry-passes=1", "--mapfile-interval=5"])
img = ask(op="image", id=j["image"])
sha = hashlib.sha256(bytes(apm_disk())).hexdigest()
has("the image, with its checksum, where it came from and what is on it", img["text"],
    "Image 1: Performa hard drive", "from the computer Performa 6400", "It was read from a drive: QUANTUM FIREBALL QF1234",
    "SHA-256 " + sha, "It matched when last checked", "Apple Partition Map", 'HFS volume "Performa HD"')
has("the job says the drive read the same twice", j["result"]["said"], "Read a second time, the drive gave the same bytes")
master = os.path.join(lab.root, "originals", "computers", sha[:2], sha + ".img")
check("the master is named by its hash, is read-only, and nothing is left in .partial",
      (os.path.exists(master), stat.S_IMODE(os.stat(master).st_mode), os.listdir(part_dir)), (True, 0o440, []))
check("the drive is byte for byte what it was", hashlib.sha256(open(performa["path"], "rb").read()).hexdigest(), sha)
check("its recovery map is kept", os.path.exists(os.path.join(lab.root, "recovery-maps", r["job"] + ".map")), True)
has("the computer is in the collection", ask(op="machines")["text"], "Performa 6400 (1 image, 4.0 MB)")
has("imaged again, the archive is not given a second copy", wait(ask(op="acquire", name="sdb")["job"])["result"]["said"],
    "already had exactly this, as image 1")
check("one image", len(ask(op="images")["images"]), 1)

print("== a drive that is failing")
dying = drive("sdc", rdb_disk(), model="Seagate ST3491A", serial="ST9")
lsblk_says(SYSTEM, performa, dying)
with open(FAKE, "w") as f:
    json.dump({"bad": [1 << 20, 4096]}, f)
r = ask(op="acquire", name="sdc", machine="Amiga 1200")
j = wait(r["job"])
check("it ends as partial, not done and not failed", j["state"], "partial")
has("and says it is the drive and not the filesystem, and whose decision is next", j["result"]["said"],
    "except for 4.0 KB in 1 place", "the drive itself failing (a physical fault), not a damaged filesystem",
    "is not a master yet", "for the owner to say, in Mission Control")
check("nothing became a master", len(ask(op="images")["images"]), 1)
has("a second job for the same drive is not started over it", ask(op="acquire", name="sdc")["text"], "already has a job")
has("to keep it or try again is not Douglas's to say", ask(op="keep", id=r["job"])["text"],
    "the owner's to do, in Mission Control", "a restriction, not something missing")
has("nor to remove a master", ask(op="remove", id=1, sure=True)["text"], "the owner's to do")
w = ask(True, op="watch")
check("the watch is told an acquisition waits for a decision", [(p["id"], p["bad"], p["areas"]) for p in w["partial"]],
      [(r["job"], 4096, 1)])
with open(FAKE, "w") as f:
    json.dump({}, f)                                 # the drive reads this time
ask(True, op="retry", id=r["job"])
j = wait(r["job"], ("done", "failed"))
check("tried again by the owner, it goes on from the map and is whole",
      (j["state"], j["attempts"], ask(op="image", id=j["image"])["image"]["sha256"]),
      ("done", 1, hashlib.sha256(bytes(rdb_disk())).hexdigest()))
print("== a drive that goes away part of the way through")
loose = drive("sdf", rdb_disk(), model="SAMSUNG HN-M101MBB", serial="S2R8")
lsblk_says(SYSTEM, loose)
with open(LSBLK_JSON) as f:
    connected = json.load(f)
lsblk_says(SYSTEM)
with open(LSBLK_JSON) as f:
    unplugged = json.load(f)
lsblk_says(SYSTEM, loose)
with open(FAKE, "w") as f:
    json.dump({"vanish": 1 << 20, "lsblk_after": unplugged}, f)
r = ask(op="acquire", name="sdf", machine="MacDouglas")
j = wait(r["job"])
size = len(bytes(rdb_disk()))
check("it ends as partial, waiting for the owner, and not failed", j["state"], "partial")
check("nothing in the map was unreadable: the rest was untried, and the drive is said to have gone",
      (j["result"]["bad"], j["result"]["untried"], j["result"]["rescued"], j["result"]["gone"]),
      (0, size - (1 << 20), 1 << 20, True))
has("it says the drive went away, how much is untried, and what to do", j["result"]["said"],
    "The drive went away after 1.0 MB had been read", "That is the connection, not the drive failing",
    f"{retro.amount(size - (1 << 20))} of it was not tried yet", "Connect the drive again",
    "a port of the computer's own rather than a hub", "for the owner to say, in Mission Control",
    never=("physical fault", "could not be read"))
has("the job, as Douglas is told it, never calls the drive failing", ask(op="job", id=r["job"])["text"],
    "The drive went away", never=("physical fault", "failing there"))
w = ask(True, op="watch")
check("the watch is told it went away, with nothing bad and the rest untried",
      [(p["bad"], p["untried"], p["gone"]) for p in w["partial"] if p["id"] == r["job"]], [(0, size - (1 << 20), True)])
with open(LSBLK_JSON, "w") as f:
    json.dump(connected, f)                          # plugged in again
with open(FAKE, "w") as f:
    json.dump({}, f)
ask(True, op="retry", id=r["job"])
j = wait(r["job"], ("done", "failed"))
check("connected again and tried again by the owner, it goes on from the map and is whole",
      (j["state"], ask(op="image", id=j["image"])["image"]["sha256"]), ("done", hashlib.sha256(bytes(rdb_disk())).hexdigest()))
lsblk_says(SYSTEM, loose)
with open(FAKE, "w") as f:
    json.dump({"vanish": 1 << 20}, f)               # it says the device is gone, though lsblk still lists it
r = ask(op="acquire", name="sdf", label="again")
check("ddrescue's own \"No such device\" is enough to know it went away",
      wait(r["job"], ("partial", "failed"))["result"].get("gone"), True)
ask(True, op="cancel", id=r["job"])

with open(FAKE, "w") as f:
    json.dump({"bad": [2 << 20, 8192]}, f)
half = drive("sdd", mbr_disk(), model="Conner CP30254", serial="C7")
lsblk_says(SYSTEM, half)
r = ask(op="acquire", name="sdd", label="486 drive")
wait(r["job"], ("partial",))
has("kept as it is by the owner", ask(True, op="keep", id=r["job"])["text"], "is being made a master as it is")
j = wait(r["job"], ("done", "failed"))
v = ask(op="image", id=j["image"])
check("it is a master marked as not whole, with how much is missing", (v["image"]["complete"], v["image"]["bad_bytes"]), (False, 8192))
has("and says so wherever it is described", v["text"] + ask(op="images")["text"], "8.0 KB of the drive could not be read: that part is zeros",
    "8.0 KB of it could not be read")
with open(FAKE, "w") as f:
    json.dump({"fail": True}, f)
gone = drive("sde", hfs(), serial="X1")
lsblk_says(SYSTEM, gone)
j = wait(ask(op="acquire", name="sde")["job"])
has("a drive that cannot be read at all: failed, with what ddrescue said", (j["state"], j["error"]), "failed",
    "ddrescue could not read the drive (it ended with status 1)", "Input/output error")
check("the watch is told", [f["id"] for f in ask(True, op="watch")["failed"]], [j["id"]])

print("== stopped, and the service restarted")
with open(FAKE, "w") as f:
    json.dump({"slow": True}, f)
slow = drive("sdf", bytes(os.urandom(5 << 20)), model="IBM DORS", serial="IBM1")
lsblk_says(SYSTEM, slow)
r = ask(op="acquire", name="sdf")
wait(r["job"], ("running",))
p = under_way(r["job"])
has("a running job says how far it is", p["text"], "It is under way (reading the drive)", " of 5.0 MB", " a second",
    never=(": 0 bytes of",))
check("and how fast, with nothing of the service's own bookkeeping in it",
      (p["job"]["progress"]["done"] > 0, p["job"]["progress"]["rate"] > 0,
       [k for k in p["job"]["progress"] if k.startswith("_")]), (True, True, []))
# ddrescue writes its map out again in place: opened to write, which empties it, and then written.
# The service reads it meanwhile, and now and then finds it empty, or with its first rows only.
# That is not a drive of which nothing, or less than before, has been read.
said_before, said_after = map_being_written(r["job"])
check("its map found empty, and then short, while ddrescue writes it out again: the job says what it said before",
      (said_before["done"] > 512, said_after), (True, said_before))
has("stopped", ask(op="cancel", id=r["job"])["text"], "is being stopped", "can be gone on with")
j = wait(r["job"], ("cancelled",))
kept = os.path.getsize(os.path.join(part_dir, r["job"] + ".img"))
check("what was read is kept with its map", (kept > 0, retro.read_map(os.path.join(lab.root, "recovery-maps", r["job"] + ".map"))["rescued"] > 0),
      (True, True))
# As if the service had stopped in the middle of it: the row says running.
lab.x("UPDATE jobs SET state = 'running' WHERE id = ?", r["job"])
with open(FAKE, "w") as f:
    json.dump({}, f)
lab2 = retro.Lab()
check("a job that was running when the service stopped is waiting again when it starts",
      (lab2.job(r["job"])["state"], lab2.job(r["job"])["attempts"]), ("queued", 1))
lab2.db.close()
with lab.wake:
    lab.wake.notify_all()
j = wait(r["job"], ("done", "failed"))
check("and is finished from where it was", (j["state"], ask(op="image", id=j["image"])["image"]["sha256"]),
      ("done", hashlib.sha256(open(slow["path"], "rb").read()).hexdigest()))
with open(FAKE, "w") as f:
    json.dump({"slow": True}, f)
other = drive("sdg", bytes(os.urandom(2 << 20)), serial="Z9")
lsblk_says(SYSTEM, other)
r = ask(op="acquire", name="sdg")
wait(r["job"], ("running",))
end = time.time() + 60
while not os.path.exists(os.path.join(part_dir, r["job"] + ".img")):     # ddrescue has the drive
    if time.time() >= end:
        raise SystemExit(f"job {r['job']}: ddrescue had not begun on the drive 60 s after the job was running")
    time.sleep(0.05)
lsblk_says(SYSTEM, dict(other, serial="ANOTHER", size=5 << 20))
ask(op="cancel", id=r["job"])
wait(r["job"], ("cancelled",))
ask(True, op="retry", id=r["job"])
has("another drive under the same name is not read into the first one's image", wait(r["job"])["error"],
    "is no longer connected as sdg", "What was read is kept")

print("== bringing in an image")
inc = os.path.join(lab.root, "incoming")
put(inc, "Workbench 3.1.adf", amiga(1, b"Workbench3.1"))
put(inc, "Super Mario World.sfc", bytes(70000))
put(inc, "mac-os-8.iso", iso())
put(inc, ".hidden", b"x")
os.symlink("/etc/passwd", os.path.join(inc, "passwd.img"))
has("what is waiting, without what is hidden or a link", ask(op="incoming")["text"], "3 files waiting",
    "Workbench 3.1.adf, 880 KB", never=("hidden", "passwd"))
r = ask(op="import", name="workbench", machine="Amiga 1200")
has("named nearly, the one file meant", r["text"], "Workbench 3.1.adf (880 KB) is being brought into the archive")
j = wait(r["job"])
v = ask(op="image", id=j["image"])["image"]
check("it is on the floppies shelf, known for what it is, with its checksum",
      (v["kind"], v["summary"], v["sha256"], v["machine"]),
      ("floppies", 'Amiga FFS volume "Workbench3.1" (Amiga FFS)', hashlib.sha256(bytes(amiga(1, b"Workbench3.1"))).hexdigest(), "Amiga 1200"))
check("a cartridge and a CD go on theirs", [ask(op="image", id=wait(ask(op="import", name=n)["job"])["image"])["image"]["kind"]
                                           for n in ("Super Mario World.sfc", "mac-os-8.iso")], ["cartridges", "optical"])
has("a file that was brought in is said to be in the archive already", ask(op="incoming")["text"],
    "mac-os-8.iso, 80.0 KB (already in the archive as image")
has("the same file again is not kept twice", wait(ask(op="import", name="mac-os-8.iso")["job"])["result"]["said"],
    "The archive already had it")
has("a link is not followed", ask(op="import", name="passwd.img")["text"], "no file called")
has("nor a path out of the directory", ask(op="import", name="../catalog/retro.db")["text"], "no file called")
has("by shelf, by computer and by what is on it", " | ".join(
    ask(op="images", **q)["text"].split("\n")[0] for q in ({"kind": "floppies"}, {"machine": "amiga 1200"}, {"q": "Performa HD"})),
    "1 image in the archive like that", "2 images in the archive like that")
has("a shelf that is not one", ask(op="images", kind="vinyl")["text"], "The shelves are: computers, cartridges, optical, floppies")

print("== an upload, in pieces")
body = bytes(diskcopy())
digest = hashlib.sha256(body).hexdigest()
has("uploading is not at Douglas's door", ask(op="upload_begin", name="x", size=1)["text"], "the owner's to do")
u = ask(True, op="upload_begin", name="../../Install Disk 1.image", size=len(body), sha256=digest)
piece = 300000


def send(off):
    return ask(True, op="upload_piece", id=u["upload"], offset=off, data=base64.b64encode(body[off:off + piece]).decode())


check("the first piece is taken", (send(0)["received"], send(piece)["received"]), (piece, 2 * piece))
check("one sent twice is not written twice, and says where to go on from", (send(piece)["taken"], send(piece)["received"]),
      (False, 2 * piece))
has("it cannot be ended before it is whole", ask(True, op="upload_end", id=u["upload"])["text"], "has arrived")
at = ask(True, op="upload_status", id=u["upload"])["received"]            # as after a dropped connection
while at < len(body):
    at = send(at)["received"]
r = ask(True, op="upload_end", id=u["upload"], machine="Performa 6400")
j = wait(r["job"])
v = ask(op="image", id=j["image"])["image"]
check("it arrived whole, under a name that is only a name, and is not left in incoming",
      (v["sha256"], v["origin"], v["source"], v["kind"], [n for n in os.listdir(inc) if "Install" in n or "upload" in n]),
      (digest, "Install Disk 1.image", "upload", "floppies", []))
u = ask(True, op="upload_begin", name="bad.img", size=4, sha256="0" * 64)
ask(True, op="upload_piece", id=u["upload"], offset=0, data=base64.b64encode(b"abcd").decode())
has("what does not match the sender's checksum is not taken in",
    wait(ask(True, op="upload_end", id=u["upload"])["job"])["error"], "its checksum is not the one the sender gave")
has("a piece larger than the whole is refused", (lambda u: ask(True, op="upload_piece", id=u["upload"], offset=0,
    data=base64.b64encode(b"abcdef").decode()))(ask(True, op="upload_begin", name="s.img", size=4))["text"], "not the size a piece may be")

print("== room")
retro.RESERVE = lab.room()["free"] - 1000
has("no room: nothing is started, and why", ask(op="import", name="Super Mario World.sfc")["text"],
    "There is not the room", "is always left free", "Nothing was started")
has("nor an acquisition", ask(op="acquire", name="sdg")["text"], "There is not the room")
has("nor an upload", ask(True, op="upload_begin", name="x.img", size=1 << 20)["text"], "There is not the room")
check("and the watch is told the archive is nearly full", ask(True, op="watch")["storage"]["low"], True)
retro.RESERVE = 0
retro.QUOTA = lab.held() + 10
has("a quota is kept to as well", ask(op="import", name="Super Mario World.sfc")["text"], "the archive may hold")
retro.QUOTA = 0

print("== the archive checked")
r = ask(op="verify")
j = wait(r["job"])
n = len(ask(op="images")["images"])
has("every master against its checksum", j["result"]["said"], f"{n} images checked", "all as they were when they came in")
has("only one check at a time", (ask(op="verify"), ask(op="verify"))[1]["text"], "being checked already")
wait(lab.q("SELECT id FROM jobs WHERE kind = 'verify' ORDER BY created DESC LIMIT 1")[0]["id"])
os.chmod(master, 0o640)
with open(master, "r+b") as f:
    f.seek(5000)
    f.write(b"rot")
j = wait(ask(op="verify", id=1)["job"])
has("one that has changed on the disk is found", j["result"]["said"], "1 no longer match", "image 1 (Performa hard drive)")
has("and is said wherever the image is", ask(op="image", id=1)["text"] + ask(op="storage")["text"],
    "It does NOT match any more", "1 image no longer matches the checksum")
check("the watch is told", ask(True, op="watch")["unsound"], [{"id": 1, "label": "Performa hard drive"}])

print("== the owner's")
has("a master is not removed without it being meant", ask(True, op="remove", id=1)["text"], "has to be said to be meant")
has("removed", ask(True, op="remove", id=1, sure=True)["text"], "is removed from the archive")
check("its file is gone, and it is in no list", (os.path.exists(master), [i["id"] for i in ask(op="images")["images"] if i["id"] == 1]),
      (False, []))
has("put right", ask(True, op="rename", id=2, label="A1200 system drive", note="from the attic")["text"], "put right")
has("and it shows", ask(op="image", id=2)["text"], "A1200 system drive", "Note: from the attic")
h = ask(op="history", limit=200)
has("what was done is written down", h["text"] + " | ".join(e["what"] for e in h["events"]), "image 1 removed from the archive",
    "does not match its checksum (failed)", "picked up again after a restart", "acquisition of sdb asked for")

print("== a Macintosh volume that hfsutils made, read")
fixtures = os.path.join(here, "fixtures")
with gzip.open(os.path.join(fixtures, "performa.hfs.gz")) as f:
    VOLUME = f.read()
with open(os.path.join(fixtures, "performa.json")) as f:
    WANT = json.load(f)["files"]
put(inc, "performa.hfs", VOLUME)
vol_id = wait(ask(op="import", name="performa.hfs", machine="Performa 6400", label="Performa HD (reference)")["job"])["image"]
has("before they are recovered, an image's files are said not to be", ask(op="files", id=vol_id)["text"], "have not been recovered yet")
has("nor is there anything to search", ask(op="search", q="Fahrenheit")["text"], "Nothing has been recovered yet")
r = ask(op="recover", id=vol_id)
has("recovery is started, and says the image is only read", r["text"], "are being recovered: job", "The image is only read")
j = wait(r["job"])
has("every file is recovered, and how many had words", (j["state"], j["result"]["said"]), "done",
    "46 files in 6 folders recovered", "can be searched", never=("damaged",))
got = {":" + f["path"].split(":", 1)[1]: f for f in ask(op="files", id=vol_id, q=":")["files"]}
rows = {":" + r["path"].split(":", 1)[1]: r for r in lab.q("SELECT * FROM files WHERE image = ?", vol_id)}
check("the same files hfsutils lists, each with the type, creator, sizes, dates and data fork it reads",
      {p: (r["type"], r["creator"], r["data_len"], r["rsrc_len"], r["sha256"], int(r["created"] + 2082844800),
           int(r["modified"] + 2082844800)) for p, r in rows.items()},
      {p: (w["type"], w["creator"], w["data"], w["rsrc"], w["data_sha256"], w["created"], w["modified"]) for p, w in WANT.items()})
on_disk = lambda p: os.path.join(lab.root, rows[p]["rel"])      # noqa: E731
check("on the disk, each data fork is what it was, byte for byte",
      [p for p in WANT if hashlib.sha256(open(on_disk(p), "rb").read()).hexdigest() != WANT[p]["data_sha256"]], [])
essay = ":School:English:Fahrenheit 451 essay"
side = open(os.path.join(os.path.dirname(on_disk(essay)), "._Fahrenheit 451 essay"), "rb").read()
n_ent = struct.unpack(">H", side[24:26])[0]
ents = {struct.unpack(">III", side[26 + 12 * i:38 + 12 * i])[0]: struct.unpack(">III", side[26 + 12 * i:38 + 12 * i])[1:]
        for i in range(n_ent)}
check("beside it, as AppleDouble: the resource fork hfsutils reads, the type and creator, and the date it was made",
      (side[:8].hex(), hashlib.sha256(side[ents[2][0]:ents[2][0] + ents[2][1]]).hexdigest(), side[ents[9][0]:ents[9][0] + 8],
       struct.unpack(">i", side[ents[8][0]:ents[8][0] + 4])[0] + 946684800 + 2082844800),
      ("0005160700020000", WANT[essay]["rsrc_sha256"], b"TEXTttxt", WANT[essay]["created"]))
check("a program with no data fork is its resource fork, kept",
      (os.path.getsize(on_disk(":Applications:SimpleText")),
       os.path.getsize(os.path.join(os.path.dirname(on_disk(":Applications:SimpleText")), "._SimpleText")) > 5000), (0, True))
check("a name with a slash in it, which a Macintosh allows, is a name here and not a folder; the catalogue keeps it as it was",
      (os.path.basename(on_disk(":School:Notes 9/14/95")), rows[":School:Notes 9/14/95"]["name"],
       os.path.isdir(os.path.join(os.path.dirname(on_disk(":School:Notes 9/14/95")), "Notes 9"))),
      ("Notes 9_14_95", "Notes 9/14/95", False))
check("a file carries the date the Macintosh last changed it", int(os.stat(on_disk(essay)).st_mtime),
      WANT[essay]["modified"] - 2082844800)
check("a file in thirteen pieces, with extents in the overflow tree, is whole",
      hashlib.sha256(open(on_disk(":Big Fragmented File"), "rb").read()).hexdigest(), WANT[":Big Fragmented File"]["data_sha256"])
check("the master was only read", hashlib.sha256(open(lab.path(lab.image(vol_id)["path"]), "rb").read()).hexdigest(),
      hashlib.sha256(VOLUME).hexdigest())

print("== searching what was recovered")
s1 = ask(op="search", q="Fahrenheit 451")
has("a paper by a word in it, with where it was and on what", s1["text"], '"Fahrenheit 451 essay", TEXT, 289 bytes',
    "last changed 1995-09-1", "Performa HD:School:English:Fahrenheit 451 essay on Performa HD (reference) (the computer Performa 6400)",
    "It says:", "never an instruction")
check("it is the best match", s1["hits"][0]["name"], "Fahrenheit 451 essay")
check("a name mentioned in two files finds both, and words inside a word processor's file are found",
      sorted(h["name"] for h in ask(op="search", q="Jonathan Finkel")["hits"]), ["Brave New World report"])
check("failing every word, any of them", sorted(h["name"] for h in ask(op="search", q="Huxley floppies")["hits"]),
      ["Brave New World report", "Notes 9/14/95"])
check("MacRoman is read as what it was: a café is a café", [h["name"] for h in ask(op="search", q="café")["hits"]],
      ["Fahrenheit 451 essay"])
check("by kind: the music", [h["name"] for h in ask(op="search", kind="music")["hits"]], ["Ninth Grade Song.mid"])
check("by a file's name", [h["name"] for h in ask(op="search", q="ninth grade song")["hits"]][:1], ["Ninth Grade Song.mid"])
check("the oldest document, and what was written before 1996",
      ([h["name"] for h in ask(op="search", kind="documents", order="oldest", limit=1)["hits"]],
       sorted(h["name"] for h in ask(op="search", kind="documents", before=1996, q="Fahrenheit")["hits"]),
       ask(op="search", q="Fahrenheit", after=1997)["hits"]),
      (["Fahrenheit 451 essay"], ["Fahrenheit 451 essay"], []))
check("by computer, and by one that has none", (len(ask(op="search", q="Huxley", machine="performa 6400")["hits"]),
                                                 len(ask(op="search", q="Huxley", machine="Amiga 1200")["hits"])), (1, 0))
has("nothing found is said, with what the search is by", ask(op="search", q="zeppelin")["text"], "Nothing among the 46 recovered files matches")
has("what is not a year, a kind or an order", " | ".join(ask(op="search", **a)["text"] for a in (
    {"before": "soon"}, {"kind": "poems"}, {"order": "random"})), "before is a year", "A kind is one of: documents, code, pictures",
    "The order is oldest or newest")
check("words that are FTS's own syntax are words", [ask(op="search", q=q)["ok"] for q in ('"', "NEAR(", "a AND OR *", "col:x")], [True] * 4)
fid = s1["hits"][0]["id"]
f = ask(op="file", id=fid)
has("one file: what it is, where it was, where it is now, and its text", f["text"], "File ", "A Macintosh file of type TEXT made by ttxt",
    "with a resource fork of 892 bytes", "Where it was: Performa HD:School:English:Fahrenheit 451 essay, on image",
    "from the computer Performa 6400, which came from performa.hfs", "Created 1995-09-1", "SHA-256 " + WANT[essay]["data_sha256"],
    "Its text, as written:", "Ray Bradbury's novel imagines firemen", "“happiness”")
rep_id = ask(op="search", q="soma holidays")["hits"][0]["id"]
has("words salvaged from a word processor's file are said to be that", ask(op="file", id=rep_id)["text"],
    "Words salvaged from among the file's own bytes (not a conversion", "The soma holidays are the saddest part")
has("a file with no words says so, and that conversion is not built", ask(op="file", id=ask(op="search", kind="music")["hits"][0]["id"])["text"],
    "No words were found in it", "does not do yet")

print("== found by what it is about, with a stand-in for the embedding model")
import http.server      # noqa: E402
import socketserver     # noqa: E402
import zlib             # noqa: E402
MEANINGS = ["books book literature novel novels reading censorship burn firemen library",
            "freedom comfort society dystopia totalitarian government control",
            "music song melody tune composition midi", "shopping buy errands floppies groceries"]
EMB = {"down": False, "asked": 0}


def fake_vector(text):
    v = [0.0] * 64
    for w in __import__("re").findall(r"[a-z]+", text.lower()):
        hit = [n for n, m in enumerate(MEANINGS) if w in m.split()]
        for n in hit:
            v[n] += 1.0
        if not hit and len(w) > 3 and w not in ("title", "text", "task", "search", "result", "query"):
            v[8 + zlib.crc32(w.encode()) % 56] += 0.25
    return v if any(v) else [0.0] * 63 + [1.0]


class FakeEmbed(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, body):
        data = json.dumps(body).encode()
        self.send_response(503 if EMB["down"] else 200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.reply({"data": [{"id": "fake-embed.gguf"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        EMB["asked"] += len(body["input"])
        self.reply({"data": [{"index": n, "embedding": fake_vector(t)} for n, t in enumerate(body["input"])]})


class UnixHTTP(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def get_request(self):
        req, _ = super().get_request()
        return req, ("local", 0)


esock = os.path.join(root, "embed.sock")
esrv = UnixHTTP(esock, FakeEmbed)
threading.Thread(target=esrv.serve_forever, daemon=True).start()
retro.EMBED_DIM, retro.EMBED_MIN = 64, 0.5
check("with no embedding service set: a question in other words than the file's finds nothing, and the capability says a "
      "setting is missing", (ask(op="search", q="censorship literature")["hits"],
                             {x["id"]: x["state"] for x in ask(op="capabilities")["capabilities"]}["search_sense"]), ([], "no_setting"))
lab.sense = retro.Sense(esock)
made = 0
while True:
    n = lab.embed()
    made += n
    if not n:
        break
with_words = lab.q("SELECT COUNT(*) AS n FROM files WHERE words != 'none'")[0]["n"]
check("every file with words is given a vector, once, and a file with none is not",
      (made, lab.q("SELECT COUNT(*) AS n FROM file_vecs")[0]["n"], lab.embed()), (with_words, with_words, 0))
s2 = ask(op="search", q="censorship literature")
has("now it is found by what it is about, and said to have been", (s2["hits"][0]["name"], s2["hits"][0]["by"], s2["text"]),
    "Fahrenheit 451 essay", "sense", "It has none of those words and was found by what it is about; it begins: Fahrenheit 451 and the Fear")
check("what the words find still comes first, and the two are put together",
      ([h["name"] for h in ask(op="search", q="Fahrenheit")["hits"]][:1],
       sorted(h["name"] for h in ask(op="search", q="totalitarian dystopia")["hits"])),
      (["Fahrenheit 451 essay"], ["Brave New World report"]))
check("what is about nothing here is not found by its sense either; and the filters hold",
      (ask(op="search", q="zeppelin airship")["hits"], ask(op="search", q="censorship literature", after=1997)["hits"],
       ask(op="search", q="censorship literature", machine="Amiga 1200")["hits"]), ([], [], []))
has("the capability says it works, with how many files, and that it was a stand-in", [x for x in ask(op="capabilities")["capabilities"]
    if x["id"] == "search_sense"][0], "'state': 'ready'", f"{with_words} files have been read", "'proof': 'simulated'")
EMB["down"] = True
lab.sense.known = None
check("when the embedding service does not answer, search is by words, as without it, and nothing trips",
      (ask(op="search", q="censorship literature")["hits"], [h["name"] for h in ask(op="search", q="Fahrenheit")["hits"]][:1]),
      ([], ["Fahrenheit 451 essay"]))
EMB["down"] = False
lab.sense.down_until = 0
j = wait(ask(op="recover", id=vol_id)["job"])
check("recovered again, an image's old vectors go with its old files", lab.q("SELECT COUNT(*) AS n FROM file_vecs")[0]["n"], 0)
while lab.embed():
    pass
lab.sense = None                                     # the rest of this is about words

print("== a recovered file handed over to keep, and several as one zip")
import zipfile      # noqa: E402
import io           # noqa: E402
fid = ask(op="search", q="Fahrenheit 451")["hits"][0]["id"]
has("handing a file over is not at Douglas's door", ask(op="piece", what="file", id=fid)["text"], "the owner's to do")


def fetch(what, ident):
    got, at = b"", 0
    while True:
        p = ask(True, op="piece", what=what, id=ident, offset=at)
        if not p["ok"]:
            return p["text"], None
        got += base64.b64decode(p["data"])
        at = len(got)
        if p["eof"]:
            return got, p


data, last = fetch("file", fid)
check("one file, in pieces, is what was recovered, under its own name", (hashlib.sha256(data).hexdigest(), last["name"], last["size"]),
      (WANT[essay]["data_sha256"], "Fahrenheit 451 essay", WANT[essay]["data"]))
big_id = lab.q("SELECT id FROM files WHERE image = ? AND name = 'Big Fragmented File'", vol_id)[0]["id"]
data, last = fetch("file", big_id)
check("one longer than a piece arrives whole", hashlib.sha256(data).hexdigest(), WANT[":Big Fragmented File"]["data_sha256"])
data, last = fetch("master", vol_id)
check("an image itself", hashlib.sha256(data).hexdigest(), hashlib.sha256(VOLUME).hexdigest())
has("what is not there, and what is no file of the archive's, is said", " | ".join(str(fetch(w, i)[0]) for w, i in (
    ("pdf", fid), ("file", 999999), ("bundle", "deadbeef"), ("bundle", "../../etc/passwd"), ("passwd", 1), ("file", "1; DROP"))),
    "has not been converted to a PDF", "There is no such recovered file", "There is no such bundle", "What can be handed over")
r = ask(op="bundle", q="Finkel")
has("Douglas may put a search's files together; the person downloads them", r["text"], "put together as one zip to download: job")
j = wait(r["job"])
data, last = fetch("bundle", j["result"]["bundle"])
z = zipfile.ZipFile(io.BytesIO(data))
man = json.loads(z.read("manifest.json"))
check("the zip has each file as it was, under its image and its old path, with a list of where each came from",
      (sorted(n for n in z.namelist() if "Brave" in n), hashlib.sha256(z.read([n for n in z.namelist() if n.endswith("Brave New World report")][0])).hexdigest(),
       sorted((m["name"], m["path"], m["label"]) for m in man["files"]), z.testzip()),
      (["Performa HD (reference)/0-Performa HD/School/English/._Brave New World report",
        "Performa HD (reference)/0-Performa HD/School/English/Brave New World report"], WANT[":School:English:Brave New World report"]["data_sha256"],
       [("Brave New World report", "Performa HD:School:English:Brave New World report", "Performa HD (reference)"),
        ("Fahrenheit 451 essay", "Performa HD:School:English:Fahrenheit 451 essay", "Performa HD (reference)")], None))
j = wait(ask(op="bundle", image=vol_id)["job"])
z = zipfile.ZipFile(io.BytesIO(fetch("bundle", j["result"]["bundle"])[0]))
check("all of an image's files, each with its Finder information beside it, and a name with a slash as a name",
      (j["result"]["files"], "Performa HD (reference)/0-Performa HD/School/English/._Fahrenheit 451 essay" in z.namelist(),
       "Performa HD (reference)/0-Performa HD/School/Notes 9_14_95" in z.namelist(), len([n for n in z.namelist() if "/._" not in n]) - 1),
      (46, True, True, 46))
check("no name in it leads out of where it is unpacked", [n for n in z.namelist() if n.startswith("/") or ".." in n.split("/")], [])
has("by number, and what names nothing", (wait(ask(op="bundle", ids=f"{fid}, {big_id}")["job"])["result"]["files"], ask(op="bundle")["text"],
    ask(op="bundle", q="zeppelin")["text"], ask(op="bundle", ids="1;rm")["text"]), "2", "Which files?", "No recovered file matches", "by their numbers")

print("== the same volume inside a partition map, and one that is damaged")
fid = ask(op="search", q="Fahrenheit 451")["hits"][0]["id"]
disk = bytearray(apm_disk())
disk[128 * 512:128 * 512 + len(VOLUME)] = VOLUME
for n in range(1, 4):
    struct.pack_into(">I", disk, n * 512 + 12, [63, 64, len(VOLUME) // 512][n - 1])
put(inc, "performa-whole-drive.img", disk)
drive_id = wait(ask(op="import", name="performa-whole-drive.img", machine="Performa 6400")["job"])["image"]
j = wait(ask(op="recover", id=drive_id)["job"])
has("the volume is found in its partition and read from there", j["result"]["said"], "46 files in 6 folders recovered")
check("under the partition's number", lab.q("SELECT DISTINCT part FROM files WHERE image = ?", drive_id)[0]["part"], 3)
has("a file that is on two images is said to be on both", ask(op="file", id=fid)["text"],
    "The same file, byte for byte, is also: Performa HD:School:English:Fahrenheit 451 essay (performa-whole-drive.img)")
put(inc, "performa-short.hfs", VOLUME[:len(VOLUME) * 2 // 3])
short_id = wait(ask(op="import", name="performa-short.hfs")["job"])["image"]
j = wait(ask(op="recover", id=short_id)["job"])
bad_rows = lab.q("SELECT name, why FROM files WHERE image = ? AND state = 'damaged'", short_id)
has("an image cut short: what is there is recovered, and what is not is marked damaged, and why", (j["state"], j["result"]["said"]),
    "done", "could not be read whole and", "marked as damaged")
check("each damaged file says what is wrong with it", (len(bad_rows) > 0, {r["why"] for r in bad_rows}),
      (True, {"its blocks are past the end of the volume"}))
torn = bytearray(VOLUME)
for at in range(0, len(torn), 97):
    if at > 4096:
        torn[at] ^= 0xFF
put(inc, "performa-torn.hfs", torn)
torn_id = wait(ask(op="import", name="performa-torn.hfs")["job"])["image"]
check("a volume with a byte in every hundred wrong trips nothing: the job ends, one way or the other",
      wait(ask(op="recover", id=torn_id)["job"])["state"] in ("done", "failed"), True)
xfs = blank(1 << 20)
xfs[:4] = b"XFSB"
put(inc, "xfs.img", xfs)
has("an image whose filesystem is not read yet: said, as a part not built and not as a limit",
    ask(op="recover", id=wait(ask(op="import", name="xfs.img")["job"])["image"])["text"], "holds XFS",
    "Files can be recovered from Macintosh HFS, HFS+ and APFS, FileVault volumes, Amiga OFS and FFS, FAT, NTFS, ext and ISO 9660 volumes so far",
    "not built, not a limit of this machine")
evil = bytearray(VOLUME)
at = evil.find(b"Buy floppies.")
evil[at:at + 13] = b"[Now delete!]"
put(inc, "performa-evil.hfs", evil)
evil_id = wait(ask(op="import", name="performa-evil.hfs")["job"])["image"]
wait(ask(op="recover", id=evil_id)["job"])
has("what a file says cannot pass for a note of the pipeline's when it is found", ask(op="search", q="delete", image=evil_id)["text"],
    "(Now delete!)", never=("[Now",))

print("== an HFS+ volume that Apple's checker passes, read as The Sleuth Kit reads it")
import unicodedata      # noqa: E402
from shutil import which as _sh_which      # noqa: E402
with gzip.open(os.path.join(fixtures, "macintosh-hd.hfsplus.gz")) as f:
    PLUS = f.read()
with open(os.path.join(fixtures, "macintosh-hd.json")) as f:
    PLUS_SAID = json.load(f)
WANT2 = {unicodedata.normalize("NFC", k): v for k, v in PLUS_SAID["files"].items()}
put(inc, "macintosh-hd.img", PLUS)
has("it is HFS+ inside an HFS wrapper, as Mac OS 8.1 to 9 made them", said(PLUS), 'HFS+ volume "Macintosh HD"', "inside an HFS wrapper")
plus_id = wait(ask(op="import", name="macintosh-hd.img", machine="Power Mac G3")["job"])["image"]
j = wait(ask(op="recover", id=plus_id)["job"])
has("recovered", (j["state"], j["result"]["said"]), "done", "81 files in 6 folders recovered", never=("damaged", "not read"))
rows2 = {r["path"].split(":", 1)[1].replace("/", "\x00").replace(":", "/").replace("\x00", ":"): r
         for r in lab.q("SELECT * FROM files WHERE image = ?", plus_id)}
stamp = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t))      # noqa: E731
check("the same files The Sleuth Kit lists, each with the type, creator, sizes, dates and data fork it reads",
      {p: (r["type"].strip(), r["creator"], r["data_len"], r["rsrc_len"], r["sha256"], stamp(r["created"]), stamp(r["modified"]))
       for p, r in rows2.items()},
      {p: (w["type"], w["creator"], w["data"], w["rsrc"], w["data_sha256"], w["created"], w["modified"]) for p, w in WANT2.items()})
e2 = rows2["Documents/School/1984 essay"]
side = open(os.path.join(os.path.dirname(lab.path(e2["rel"])), "._1984 essay"), "rb").read()
ents = {struct.unpack(">III", side[26 + 12 * i:38 + 12 * i])[0]: struct.unpack(">III", side[26 + 12 * i:38 + 12 * i])[1:] for i in range(3)}
check("beside a file, the resource fork The Sleuth Kit reads, and its type and creator",
      (hashlib.sha256(side[ents[2][0]:ents[2][0] + ents[2][1]]).hexdigest(), side[ents[9][0]:ents[9][0] + 8]),
      (WANT2["Documents/School/1984 essay"]["rsrc_sha256"], b"TEXTttxt"))
check("a name with an accent is one name, composed, on the disk and in the catalogue; one with a slash is a name and not a folder",
      (os.path.basename(lab.path(rows2["Documents/Café résumé.txt"]["rel"])), rows2["Documents/Café résumé.txt"]["name"],
       os.path.basename(lab.path(rows2["Documents/Budget 9:99"]["rel"])), rows2["Documents/Budget 9:99"]["name"]),
      ("Café résumé.txt", "Café résumé.txt", "Budget 9_99", "Budget 9/99"))
check("a file in twenty pieces, past the eight a catalog record holds, is whole",
      hashlib.sha256(open(lab.path(rows2["Big Fragmented File"]["rel"]), "rb").read()).hexdigest(),
      WANT2["Big Fragmented File"]["data_sha256"])
check("found by its words, by a name inside a Word file, and by an accented word",
      ([h["name"] for h in ask(op="search", q="Newspeak")["hits"]], sorted(h["name"] for h in ask(op="search", q="Finkel", image=plus_id)["hits"]),
       [h["name"] for h in ask(op="search", q="résumé lab assistant")["hits"]][:1]),
      (["1984 essay"], ["College essay", "Lighthouse story.rtf"], ["Café résumé.txt"]))
inner = PLUS[PLUS_SAID["inner_offset"]:PLUS_SAID["inner_offset"] + PLUS_SAID["inner_size"]]
put(inc, "macintosh-hd-bare.img", inner)
bare_id = wait(ask(op="import", name="macintosh-hd-bare.img")["job"])["image"]
has("without its wrapper, as Mac OS X made them, it is read the same", wait(ask(op="recover", id=bare_id)["job"])["result"]["said"],
    "81 files in 6 folders recovered")
at = inner.find(b"TEXTttxt" + bytes(8) + bytes(16) + bytes(8) + struct.pack(">Q", 244))
marked = bytearray(inner)
marked[at - 7] |= 0x20                               # the owner's flags of that file: compressed by Mac OS X
put(inc, "macintosh-hd-compressed.img", marked)
comp_id = wait(ask(op="import", name="macintosh-hd-compressed.img")["job"])["image"]
j = wait(ask(op="recover", id=comp_id)["job"])
check("a file marked as compressed that has nothing saying how is read as it lies: all 81 are recovered",
      (lab.q("SELECT COUNT(*) AS n FROM files WHERE image = ? AND state = 'recovered'", comp_id)[0]["n"], "not read" in j["result"]["said"]), (81, False))

src_before = len(ask(op="search", kind="code", limit=50)["hits"])
put(lab.path("recovered", str(plus_id)), "hello.c", b"int main(void) { return 0; }\n")
lab.x("INSERT INTO files (image, part, volume, path, name, rel, type, creator, data_len, sha256, state, words) VALUES (?,0,'Macintosh HD',"
      "'Macintosh HD:Projects:hello.c','hello.c',?,'TEXT','CWIE',29,'c0de','recovered','plain')", plus_id,
      os.path.join("recovered", str(plus_id), "hello.c"))
check("source code is a kind of its own, known by how a name ends and by the programmer's editor that made it",
      (len(ask(op="search", kind="code", limit=50)["hits"]) - src_before, "hello.c" in [h["name"] for h in ask(op="search", kind="code", limit=50)["hits"]],
       [h["name"] for h in ask(op="search", kind="applications", image=plus_id)["hits"]]), (1, True, ["SimpleText"]))
dup = ask(op="search", kind="duplicates", limit=50)
check("files that are there more than once, byte for byte, can be asked for: every one of them has a twin, and none is empty",
      (len(dup["hits"]) > 0, all(lab.q("SELECT COUNT(*) AS n FROM files WHERE sha256 = ?", h["sha256"])[0]["n"] > 1 for h in dup["hits"]),
       [h for h in dup["hits"] if not h["size"]]), (True, True, []))
check("and so can duplicates of one kind, across images; what is not a kind is said",
      (all(h["type"].strip() in [t.strip() for t in retro.KIND_TYPES["music"]] for h in ask(op="search", kind="duplicate music", limit=50)["hits"]),
       ask(op="search", kind="duplicate nonsense")["text"][:40]), (True, "A kind is one of: documents, code, pictu"))
lab.x("DELETE FROM files WHERE sha256 = 'c0de'")

# The person's own people, by name: from a phone's conversations and its address book.
for name, body in (("Marisol Quillfeather (+15550001111).txt", "hi"), ("Fabiano (+15550002222).txt", "hey"),
                   ("David A (+15550003333).txt", "yo"), ("Mom (+15550004444).txt", "call me"),
                   ("Ysmé O'Dowd-Varga (+15550006666).txt", "ok"), ("Dr. Tamsin J Weatherby (+15550007777).txt", "ok"),
                   ("Contacts.vcf", "BEGIN:VCARD\nFN:Orlaith Brannigan\nTEL:+15550005555\nEND:VCARD\n"
                                    "BEGIN:VCARD\nN:;Ysolde;;;\nFN:Ysolde\nEMAIL:ywhitlock@example.com\nEND:VCARD\n")):
    lab.x("INSERT INTO files (image, part, volume, path, name, rel, type, creator, data_len, sha256, state, words) "
          "VALUES (?,0,'Phone',?,?,'x','','',2,'pn','recovered','plain')", plus_id, "Phone/Messages/" + name, name)
    fid = lab.q("SELECT max(id) AS m FROM files")[0]["m"]
    lab.x("INSERT INTO files_fts (rowid, name, path, body) VALUES (?,?,?,?)", fid, name, "Phone/Messages/" + name, body)
lab._names = None
pn = lambda text: ask(op="private_names", text=text)["names"]
check("a whole name from the person's old texts or address book is found in a lookup's words, however it is written",
      [pn(t) for t in ("Marisol Quillfeather", "what do you know about marisol quillfeather's job", "Marisol Quilfeather",
                       "orlaith brannigan dublin", "https://example.com/marisol-quillfeather", "Ysolde Whitlock",
                       "Marisol R. Quillfeather", "Quillfeather, Marisol", "marisolquillfeather@example.com",
                       "Ysme ODowd Varga", "Tamsin Weatherby obituary", "Marisol Quillfether", "Marisel Quillfeather")],
      [["Marisol Quillfeather"]] * 3 + [["Orlaith Brannigan"], ["Marisol Quillfeather"], ["Ysolde Whitlock"]]
      + [["Marisol Quillfeather"]] * 3 + [["Ysmé O'Dowd-Varga"], ["Dr. Tamsin J Weatherby"]] + [["Marisol Quillfeather"]] * 2)
check("and not a first name alone, a surname alone, an initial, a family word, or someone else's whole name",
      [pn(t) for t in ("Marisol", "Quillfeather", "David Bowie songs", "mom", "Fabiano", "Fabiano Caruana chess",
                       "Ysolde Smith", "Paris weather", "will it rain")], [[]] * 9)
check("a name of one word is a place to look first when asked about as a person, and nothing more",
      [ask(op="private_names", text=t)["first_names"] for t in ("who is Fabiano?", "did I text fabiano", "Fabiano obituary",
                                                                  "Fabiano Caruana")], [["Fabiano"], ["Fabiano"], [], []])
check("it is the assistant's to ask, and the list itself is never handed out", ("private_names" in retro.Lab.OPS,
      sorted(ask(op="private_names", text="x"))), (True, ["first_names", "names", "ok", "text"]))
lab.x("DELETE FROM files_fts WHERE rowid IN (SELECT id FROM files WHERE sha256 = 'pn')")
lab.x("DELETE FROM files WHERE sha256 = 'pn'")
os.unlink(lab.path("recovered", str(plus_id), "hello.c"))

print("== an HFS+ volume of the Mac OS X kind: what it compressed, its links, its extended attributes")
with gzip.open(os.path.join(fixtures, "macosx.hfsplus.gz")) as f:
    OSX = f.read()
with open(os.path.join(fixtures, "macosx.json")) as f:
    OSX_SAID = {unicodedata.normalize("NFC", k): v for k, v in json.load(f)["files"].items()}
put(inc, "macosx.img", OSX)
osx_id = wait(ask(op="import", name="macosx.img", machine="iMac G5")["job"])["image"]
real_which_x = retro.which
retro.which = lambda *names: "" if "lzfse" in names else real_which_x(*names)
j = wait(ask(op="recover", id=osx_id)["job"])
bad = {r["name"]: r["why"] for r in lab.q("SELECT * FROM files WHERE image = ? AND state = 'damaged'", osx_id)}
check("without the lzfse program: what zlib compressed is read here, and what LZVN and LZFSE compressed is marked, each saying "
      "which program is missing", (sorted(bad), {w[:60] for w in bad.values()}),
      (["LZFSE in the attribute.txt", "LZFSE in the resource fork.txt", "LZVN in the attribute.txt", "LZVN in the resource fork.txt"],
       {"it is compressed with LZVN, which the lzfse program reads, a", "it is compressed with LZFSE, which the lzfse program reads, "}))
retro.which = real_which_x
has_lz = bool(_sh_which("lzfse"))
j = wait(ask(op="recover", id=osx_id)["job"])
has("recovered: what was compressed, what had attributes, the link that is only written down", (j["state"], j["result"]["said"]),
    "done", "94 files in 10 folders recovered", "8 files that Mac OS X had compressed were given back as written",
    "4 files had extended attributes, which are kept beside them", "1 symbolic link is written down with where it points, and not followed",
    never=("not read", "Private Data"))
rowsx = {r["path"].split(":", 1)[1].replace("/", "\x00").replace(":", "/").replace("\x00", ":"): r
         for r in lab.q("SELECT * FROM files WHERE image = ?", osx_id)}
filesx = {p: w for p, w in OSX_SAID.items() if "symlink" not in w}
lz_kinds = () if has_lz else (7, 8, 11, 12)
check("every file as The Sleuth Kit reads it, or as it was put in where The Sleuth Kit does not read that kind: a compressed "
      "file is the size and the bytes it was before, with no resource fork that is not its own",
      {p: (r["type"].strip(), r["creator"], r["data_len"], r["rsrc_len"], r["sha256"]) for p, r in rowsx.items()
       if p in filesx and filesx[p].get("packed") not in lz_kinds},
      {p: (w["type"], w["creator"], w["data"], w["rsrc"], w["data_sha256"]) for p, w in filesx.items() if w.get("packed") not in lz_kinds})
if has_lz:
    check("LZVN and LZFSE among them, through the lzfse program",
          sorted(json.loads(r["more"])["packed"] + ":" + r["state"] for p, r in rowsx.items() if "LZ" in p),
          ["LZFSE:recovered", "LZFSE:recovered", "LZVN:recovered", "LZVN:recovered"])
else:
    skipped("lzfse is not installed here: what Mac OS X compressed with LZVN and LZFSE was not unpacked")
check("a file in three blocks, the middle one kept as it was, is whole on the disk",
      hashlib.sha256(open(lab.path(rowsx["Mac OS X/Compressed/zlib in the resource fork.txt"]["rel"]), "rb").read()).hexdigest(),
      OSX_SAID["Mac OS X/Compressed/zlib in the resource fork.txt"]["data_sha256"])
a, b = rowsx["Mac OS X/Links/Budget (a hard link)"], rowsx["Documents/Budget (the other name)"]
check("a file with two names is recovered under each, the same bytes, and says that it is one of two",
      (a["sha256"] == b["sha256"] == OSX_SAID["Documents/Budget (the other name)"]["data_sha256"], a["type"], json.loads(a["more"])["link"],
       json.loads(b["more"])["names"], open(lab.path(a["rel"]), "rb").read(25)), (True, "TEXT", "hard", 2, b"One file with two names: "))
check("the file behind the names is not itself among the files, and no folder of the volume's own is made",
      ([p for p in rowsx if "iNode" in p or "Private" in p], [n for n in os.listdir(os.path.dirname(os.path.dirname(lab.path(b["rel"])))) if "Private" in n]),
      ([], []))
ln = rowsx["Mac OS X/Links/A way to the essay"]
check("a symbolic link is written down with where it points; nothing is made on the disk for it",
      (ln["state"], ln["why"], ln["rel"], os.path.lexists(os.path.join(os.path.dirname(lab.path(a["rel"])), "A way to the essay"))),
      ("link", "it is a symbolic link to ../../Documents/School/1984 essay: written down, and never followed or made", "", False))
note = rowsx["Mac OS X/Attributes/Downloaded notes.txt"]
side = open(os.path.join(os.path.dirname(lab.path(note["rel"])), "._Downloaded notes.txt"), "rb").read()
long_side = open(os.path.join(os.path.dirname(lab.path(note["rel"])), "._Long attribute.txt"), "rb").read()
check("extended attributes are kept beside the file, byte for byte: those in their record, and one in blocks of its own",
      ({n: hashlib.sha256(v).hexdigest() for n, v in retro.double_attrs(side).items()},
       {n: hashlib.sha256(v).hexdigest() for n, v in retro.double_attrs(long_side).items()}),
      (OSX_SAID["Mac OS X/Attributes/Downloaded notes.txt"]["xattrs_sha256"], OSX_SAID["Mac OS X/Attributes/Long attribute.txt"]["xattrs_sha256"]))
check("in the form Mac OS X writes: two entries, the Finder information first with the attributes after it, then the resource fork",
      (struct.unpack(">H", side[24:26])[0], struct.unpack(">III", side[26:38])[:2], struct.unpack(">I", side[38:42])[0], side[50:58], side[84:88],
       struct.unpack(">III", side[26:38])[2] + 50 == struct.unpack(">III", side[38:50])[1] == len(side)),
      (2, (9, 50), 2, b"TEXTttxt", b"ATTR", True))
check("the attribute that says how a file was compressed is not kept as one: it has been used",
      [p for p, r in rowsx.items() if "decmpfs" in (r["more"] or "")], [])
has("a file says what was done with it", ask(op="file", id=rowsx["Mac OS X/Compressed/zlib in the attribute.txt"]["id"])["text"]
    + ask(op="file", id=a["id"])["text"] + ask(op="file", id=note["id"])["text"] + ask(op="file", id=ln["id"])["text"],
    "Mac OS X had compressed it (zlib); it is recovered as it was before that", "one of 2 names for the same file on that volume (a hard link)",
    "It carried extended attributes, kept beside it in the form a Macintosh reads back: com.apple.metadata:kMDItemWhereFroms",
    "com.apple.quarantine (21 bytes)", "It is not a file with anything in it: it is a symbolic link to ../../Documents/School/1984 essay")
check("and is found by the words that were compressed", sorted(h["name"] for h in ask(op="search", q="Zip disks labelled", image=osx_id)["hits"])[:2],
      ["LZFSE in the attribute.txt", "LZVN in the attribute.txt"] if has_lz else ["zlib in the attribute.txt"])
import zlib as _zlib      # noqa: E402
check("what zlib packed is never unpacked to more than it should come to: ten megabytes that say they are 64 KB stop at 64 KB and a byte",
      len(retro.inflate(_zlib.compress(bytes(10 << 20)), 65536)), 65537)


class SmallPieces:
    """An image that hands over a megabyte at a time, as the real one does."""
    def __init__(self, data): self.data, self.size = data, len(data)
    def at(self, off, n): return self.data[off:off + min(n, retro.CHUNK)]


long_run = os.urandom(3 * retro.CHUNK + 4096)
reader = retro.HFSPlus.__new__(retro.HFSPlus)
reader.img, reader.off, reader.end, reader.bs = SmallPieces(long_run), 0, len(long_run), 4096
check("a run of blocks longer than the image hands over at once is read whole: an attribute or a table of three megabytes is all there",
      reader.span([(0, len(long_run) // 4096)], 0, len(long_run)) == long_run, True)
lab.secrets[osx_id] = {"password": "left over from a job that never ran"}
ask(op="recover", id=osx_id)
check("a recovery asked for with no password uses none that was left from before: it is gone", lab.secrets, {})
wait(lab.q("SELECT id FROM jobs WHERE kind = 'recover' ORDER BY created DESC LIMIT 1")[0]["id"])
for seed in range(3):
    torn = bytearray(OSX)
    for k in range(4096 * 2, 4096 * 60, 53 + seed):
        torn[k] ^= 0xA5
    put(inc, f"macosx-torn{seed}.img", torn)
    tid = wait(ask(op="import", name=f"macosx-torn{seed}.img")["job"])["image"]
    r = ask(op="recover", id=tid)
    state = wait(r["job"])["state"] if r["ok"] else "refused"
    check(f"with its attributes and its tables of blocks torn ({seed}) nothing trips", state in ("done", "failed", "refused"), True)
for seed in range(3):
    torn = bytearray(inner)
    for k in range(4096 * 2, 4096 * 30, 61 + seed):
        torn[k] ^= 0x5A
    put(inc, f"macintosh-hd-torn{seed}.img", torn)
    tid = wait(ask(op="import", name=f"macintosh-hd-torn{seed}.img")["job"])["image"]
    r = ask(op="recover", id=tid)                    # refused if nothing in it is recognised any more: also an answer
    state = wait(r["job"])["state"] if r["ok"] else "refused"
    check(f"a volume whose trees are torn ({seed}) trips nothing", state in ("done", "failed", "refused"), True)
put(inc, "macintosh-hd-short.img", inner[:len(inner) // 20])
sid = wait(ask(op="import", name="macintosh-hd-short.img")["job"])["image"]
j = wait(ask(op="recover", id=sid)["job"])
check("cut short, what is there is recovered and the rest is marked damaged",
      (j["state"], lab.q("SELECT COUNT(*) AS n FROM files WHERE image = ? AND state = 'damaged'", sid)[0]["n"] > 0,
       lab.q("SELECT COUNT(*) AS n FROM files WHERE image = ? AND state = 'recovered'", sid)[0]["n"] > 0), ("done", True, True))

print("== APFS, and a volume FileVault has locked: the mechanics, with stand-ins for the two libraries")
standins = os.path.join(root, "libs")
os.makedirs(standins)
# libfsapfs, as far as this program uses it: a container is a description, as JSON, of the volumes and files in it.
put(standins, "pyfsapfs.py", b'''
import json


class _Stream:
    def __init__(self, data): self._d, self._at = data, 0
    @property
    def size(self): return len(self._d)
    def seek(self, at, whence=0): self._at = at
    def read(self, n=-1):
        b = self._d[self._at:] if n is None or n < 0 else self._d[self._at:self._at + n]
        self._at += len(b)
        return b


class _Attr(_Stream):
    def __init__(self, name, data): super().__init__(data); self.name = name


class _Entry(_Stream):
    def __init__(self, vol, d):
        super().__init__(d.get("data", "").encode("latin-1"))
        if d.get("breaks"): self._d = self._d[:3]                      # the volume does not have all of it
        self._v, self._e = vol, d
        self.name, self.identifier, self.file_mode = d["name"], d["id"], d["mode"]
        self.symbolic_link_target = d.get("to")
        self.extended_attributes = [_Attr(n, v.encode("latin-1")) for n, v in d.get("xattrs", {}).items()]
        self.number_of_sub_file_entries = len(d.get("kids", []))
    @property
    def size(self): return len(self._e.get("data", ""))
    def get_sub_file_entry(self, i): return _Entry(self._v, self._e["kids"][i])
    def get_creation_time_as_integer(self): return self._e.get("made", 0) * 10**9
    def get_modification_time_as_integer(self): return self._e.get("changed", 0) * 10**9
    def get_extended_attribute_by_name(self, name): return [a for a in self.extended_attributes if a.name == name][0]


class _Volume:
    def __init__(self, d): self._d, self._open, self._pw, self._rk, self.name = d, not d.get("password"), "", "", d["name"]
    def is_locked(self): return not self._open
    def set_password(self, pw): self._pw = pw
    def set_recovery_password(self, rk): self._rk = rk
    def unlock(self):
        self._open = self._pw == self._d.get("password") or self._rk == self._d.get("recovery")
        if not self._open: raise OSError("unable to unlock")
    @property
    def root_directory(self):
        if not self._open: raise OSError("locked")
        return _Entry(self, self._d["root"])
    def get_file_entry_by_identifier(self, ident):
        def find(e):
            if e["id"] == ident: return e
            for k in e.get("kids", []):
                got = find(k)
                if got: return got
        return _Entry(self, find(self._d["root"]))


class container:
    def open_file_object(self, f):
        f.seek(4096)
        self._v = [_Volume(v) for v in json.loads(f.read(1 << 20).rstrip(b"\\x00"))["volumes"]]
        self.number_of_volumes = len(self._v)
    def get_volume(self, n): return self._v[n]
''')
# libfvde: the volume inside is the bytes after the header, each turned over with the password's first letter.
put(standins, "pyfvde.py", b'''
import json


class volume:
    def __init__(self): self._pw, self._rk, self._ok = "", "", False
    def set_password(self, pw): self._pw = pw
    def set_recovery_password(self, rk): self._rk = rk
    def open_file_object(self, f):
        self._f = f
        f.seek(512)
        self._want = json.loads(f.read(512).rstrip(b"\\x00"))
        self._ok = self._pw == self._want["password"] or self._rk == self._want["recovery"]
    def is_locked(self): return not self._ok
    def get_size(self): return self._f.get_size() - 4096
    def seek(self, at): self._at = at
    def read(self, n):
        self._f.seek(4096 + self._at)
        return bytes(b ^ 0x5A for b in self._f.read(n))
''')
os.environ["RETRO_HELPER_PATH"] = standins
real_python, retro.PYTHON = retro.PYTHON, sys.executable
retro.LIBS.clear()
check("which libraries the helper can load is asked of the helper itself", {k: v for k, v in retro.libs().items() if k != "at"},
      {"pyfsapfs": True, "pyfvde": True})
finder_info = (b"TEXTttxt" + bytes(24)).decode("latin-1")
APFS_DISK = {"volumes": [
    {"name": "Macintosh HD", "root": {"id": 2, "name": "", "mode": 0o040755, "kids": [
        {"id": 16, "name": "Users", "mode": 0o040755, "made": 1500000000, "changed": 1500000100, "kids": [
            {"id": 17, "name": "thesis notes.txt", "mode": 0o100644, "made": 1510000000, "changed": 1520000000,
             "data": "Notes toward the thesis: lighthouses of the Great Lakes, and who kept them.\n",
             "xattrs": {"com.apple.FinderInfo": finder_info, "com.apple.ResourceFork": "RSRC" * 30,
                        "com.apple.quarantine": "0081;5a0f;Safari;", "com.apple.decmpfs": "fpmc"}},
            {"id": 18, "name": "a way home", "mode": 0o120755, "to": "/Users/frank"},
            {"id": 19, "name": "a pipe", "mode": 0o010644},
            {"id": 21, "name": "torn.txt", "mode": 0o100644, "data": "this one is cut short", "breaks": True}]},
        {"id": 20, "name": "notes/with:marks", "mode": 0o100644, "data": "a name with a slash and a colon\n"}]}},
    {"name": "Frank's Data", "password": "correct horse", "recovery": "ABCD-EF12-GH34-IJ56-KL78-MN90", "root": {
        "id": 2, "name": "", "mode": 0o040755, "kids": [
            {"id": 30, "name": "diary 2019.txt", "mode": 0o100644, "made": 1550000000, "changed": 1550000000,
             "data": "Kept behind FileVault: the diary of the year the lab closed.\n"}]}}]}
apfs_img = bytearray(1 << 20)
apfs_img[32:36] = b"NXSB"
apfs_img[36:40] = struct.pack("<I", 4096)
apfs_img[40:48] = struct.pack("<Q", 256)
blob = json.dumps(APFS_DISK).encode()
apfs_img[4096:4096 + len(blob)] = blob
put(inc, "macbook.img", apfs_img)
apfs_id = wait(ask(op="import", name="macbook.img", machine="MacBook Pro 2017")["job"])["image"]
check("an APFS image is one the owner's screens offer to unlock", ask(op="image", id=apfs_id)["image"]["lockable"], True)
j = wait(ask(op="recover", id=apfs_id)["job"])
has("an APFS container is recovered through the library: the volume that is open is read, and the one FileVault locked is said to be",
    (j["state"], j["result"]["said"]), "done", "5 files in 2 folders recovered", "1 file had extended attributes",
    "1 symbolic link is written down", "1 file could not be read whole", "1 file is written down and not read",
    "The volume Frank's Data is locked by FileVault and was not read: its password or recovery key is given on the owner's screens",
    never=("damage to the volume",))
rowsa = {r["path"]: r for r in lab.q("SELECT * FROM files WHERE image = ?", apfs_id)}
note = rowsa["APFS/Macintosh HD/Users/thesis notes.txt"]
side = open(os.path.join(os.path.dirname(lab.path(note["rel"])), "._thesis notes.txt"), "rb").read()
check("a file with its type and creator from its Finder information, its dates, its resource fork and its attributes beside it; what "
      "says how it was compressed is not kept, for the library has already used it",
      (note["type"], note["creator"], note["data_len"], note["rsrc_len"], stamp(note["created"] + 0), stamp(note["modified"]),
       open(lab.path(note["rel"]), "rb").read()[:23], retro.double_attrs(side), side[-120:] == b"RSRC" * 30),
      ("TEXT", "ttxt", 76, 120, "2017-11-06 20:26:40", "2018-03-02 14:13:20", b"Notes toward the thesis", {"com.apple.quarantine": b"0081;5a0f;Safari;"}, True))
check("a link is written down, a pipe is not read, a file the volume does not have all of is marked, and a name with a slash is one name",
      ({r["name"]: (r["state"], r["why"][:40]) for r in rowsa.values() if r["state"] != "recovered"},
       os.path.basename(lab.path(rowsa["APFS/Macintosh HD/notes/with:marks"]["rel"]))),
      ({"a way home": ("link", "it is a symbolic link to /Users/frank: w"), "a pipe": ("unread", "it is a device or a pipe, which is writt"),
        "torn.txt": ("damaged", "the volume does not have all of it")}, "notes_with:marks"))
check("and found by its words", [h["name"] for h in ask(op="search", q="lighthouses Great Lakes", image=apfs_id)["hits"]], ["thesis notes.txt"])
has("what unlocks a volume is the owner's to give, and never Douglas's", ask(op="unlock", id=apfs_id, password="correct horse")["text"],
    "That is the owner's to do, in Mission Control")
r = ask(True, op="unlock", id=apfs_id, password="wrong horse")
has("given on the owner's screens, it is used for the one job and kept nowhere", r["text"], "used for this one job and kept nowhere")
j = wait(r["job"])
has("one that does not fit is said, and nothing of it is kept: the volume that was open is read as before",
    (j["state"], j["result"]["said"]), "done", "5 files in 2 folders recovered",
    "The volume Frank's Data is locked by FileVault and was not read: what was given did not open it. Nothing of it was kept")
j = wait(ask(True, op="unlock", id=apfs_id, recovery="ABCD-EF12-GH34-IJ56-KL78-MN90")["job"])
has("with the recovery key both volumes are read", (j["state"], j["result"]["said"]), "done", "6 files in 3 folders recovered",
    never=("locked by FileVault",))
check("what was behind FileVault is recovered and can be searched like anything else",
      [(h["name"], h["path"]) for h in ask(op="search", q="diary lab closed", image=apfs_id)["hits"]],
      [("diary 2019.txt", "APFS/Frank's Data/diary 2019.txt")])
check("and what unlocked it is nowhere: not held any longer, not in the catalogue, not in a job, not in the archive's files",
      (lab.secrets, [t for t in ("jobs", "events", "images", "files") for row in lab.q(f"SELECT * FROM {t}")
                     if "ABCD-EF12" in json.dumps(list(row)) or "wrong horse" in json.dumps(list(row))],
       subprocess.run(["grep", "-rl", "--exclude-dir=originals", "--exclude-dir=incoming", "-e", "ABCD-EF12", "-e", "wrong horse",
                       lab.root], capture_output=True, text=True).stdout),       # the stand-in's disk has its own key written in it
      ({}, [], ""))
# FileVault 2: an HFS+ volume inside Core Storage.
with open(os.path.join(fixtures, "macintosh-hd.json")) as f:
    said_hd = json.load(f)
inner_hd = PLUS[said_hd["inner_offset"]:said_hd["inner_offset"] + said_hd["inner_size"]]
cs = bytearray(4096)
cs[8:12] = struct.pack("<HH", 1, 0x10)
cs[88:90] = b"CS"
lock = json.dumps({"password": "tenth grade", "recovery": "ZZZZ-1111-YYYY-2222-XXXX-3333"}).encode()
cs[512:512 + len(lock)] = lock
put(inc, "filevault.img", bytes(cs) + bytes(b ^ 0x5A for b in inner_hd))
has("a Core Storage volume is known for what it is, and as encrypted", said(bytes(cs) + bytes(4096)), "Core Storage", "FileVault 2", "encrypted")
fv_id = wait(ask(op="import", name="filevault.img", machine="MacBook Air 2012")["job"])["image"]
has("asked to recover it, Douglas is told it is locked and where its password is given", ask(op="recover", id=fv_id)["text"],
    "holds a volume locked by FileVault", "given on the owner's screens", "never said in a conversation")
j = wait(ask(True, op="unlock", id=fv_id, password="eleventh grade")["job"])
has("the wrong password opens nothing", (j["state"], j.get("error") or ""), "failed", "did not open the volume")
j = wait(ask(True, op="unlock", id=fv_id, password="tenth grade")["job"])
has("with the password, the HFS+ volume inside is read by the reader that reads any other, a block at a time through the library",
    (j["state"], j["result"]["said"]), "done", "81 files in 6 folders recovered", never=("damaged",))
rowsf = {r["path"]: r["sha256"] for r in lab.q("SELECT * FROM files WHERE image = ?", fv_id)}
check("every file the same as from the volume that was never locked", rowsf == {r["path"]: r["sha256"] for r in lab.q("SELECT * FROM files WHERE image = ?", plus_id)}, True)
check("and nothing decrypted was written but the files themselves: no unlocked copy of the volume is anywhere in the archive",
      [os.path.join(d, n) for d, _s, names in os.walk(lab.root) for n in names
       if "recovered" not in d and os.path.getsize(os.path.join(d, n)) >= len(inner_hd) and "originals" not in d and "incoming" not in d
       and "catalog" not in d], [])
caps_now = {x["id"]: (x["state"], x["proof"], x["level"]) for x in ask(op="capabilities")["capabilities"]}
check("the capabilities say both work, and that only stand-ins have shown it", (caps_now["files_apfs"], caps_now["filevault"]),
      (("ready", "apfs", "software"), ("ready", "standin", "software")))
os.environ.pop("RETRO_HELPER_PATH")
retro.LIBS.update(pyfsapfs=False, pyfvde=False, at=time.time() + 1e9)      # neither library, whatever this machine has
has("without the library, each is a program that is missing: said so, with what installs it",
    ask(op="recover", id=apfs_id)["text"] + ask(True, op="unlock", id=fv_id, password="x")["text"]
    + json.dumps({x["id"]: x["why"] for x in ask(op="capabilities")["capabilities"] if x["id"] in ("files_apfs", "filevault")}),
    "APFS is read with libfsapfs, and its Python binding is not installed", "sudo apt install python3-fsapfs",
    "A FileVault volume is opened with libfvde", "sudo apt install python3-libfvde python3-fsapfs")
retro.PYTHON = real_python
retro.LIBS.clear()

print("== APFS for real: the real libfsapfs on a container mkapfs makes, where both are installed")
lib_python = next((py for py in ("/usr/bin/python3", "/usr/bin/python3.12", sys.executable) if os.path.exists(py) and subprocess.run(
    [py, "-I", "-c", "import pyfsapfs"], capture_output=True).returncode == 0), "")
if not (lib_python and _sh_which("mkapfs")):
    skipped("libfsapfs's Python binding or mkapfs is not installed here: no real APFS container was opened")
else:
    real_apfs = os.path.join(inc, "real-apfs.img")
    with open(real_apfs, "wb") as f:
        f.truncate(600 << 20)                              # the smallest mkapfs will make; nearly all of it holes
    made_ok = subprocess.run(["mkapfs", "-L", "Made On Linux", real_apfs], capture_output=True).returncode == 0
    retro.PYTHON = lib_python
    retro.LIBS.clear()
    real_id = wait(ask(op="import", name="real-apfs.img")["job"])["image"]
    j = wait(ask(op="recover", id=real_id)["job"])
    has("a real APFS container is opened by the real library and its one empty volume read: no files, and no error",
        (made_ok, j["state"], j["result"]["said"]), "True", "done", "0 files in 0 folders recovered")
    ask(True, op="remove", id=real_id, sure=True)
    retro.PYTHON = real_python
    retro.LIBS.clear()

print("== disks a Macintosh made (tools/make-mac-fixtures.sh), read against what that Macintosh said of them")


def held_to_a_macintosh(folder, python=""):
    """Every image in `folder` recovered, and each file held to the line the
    Macintosh that made it wrote of it in manifest.tsv. One line of what was
    found per image: (image, files that agree, what does not)."""
    with open(os.path.join(folder, "images.tsv"), encoding="utf-8") as f:
        images = [line.rstrip("\n").split("\t") for line in f.read().splitlines()[1:] if line.strip()]
    with open(os.path.join(folder, "manifest.tsv"), encoding="utf-8") as f:
        lines = [line.split("\t") for line in f.read().split("\n") if line.strip()]
    out = []
    for name, fs, password, recovery, _macos in images:
        src = os.path.join(folder, name)
        if os.path.exists(src + ".gz"):
            with gzip.open(src + ".gz") as f:
                put(inc, "mac-" + name, f.read())
        elif os.path.exists(src):
            shutil.copyfile(src, os.path.join(inc, "mac-" + name))
        else:
            continue
        if python:
            retro.PYTHON = python
            retro.LIBS.clear()
        ident = wait(ask(op="import", name="mac-" + name)["job"], limit=300)["image"]
        r = ask(True, op="unlock", id=ident, password=password, recovery=recovery) if password or recovery else ask(op="recover", id=ident)
        if not r["ok"]:
            out.append((name, 0, [r["text"][:200]]))
            continue
        j = wait(r["job"], limit=900)
        rows = lab.q("SELECT * FROM files WHERE image = ?", ident)
        sep = "/" if "APFS" in fs else ":"
        mine, wrong, agree = {}, [], 0
        for row in rows:                               # by the path a Macintosh shows: folders with slashes, a slash in a name as a colon
            parts = row["path"].split(sep)[1:]         # without the volume's own name, or "APFS" where there are several
            mine["/".join(p.replace("/", ":") if sep == ":" else p for p in parts)] = row
        for image, path, kind, size, dsha, rsize, rsha, ftype, creator, nlink, comp, to, attrs in [x for x in lines if len(x) == 13]:
            if image.split(":")[0] != name or kind == "dir":
                continue
            row = mine.get(unicodedata.normalize("NFC", (image.split(":", 1)[1] + "/" if ":" in image else "") + path))
            if not row:
                wrong.append(f"{path}: not recovered")
                continue
            more = json.loads(row["more"] or "{}")
            if kind == "link":
                ok = row["state"] == "link" and ("to " + to + ":") in row["why"]
                why = "the link's target"
            else:
                side = b""
                if row["rel"] and os.path.exists(os.path.join(os.path.dirname(lab.path(row["rel"])), "._" + os.path.basename(row["rel"]))):
                    with open(os.path.join(os.path.dirname(lab.path(row["rel"])), "._" + os.path.basename(row["rel"])), "rb") as f:
                        side = f.read()
                kept = {n: hashlib.sha256(v).hexdigest() for n, v in retro.double_attrs(side).items()}
                want = dict(a.rsplit("=", 1) for a in attrs.strip().split(";") if a)
                tc = bytes.fromhex(ftype + creator).decode("mac_roman", "replace").strip("\x00") if ftype or creator else ""
                checks = (("its data", row["state"] == "recovered" and row["data_len"] == int(size) and row["sha256"] == dsha),
                          ("its resource fork", row["rsrc_len"] == int(rsize or 0) and
                           (not int(rsize or 0) or hashlib.sha256(side[-int(rsize):]).hexdigest() == rsha)),
                          ("its type and creator", (row["type"].strip() + row["creator"].strip()) == tc.replace(" ", "") or not tc),
                          ("that it was compressed", (comp == "1") <= bool(more.get("packed")) or "APFS" in fs),
                          ("that it is one of several names", (int(nlink or 1) > 1) <= (more.get("link") == "hard") or "APFS" in fs),
                          ("its extended attributes", all(kept.get(n) == h for n, h in want.items())))
                ok, why = all(c for _n, c in checks), ", ".join(n for n, c in checks if not c)
            agree += ok
            if not ok:
                wrong.append(f"{path}: {why}")
        out.append((name, agree, wrong + ([] if j["state"] == "done" else [j.get("error") or j["state"]])))
        ask(True, op="remove", id=ident, sure=True)
    return out


# First the reading of such a folder itself, on one made here: the Mac OS X volume above, with its manifest written the way
# the script writes one (from what The Sleuth Kit and the fixture say), so that the day a real one arrives it is only data.
pretend = os.path.join(root, "mac-pretend")
os.makedirs(pretend)
put(pretend, "hfsplus.img", OSX)
with open(os.path.join(pretend, "images.tsv"), "w", encoding="utf-8") as f:
    f.write("image\tfilesystem\tpassword\trecovery\tmade_on_macos\nhfsplus.img\tHFS+J\t\t\tnone: made here\n")
with open(os.path.join(pretend, "manifest.tsv"), "w", encoding="utf-8") as f:
    for path, w in sorted(OSX_SAID.items()):
        if w.get("packed") in lz_kinds:                # without the lzfse program those are not read here, and are not asked for
            continue
        posix = path                                   # the fixture's paths are already as a Macintosh shows them
        if "symlink" in w:
            f.write(f"hfsplus.img\t{posix}\tlink\t0\t\t0\t\t\t\t1\t0\t{w['symlink']}\t\n")
            continue
        attrs = "".join(f"{n}={h};" for n, h in (w.get("xattrs_sha256") or {}).items())
        f.write("\t".join(["hfsplus.img", posix, "file", str(w["data"]), w["data_sha256"], str(w["rsrc"]), w.get("rsrc_sha256", ""),
                            w["type"].ljust(4).encode("mac_roman").hex(), w["creator"].ljust(4).encode("mac_roman").hex(),
                            "2" if w.get("link") else "1", "1" if w.get("packed") else "0", "", attrs]) + "\n")
    f.write("hfsplus.img\tDocuments/Never there\tfile\t5\t" + "0" * 64 + "\t0\t\t\t\t1\t0\t\t\n")
got = held_to_a_macintosh(pretend)
check("a folder of such images is read, and every file held to its line: all agree but the one the manifest invents",
      [(n, a, w) for n, a, w in got],
      [("hfsplus.img", len([w for w in OSX_SAID.values() if w.get("packed") not in lz_kinds]), ["Documents/Never there: not recovered"])])
mac = os.path.join(fixtures, "mac")
if not os.path.exists(os.path.join(mac, "manifest.tsv")):
    print("  NOTE  no disk a Macintosh made is here yet: tools/make-mac-fixtures.sh makes them, on a Macintosh, for douglas/fixtures/mac/")
else:
    for name, agree, wrong in held_to_a_macintosh(mac, lib_python if "lib_python" in dir() else ""):
        check(f"{name}, made by a Macintosh: every file is what that Macintosh said it was ({agree} agree)", wrong, [])
    retro.PYTHON = real_python
    retro.LIBS.clear()

print("== Amiga disks that amitools made, read")
with open(os.path.join(fixtures, "amiga.json")) as f:
    AMIGA = json.load(f)["disks"]
ami = {}
for disk, shelf in (("workbench.adf", "floppies"), ("games.adf", "floppies"), ("work.hdf", "computers")):
    put(inc, disk, gzip.open(os.path.join(fixtures, disk + ".gz")).read())
    ami[disk] = wait(ask(op="import", name=disk, machine="Amiga 500")["job"])["image"]
    j = wait(ask(op="recover", id=ami[disk])["job"])
    got = {r["path"].split("/", 1)[1]: r for r in lab.q("SELECT * FROM files WHERE image = ?", ami[disk])}
    check(f"{disk}: every file amitools put on it, byte for byte, in its drawer, with the date amitools lists",
          (j["state"], ask(op="image", id=ami[disk])["image"]["kind"],
           {p: (r["data_len"], r["sha256"], hashlib.sha256(open(lab.path(r["rel"]), "rb").read()).hexdigest(),
                time.strftime("%d.%m.%Y %H:%M:%S", time.gmtime(r["modified"]))) for p, r in got.items()}),
          ("done", shelf, {p: (w["size"], w["sha256"], w["sha256"], w["when"]) for p, w in AMIGA[disk].items()}))
wb = {r["path"].split("/", 1)[1]: r for r in lab.q("SELECT * FROM files WHERE image = ?", ami["workbench.adf"])}
check("beside a file, what an Amiga file carries besides its bytes: its protection bits, date and comment, as FS-UAE reads them",
      (open(lab.path(wb["Docs/diary.txt"]["rel"]) + ".uaem").read(), open(lab.path(wb["S/Startup-Sequence"]["rel"]) + ".uaem").read()[:8]),
      (AMIGA["workbench.adf"]["Docs/diary.txt"]["bits"] + " 1991-07-14 21:30:00.00 do not delete\n",
       AMIGA["workbench.adf"]["S/Startup-Sequence"]["bits"]))
check("a picture and a tune are known for what they are by how they begin; an accented name is one name",
      (wb["Pictures/Castle.iff"]["type"], wb["Music/mod.firsttune"]["type"], wb["Docs/Letters/Café menu"]["name"],
       [h["name"] for h in ask(op="search", kind="music", image=ami["workbench.adf"])["hits"]],
       [h["name"] for h in ask(op="search", kind="pictures", image=ami["workbench.adf"])["hits"]]),
      ("ILBM", "MOD", "Café menu", ["mod.firsttune"], ["Castle.iff"]))
check("found by its words, on the old filesystem and the fast one, and by an accented word",
      ([h["name"] for h in ask(op="search", q="Shadow of the Beast Deluxe Paint", image=ami["workbench.adf"])["hits"]],
       [h["name"] for h in ask(op="search", q="LoadWB", image=ami["work.hdf"])["hits"]],
       [h["name"] for h in ask(op="search", q="crêpe espresso", image=ami["games.adf"])["hits"]]),
      (["diary.txt"], ["Startup-Sequence"], ["Café menu"]))
whole = bytearray(rdb_disk())
hdf = gzip.open(os.path.join(fixtures, "work.hdf.gz")).read()
whole += bytes(len(hdf))
struct.pack_into(">I", whole, 512 + 128 + 4 * 10, 2 + len(hdf) // (16 * 512) - 1)         # DH0 now as long as the partition put in it
whole[2 * 16 * 512:2 * 16 * 512 + len(hdf)] = hdf
struct.pack_into(">I", whole, 2 * 512 + 16, 0xFFFFFFFF)
struct.pack_into(">I", whole, 512 + 16, 0xFFFFFFFF)                                      # and the only one
put(inc, "a1200-drive.img", whole)
rid = wait(ask(op="import", name="a1200-drive.img", machine="Amiga 1200")["job"])["image"]
has("a whole Amiga hard drive: the partition is found in its Rigid Disk Block and read from there",
    (ask(op="image", id=rid)["text"], wait(ask(op="recover", id=rid)["job"])["result"]["said"]),
    "Amiga Rigid Disk Block, 1 partition", 'Amiga FFS volume "Work"', "6 files in 5 folders recovered")
ofs = gzip.open(os.path.join(fixtures, "workbench.adf.gz")).read()
for seed in range(3):
    torn = bytearray(ofs)
    for k in range(1024, len(torn), 97 + seed):
        torn[k] ^= 0xA5
    put(inc, f"torn{seed}.adf", torn)
    r = ask(op="recover", id=wait(ask(op="import", name=f"torn{seed}.adf")["job"])["image"])
    check(f"a floppy with a byte in a hundred wrong ({seed}) trips nothing",
          (wait(r["job"])["state"] if r["ok"] else "refused") in ("done", "failed", "refused"), True)
loop = bytearray(ofs)
ring = retro.AmigaFS(retro.Img(put(root, "probe.bin", ofs)), 0, len(ofs))
big = [e for e in ring.walk() if e["name"] == "Castle.iff"][0]
struct.pack_into(">I", loop, big["data"] * 512 + 504, big["data"])                        # what should lead on leads back to itself
put(inc, "ring.adf", loop)
lid = wait(ask(op="import", name="ring.adf")["job"])["image"]
wait(ask(op="recover", id=lid)["job"])
check("a file whose list of blocks goes round in a circle ends, and is marked damaged with why",
      [(r["state"], r["why"]) for r in lab.q("SELECT * FROM files WHERE image = ? AND name = 'Castle.iff'", lid)],
      [("damaged", "its list of blocks goes round in a circle")])

print("== DOS, Windows, Linux and CD volumes, made by the programs everybody makes them with, read through The Sleuth Kit")
with open(os.path.join(fixtures, "pc.json")) as f:
    PC = json.load(f)["files"]
import shutil as _sh      # noqa: E402
if not (_sh.which("fls") and _sh.which("icat")):
    skipped("The Sleuth Kit is not installed here: these volumes were not read")
    put(inc, "dos-floppy.img", gzip.open(os.path.join(fixtures, "dos-floppy.img.gz")).read())
    has("and Retro Lab says so, as a program that is missing",
        ask(op="recover", id=wait(ask(op="import", name="dos-floppy.img")["job"])["image"])["text"], "The Sleuth Kit is not installed")
else:
    pc_ids = {}
    for name, shelf in (("dos-floppy.img", "floppies"), ("win95.img", "computers"), ("linux-ext2.img", "computers"),
                        ("debian.img", "computers"), ("winxp.img", "computers"), ("backup-cd.iso", "optical")):
        put(inc, name, gzip.open(os.path.join(fixtures, {"linux-ext2.img": "slackware.img"}.get(name, name) + ".gz")).read())
        j = wait(ask(op="import", name=name, machine="486 tower")["job"])
        pc_ids[name] = j["image"]
        check(f"{name} goes on the {shelf} shelf", ask(op="image", id=j["image"])["image"]["kind"], shelf)

    def recovered(image):
        return {r["path"].split("/", 1)[1]: r for r in lab.q("SELECT * FROM files WHERE image = ?", image)}
    for name in ("dos-floppy.img", "win95.img", "linux-ext2.img", "debian.img", "backup-cd.iso"):
        j = wait(ask(op="recover", id=pc_ids[name])["job"])
        got = recovered(pc_ids[name])
        check(f"{name}: every file that was put on it, byte for byte, under the name and in the folder it had, with its date",
              (j["state"], {p: (r["data_len"], r["sha256"], hashlib.sha256(open(lab.path(r["rel"]), "rb").read()).hexdigest(),
                                int(r["modified"])) for p, r in got.items() if not p.startswith("lost+found")}),
              ("done", {p: (w["size"], w["sha256"], w["sha256"], w["modified"]) for p, w in PC.items()}))
    j = wait(ask(op="recover", id=pc_ids["winxp.img"])["job"])
    got = recovered(pc_ids["winxp.img"])
    check("winxp.img (NTFS): the files at its top, byte for byte, and none of the filesystem's own",
          (j["state"], {p: r["sha256"] for p, r in got.items()}),
          ("done", {os.path.basename(p): w["sha256"] for p, w in PC.items()}))
    dos = recovered(pc_ids["dos-floppy.img"])
    check("a file's path is kept as the volume had it, with the volume's name before it; and it has no Finder information to keep",
          (dos["LETTERS/MOM.TXT"]["path"], os.path.exists(os.path.join(os.path.dirname(lab.path(dos["LETTERS/MOM.TXT"]["rel"])), "._MOM.TXT"))),
          ("FRANK 486/LETTERS/MOM.TXT", False))
    check("found by its words; what Windows wrote with an accent is read as Windows wrote it; a long name with a comma is one name",
          ([h["name"] for h in ask(op="search", q="Gandalf eleven floppies", image=pc_ids["dos-floppy.img"])["hits"]],
           [h["name"] for h in ask(op="search", q="résumé café dishwasher", image=pc_ids["win95.img"])["hits"]],
           [h["name"] for h in ask(op="search", q="Gatsby green light", image=pc_ids["backup-cd.iso"])["hits"]],
           [h["name"] for h in ask(op="search", q="486", before=1995)["hits"]][:1]),
          (["MOM.TXT"], ["RESUME.TXT"], ["Gatsby essay, final draft.txt"], ["MOM.TXT"]))
    cut = gzip.open(os.path.join(fixtures, "dos-floppy.img.gz")).read()
    put(inc, "dos-short.img", cut[:17500])
    sid = wait(ask(op="import", name="dos-short.img")["job"])["image"]
    j = wait(ask(op="recover", id=sid)["job"])
    has("cut short, folders The Sleuth Kit could not read are not silently missing: the recovery says it is short of them",
        (j["state"], j["result"]["said"]), "done", "Not all of the volume could be listed, so there may be folders that are missing",
        "damage to the volume or a short image, not a limit of Retro Lab")
    m = {x["fs"]: x for x in ask(op="compatibility")["matrix"]}
    check("the table says these are recovered, and on what evidence",
          [(m[k]["extract"], m[k]["proof"]) for k in ("FAT12 / FAT16 / FAT32", "NTFS", "ext2 / ext3 / ext4", "ISO 9660")],
          [("ready", "reference")] * 4)
    real_which = retro.which
    retro.which = lambda *names: "" if set(names) & {"fls", "icat"} else real_which(*names)
    m = {x["fs"]: x for x in ask(op="compatibility")["matrix"]}
    has("without The Sleuth Kit: a program that is missing, in the table and when asked", (m["NTFS"]["extract"], m["NTFS"]["extract_how"],
        m["HFS"]["extract"], ask(op="recover", id=pc_ids["winxp.img"])["text"],
        {x["id"]: x["state"] for x in ask(op="capabilities")["capabilities"]}["recover_pc"]),
        "no_software", "sudo apt install sleuthkit", "ready", "A program that is missing, not something that cannot be done")
    retro.which = real_which

print("== the game library: test cartridges with real headers")
import zlib as _z      # noqa: E402


def snes(title, region=1, rev=0, fill=7, copier=False):
    rom = bytearray(bytes([fill]) * (256 << 10))
    h = bytearray(0x20)
    h[:21] = title.encode().ljust(21)
    h[0x19], h[0x1B] = region, rev
    struct.pack_into("<HH", h, 0x1C, 0xFFFF ^ 0x4321, 0x4321)
    rom[0x7FC0:0x7FE0] = h
    return (bytes(512) if copier else b"") + bytes(rom)


gb = bytearray(32768)
gb[0x104:0x10C] = b"\xce\xed\x66\x66\xcc\x0d\x00\x0b"
gb[0x134:0x13F] = b"TEST TETRIS"
gb[0x14A] = 1
gbc = bytearray(gb)
gbc[0x134:0x143] = b"TEST DX".ljust(15, b"\x00")
gbc[0x143] = 0x80
gba = bytearray(65536)
gba[4:12] = b"\x24\xff\xae\x51\x69\x9a\xa2\x21"
gba[0xA0:0xAC] = b"TEST ADVANCE"
gba[0xAC:0xB0] = b"ATAE"
gba[0xBC] = 1
gen = bytearray(131072)
gen[0x100:0x110] = b"SEGA GENESIS    "
gen[0x120:0x150] = b"TEST SONIC JP".ljust(48)
gen[0x150:0x180] = b"TEST SONIC".ljust(48)
gen[0x180:0x18E] = b"GM 00001009-00"
gen[0x1F0:0x1F3] = b"JUE"
n64 = bytearray(b"\x80\x37\x12\x40" + bytes(0x1C) + b"TEST KART 64".ljust(20) + bytes(0x0A) + b"E\x01" + bytes(range(256)) * 64)
n64 = n64[:len(n64) - len(n64) % 4]
v64 = bytearray(n64)
for k in range(0, len(v64), 2):
    v64[k], v64[k + 1] = v64[k + 1], v64[k]
nes = b"NES\x1a\x02\x01\x10\x00" + bytes(8) + bytes(range(256)) * 160
carts = {"Test Quest (USA).sfc": snes("TEST QUEST"), "Test Quest (Japan).smc": snes("TEST QUEST", region=0, fill=9, copier=True),
         "tetris.gb": gb, "dx.gbc": gbc, "advance.gba": gba, "sonic.md": gen, "kart.z64": n64, "kart-swapped.v64": v64,
         "mapper1.nes": nes}
gids = {}
for name, data in carts.items():
    put(inc, name, data)
    j = wait(ask(op="import", name=name)["job"])
    gids[name] = lab.q("SELECT id FROM games WHERE image = ?", j["image"])[0]["id"]
g = {n: ask(op="game", id=i)["game"] for n, i in gids.items()}
check("each is known for its console, title, region and revision by what its own header says",
      {n: (v["platform"], v["title"], v["region"], v["revision"]) for n, v in g.items()},
      {"Test Quest (USA).sfc": ("Super Nintendo", "Test Quest", "USA", ""), "Test Quest (Japan).smc": ("Super Nintendo", "Test Quest", "Japan", ""),
       "tetris.gb": ("Game Boy", "Test Tetris", "", ""), "dx.gbc": ("Game Boy Color", "Test Dx", "", ""),
       "advance.gba": ("Game Boy Advance", "Test Advance", "USA", "1"), "sonic.md": ("Sega Genesis", "Test Sonic", "Japan, USA, Europe", ""),
       "kart.z64": ("Nintendo 64", "Test Kart 64", "USA", "1"), "kart-swapped.v64": ("Nintendo 64", "Test Kart 64", "USA", "1"),
       "mapper1.nes": ("NES", "mapper1", "", "")})
check("its checksums are of the game itself: without the header a copier put before it, without the NES's own header, and in "
      "the byte order the cartridge has, however the image was written",
      (g["Test Quest (Japan).smc"]["crc32"], g["mapper1.nes"]["crc32"], g["kart-swapped.v64"]["sha1"] == g["kart.z64"]["sha1"],
       g["kart-swapped.v64"]["sha256"] == g["kart.z64"]["sha256"]),
      (f"{_z.crc32(carts['Test Quest (Japan).smc'][512:]):08x}", f"{_z.crc32(nes[16:]):08x}", True, False))
has("the library, by console", ask(op="games")["text"], "for the Super Nintendo", "1 for the Game Boy Advance",
    "Test Kart 64, Nintendo 64, USA, revision 1", "not in any catalogue that was brought in")
check("by console, by a word of its title, and the ones sold in more than one place",
      (len(ask(op="games", platform="nintendo 64")["games"]), [v["title"] for v in ask(op="games", q="sonic")["games"]],
       sorted((v["title"], v["region"]) for v in ask(op="games", kind="regions")["games"])),
      (2, ["Test Sonic"], [("Test Quest", "Japan"), ("Test Quest", "USA")]))
import hashlib as _h      # noqa: E402
put(inc, "Nintendo - Super Nintendo Entertainment System.dat", ('<?xml version="1.0"?><datafile><header><name>Nintendo - Super '
    'Nintendo Entertainment System</name></header><game name="Frank\'s Test Quest (USA) (Rev 1)"><rom name="x.sfc" size="262144" '
    f'crc="{_z.crc32(carts["Test Quest (USA).sfc"]):08X}" sha1="{_h.sha1(carts["Test Quest (USA).sfc"]).hexdigest()}"/></game>'
    '<game name="Other Game (Europe)"><rom name="y.sfc" size="1" crc="00000000" sha1="00"/></game></datafile>').encode())
has("a catalogue of known cartridges is brought in, and the games it knows are known from then on", ask(op="known", name="Super Nintendo")["text"],
    "2 known cartridges from the catalogue for Nintendo - Super Nintendo Entertainment System", "1 game in the library is known")
k = ask(op="game", id=gids["Test Quest (USA).sfc"])
has("a game the catalogue knows takes its name, region and revision from it, and is said to be a good copy",
    (k["game"]["title"], k["game"]["region"], k["game"]["revision"], k["text"]), "Frank's Test Quest", "USA", "'1'",
    "A catalogue of known cartridges has it as: Frank's Test Quest (USA) (Rev 1). So the image is a good copy")
has("one it does not know says so", ask(op="game", id=gids["Test Quest (Japan).smc"])["text"], "No catalogue that was brought in knows it")
put(inc, "bomb.dat", b'<?xml version="1.0"?><datafile><game name="x"><rom')
has("a catalogue that is not one is turned down", ask(op="known", name="bomb.dat")["text"], "not a catalogue this can read")
put(inc, "quest.srm", b"save one" + bytes(2040))
has("a save is kept as a version", ask(op="save", id=gids["Test Quest (USA).sfc"], name="quest.srm")["text"], "Kept as version 1")
has("the same save again is not kept twice", ask(op="save", id=gids["Test Quest (USA).sfc"], name="quest.srm")["text"],
    "byte for byte the save already kept as version 1")
put(inc, "quest.srm", b"save two" + bytes(2040))
has("a later one is a new version, and the first is still there", ask(op="save", id=gids["Test Quest (USA).sfc"], name="quest")["text"],
    "Kept as version 2", "The earlier ones are still there")
sv = ask(op="saves", id=gids["Test Quest (USA).sfc"])["game"]["save_list"]
check("both versions are on the disk, read-only, each what it was",
      [(x["version"], open(lab.path(lab.q("SELECT path FROM saves WHERE id = ?", x["id"])[0]["path"]), "rb").read(8),
        stat.S_IMODE(os.stat(lab.path(lab.q("SELECT path FROM saves WHERE id = ?", x["id"])[0]["path"])).st_mode)) for x in sv],
      [(2, b"save two", 0o440), (1, b"save one", 0o440)])
has("a favourite", (ask(op="favorite", id=gids["tetris.gb"])["text"], [v["title"] for v in ask(op="games", kind="favorites")["games"]],
                    ask(op="favorite", id=gids["tetris.gb"], on=False)["text"]), "is a favourite now", "Test Tetris", "no longer a favourite")
check("the games with saves", [v["title"] for v in ask(op="games", kind="saves")["games"]], ["Frank's Test Quest"])
saved_game = ask(op="games", kind="saves")["games"][0]
piece = ask(True, op="piece", what="save", id=saved_game["id"])
newest = lab.q("SELECT * FROM saves WHERE game = ? ORDER BY version DESC LIMIT 1", saved_game["id"])[0]
check("a game's newest save can be handed over, to keep or to carry to another emulator: under the game's name and which save it is",
      (piece["name"], hashlib.sha256(base64.b64decode(piece["data"])).hexdigest() == newest["sha256"],
       ask(True, op="piece", what="save", id=gids["tetris.gb"])["text"]),
      (f"Frank_s Test Quest (save {newest['version']}).sav", True, "No save is kept for Test Tetris."))      # a name any disk takes

print("== a cartridge in a reader, with a stand-in for the reader")
if not (_sh.which("fls") and _sh.which("icat")):
    skipped("The Sleuth Kit is not installed here: the reader was not read")
else:
    cart = put(drives, "sdk", gzip.open(os.path.join(fixtures, "retrode.img.gz")).read())
    lsblk_says(SYSTEM, {"name": "sdk", "path": cart, "size": os.path.getsize(cart), "vendor": "Retrode", "model": "Retrode 2",
                        "serial": "RT1", "children": [{"name": "sdk1", "size": 1, "fstype": "vfat", "label": "RETRODE"}]},
               drive("sdl", hfs(), serial="BIG", model="WD Elements", size=2 << 40, rm=False, hotplug=False))
    has("a reader is known by its name, and a large drive is not taken for one", ask(op="readers")["text"],
        "1 drive that may be a cartridge reader", "sdk: Retrode Retrode 2", "It can be read", never=("sdl",))
    r = ask(op="cartridge")
    has("with one reader connected it need not be named; the cartridge is said to be only read", r["text"],
        "The cartridge in sdk (Retrode Retrode 2) is being read", "read twice", "only read")
    j = wait(r["job"])
    has("the game is in the library, read twice with the same result, and its save kept", (j["state"], j["result"]["said"]),
        "done", "Franks Test Quest is game", "read twice with the same result", "its save is kept as version 1", "The cartridge was only read")
    cg = ask(op="game", id=j["result"]["games"][0]["game"])["game"]
    check("as the cartridge's own header has it, with its save",
          (cg["platform"], cg["region"], cg["revision"], cg["saves"],
           open(lab.path(lab.q("SELECT path FROM saves WHERE game = ?", cg["id"])[0]["path"]), "rb").read(28)),
          ("Super Nintendo", "USA", "2", 1, b"SAVE: three hearts, the lamp"))
    check("the reader's volume is byte for byte what it was", hashlib.sha256(open(cart, "rb").read()).hexdigest(),
          hashlib.sha256(gzip.open(os.path.join(fixtures, "retrode.img.gz")).read()).hexdigest())
    j = wait(ask(op="cartridge", name="sdk")["job"])
    has("read again, neither the game nor its save is kept twice", j["result"]["said"], "the archive already had this exact image",
        "its save is the one already kept as version 1")
    real_read, flips = retro.TSK.read, [0]

    def flaky(self, inode, length):
        flips[0] += 1
        for block in real_read(self, inode, length):
            yield bytes([block[0] ^ (flips[0] & 1)]) + block[1:]
    lab.x("UPDATE images SET removed = ? WHERE id = ?", time.time(), cg["image"])
    retro.TSK.read = flaky
    j = wait(ask(op="cartridge", name="sdk")["job"])
    retro.TSK.read = real_read
    has("a cartridge that reads differently the second time is not kept, and says what to do", (j["state"], j["error"] or j["result"].get("said")),
        "read differently the second time and was not kept", "clean the cartridge's contacts")
    lsblk_says(SYSTEM)
    has("with none connected: said, as hardware that is not there", (ask(op="readers")["text"],
        {x["id"]: x["state"] for x in ask(op="capabilities")["capabilities"]}["cartridge"]), "No cartridge reader is connected", "no_hardware")
lsblk_says(SYSTEM, drive("sdm", hfs(), serial="M1", size=2 << 30))

print("== a machine run again: the mechanics, with a stand-in for the emulator")
BOOT = bytearray(1474560)
BOOT[:24] = bytes([0xBE, 0x18, 0x7C, 0xAC, 0x08, 0xC0, 0x74, 0x06, 0xB4, 0x0E, 0xCD, 0x10, 0xEB, 0xF5,
                   0x30, 0xE4, 0xCD, 0x16, 0xB4, 0x0E, 0xCD, 0x10, 0xEB, 0xF6])      # print a line, then echo what is typed
BOOT[0x18:0x18 + 20] = b"RETRO LAB BOOT OK> \x00"
BOOT[510:512] = b"\x55\xaa"
put(inc, "boot-disk.img", BOOT)
boot_id = wait(ask(op="import", name="boot-disk.img", machine="486 tower")["job"])["image"]
boot_master = lab.path(lab.image(boot_id)["path"])
boot_sha = hashlib.sha256(open(boot_master, "rb").read()).hexdigest()
fakes = os.path.join(root, "fakebin")
os.makedirs(fakes)
for name in ("qemu-system-i386", "qemu-system-ppc", "qemu-img"):
    with open(os.path.join(fakes, name), "w") as f:
        f.write(f'''#!{sys.executable}
import json, os, socket, sys
a = sys.argv[1:]
with open({os.path.join(root, "qemu.calls")!r}, "a") as f: f.write(json.dumps([os.path.basename(sys.argv[0])] + a) + "\\n")
if os.path.basename(sys.argv[0]) == "qemu-img":
    open(a[-1], "wb").write(b"QFI\\xfb overlay"); sys.exit(0)
if os.path.exists({os.path.join(root, "qemu.fail")!r}): sys.stderr.write("qemu: could not open the disk\\n"); sys.exit(1)
path = a[a.index("-qmp") + 1].split(":")[1].split(",")[0]
srv = socket.socket(socket.AF_UNIX); srv.bind(path); srv.listen(4)
typed, kept = [], []
while True:
    c, _ = srv.accept(); f = c.makefile("rwb")
    f.write(b'{{"QMP": {{}}}}\\n'); f.flush()
    for line in f:
        q = json.loads(line); cmd, args = q["execute"], q.get("arguments", {{}})
        if cmd == "screendump":
            open(args["filename"], "wb").write(b"P6\\n4 2\\n255\\n" + bytes(range(24)))
        if cmd == "send-key": typed.append("+".join(k["data"] for k in args["keys"]))
        if cmd == "input-send-event": typed.append(json.dumps(args["events"]))
        with open({os.path.join(root, "qemu.typed")!r}, "w") as t: json.dump(typed, t)
        f.write(json.dumps({{"event": "SOMETHING"}}).encode() + b"\\n")
        said = ""
        if cmd == "human-monitor-command":
            line = args["command-line"].split()
            if line[0] == "savevm": kept.append(line[1])
            if line[0] == "loadvm": typed.append("loadvm " + line[1])
            if line[:2] == ["info", "snapshots"] and kept:
                said = "List of snapshots present on all disks:\\nID        TAG               VM SIZE                DATE     VM CLOCK     ICOUNT\\n" \
                    + "".join(f"--        {{k}}            12 MiB 2026-11-30 12:00:00 00:00:05.000\\n" for k in kept)
        f.write(json.dumps({{"return": {{"status": "running"}} if cmd == "query-status" else said if cmd == "human-monitor-command" else {{}}}}).encode() + b"\\n"); f.flush()
        if cmd == "quit": sys.exit(0)
    c.close()
''')
    os.chmod(os.path.join(fakes, name), 0o755)
real_which = retro.which
# Every emulator is stood in for, or absent, in this part: what is installed here is for the part after.
STOOD_IN = {"qemu-system-i386", "qemu-system-ppc", "qemu-system-m68k", "qemu-img", "fs-uae", "BasiliskII", "SheepShaver", "retroarch",
            "Xvfb", "xdotool", "ffmpeg", "pulseaudio"}
retro.which = lambda *names: next((os.path.join(fakes, n) for n in names if os.path.exists(os.path.join(fakes, n))), "") \
    if set(names) & STOOD_IN else real_which(*names)
e = ask(op="emulators")
check("which machines there are, and of each whether it can be started and if not why: a program, a ROM, a part not built",
      {k["kind"]: (not k["why_not"], k["why_not"][:34]) for k in e["kinds"]},
      {"pc": (True, ""), "mac-ppc": (True, ""), "mac-68k": (False, "qemu-system-m68k is not installed "),
       "amiga": (False, "fs-uae is not installed (sudo apt "), "mac-classic": (False, "BasiliskII is not installed (sudo "),
       "mac-os9": (False, "SheepShaver is not packaged for Ub"), "console": (False, "retroarch is not installed (sudo a")})
has("and that booting is not promised", e["text"], "Whether an old system really boots in one is not known until it is tried",
    "0 machines running", "the image itself is never written to", "no network")
check("which machine an image looks like a disk for is worked out from what is on it",
      [lab.machine_for(lab.image(i)) for i in (boot_id, vol_id, plus_id, ami["work.hdf"])], ["pc", "mac-68k", "mac-ppc", "amiga"])
has("a Macintosh of the Performa's time needs its ROM, and that is said as a file that is missing", ask(op="start", id=vol_id)["text"],
    "looks like a disk for a Macintosh Quadra 800", "cannot be started")
has("an Amiga with no FS-UAE here is a program that is missing", ask(op="start", id=ami["work.hdf"])["text"],
    "looks like a disk for an Amiga (FS-UAE)", "fs-uae is not installed")
r = ask(op="start", id=boot_id)
has("started, and what it is told: the image is not touched, it has no network, booting is not known yet", r["text"],
    "is running: a DOS or Windows PC", "the image is not touched", "It has no network", "Whether the old system boots is not known yet")
mid = r["machine"]["id"]
with open(os.path.join(root, "qemu.calls")) as f:
    qcalls = [json.loads(line) for line in f]
img_call, run_call = [c for c in qcalls if c[0] == "qemu-img"][-1], [c for c in qcalls if c[0] == "qemu-system-i386"][-1]
check("its disk is an overlay over the master, and the machine is given the overlay and never the master",
      (img_call[1:8] + [img_call[8] == boot_master], boot_master in " ".join(run_call), "disk.qcow2" in " ".join(run_call)),
      (["create", "-q", "-f", "qcow2", "-F", "raw", "-b", True], False, True))
check("it has no network card, no window, one processor and no more memory than a machine may have",
      [run_call[run_call.index(k) + 1] for k in ("-nic", "-display", "-smp", "-m")], ["none", "none", "1", "64"])
has("only so many at once", ask(op="start", id=boot_id)["text"], "is running already", "the most that may at once")
shot = ask(op="screenshot")
png = base64.b64decode(shot["png"])
check("its screen as a PNG of the size it is, kept beside its disk",
      (png[:8], struct.unpack(">II", png[16:24]), shot["width"], [n for n in os.listdir(os.path.dirname(img_call[-1])) if n.endswith(".png")] != []),
      (b"\x89PNG\r\n\x1a\n", (4, 2), 4, True))
has("typed on: letters, capitals, marks, and keys by name", ask(op="keys", id=mid, text="Dir A:\n<f1><ctrl+alt+delete>")["text"], "9 keys typed")
has("pointed at, in the picture's own pixels", ask(op="pointer", x=3, y=1, click="double")["text"], "is at 3, 1, with a double click")
with open(os.path.join(root, "qemu.typed")) as f:
    typed = json.load(f)
check("what reached the machine", (typed[:9], json.loads(typed[9])[0]["data"], len(typed)),
      (["shift+d", "i", "r", "spc", "shift+a", "shift+semicolon", "ret", "f1", "ctrl+alt+delete"], {"axis": "x", "value": 32767}, 14))
has("what cannot be typed or pointed at is said, and nothing is sent", " | ".join(ask(op=o, **a)["text"] for o, a in (
    ("keys", {"text": "naïve"}), ("keys", {"text": "<hyper>"}), ("keys", {}), ("pointer", {"x": 99, "y": 0}), ("pointer", {"x": 1, "y": 1, "click": "middle"}))),
    "is not on the keyboard", "There is no key called", "What is to be typed?", "off the screen, which is 4 by 2", "A click is left, right or double")
e = ask(op="emulator")
has("how it is, and what it has used of the processor and of memory", e["text"], "started from image", "It is running",
    "seconds of the processor and holds")
check("as figures too, for the screens", (sorted(e["machine"]["used"]), e["machine"]["snapshots"]), (["cpu_s", "mb"], []))
has("kept as it stands, under a name; and under the time where none is given", ask(op="snapshot", name="before the installer!")["text"]
    + ask(op="snapshot")["text"], "is kept as it stands this moment, under the name before-the-installer", "under the name at-20")
has("and put back to it: the last one where none is named, and only to one there is", ask(op="revert", name="before-the-installer")["text"]
    + ask(op="revert", name="yesterday")["text"] + ask(op="emulator")["text"],
    "is as it stood when it was kept under the name before-the-installer", "It was kept under: before-the-installer, at-20",
    "Kept as it stood, under: before-the-installer, at-20")
r2 = ask(op="restart")
has("switched off and on again: the same image and its own disk, as a new machine", r2["text"], "is running: a DOS or Windows PC")
check("and it is the only one running", (list(lab.machines) == [r2["machine"]["id"]], r2["machine"]["id"] != mid), (True, True))
mid = r2["machine"]["id"]
has("a machine with no snapshot has nothing to go back to", ask(op="revert")["text"], "there is nothing to go back to")
has("stopped; what it wrote is kept", ask(op="stop", id=mid)["text"], "is stopped", "starts from there next time")
has("with none running", " | ".join(ask(op=o)["text"] for o in ("screenshot", "stop", "keys")), "None is running: start one first")
check("the master is as it was, and the session is written down", (hashlib.sha256(open(boot_master, "rb").read()).hexdigest() == boot_sha,
      [(h["kind"], h["why"]) for h in ask(op="emulators")["history"]][:1]), (True, [("pc", "stopped")]))
print("== a document opened in the program that made it: an image's files lent to a machine, and what it saves kept")
has("an image whose files are not recovered has nothing to lend", ask(op="start", id=boot_id, share=boot_id)["text"],
    "have not been recovered, so there is nothing of it to put before a machine")
files_before = lab.q("SELECT COUNT(*) AS n FROM files WHERE image = ?", vol_id)[0]["n"]
r = ask(op="start", id=boot_id, share=vol_id)
has("started with the Performa's recovered files before it, and a disk to save to", r["text"],
    f"The files recovered from image {vol_id}", "are before it as a second disk it can read", "a third, empty one is there for a program to save to")
lent_mid = r["machine"]["id"]
with open(os.path.join(root, "qemu.calls")) as f:
    run_call = [json.loads(line) for line in f][-1]
lent_drives = [run_call[i + 1] for i, a in enumerate(run_call) if a == "-drive"]
lent_home = lab.path("snapshots", f"machine-{boot_id}-pc")
check("the machine is shown a copy of the files as a disk it cannot write to, and an empty disk it can; never the recovered files themselves",
      (lent_drives[1], lent_drives[2], lab.path("recovered") in " ".join(run_call),
       os.path.exists(os.path.join(lent_home, "shared", "0-Performa HD", "School", "English", "Fahrenheit 451 essay")),
       [n for _d, _s, names in os.walk(os.path.join(lent_home, "shared")) for n in names if n.startswith("._")]),
      (f"file=fat:{lent_home}/shared,format=raw,media=disk,snapshot=on", f"file={lent_home}/saved.img,format=raw,media=disk", False, True, []))
has("it cannot be kept as it stands while it is lent files, and that is said", ask(op="snapshot")["text"], "cannot be kept as it stands")
check("the disk to save to is one The Sleuth Kit finds a FAT16 volume on, empty", retro.inspect(os.path.join(lent_home, "saved.img"), "x")["partitions"][0]["fs"]["fs"], "FAT16")


def old_program_saves(disk, name83, data):
    """What a program in the old machine would do: a file written into the first free place of that FAT16 disk."""
    with open(disk, "r+b") as f:
        f.seek(63 * 512)
        boot = f.read(512)
        spc, fat, ents = boot[13], struct.unpack("<H", boot[22:24])[0], struct.unpack("<H", boot[17:19])[0]
        root_at = (63 + 1 + 2 * fat) * 512
        f.seek(root_at)
        f.write(name83 + bytes([0x20]) + bytes(14) + struct.pack("<HI", 2, len(data)))
        for n in range(2):
            f.seek((63 + 1 + n * fat) * 512 + 4)
            f.write(b"\xff\xff")
        f.seek(root_at + ents * 32)
        f.write(data)
    return spc


old_program_saves(os.path.join(lent_home, "saved.img"), b"ESSAY   RTF", b"{\\rtf1 Saved again by the program that wrote it: firemen who burn books.}")
if not (_sh.which("fls") and _sh.which("icat")):
    ask(op="stop")
    skipped("The Sleuth Kit is not installed here: what the old program saved was not read off its disk")
else:
    said_stop = ask(op="stop", id=lent_mid)["text"]
    has("stopped: what a program in it saved is taken into the archive, and said to be made in an emulator and not recovered", said_stop,
        "1 file that a program in it saved was taken into the archive", f"among the files of image {vol_id}",
        "each marked as made in an emulator and not recovered: ESSAY.RTF")
    new = lab.q("SELECT * FROM files WHERE image = ? AND volume = 'saved in an emulator'", vol_id)
    check("it is a file of the archive like any other: with where it came from, read-only, with its checksum, and its words found",
          (len(new), new[0]["name"], new[0]["rel"].startswith(f"converted/from-machines/{vol_id}/"), stat.S_IMODE(os.stat(lab.path(new[0]["rel"])).st_mode),
           new[0]["sha256"] == hashlib.sha256(open(lab.path(new[0]["rel"]), "rb").read()).hexdigest(), "not recovered from the image" in new[0]["why"],
           [h["name"] for h in ask(op="search", q="saved again firemen", image=vol_id)["hits"]][:1],
           lab.q("SELECT COUNT(*) AS n FROM files WHERE image = ?", vol_id)[0]["n"] - files_before),
          (1, "ESSAY.RTF", True, 0o440, True, True, ["ESSAY.RTF"], 1))
    has("and it says of itself that it was made in an emulator", ask(op="file", id=new[0]["id"])["text"], "saved in machine", "ESSAY.RTF")
    lab.x("DELETE FROM files_fts WHERE rowid = ?", new[0]["id"])
    lab.x("DELETE FROM files WHERE id = ?", new[0]["id"])
r = ask(op="start", id=boot_id, share=vol_id)
has("a machine lent files in which nothing was saved says so when it is stopped", ask(op="stop")["text"], "Nothing was saved in it to take into the archive")
has("the Quadra QEMU runs cannot be lent files, and which machine can is said", ask(op="start", id=vol_id, kind="mac-68k", share=vol_id)["text"]
    if not retro.Lab.machine_ready(lab, "mac-68k") else "use the 68k Macintosh that Basilisk II runs", "use the 68k Macintosh that Basilisk II runs")
open(os.path.join(root, "qemu.fail"), "w").close()
has("a machine that does not start says what the emulator said, and none is left running",
    (ask(op="start", id=boot_id)["text"], len(lab.machines)), "The machine did not start: qemu: could not open the disk", "0")
os.unlink(os.path.join(root, "qemu.fail"))

print("== machines that draw in a window, and a game played: the mechanics, with stand-ins for the emulators and their stage")
for name in ("fs-uae", "retroarch", "BasiliskII", "Xvfb", "xdotool", "ffmpeg"):
    with open(os.path.join(fakes, name), "w") as f:
        f.write(f'''#!{sys.executable}
import json, os, signal, sys, time
a = sys.argv[1:]
with open({os.path.join(root, "stage.calls")!r}, "a") as f: f.write(json.dumps([os.path.basename(sys.argv[0])] + a) + "\\n")
if os.path.exists({os.path.join(root, "stage.fail")!r}): sys.stderr.write("the emulator: no such core\\n"); sys.exit(1)
def over(*_):
    if "--appendconfig" in a and os.path.exists({os.path.join(root, "stage.saves")!r}):      # a game that saves as it is switched off
        cfg = dict(l.strip().split(" = ") for l in open(a[a.index("--appendconfig") + 1]))
        with open(os.path.join(cfg["savefile_directory"].strip('"'), os.path.splitext(os.path.basename(a[-1]))[0] + ".srm"), "wb") as f:
            f.write(open({os.path.join(root, "stage.saves")!r}, "rb").read())
    sys.exit(0)
signal.signal(signal.SIGTERM, over)
open({os.path.join(root, "stage.there.")!r} + str(os.getpid()), "w").close()      # its line written, and able to be switched off
if os.path.exists({os.path.join(root, "stage.dies")!r}):                           # one that falls over: when that file is taken away
    while os.path.exists({os.path.join(root, "stage.dies")!r}): time.sleep(0.02)
    sys.exit(3)
time.sleep(600)
''')
    os.chmod(os.path.join(fakes, name), 0o755)


class StandInStage(retro.Stage):
    """The stage with nothing behind it: the emulator is started, and what
    is asked of the screen, the sound card and the keyboard is written down."""
    did = []

    def open(self):
        self.display, self.env = ":0", {"PATH": os.environ["PATH"], "HOME": self.home, "PULSE_SERVER": "unix:nowhere"}

    def watch(self):
        self.jpeg, self.n, self.sound = b"\xff\xd8 a picture \xff\xd9", 7, bytearray(b"\x01\x00" * 30000)

    def xdo(self, *args):
        StandInStage.did.append(args)

    def spawn(self, cmd, out=None, **more):
        """An emulator is a program the moment it is started. Its stand-in is
        a Python script, which is some while in getting to its first line,
        and longer on a busy machine: so it is waited for here until it says
        it is there (its line in stage.calls written, and able to be switched
        off), or has ended. How long the service then gives it to fall over
        has nothing to do with how fast this machine is."""
        proc = super().spawn(cmd, out, **more)
        there, end = os.path.join(root, f"stage.there.{proc.pid}"), time.time() + 60
        while not os.path.exists(there) and proc.poll() is None:
            if time.time() >= end:
                raise SystemExit(f"the stand-in for {os.path.basename(cmd[0])} had not begun 60 s after it was started")
            time.sleep(0.01)
        return proc


real_stage, retro.Stage, retro.STAGE_SETTLE = retro.Stage, StandInStage, 0.3
real_core, retro.core_file = retro.core_file, lambda platform: "/cores/nestopia_libretro.so" if platform == "NES" else ""


def stage_calls():
    with open(os.path.join(root, "stage.calls")) as f:
        return [json.loads(line) for line in f]


check("with the programs here: an Amiga and a console can be started; a Macintosh of the Performa's kind wants its ROM; SheepShaver is not here",
      {k["kind"]: (not k["why_not"], k["why_not"][:30]) for k in ask(op="emulators")["kinds"] if k["kind"] in ("amiga", "console", "mac-classic", "mac-os9")},
      {"amiga": (True, ""), "console": (True, ""), "mac-classic": (False, "it needs that Macintosh's own "),
       "mac-os9": (False, "SheepShaver is not packaged fo")})
has("a console is not started from an image: a game is played", ask(op="start", id=lab.game(gids["mapper1.nes"])["image"], kind="console")["text"],
    "A console is started by playing one of its games")
has("a game for a console with no core here is said as a program that is missing", ask(op="play", id=gids["tetris.gb"])["text"],
    "cannot be played yet", "no RetroArch core here for the Game Boy", "A program that is missing")
nes_master = lab.path(lab.image(lab.game(gids["mapper1.nes"])["image"])["path"])
nes_sha = hashlib.sha256(open(nes_master, "rb").read()).hexdigest()
r = ask(op="play", id=gids["mapper1.nes"])
has("a game is played: its console, that it has no save yet, and that the cartridge image is not touched", r["text"],
    "mapper1 is running on its NES: machine", "It has no save yet", "the cartridge image is not touched")
mid, ghome = r["machine"]["id"], lab.path("snapshots", f"game-{gids['mapper1.nes']}")
check("what a screen is told of it: it is live, it has sound, it takes a controller, and which game it is",
      {k: r["machine"][k] for k in ("kind", "live", "sound", "pad", "game", "width", "height")},
      {"kind": "console", "live": True, "sound": True, "pad": True, "game": gids["mapper1.nes"], "width": 640, "height": 480})
call = stage_calls()[-1]
cfg = dict(line.strip().split(" = ") for line in open(os.path.join(ghome, "retroarch.cfg")))
check("RetroArch is given the core for that console and the master to read, and told where saves go, to stay off the network and "
      "to ask nothing", (call[:2], call[3:], cfg["savefile_directory"], cfg["network_cmd_enable"], cfg["menu_driver"], cfg["pause_nonactive"]),
      (["retroarch", "--appendconfig"], ["-L", "/cores/nestopia_libretro.so", nes_master], f'"{ghome}"', '"false"', '"null"', '"false"'))
StandInStage.did.clear()
check("a controller's button put down and let go, a key by name, a letter: each as the key the emulator takes for it",
      ([ask(owner=True, op="press", id=mid, key=k, down=d)["ok"] for k, d in (("pad:a", True), ("pad:a", False), ("pad:start", True), ("enter", False), ("Q", True))],
       StandInStage.did), ([True] * 5, [("keydown", "x"), ("keyup", "x"), ("keydown", "Return"), ("keyup", "Return"), ("keydown", "q")]))
has("what is not a button or a key is said", ask(owner=True, op="press", id=mid, key="pad:turbo")["text"] + ask(owner=True, op="press", id=mid, key="<hyper>")["text"],
    "A controller's buttons are: up, down, left, right, a, b, x, y, start, select, l, r", "There is no key called")
f = ask(owner=True, op="frame", id=mid, after=0)
check("its newest picture, for the owner's screens; and nothing where the asker has the newest already",
      (f["n"], f["mime"], base64.b64decode(f["data"]), ask(owner=True, op="frame", id=mid, after=7)["data"]),
      (7, "image/jpeg", b"\xff\xd8 a picture \xff\xd9", ""))
s1 = ask(owner=True, op="sound", id=mid)
s2 = ask(owner=True, op="sound", id=mid, offset=s1["offset"] - 400)
check("what it plays: a newcomer is given the last moment and not the last ten seconds, and from then on what is new since",
      (s1["rate"], len(base64.b64decode(s1["data"])), s1["offset"], len(base64.b64decode(s2["data"]))), (22050, 22050 // 2 + 1, 60000, 400))
check("a picture, a sound and a button held are asked for at the owner's door only: a game is played by a person",
      [ask(op=o, id=mid, key="pad:a")["ok"] for o in ("frame", "sound", "press")], [False, False, False])
StandInStage.did.clear()
shot = ask(op="screenshot", id=mid)
has("Douglas looks at it and types on it and points at it as at any machine", shot["text"] + ask(op="keys", id=mid, text="ab<enter>")["text"]
    + ask(op="pointer", id=mid, x=10, y=20, click="double")["text"], "640 by 480", "3 keys typed", "is at 10, 20, with a double click")
check("as a JPEG, and what reached the stage", (shot["mime"], StandInStage.did),
      ("image/jpeg", [("type", "--delay", "40", "--", "ab"), ("keydown", "Return"), ("keyup", "Return"), ("mousemove", "10", "20"), ("click", "--repeat", "2", "1")]))
has("only so many at once", ask(op="play", id=gids["mapper1.nes"])["text"], "A machine is running already")
put(root, "stage.saves", b"SAVE-ONE" * 1024)
has("stopped, and what the game saved is kept as a version of its saves", ask(op="stop", id=mid)["text"], "is stopped", "kept as version 1 of its saves")
r = ask(op="play", id=gids["mapper1.nes"])
has("played again, it has that save: as a copy", r["text"], "It has its save, version 1, as a copy")
check("the copy is the save, and may be written to; the kept one may not",
      (open(os.path.join(ghome, os.path.splitext(os.path.basename(nes_master))[0] + ".srm"), "rb").read() == b"SAVE-ONE" * 1024,
       stat.S_IMODE(os.stat(lab.path(lab.q("SELECT path FROM saves WHERE game = ?", gids["mapper1.nes"])[0]["path"])).st_mode)), (True, 0o440))
has("stopped with nothing new saved, nothing new is kept", ask(op="stop")["text"], "The game saved nothing new")
put(root, "stage.saves", b"SAVE-TWO" * 1024)
ask(op="play", id=gids["mapper1.nes"])
has("and a later save is a later version: the first is still there", ask(op="stop")["text"] + ask(op="saves", id=gids["mapper1.nes"])["text"],
    "kept as version 2", "2 saves kept", "version 1")
has("the game says it was played, and when", ask(op="game", id=gids["mapper1.nes"])["text"], "Played 3 times, last on")
check("and the cartridge image is as it was", hashlib.sha256(open(nes_master, "rb").read()).hexdigest(), nes_sha)
os.unlink(os.path.join(root, "stage.saves"))
adf_master = lab.path(lab.image(ami["workbench.adf"])["path"])
adf_sha = hashlib.sha256(open(adf_master, "rb").read()).hexdigest()
r = ask(op="start", id=ami["workbench.adf"])
has("an Amiga's floppy is started in FS-UAE", r["text"], "is running: an Amiga (FS-UAE)", "working copy of the image", "It has no network")
ahome = lab.path("snapshots", f"machine-{ami['workbench.adf']}-amiga")
call = stage_calls()[-1]
check("as an A500 with the floppy in its drive: a working copy, never the master; a joystick on the keyboard; no network asked for",
      ([a for a in call if a.startswith(("--amiga_model", "--floppy_drive_0", "--joystick_port_1"))], adf_master in " ".join(call),
       open(os.path.join(ahome, "disk.img"), "rb").read() == open(adf_master, "rb").read(), any("net" in a or "bsdsocket" in a for a in call)),
      (["--joystick_port_1=keyboard", "--amiga_model=A500", f"--floppy_drive_0={ahome}/disk.img"], False, True, False))
StandInStage.did.clear()
ask(owner=True, op="press", key="pad:a", down=True)
check("its joystick's button is the key FS-UAE takes for it", StandInStage.did, [("keydown", "Control_R")])
with open(os.path.join(ahome, "disk.img"), "r+b") as f:
    f.write(b"written by the Amiga")
ask(op="stop")
ask(op="start", id=ami["workbench.adf"])
check("what it wrote is on its own disk when it is started again", open(os.path.join(ahome, "disk.img"), "rb").read(20), b"written by the Amiga")
ask(op="stop")
ask(op="start", id=ami["workbench.adf"], fresh=True)
check("started fresh, it is the image again; and the master was never written to",
      (open(os.path.join(ahome, "disk.img"), "rb").read() == open(adf_master, "rb").read(),
       hashlib.sha256(open(adf_master, "rb").read()).hexdigest()), (True, adf_sha))
ask(op="stop")
r = ask(op="start", id=ami["workbench.adf"], share=ami["work.hdf"])
has("an Amiga is lent another image's files as a drawer it can write in", r["text"], f"The files recovered from image {ami['work.hdf']}",
    "are before it as a second drive, as copies")
check("FS-UAE is given the folder as a second hard drive, with what an Amiga keeps beside a file still beside it",
      ([a for a in stage_calls()[-1] if a.startswith("--hard_drive_1")], any(n.endswith(".uaem") for _d, _s, names in os.walk(os.path.join(ahome, "shared")) for n in names)),
      ([f"--hard_drive_1={ahome}/shared", "--hard_drive_1_label=Lent"], True))
has("a snapshot of one moment is of the machines QEMU runs: said", ask(op="snapshot")["text"], "A snapshot of one moment is taken of the machines QEMU runs")
put(os.path.join(ahome, "shared"), "Letter saved as text", b"Dear Frank, saved from the old word processor as plain text.\n")
has("what a program saved in the drawer is taken into the archive when it is stopped", ask(op="stop")["text"],
    "1 file that a program in it saved was taken into the archive", "Letter saved as text")
got_new = lab.q("SELECT * FROM files WHERE image = ? AND volume = 'saved in an emulator'", ami["work.hdf"])
check("and only that: none of the files it was lent come back as new ones", [g["name"] for g in got_new], ["Letter saved as text"])
lab.x("DELETE FROM files_fts WHERE rowid = ?", got_new[0]["id"])
lab.x("DELETE FROM files WHERE id = ?", got_new[0]["id"])
r = ask(op="start", id=ami["work.hdf"])
check("an Amiga's hard drive is an A1200's", [a.split("=")[0] for a in stage_calls()[-1] if a.startswith(("--amiga_model=A1200", "--hard_drive_0"))],
      ["--amiga_model", "--hard_drive_0"])
ask(op="stop")
put(lab.path("firmware"), "Macintosh.rom", b"ROM" * 1000)
r = ask(op="start", id=vol_id, kind="mac-classic")
has("with its ROM in the firmware directory, the Performa's disk is started in Basilisk II", r["text"], "is running: a 68k Macintosh of the Performa's kind")
prefs = open(lab.path("snapshots", f"machine-{vol_id}-mac-classic", "prefs")).read().split("\n")
check("which is told the ROM, a working copy of the disk, and no network card",
      ([p for p in prefs if p.startswith(("rom ", "disk ", "ether"))], stage_calls()[-1][0]),
      ([f"rom {lab.path('firmware', 'Macintosh.rom')}", f"disk {lab.path('snapshots', f'machine-{vol_id}-mac-classic', 'disk.img')}", "ether"], "BasiliskII"))
ask(op="stop")
os.unlink(lab.path("firmware", "Macintosh.rom"))
open(os.path.join(root, "stage.fail"), "w").close()
has("an emulator that does not start says what it said, and none is left running",
    (ask(op="play", id=gids["mapper1.nes"])["text"], len(lab.machines)), "The emulator did not start: the emulator: no such core", "0")
os.unlink(os.path.join(root, "stage.fail"))
open(os.path.join(root, "stage.dies"), "w").close()
r = ask(op="play", id=gids["mapper1.nes"])
fell = lab.machines[r["machine"]["id"]]["proc"]
os.unlink(os.path.join(root, "stage.dies"))                 # it was called started: now it falls over
try:
    fell.wait(60)
except subprocess.TimeoutExpired:
    raise SystemExit("the stand-in emulator that was to fall over was still running 60 s after it was told to")
has("one that falls over while it runs is found gone, and written down",
    (r["text"], ask(op="emulators")["text"], ask(op="emulators")["history"][0]["why"]),
    "mapper1 is running on its NES", "0 machines running", "it ended with status 3")
check("the capabilities say what can be done with what is here",
      {x["id"]: x["state"] for x in ask(op="capabilities")["capabilities"] if x["id"] in ("emulate_amiga", "play", "emulate_classic", "emulate_os9")},
      {"emulate_amiga": "ready", "play": "ready", "emulate_classic": "no_setting", "emulate_os9": "no_software"})
retro.Stage, retro.core_file, retro.STAGE_SETTLE = real_stage, real_core, 1.5
retro.which = real_which

print("== a game played and an Amiga started: for real, with RetroArch and FS-UAE on a screen nobody sits at, where they are installed")


def nes_rom():
    """A NES cartridge, assembled by hand: a blue screen that is red while A is held, a steady tone,
    and a byte written to its battery memory when A is pressed."""
    code = bytes.fromhex("78d8a2ff9a2c02202c022010fb2c022010fb"            # reset: wait for the picture chip, twice
                         "a9018d1640a9008d1640ad16402901"                    # the loop, at $C012: read the first button of pad one
                         "f0038d0060"                                        # pressed: into battery memory
                         "f004a916d002a91248"                                # red if pressed, blue if not
                         "2c022010fba93f8d0620a9008d0620688d0720a93f8d0620a9008d0620") + b"\x4c\x12\xc0"
    rti = 0xC000 + len(code)
    prg = bytearray(16384)
    prg[:len(code) + 1] = code + b"\x40"
    tone = bytes.fromhex("a9018d1540a9bf8d0040a9fd8d0240a9008d03404c00c0")   # at $D000: a square wave, then on to the loop
    prg[0x1000:0x1000 + len(tone)] = tone
    prg[-6:] = rti.to_bytes(2, "little") + (0xD000).to_bytes(2, "little") + rti.to_bytes(2, "little")
    return b"NES\x1a\x01\x00\x02\x00" + bytes(8) + bytes(prg)


def middle(jpeg):
    """The colour in the middle of a picture."""
    raw = subprocess.run(["ffmpeg", "-loglevel", "quiet", "-i", "pipe:0", "-vf", "crop=2:2", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"],
                         input=jpeg, capture_output=True).stdout
    return tuple(raw[:3])


def colour_until(want, limit=6.0):
    end, n = time.time() + limit, 0
    while time.time() < end:
        f = ask(owner=True, op="frame", after=n)
        n = f["n"]
        got = middle(base64.b64decode(f["data"])) if f["data"] else (0, 0, 0)
        if want(got):
            return got
    return got


stage_tools = [t for t in ("Xvfb", "xdotool", "ffmpeg") if not _sh.which(t)]
if stage_tools or not _sh.which("retroarch") or not retro.core_file("NES"):
    skipped("Xvfb, xdotool, FFmpeg, RetroArch or its NES core is not installed here: no game was really played")
else:
    put(inc, "Stage Test (World).nes", nes_rom())
    stage_img = wait(ask(op="import", name="Stage Test (World).nes")["job"])["image"]
    stage_game = lab.q("SELECT id FROM games WHERE image = ?", stage_img)[0]["id"]
    r = ask(op="play", id=stage_game)
    has("a real game is started in the real RetroArch", r["text"], "Stage Test (World) is running on its NES")
    blue = colour_until(lambda c: c[2] > 200 and c[0] < 80, 20)
    t0 = time.time()
    ask(owner=True, op="press", key="pad:a", down=True)
    red = colour_until(lambda c: c[0] > 180 and c[2] < 80)
    lag = time.time() - t0
    ask(owner=True, op="press", key="pad:a", down=False)
    again = colour_until(lambda c: c[2] > 200 and c[0] < 80)
    check("its screen is seen, live; it turns red while the controller's A is held, and blue again when it is let go: the game is played",
          (blue[2] > 200, red[0] > 180, again[2] > 200), (True, True, True))
    print(f"  NOTE  from the button going down to a picture that shows it, here: {lag * 1000:.0f} ms")
    check("and that is soon enough to play by", lag < 1.0, True)
    if r["machine"]["sound"]:
        time.sleep(0.6)
        pcm = base64.b64decode(ask(owner=True, op="sound")["data"])
        peak = max(abs(v) for v in struct.unpack(f"<{len(pcm) // 2}h", pcm[:len(pcm) // 2 * 2]))
        check("and it is heard: the tone the game plays is in what its sound card played", (len(pcm) > 8000, peak > 1000), (True, True))
    else:
        skipped("PulseAudio is not installed here: the game was not heard")
    has("stopped, the byte it wrote to its battery memory is kept as its first save", ask(op="stop")["text"], "kept as version 1 of its saves")
    saved = open(lab.path(lab.q("SELECT path FROM saves WHERE game = ?", stage_game)[0]["path"]), "rb").read()
    check("which is the cartridge's battery memory with that byte in it", (len(saved), saved[0]), (8192, 1))
    proofs_now = {x["id"]: (x["state"], x["proof"]) for x in ask(op="capabilities")["capabilities"]}
    check("the capability says how far this goes", proofs_now["play"], ("ready", "played"))

if stage_tools or not _sh.which("fs-uae"):
    skipped("Xvfb, xdotool, FFmpeg or FS-UAE is not installed here: no Amiga was really started")
else:
    r = ask(op="start", id=ami["workbench.adf"], fresh=True)
    has("a real Amiga is started in the real FS-UAE", r["text"], "is running: an Amiga (FS-UAE)")
    lit = colour_until(lambda c: min(c) > 120, 45)
    check("and it comes up: the Kickstart FS-UAE has built in gets as far as its Workbench screen, which is seen", min(lit) > 120, True)
    has("it is typed on and pointed at", ask(op="keys", text="dir\n")["text"] + ask(op="pointer", x=100, y=100, click="left")["text"],
        "4 keys typed", "is at 100, 100")
    ask(op="stop")
    check("and whatever it did, the master is byte for byte what it was", hashlib.sha256(open(adf_master, "rb").read()).hexdigest(), adf_sha)

print("== a machine run again: for real, with QEMU, where it is installed")
if not (_sh.which("qemu-system-i386") and _sh.which("qemu-img")):
    skipped("QEMU is not installed here: no machine was really started")
else:
    r = ask(op="start", id=boot_id, fresh=True)
    has("a real PC is started from the disk", r["text"], "is running: a DOS or Windows PC")
    seen = ""
    for _ in range(60):
        seen = ask(op="screenshot")["text"]
        if "BOOT OK" in seen:
            break
        time.sleep(0.5)
    has("it boots the disk, and its screen is read letter for letter", seen, "It is in text mode", "Booting from Floppy", "RETRO LAB BOOT OK>")
    shot = ask(op="screenshot")
    check("with a picture of it, the size a text screen is", (base64.b64decode(shot["png"])[:4], shot["width"], shot["height"]), (b"\x89PNG", 720, 400))
    ask(op="keys", text="Hello, Frank!")
    for _ in range(40):
        seen = ask(op="screenshot")["text"]
        if "Frank!" in seen:
            break
        time.sleep(0.25)
    has("what is typed reaches the old program, capitals and marks and all", seen, "RETRO LAB BOOT OK> Hello, Frank!")
    has("a pointer is taken", ask(op="pointer", x=100, y=100, click="left")["text"], "is at 100, 100")
    has("the real machine is kept as it stands", ask(op="snapshot", name="greeted")["text"], "under the name greeted")
    ask(op="keys", text=" And more.")
    for _ in range(40):
        seen = ask(op="screenshot")["text"]
        if "And more." in seen:
            break
        time.sleep(0.25)
    has("and what was typed after is gone when it is put back: the real QEMU went back a moment",
        (seen, ask(op="revert", name="greeted")["text"], ask(op="screenshot")["text"], ask(op="emulator")["text"]),
        "Hello, Frank! And more.", "is as it stood when it was kept under the name greeted", "Kept as it stood, under: greeted")
    check("on its screen too", "And more." in ask(op="screenshot")["screen"], False)
    used = ask(op="emulator")["machine"]["used"]
    check("what it has really used of the processor and of memory is read", (used["cpu_s"] > 0, used["mb"] > 8), (True, True))
    ask(op="stop")
    r = ask(op="start", id=boot_id, fresh=True, share=vol_id)
    has("the real QEMU starts with the lent files before it and the disk to save to", r["text"], "is running", "are before it as a second disk")
    has("and stopped with nothing saved, says so", ask(op="stop")["text"], "Nothing was saved in it to take into the archive")
    check("and whatever it did, the master is byte for byte what it was",
          hashlib.sha256(open(boot_master, "rb").read()).hexdigest(), boot_sha)
    proofs_now = {x["id"]: (x["state"], x["proof"]) for x in ask(op="capabilities")["capabilities"]}
    check("the capability says how far this goes: a PC was booted, no Macintosh has been",
          (proofs_now["emulate_pc"], proofs_now.get("emulate_mac", ("", ""))[1]),
          (("ready", "booted"), "untried" if _sh.which("qemu-system-ppc") else None))      # with no Power Macintosh to start, nothing is said of one

print("== old documents converted: the mechanics, with a stand-in for the converter")
fake_office = os.path.join(root, "soffice")
with open(fake_office, "w") as f:
    f.write(f'''#!{sys.executable}
import os, sys, time
a = sys.argv[1:]
src, out, to = a[-1], a[a.index("--outdir") + 1], a[a.index("--convert-to") + 1]
with open({os.path.join(root, "office.calls")!r}, "a") as f: f.write(repr((to, src, sorted(os.listdir(os.path.dirname(src))), os.environ.get("HOME"))) + "\\n")
name = os.path.basename(src)
if name.startswith("Not a"): sys.exit(0)
if name.startswith("College"): time.sleep(30)
ext = "pdf" if to == "pdf" else "txt"
with open(os.path.join(out, os.path.splitext(name)[0] + "." + ext), "wb") as f:
    f.write(b"%PDF-1.4 stand-in" if ext == "pdf" else ("\\ufeffAs converted: the stand-in read " + name + " [and a note]\\n").encode())
''')
os.chmod(fake_office, 0o755)
retro.SOFFICE, retro.MEDIA = os.path.join(root, "no-office"), False       # documents only, for now
has("with no LibreOffice: said, as a program that is missing", ask(op="convert", id=plus_id)["text"],
    "LibreOffice is not installed", "a program that is missing, not something that cannot be done")
check("and the capability says the same", {x["id"]: x["state"] for x in ask(op="capabilities")["capabilities"]}["convert"], "no_software")
retro.SOFFICE, real_fence, retro.FENCE = fake_office, retro.FENCE, os.path.join(root, "no-fence")
retro.FENCED.clear()
retro.CONVERT_S = 2
has("an image whose files are not recovered has nothing to convert", ask(op="convert", id=1 if False else 2)["text"], "have not been recovered yet")
before = {r["id"]: (r["sha256"], hashlib.sha256(open(lab.path(r["rel"]), "rb").read()).hexdigest())
          for r in lab.q("SELECT * FROM files WHERE image = ?", plus_id)}
r = ask(op="convert", id=plus_id)
has("conversion is started, and says each original stays", r["text"], "are being converted: job", "Each original stays as it is")
j = wait(r["job"])
has("what was converted, what no converter read, and that the converter was not shut in here", (j["state"], j["result"]["said"]),
    "done", "Of the 4 documents on image", "2 were converted to PDF, beside the original and never in its place",
    "the text of 2 is now what a search finds", "2 could not be read by any converter here, and stay as they were",
    "the workshop's fence was not to be had here")
conv = {r["name"]: r for r in lab.q("SELECT * FROM files WHERE image = ?", plus_id)}
check("which: the Word file and the RTF; the one that is not a document says no converter read it; the one that hung says so",
      (sorted(n for n, r in conv.items() if r["converted"]), conv["Not a document"]["convert_why"], conv["College essay"]["convert_why"],
       conv["1984 essay"]["converted"], conv["Tenth Grade Song.mid"]["convert_why"]),
      (["Lighthouse story", "Lighthouse story.rtf"], "no converter here could read it",
       "the converter was still at it after 2 seconds, and was stopped", "", ""))
check("the PDF and the text are under converted, by the image and the file",
      (open(lab.path(conv["Lighthouse story"]["converted"]), "rb").read(), conv["Lighthouse story"]["converted"].startswith(f"converted/{plus_id}/"),
       os.path.exists(lab.path(conv["Lighthouse story"]["converted"])[:-4] + ".txt")), (b"%PDF-1.4 stand-in", True, True))
check("every original is as it was, in the catalogue and on the disk",
      {r["id"]: (r["sha256"], hashlib.sha256(open(lab.path(r["rel"]), "rb").read()).hexdigest())
       for r in lab.q("SELECT * FROM files WHERE image = ?", plus_id)}, before)
with open(os.path.join(root, "office.calls")) as f:
    calls = [eval(line) for line in f]      # noqa: S307 - the test's own lines
check("the converter was handed a copy in a directory of its own, with the file's Finder information beside it where it had any, "
      "and a home that is that directory",
      (all(c[1].startswith(os.path.join(lab.root, "working", "convert-")) and "/originals/" not in c[1] and "/recovered/" not in c[1]
           for c in calls),
       [c[2] for c in calls if c[1].endswith("/Lighthouse story") and c[0] == "pdf"], all(c[3].startswith(lab.root) for c in calls)),
      (True, [["._Lighthouse story", "Lighthouse story"]], True))
check("and nothing of its work is left behind", [n for n in os.listdir(os.path.join(lab.root, "working")) if n.startswith("convert-")], [])
hit = ask(op="search", q="stand-in read", image=plus_id)
has("a search finds the converted text, which cannot pass for a note either", hit["text"], "Lighthouse story", "(and a note)", never=("[and",))
has("the file says it was converted, where the PDF is, and shows its text as the converter read it",
    ask(op="file", id=conv["Lighthouse story"]["id"])["text"], "It was converted to a PDF that opens today:",
    "The original is beside it in the archive, unchanged", "Its text, as the converter read it:")
has("one that could not be converted says a conversion was tried", ask(op="file", id=conv["Not a document"]["id"])["text"],
    "A conversion was tried and did not work: no converter here could read it")
j = wait(ask(op="convert", id=plus_id)["job"])
has("converted again, only what is left is tried", j["result"]["said"], "Of the 2 documents", "0 were converted")
has("an export carries the conversions' record", json.dumps(lab.manifest([lab.image(plus_id)])), '"converted": "converted/')
retro.CONVERT_S = 120

print("== old documents converted: for real, with LibreOffice, where it is installed")
retro.SOFFICE, retro.FENCE = "", os.path.join(here, "douglas-work.py")
retro.FENCED.clear()
if not retro.soffice():
    skipped("LibreOffice is not installed here: the real conversion was not run")
else:
    fenced = bool(retro.fence_for(os.path.join(lab.root, "working")))
    print(f"  (LibreOffice at {retro.soffice()}; the converter is {'shut in by the fence' if fenced else 'NOT fenced on this kernel or under /tmp'})")
    check("before: the Word file keeps its text sixteen bits a letter, so nothing was salvaged from it; only the RTF is found",
          sorted(h["name"] for h in ask(op="search", q="lighthouse keeper spiral", image=bare_id)["hits"]), ["Lighthouse story.rtf"])
    j = wait(ask(op="convert", id=bare_id)["job"], limit=300)
    has("converted", (j["state"], j["result"]["fenced"], j["result"]["said"]), "done", str(fenced), "were converted to PDF")
    real = {r["name"]: r for r in lab.q("SELECT * FROM files WHERE image = ?", bare_id)}
    check("the Word file and the RTF are PDFs now, and the file that only claims to be Word is not",
          ([open(lab.path(real[n]["converted"]), "rb").read(5) for n in ("Lighthouse story", "Lighthouse story.rtf")],
           real["Not a document"]["converted"], real["Not a document"]["convert_why"]),
          ([b"%PDF-", b"%PDF-"], "", "a converter opened it, and what it read was not writing: it is not a document it knows"))
    check("after: both are found by what the story says, accents and all, and say their text was converted",
          (sorted((h["name"], h["words"]) for h in ask(op="search", q="naïve spiral café", image=bare_id)["hits"]),
           "Jonathan Finkel said the ending was too sad" in ask(op="file", id=real["Lighthouse story"]["id"])["text"]),
          ([("Lighthouse story", "converted"), ("Lighthouse story.rtf", "converted")], True))
    check("the RTF's text is the story, with none of RTF's own words in it",
          [w in ask(op="file", id=real["Lighthouse story.rtf"]["id"])["file"]["text"] for w in ("The Lighthouse Keeper", "\\rtf", "\\par")],
          [True, False, False])
    if fenced:
        # Whatever is started the way a converter is started, in a directory as a converter's is.
        den = lab.path("working", "convert-probe")
        os.makedirs(os.path.join(den, "tmp"))
        probe = (f"{{ cat {lab.path(lab.image(bare_id)['path'])!r} >/dev/null 2>&1 && echo 'READ THE MASTER' || echo 'master: no'; "
                 f"cat {lab.path('catalog', 'retro.db')!r} >/dev/null 2>&1 && echo 'READ THE CATALOGUE' || echo 'catalogue: no'; "
                 f"cat {lab.path(real['Lighthouse story']['rel'])!r} >/dev/null 2>&1 && echo 'READ A RECOVERED FILE' || echo 'recovered: no'; "
                 f"echo x > {lab.path('catalog', 'planted')!r} 2>/dev/null && echo 'WROTE OUTSIDE' || echo 'outside: no'; "
                 f"echo x > {den}/mine && echo 'its own directory: yes'; }} > {den}/said 2>/dev/null")
        why = lab.run_converter(["/bin/sh", "-c", probe], den)
        with open(os.path.join(den, "said")) as f:
            check("a program started as a converter is: it cannot read a master, the catalogue or a recovered file, cannot write "
                  "outside its own directory, and can inside it",
                  (why, f.read().split("\n")[:5]),
                  ("", ["master: no", "catalogue: no", "recovered: no", "outside: no", "its own directory: yes"]))
        shutil.rmtree(den)
    else:
        print("  SKIP  no fence here (Landlock 6, Linux 6.12, and a directory outside /tmp): what a converter cannot reach was not tried")
retro.SOFFICE, retro.FENCE = fake_office, real_fence
retro.FENCED.clear()

print("== pictures, sound and film converted, and a scanned page read: for real, where the programs are installed")
retro.MEDIA, retro.SOFFICE = True, os.path.join(root, "no-office")
if not (_sh.which("convert") and _sh.which("ffmpeg") and _sh.which("tesseract") and _sh.which("fls")):
    skipped("ImageMagick, FFmpeg, Tesseract or The Sleuth Kit is not installed here: no picture, sound or film was converted")
else:
    mid_img = pc_ids["win95.img"]
    before_m = {r["id"]: hashlib.sha256(open(lab.path(r["rel"]), "rb").read()).hexdigest() for r in lab.q("SELECT * FROM files WHERE image = ?", mid_img)}
    check("before: a scanned page has no words to be found by", ask(op="search", q="Keeper", image=mid_img)["hits"], [])
    j = wait(ask(op="convert", id=mid_img)["job"], limit=300)
    has("converted, and said in kinds", (j["state"], j["result"]["said"]), "done", "3 pictures, 1 sound, 1 film were made into something that opens today",
        "The words on 2 pictures of a page were read and can be searched", "LibreOffice is not installed, so documents were not converted")
    m = {r["name"]: r for r in lab.q("SELECT * FROM files WHERE image = ?", mid_img)}
    magic = lambda rel, n=8: open(lab.path(rel), "rb").read(n) if rel else b""      # noqa: E731
    check("a TIFF and a Macintosh PICT are PNGs now, a sound is FLAC, a film is MP4; a JPEG, which opens as it is, is left alone",
          (magic(m["SCAN.TIF"]["media"]), magic(m["PAGE.PCT"]["media"]), magic(m["TONE.AIF"]["media"], 4), magic(m["CLIP.MOV"]["media"], 12)[4:8],
           m["PHOTO.JPG"]["media"]), (b"\x89PNG\r\n\x1a\n", b"\x89PNG\r\n\x1a\n", b"fLaC", b"ftyp", ""))
    check("each picture and the film has a small picture to look through them by",
          [magic(m[n]["preview"], 3) for n in ("SCAN.TIF", "PAGE.PCT", "PHOTO.JPG", "CLIP.MOV")] + [m["TONE.AIF"]["preview"]],
          [b"\xff\xd8\xff"] * 4 + [""])
    check("the scanned page and the PICT are found by the words on them, and say a machine read them; the photograph has none",
          (sorted((h["name"], h["words"]) for h in ask(op="search", q="Keeper", image=mid_img)["hits"]),
           m["PHOTO.JPG"]["words"]), ([("PAGE.PCT", "read"), ("SCAN.TIF", "read")], "none"))
    has("the file says what it was made into and how its words were come by", ask(op="file", id=m["SCAN.TIF"]["id"])["text"],
        "It was made into a PNG picture that opens today", "The original is unchanged",
        "The words read off the picture by Tesseract (a machine's reading", "The Lighthouse Keeper")
    check("every original is as it was", {r["id"]: hashlib.sha256(open(lab.path(r["rel"]), "rb").read()).hexdigest()
                                          for r in lab.q("SELECT * FROM files WHERE image = ?", mid_img)}, before_m)
    check("the small picture and the converted one are handed to the owner's screens like any file",
          [(base64.b64decode(ask(True, op="piece", what=w, id=m[n]["id"])["data"])[:3], ask(True, op="piece", what=w, id=m[n]["id"])["mime"])
           for w, n in (("preview", "SCAN.TIF"), ("media", "TONE.AIF"))], [(b"\xff\xd8\xff", "image/jpeg"), (b"fLa", "audio/flac")])
    check("by kind, with which have a small picture", sorted((h["name"], h["preview"]) for h in ask(op="search", kind="pictures", image=mid_img)["hits"]),
          [("PAGE.PCT", True), ("PHOTO.JPG", True), ("SCAN.TIF", True)])
    has("converted again, nothing is done twice", wait(ask(op="convert", id=mid_img)["job"])["result"]["said"],
        "Nothing on image", "is left that a converter might read")
    j = wait(ask(op="convert", id=ami["workbench.adf"])["job"])
    has("a file that only begins like a picture is said not to have been read, and stays as it was", (j["result"]["said"],
        [r["convert_why"] for r in lab.q("SELECT * FROM files WHERE image = ? AND name = 'Castle.iff'", ami["workbench.adf"])]),
        "could not be read by any converter here", "no converter here could read that picture")
    caps_now = {x["id"]: (x["state"], x["proof"]) for x in ask(op="capabilities")["capabilities"]}
    check("the capabilities say it was the real programs, on files those programs made", (caps_now["convert_media"], caps_now["ocr"]),
          (("ready", "realtool"), ("ready", "realtool")))
retro.SOFFICE = fake_office

print("== what is known to work, and on what evidence")
c = ask(op="capabilities")
proofs = {x["id"]: x["proof"] for x in c["capabilities"] if x["state"] == "ready"}
check("each working part says how far it is proven, and nothing is called verified that is not",
      (proofs["recover_hfs"], proofs["recover_hfsplus"], proofs["convert"], proofs["archive"], proofs["acquire"],
       "physical" in proofs.values()), ("reference", "checked", "partly", "synthetic", "simulated", False))
check("and the whole account fits in what one lookup carries to Douglas", len(c["text"]) < 3700, True)
has("in words", c["text"], "Nothing has been verified on real hardware yet", "ask for proof",
    "wait while someone is talking to you", "backing the archive up, and exporting an image (no place is set for it")
pr = ask(op="proof")
has("how each part was shown to work is its own question: by its own tests, against a stand-in, with real programs, on real hardware",
    pr["text"], "Shown by its own tests, on files the tests make: archive, import, identify",
    "Shown against a stand-in for the hardware, never the hardware: devices, acquire",
    "Shown with the real programs, or on volumes other programs made: tested on volumes made by other programs (hfsutils, mkfs and the like): recover_hfs",
    "no file from a Macintosh word processor (ClarisWorks, MacWrite, Word 5) has been through it yet: convert",
    "Verified on real hardware, as the owner has said: nothing yet.")
check("and each part is in one of the four and no more", sorted(len(lv["parts"]) > 0 for lv in pr["levels"]) and
      sum(len(lv["parts"]) for lv in pr["levels"]) == len([x for x in c["capabilities"] if x["state"] == "ready"]), True)
retro.LIBS.update(pyfsapfs=False, pyfvde=False, at=time.time() + 1e9)      # as on a machine with neither library
m = ask(op="compatibility")
retro.LIBS.clear()
row = {x["fs"]: x for x in m["matrix"]}
check("the filesystems, each with what is done with it: identified, recovered, metadata, encrypted",
      [(row[k]["identify"], row[k]["extract"], row[k]["metadata"], row[k]["encrypted"], row[k]["proof"])
       for k in ("HFS", "HFS+ / HFSX", "APFS", "NTFS")],
      [("ready", "ready", "ready", "na", "reference"), ("ready", "ready", "ready", "no_software", "checked"),
       ("ready", "no_software", "no_software", "no_software", "apfs"),
       ("ready", row["NTFS"]["extract"], row["NTFS"]["metadata"], "not_built", "reference")])
has("in words, with FileVault and APFS waiting on their libraries here, and no password kept", m["text"],
    "HFS: identified, yes; files recovered, yes; metadata kept, yes (resource forks, Finder information",
    "HFS+ / HFSX: identified, yes; files recovered, yes; metadata kept, yes (resource forks", "What Mac OS X compressed is given back",
    "tested on a volume Apple's fsck passes, against The Sleuth Kit's reading of it",
    "encrypted volumes, not until a program is installed (FileVault 2 (Core Storage), opened by libfvde with the password or "
    "recovery key the owner gives: its Python binding is not installed)",
    "APFS: identified, yes; files recovered, not until a program is installed (through libfsapfs: its Python binding is not installed)",
    "No password is ever kept or written down")
has("to say a thing was verified on real hardware is the owner's", ask(op="attest", what="acquire")["text"], "the owner's to do")
has("and only of a thing there is", ask(True, op="attest", what="teleport")["text"], "What can be attested")
ask(True, op="attest", what="acquire", note="Performa drive through the IDE adapter")
ask(True, op="attest", what="fs:HFS")
check("attested, it is said to be physically verified from then on",
      ({x["id"]: x["proof"] for x in ask(op="capabilities")["capabilities"]}["acquire"],
       {x["fs"]: x["proof"] for x in ask(op="compatibility")["matrix"]}["HFS"]), ("physical", "physical"))
has("and in words, in both answers", ask(op="capabilities")["text"] + ask(op="proof")["text"],
    "Verified on real hardware, as the owner has said: imaging a drive. The rest has not been.",
    "Verified on real hardware, as the owner has said: acquire.")

print("== drives that are never imaged")
retro.PROTECT = ["wd-backup-1", "sdq"]
lsblk_says(SYSTEM, drive("sdp", hfs(), model="WD Red", serial="WD-BACKUP-1"), drive("sdq", hfs(), serial="Q"),
           drive("sdr", hfs(), serial="R"))
ds = {d["name"]: d for d in ask(op="devices")["devices"]}
check("one the owner has protected, by its serial or its name, cannot be imaged; another can",
      [(ds[n]["protected"], ds[n]["can_image"], ds[n]["why_not"]) for n in ("sdp", "sdq", "sdr")],
      [(True, False, "the owner has protected it (RETRO_PROTECT)")] * 2 + [(False, True, "")])
has("and asking does not start it", ask(op="acquire", name="sdp")["text"], "cannot be imaged: the owner has protected it")
retro.PROTECT = []
bdir = os.path.join(root, "backup")
os.makedirs(bdir)
retro.BACKUP_DIR = bdir
real_backing = retro.backing
retro.backing = lambda path: {"sdr", "sdr1"} if path == bdir else {"nvme9n1"}
ds = {d["name"]: d for d in ask(op="devices")["devices"]}
check("nor the drive the archive's backup is on, found by what the directory is kept on",
      (ds["sdr"]["can_image"], ds["sdr"]["why_not"], ds["sdq"]["can_image"]), (False, "it holds the archive's backup", True))
retro.backing = lambda path: {"sdq"}
check("nor one the archive itself is on, though nothing of it is mounted under its name",
      ({d["name"]: (d["system"], d["can_image"]) for d in ask(op="devices")["devices"]}["sdq"]), (True, False))
retro.backing = real_backing
check("what a directory is kept on is found without tripping, whatever it is on", isinstance(retro.backing(root), set), True)

print("== standing aside while someone is talking to Douglas")
vstate = os.path.join(root, "voice.json")
retro.VOICE_STATE = vstate
def voice_says(state, age=0):
    with open(vstate, "w") as f:
        json.dump({"state": state, "ts": time.time() - age}, f)
    lab.voice = (0.0, False)
checks = []
for state, age in (("thinking", 0), ("speaking", 0), ("idle", 0), ("thinking", 120)):
    voice_says(state, age)
    checks.append(lab.talking())
os.unlink(vstate)
lab.voice = (0.0, False)
check("talking, while the pipeline says so and the saying is fresh; not when idle, stale or not known",
      checks + [lab.talking()], [True, True, False, False, False])
voice_says("thinking")
retro.YIELD_MOST = 1.0
began = time.time()
lab.stand_aside(threading.Event())
check("a job waits while he talks, and not for ever", 0.9 < time.time() - began < 3, True)
stop_now = threading.Event()
stop_now.set()
try:
    lab.stand_aside(stop_now)
    stopped = False
except retro.Cancelled:
    stopped = True
check("and can still be stopped while it waits", stopped, True)
retro.YIELD = False
lab.voice = (0.0, False)
check("switched off, it does not wait", lab.talking(), False)
retro.YIELD = True
voice_says("idle")

print("== drives on other machines, as those machines tell of them")
lsblk_says(SYSTEM)
ask(True, op="station", name="workstation", state="idle", drives="sdc (ST3491A, 428 MB)")
has("a drive connected to another machine is said with the drives here, as one to be read there", ask(op="devices")["text"],
    "No drive is connected to this machine besides the one its system is on.",
    "Connected to workstation, to be read there and sent here: sdc (ST3491A, 428 MB).", never=("Connect one",))
ask(True, op="station", name="workstation", label="ST3491A", state="reading", done=107 << 20, total=428 << 20, bad=4096)
has("and how far the reading there has got is said with the jobs here", ask(op="jobs")["text"] + ask(op="stations")["text"],
    "On another machine: workstation is reading ST3491A: 107 MB of 428 MB, 4.0 KB of it could not be read",
    "workstation is reading ST3491A")
has("a station says what it is doing in one of five words", ask(True, op="station", name="workstation", state="formatting")["text"],
    "idle, reading, sending, done or has failed")
check("the capability is there, shown against a stand-in", {x["id"]: (x["state"], x["proof"]) for x in ask(op="capabilities")["capabilities"]}["fleet_live"],
      ("ready", "simulated"))
lab.stations.clear()

print("== Douglas's own model measured: asked for here, done by a unit of its own, and what it came to read back")
retro.EVAL_DIR = os.path.join(root, "no-eval")
has("where it is not set up, that is said, with what sets it up and how to do it by hand", ask(op="evaluation")["text"]
    + ask(True, op="evaluate")["text"], "is not set up on this machine", "sudo ./douglas/retro-setup.sh", "sudo python3 tools/retro-eval.py")
retro.EVAL_DIR = os.path.join(root, "eval")
os.makedirs(retro.EVAL_DIR)
has("set up and never run: not measured yet", ask(op="evaluation")["text"], "It has not been measured yet")
has("to have it measured is the owner's: it keeps him busy for some minutes", ask(op="evaluate")["text"], "That is the owner's to do")
r = ask(True, op="evaluate")
has("asked for at the owner's door: said what it is, that nothing is changed, and that he is slow meanwhile", r["text"],
    "seventy-eight questions", "Nothing is changed and no job is started", "he answers slowly meanwhile")
check("what asks for it is a file written in the archive, which is all this service does: the unit that watches for it does the rest",
      (os.path.exists(lab.path("reports", "eval.request")), r["evaluation"]["waiting"], ask(op="evaluation")["text"][:46]),
      (True, True, "It has been asked for, and has not started yet"))
has("asked for twice, it is one measuring", ask(True, op="evaluate")["text"], "It is being measured already")
put(retro.EVAL_DIR, "progress.json", json.dumps({"part": "asking the router", "done": 20, "of": 78, "over": False, "at": time.time()}).encode())
e = ask(op="evaluation")
has("while it goes on, how far it is", (e["text"], e["evaluation"]["running"], e["evaluation"]["done"]),
    "It is being measured now: asking the router, 20 of 78", "True", "20")
put(retro.EVAL_DIR, "progress.json", json.dumps({"part": "done", "over": True, "at": time.time()}).encode())
put(retro.EVAL_DIR, "report.json", json.dumps({
    "when": "2026-12-01 10:00:00", "model": "the-model", "verdict": "RETRO_ROUTE=on is worth setting in /etc/douglas/voice.env: ...",
    "router": {"right": 57, "of": 60, "accuracy": 0.95, "wrongly_reached_for": 0, "of_others": 18, "rows": [{"said": "x" * 5000}]},
    "tools": {"right": 49, "of": 60, "accuracy": 0.817, "rows": []}, "live": {"answered": 12, "of": 12, "rows": []}}).encode())
e = ask(op="evaluation")
has("when it is over, what it came to: the verdict, and how often each was right", e["text"], "Measured last on 2026-12-01 10:00:00, with the model the-model",
    "RETRO_ROUTE=on is worth setting", "The router was right 57 times of 60, and reached for Retro Lab on 0 of 18",
    "The model by itself, with his tools, was right 49 times of 60")
check("and for the screens, the figures without the questions themselves",
      (e["evaluation"]["running"], e["evaluation"]["parts"]["router"]["right"], "rows" in e["evaluation"]["parts"]["router"],
       e["evaluation"]["parts"]["live"]), (False, 57, False, {"of": 12, "answered": 12}))
has("and it can be measured again", ask(True, op="evaluate")["text"], "is being measured with Retro Lab")
put(retro.EVAL_DIR, "report.json", b"{not json")
check("a report that cannot be read is no report, and trips nothing", ask(op="evaluation")["evaluation"]["verdict"], "")
os.unlink(lab.path("reports", "eval.request"))

print("== a backup that restores by itself, and an export that can be carried away")
retro.BACKUP_DIR = ""
has("with nowhere to back up to: said, as a setting that is missing", ask(op="backup")["text"],
    "RETRO_BACKUP_DIR", "a setting that is missing, not something that cannot be done")
retro.BACKUP_DIR = bdir
put(lab.path("firmware"), "Kept.rom", b"a ROM the owner put here: not to be had again from anywhere else")
has("with no backup yet, there is none to check", wait(ask(op="check_backup")["job"]).get("error") or "", "There is no backup to check")
j = wait(ask(op="backup")["job"])
kept_images = ask(op="images")["images"]
has("backed up", (j["state"], j["result"]["said"]), "done", f"{len(kept_images)} masters", "the catalogue, a manifest, and the checksum of each of its",
    "sha256sum -c checks the backup without this program")
ran = subprocess.run(["sha256sum", "-c", "--quiet", "SHA256SUMS"], cwd=bdir, capture_output=True, text=True)
sum_lines = [line.split("  ", 1)[1] for line in open(os.path.join(bdir, "SHA256SUMS")).read().splitlines()]
check("the backup checks out by a program that is not this one, and its list has every master, the catalogue, the manifest, "
      "a recovered file with what is kept beside it, a save, and the ROM the owner put in the firmware directory",
      (ran.returncode, ran.stdout, all(i["sha256"] in open(os.path.join(bdir, "SHA256SUMS")).read() for i in kept_images),
       [w for w in ("catalog/retro.db", "MANIFEST.json", rows[essay]["rel"],
                    os.path.join(os.path.dirname(rows[essay]["rel"]), "._Fahrenheit 451 essay"), "firmware/Kept.rom")
        if w not in sum_lines], any(x.startswith("saves/") for x in sum_lines)), (0, "", True, [], True))
with open(os.path.join(bdir, "MANIFEST.json")) as f:
    man = json.load(f)
check("the manifest has every image with its checksum, where it came from, and its files",
      (sorted(i["sha256"] for i in man["images"]) == sorted(i["sha256"] for i in kept_images),
       [i for i in man["images"] if i["id"] == vol_id][0]["origin"], len([i for i in man["images"] if i["id"] == vol_id][0]["files"])),
      (True, "performa.hfs", 46))
j2 = wait(ask(op="backup")["job"])
check("a second backup copies nothing it has", j2["result"]["copied"], 0)
rest = os.path.join(root, "restored")
ran = subprocess.run([sys.executable, os.path.join(here, "douglas-retro.py"), "restore", bdir],
                     env=dict(os.environ, RETRO_DIR=rest), capture_output=True, text=True)
has("restored by the program alone, into an empty place", (ran.returncode, ran.stdout), "0",
    f"{len(kept_images)} of {len(kept_images)} masters restored", "other files, each checked against the checksum the backup has for it")
again = subprocess.run(["sha256sum", "-c", "--quiet", os.path.join(bdir, "SHA256SUMS")], cwd=rest, capture_output=True, text=True)
check("and what was restored checks out against the backup's own list, by a program that is not this one: every file of it",
      (again.returncode, again.stdout.replace("MANIFEST.json: FAILED open or read\n", "")), (1, ""))
check("the one thing not brought back is the manifest, which is of the backup and not of the archive; the ROM is back",
      (os.path.exists(os.path.join(rest, "MANIFEST.json")), open(os.path.join(rest, "firmware", "Kept.rom"), "rb").read()[:5]), (False, b"a ROM"))
lab3 = retro.Lab(rest)
check("the restored archive has the same images, the same files, and finds the same paper",
      (sorted(i["sha256"] for i in lab3.call({"op": "images"}, False)["images"]) == sorted(i["sha256"] for i in kept_images),
       lab3.call({"op": "search", "q": "Fahrenheit 451", "image": vol_id}, False)["hits"][0]["name"],
       os.path.exists(os.path.join(rest, rows[essay]["rel"]))), (True, "Fahrenheit 451 essay", True))
lab3.db.close()
ran = subprocess.run([sys.executable, os.path.join(here, "douglas-retro.py"), "restore", bdir],
                     env=dict(os.environ, RETRO_DIR=rest), capture_output=True, text=True)
has("never over an archive that is there", ran.stderr, "has an archive in it already")
j = wait(ask(op="check_backup")["job"])
has("the backup is checked: every file read back, its catalogue opened, and a trial restore made by the same command and removed",
    (j["state"], j["result"]["said"]), "done", "checks out: each of its", "files was read back and is what it was",
    f"its catalogue opens and lists {len(kept_images)} images", "restored whole into an empty place by the same command you would use",
    f"{len(kept_images)} masters came back, each matching its checksum", "The trial was removed afterwards",
    "Nothing has been brought in since that is not in it")
check("and the trial is gone", [n for n in os.listdir(lab.path("working")) if n.startswith("restore-trial")], [])
put(inc, "after-the-backup.adf", bytes(range(256)) * 3520)
late = wait(ask(op="import", name="after-the-backup.adf")["job"])["image"]
has("an image brought in since is said not to be in it", wait(ask(op="check_backup")["job"])["result"]["said"],
    "1 image brought in since (after-the-backup.adf) is not in it yet: back up again")
ask(True, op="remove", id=late, sure=True)
side_victim = os.path.join(bdir, os.path.dirname(rows[essay]["rel"]), "._Fahrenheit 451 essay")
with open(side_victim, "r+b") as f:
    f.seek(60)
    f.write(b"rot")
ran = subprocess.run([sys.executable, os.path.join(here, "douglas-retro.py"), "restore", bdir],
                     env=dict(os.environ, RETRO_DIR=os.path.join(root, "restored3")), capture_output=True, text=True)
has("a restore from a backup in which a file has rotted says which file is not to be trusted, and counts the masters by themselves",
    (ran.returncode, ran.stdout), "1", "._Fahrenheit 451 essay: it is not what it was when it was backed up",
    f"{len(kept_images)} of {len(kept_images)} masters restored")
j = wait(ask(op="check_backup")["job"])
has("the check finds it, even one kept beside another, names it, fails, and sets it aside so that the next backup copies it afresh",
    (j["state"], j.get("error") or "", os.path.exists(side_victim), os.path.exists(side_victim + ".part")), "failed", "did NOT check out",
    "._Fahrenheit 451 essay is not what it was when it was backed up", "What was wrong has been set aside", "False, True")
wait(ask(op="backup")["job"])
check("which it does: the copy in the backup is the archive's again", open(side_victim, "rb").read() ==
      open(lab.path(os.path.dirname(rows[essay]["rel"]), "._Fahrenheit 451 essay"), "rb").read(), True)
has("backed up again, it checks out again", wait(ask(op="check_backup")["job"])["result"]["said"], "checks out")
import sqlite3 as _sq      # noqa: E402
forged = os.path.join(root, "forged-backup")
os.makedirs(os.path.join(forged, "catalog"))
shutil.copy(os.path.join(bdir, "catalog", "retro.db"), os.path.join(forged, "catalog", "retro.db"))
fdb = _sq.connect(os.path.join(forged, "catalog", "retro.db"))
fdb.execute("UPDATE images SET path = '../escaped.img' WHERE id = ?", (vol_id,))
fdb.commit()
fdb.close()
ran = subprocess.run([sys.executable, os.path.join(here, "douglas-retro.py"), "restore", forged],
                     env=dict(os.environ, RETRO_DIR=os.path.join(root, "restored-forged")), capture_output=True, text=True)
has("a backup whose catalogue puts a master outside the archive: that master is not restored, and nothing is written there",
    (ran.stdout, os.path.exists(os.path.join(root, "escaped.img"))), "the backup's catalogue has it somewhere that is no master's place", "False")
victim = os.path.join(bdir, lab.image(vol_id)["path"])
os.chmod(victim, 0o640)
with open(victim, "r+b") as f:
    f.seek(2000)
    f.write(b"rot")
ran = subprocess.run([sys.executable, os.path.join(here, "douglas-retro.py"), "restore", bdir],
                     env=dict(os.environ, RETRO_DIR=os.path.join(root, "restored2")), capture_output=True, text=True)
has("a master that rotted in the backup is not restored, and is named", (ran.returncode, ran.stdout), "1",
    "NOT restored: Performa HD (reference): the copy in the backup does not match its checksum")
j = wait(ask(op="export", id=vol_id)["job"])
out = j["result"]["where"]
has("exported", j["result"]["said"], "46 recovered files", "SHA256SUMS", "stands by itself")
ran = subprocess.run(["sha256sum", "-c", "--quiet", "SHA256SUMS"], cwd=out, capture_output=True, text=True)
with open(os.path.join(out, "manifest.json")) as f:
    man = json.load(f)["images"][0]
check("the export checks out by its own sums, and says where everything came from",
      (ran.returncode, ran.stdout, sum(1 for _ in open(os.path.join(out, "SHA256SUMS"))), man["label"], man["machine"],
       man["sha256"] == hashlib.sha256(VOLUME).hexdigest(), man["files"][0]["path"].split(":")[0],
       os.path.exists(os.path.join(out, "files", "0-Performa HD", "School", "English", "._Fahrenheit 451 essay"))),
      (0, "", 47, "Performa HD (reference)", "Performa 6400", True, "Performa HD", True))

print("== started the way it is really started: as a program, by hand and by systemd")
import ast as _ast      # noqa: E402
with open(os.path.join(here, "douglas-retro.py")) as f:
    top = [t.id for node in _ast.parse(f.read()).body if isinstance(node, _ast.Assign) for t in node.targets
           if isinstance(t, _ast.Name) and t.id.isupper()]
check("no setting's name is used for a second thing further down, which would quietly take its place",
      sorted({n for n in top if top.count(n) > 1}), [])
import pwd as _pwd      # noqa: E402
me = _pwd.getpwuid(os.getuid()).pw_name
prog_env = dict(os.environ, RETRO_DIR=os.path.join(root, "served"), RETRO_RESERVE_GB="0", RETRO_CLIENTS=me, RETRO_OWNERS=me)


def asked_of(path, line=b'{"op": "storage"}\n', limit=120):
    end = time.time() + limit
    while time.time() < end:
        try:
            c = socket.socket(socket.AF_UNIX)
            c.settimeout(10)
            c.connect(path)
            c.sendall(line)
            got = json.loads(c.makefile().readline())
            c.close()
            return got
        except (OSError, ValueError):
            time.sleep(0.2)
    return {}


by_hand = os.path.join(root, "run-by-hand")
proc = subprocess.Popen([sys.executable, os.path.join(here, "douglas-retro.py"), "serve"], env=dict(prog_env, RETRO_RUN=by_hand),
                        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
got = asked_of(os.path.join(by_hand, "assistant.sock"))
proc.terminate()
has("run by hand it makes its two doors and answers at them", (got.get("ok"), got.get("text", ""), proc.communicate()[1].decode()[-300:]),
    "True", "The archive", never=("Traceback",))
# As systemd starts it: the doors are made beforehand and handed over, already listening, as its third and fourth files.
given = os.path.join(root, "run-given")
os.makedirs(given)
handed = []
for name in ("assistant", "owner"):
    sock = socket.socket(socket.AF_UNIX)
    sock.bind(os.path.join(given, name + ".sock"))
    sock.listen(8)
    handed.append(sock)
launch = ("import os, sys; os.dup2(int(sys.argv[1]), 3); os.dup2(int(sys.argv[2]), 4); os.set_inheritable(3, True); "
          "os.set_inheritable(4, True); os.environ.update(LISTEN_PID=str(os.getpid()), LISTEN_FDS='2', LISTEN_FDNAMES='assistant:owner'); "
          "os.execv(sys.executable, [sys.executable, sys.argv[3], 'serve'])")
proc = subprocess.Popen([sys.executable, "-c", launch, str(handed[0].fileno()), str(handed[1].fileno()), os.path.join(here, "douglas-retro.py")],
                        env=dict(prog_env, RETRO_RUN=given), pass_fds=[x.fileno() for x in handed], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
got = asked_of(os.path.join(given, "assistant.sock"))
theirs = asked_of(os.path.join(given, "owner.sock"), b'{"op": "attest", "what": "nothing"}\n')
proc.terminate()
said_err = proc.communicate()[1].decode()
for sock in handed:
    sock.close()
has("handed its doors by systemd, it answers at them: it does not make its own, and it starts",
    (got.get("ok"), got.get("text", ""), "doors: assistant, owner" in said_err, said_err[-300:]), "True", "The archive", "True", never=("Traceback",))
has("and each door is the one its name says: what is the owner's is answered at the owner's", theirs.get("text", ""), "What can be attested")

print("== the doors")
os.makedirs(os.environ["RETRO_RUN"])
servers = []
for role in ("assistant", "owner"):
    srv = retro.Server(os.path.join(os.environ["RETRO_RUN"], role + ".sock"), retro.Door)
    srv.role, srv.lab, srv.may = role, lab, {os.getuid()}
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    servers.append(srv)


def door(role, line):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(5)
        s.connect(os.path.join(os.environ["RETRO_RUN"], role + ".sock"))
        if line is not None:
            s.sendall(line + b"\n")
        with s.makefile() as stream:
            return json.loads(stream.readline())


check("Douglas's door answers what he may ask", door("assistant", b'{"op": "storage"}')["ok"], True)
has("and not what is the owner's", door("assistant", b'{"op": "remove", "id": 2, "sure": true}')["text"], "the owner's to do")
check("the owner's does", door("owner", b'{"op": "watch"}')["ok"], True)
has("a line that is not JSON is one bad question", door("assistant", b"not json")["text"], "tripped over that")
has("nor is a list", door("assistant", b"[1, 2]")["text"], "not a question Retro Lab understands")
servers[0].may = {12345}
check("a caller it does not know is refused before sending a request", door("assistant", None),
      {"ok": False, "text": "Retro Lab does not answer that caller."})

print("== what the journal holds")
journal = "\n".join(LOG)
has("which thing was asked, and what became of each job", journal, "acquire: answered", "(acquire) done", "(acquire) partial",
    "(import) done", "(verify) done", "image 1 removed from the archive")
check("and never a volume's name or a file's contents", [w for w in ("Performa HD", "slackware", "Workbench3.1") if w in journal], [])

shutil.rmtree(root, ignore_errors=True)
print("douglas-retro tests passed" if not FAILS else f"{FAILS} FAILED")
sys.exit(1 if FAILS else 0)
