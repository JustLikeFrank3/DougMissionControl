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


def has(name, text, *parts, never=()):
    missing = [p for p in parts if p not in str(text)] + [f"(unwanted) {p}" for p in never if p in str(text)]
    global FAILS
    FAILS += bool(missing)
    print(f"  {'FAIL' if missing else 'PASS'}  {name}: " + (
        f"missing {missing!r} in {str(text)[:900]!r}" if missing else f"got {str(text)[:110]!r}"))


root = tempfile.mkdtemp(prefix="douglas-retro-test-")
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
# it reads only what the map says is missing.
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
signal.signal(signal.SIGINT, lambda *_: (save(at[0]), sys.exit(0)))
with open(src, "rb") as i, open(dst, "r+b" if os.path.exists(dst) else "wb") as o:
    o.truncate(size)
    while at[0] < size:
        n = min(65536, size - at[0])
        i.seek(at[0]); block = i.read(n)
        if not (bad and at[0] < bad[0] + bad[1] and at[0] + n > bad[0]):
            o.seek(at[0]); o.write(block)
        at[0] += n
        if how.get("slow"): save(at[0]); time.sleep(0.05)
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


def wait(job, until=retro.OVER, limit=30):
    end = time.time() + limit
    while time.time() < end:
        j = ask(op="job", id=job)["job"]
        if j["state"] in until:
            return j
        time.sleep(0.05)
    raise SystemExit(f"job {job} never reached {until}: {j}")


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
    "Not built yet (parts of Retro Lab that are still to come, not limits of this machine)", "milestone 4",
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
for op, stone in (("search", "2"), ("files", "2"), ("start", "4"), ("games", "5")):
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
time.sleep(2.8)
p = ask(op="job", id=r["job"])
has("a running job says how far it is", p["text"], "It is under way (reading the drive)", " of 5.0 MB")
check("and how fast, with nothing of the service's own bookkeeping in it",
      (p["job"]["progress"]["rate"] > 0, [k for k in p["job"]["progress"] if k.startswith("_")]), (True, []))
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
while not os.path.exists(os.path.join(part_dir, r["job"] + ".img")):     # ddrescue has the drive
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

print("== the doors")
os.makedirs(os.environ["RETRO_RUN"])
servers = []
for role in ("assistant", "owner"):
    srv = retro.Server(os.path.join(os.environ["RETRO_RUN"], role + ".sock"), retro.Door)
    srv.role, srv.lab, srv.may = role, lab, {os.getuid()}
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    servers.append(srv)


def door(role, line):
    s = socket.socket(socket.AF_UNIX)
    s.connect(os.path.join(os.environ["RETRO_RUN"], role + ".sock"))
    s.sendall(line + b"\n")
    got = json.loads(s.makefile().readline())
    s.close()
    return got


check("Douglas's door answers what he may ask", door("assistant", b'{"op": "storage"}')["ok"], True)
has("and not what is the owner's", door("assistant", b'{"op": "remove", "id": 2, "sure": true}')["text"], "the owner's to do")
check("the owner's does", door("owner", b'{"op": "watch"}')["ok"], True)
has("a line that is not JSON is one bad question", door("assistant", b"not json")["text"], "tripped over that")
has("nor is a list", door("assistant", b"[1, 2]")["text"], "not a question Retro Lab understands")
servers[0].may = {12345}
check("a caller it does not know is told nothing", door("assistant", b'{"op": "images"}'),
      {"ok": False, "text": "Retro Lab does not answer that caller."})

print("== what the journal holds")
journal = "\n".join(LOG)
has("which thing was asked, and what became of each job", journal, "acquire: answered", "(acquire) done", "(acquire) partial",
    "(import) done", "(verify) done", "image 1 removed from the archive")
check("and never a volume's name or a file's contents", [w for w in ("Performa HD", "slackware", "Workbench3.1") if w in journal], [])

shutil.rmtree(root, ignore_errors=True)
print("douglas-retro tests passed" if not FAILS else f"{FAILS} FAILED")
sys.exit(1 if FAILS else 0)
