#!/usr/bin/env python3
"""douglas-retro: Retro Lab. Old drives, floppies and cartridges, read once
into an archive that is never changed afterwards, and what is known of them.

Runs ON DOUGLAS as its own user. Stdlib only. See docs/RETRO-LAB-PLAN.md for
where this is going and docs/adr/ for why it is built this way; this file is
milestone 1: the archive, the catalogue, the jobs, imaging a drive, and
saying what is on an image.

    douglas-retro.py serve            the service (douglas-retro.service)
    douglas-retro.py inspect FILE     what an image is, by hand: its partitions
                                      and filesystems, as the service would say it

Two doors, two kinds of caller, told apart by which door they can open:

    assistant.sock   the voice pipeline: Douglas's retro tool. He may look at
                     everything, bring an image in from the incoming
                     directory, have a drive imaged, have the archive
                     checked, and stop a job.
    owner.sock       Mission Control, through douglas-agent: all of that, and
                     what is the owner's alone: removing a master, deciding
                     what becomes of an acquisition with unreadable areas,
                     renaming, uploading an image in pieces.

One line of JSON in, one out:

    {"op": "devices"}        {"ok": true, "text": "...", "devices": [...]}

`text` is in plain words, for Douglas to answer from; the same facts are in
the other fields, for the screens. Nothing an image says (a volume's name, a
drive's model) is ever acted on: it is handed over as data, with what could
pass for anything else taken out.

The archive (RETRO_DIR):

    incoming/         where images are dropped (SFTP, a copy, an upload)
    originals/        the masters: <kind>/<aa>/<sha256>.img, read-only, and
                      .partial/ for what is still coming in
        computers/  cartridges/  optical/  floppies/
    recovery-maps/    ddrescue's map for each acquisition
    catalog/retro.db  what is known of every image, the jobs, the history
    logs/             what ddrescue said, a file a job
    working/ recovered/ converted/ saves/ machines/ roms/ firmware/
    reports/ snapshots/        made now, filled by later milestones

A master is never opened for writing by anything here. A drive is only ever
read: ddrescue is given it as its input and a file this program names, inside
the archive, as its output. Nobody who asks can say where an image goes, so
source and destination cannot be swapped. The disk the system or the archive
is on is not imaged, a mounted drive is not imaged and is not unmounted, and
there is no operation that formats, repairs or initialises anything.

Jobs (import, acquire, verify) are rows in the catalogue, run by this
program's own worker threads, a megabyte at a time. One that was running when
the service stopped is picked up when it starts: an acquisition goes on from
its recovery map.

Settings (environment; /etc/douglas/retro.env):
    RETRO_DIR           the archive                        /srv/retro-lab
    RETRO_RUN           where the doors are                /run/douglas-retro
    RETRO_WORKERS       jobs at once                                    1
    RETRO_RESERVE_GB    room always left free on the archive's disk    20
    RETRO_QUOTA_GB      the most the archive may hold; 0 for no limit   0
    RETRO_VERIFY_DAYS   a master is checked against its checksum again
                        after this many days; 0 for never              30
    RETRO_VERIFY_SOURCE 1: after a drive is imaged without an error it is
                        read a second time and compared                 1
    RETRO_MBPS          the most megabytes a second a copy may move; 0
                        for as fast as idle I/O priority lets it        0
    RETRO_DDRESCUE      GNU ddrescue                    /usr/bin/ddrescue
    RETRO_DDRESCUE_ARGS what it is run with besides the three files
                        --idirect --retry-passes=1 --mapfile-interval=5
    RETRO_LSBLK         lsblk                              /usr/bin/lsblk
    RETRO_CLIENTS, RETRO_OWNERS   users who may ask at each door, when the
                        doors are made by this program and not by systemd
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import pwd
import re
import secrets
import shutil
import signal
import socket
import socketserver
import sqlite3
import stat
import struct
import subprocess
import sys
import threading
import time
import uuid


def E(name: str, default: str = "") -> str:
    v = os.environ.get(name, "")
    return v if v != "" else default


RETRO_DIR = E("RETRO_DIR", "/srv/retro-lab")
RUN = E("RETRO_RUN", "/run/douglas-retro")
WORKERS = max(1, int(E("RETRO_WORKERS", "1")))
RESERVE = int(float(E("RETRO_RESERVE_GB", "20")) * (1 << 30))
QUOTA = int(float(E("RETRO_QUOTA_GB", "0")) * (1 << 30))
VERIFY_DAYS = float(E("RETRO_VERIFY_DAYS", "30"))
VERIFY_SOURCE = E("RETRO_VERIFY_SOURCE", "1") != "0"
MBPS = float(E("RETRO_MBPS", "0"))
DDRESCUE = E("RETRO_DDRESCUE", "/usr/bin/ddrescue")
DDRESCUE_ARGS = E("RETRO_DDRESCUE_ARGS", "--idirect --retry-passes=1 --mapfile-interval=5").split()
LSBLK = E("RETRO_LSBLK", "/usr/bin/lsblk")
CLIENTS = E("RETRO_CLIENTS", "douglas").split()
OWNERS = E("RETRO_OWNERS", "douglas").split()

KINDS = ("computers", "cartridges", "optical", "floppies")
DIRS = ("incoming", "originals", "working", "recovered", "converted", "saves", "machines", "roms", "firmware",
        "catalog", "reports", "logs", "recovery-maps", "snapshots") + tuple("originals/" + k for k in KINDS) \
    + ("originals/.partial",)
CHUNK = 1 << 20                 # what is read at a time: an image is never held in memory
FLUSH = 64 << 20                # after this much, what was copied is written out and let go of
UPLOAD_PIECE = 1 << 20          # the largest piece of an upload
JOB_ID = re.compile(r"[0-9a-f]{8}")
EVENTS_KEPT = 5000
RECENT_S = 3600.0               # how long a job that ended is "just finished" for the watch
FAILED_S = 86400.0              # how long a job that failed is said to have failed
MAC_EPOCH = 2082844800          # seconds from 1904 to 1970


def log(msg: str) -> None:
    print("douglas-retro: " + msg, flush=True)


HIDDEN = re.compile("[\x00-\x1f\x7f​-‏‪-‮⁠-⁩﻿]+")


def tidy(text, limit: int = 120) -> str:
    """Words that came off a disk or a drive (a volume's name, a model, a file
    name), as data: nothing that does not show, no square brackets (the
    pipeline's own notes are written in them), cut to size."""
    s = " ".join(HIDDEN.sub(" ", str(text if text is not None else "")).split())
    s = s.replace("[", "(").replace("]", ")")
    return s if len(s) <= limit else s[:limit - 4].rstrip() + " ..."


def amount(n) -> str:
    """A number of bytes as a person says it."""
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "an unknown amount"
    for unit, size in (("TB", 1 << 40), ("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if n >= size:
            return f"{n / size:.0f} {unit}" if n / size >= 100 else f"{n / size:.1f} {unit}"
    return f"{n:.0f} bytes"


def span(seconds) -> str:
    s = max(0, int(seconds or 0))
    if s < 90:
        return f"{s} seconds"
    if s < 5400:
        return f"{round(s / 60)} minutes"
    if s < 172800:
        return f"{s / 3600:.1f} hours"
    return f"{round(s / 86400)} days"


def day(stamp) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(stamp)) if stamp else "an unknown day"


def count(n: int, one: str, many: str = "") -> str:
    return f"{n:,} {one if n == 1 else (many or one + 's')}"


class Problem(Exception):
    """Something that was not done, in words that can be passed on."""


class Cancelled(Exception):
    pass


# ── what an image is ─────────────────────────────────────────────────────────
#
# Everything here reads a few sectors at stated offsets and believes none of
# them: every number from the image is checked against the image's size
# before it is used, and every chain is walked a bounded number of steps.

def u16(b: bytes, o: int, be: bool = False) -> int:
    return struct.unpack_from(">H" if be else "<H", b, o)[0] if len(b) >= o + 2 else 0


def u32(b: bytes, o: int, be: bool = False) -> int:
    return struct.unpack_from(">I" if be else "<I", b, o)[0] if len(b) >= o + 4 else 0


def u64(b: bytes, o: int, be: bool = False) -> int:
    return struct.unpack_from(">Q" if be else "<Q", b, o)[0] if len(b) >= o + 8 else 0


def text_of(b: bytes, coding: str = "latin-1") -> str:
    return tidy(b.split(b"\x00", 1)[0].decode(coding, "replace").strip(), 64)


def mac_day(secs: int) -> str | None:
    """A date as the Macintosh kept it (seconds from 1904), where it is one
    a Macintosh could have written."""
    t = secs - MAC_EPOCH
    return time.strftime("%Y-%m-%d", time.gmtime(t)) if 0 < t < time.time() + 86400 else None


class Img:
    """An image, or a drive, read a little at a time."""

    def __init__(self, path: str) -> None:
        self.f = open(path, "rb", buffering=0)
        self.size = self.f.seek(0, os.SEEK_END)

    def at(self, off: int, n: int) -> bytes:
        if off < 0 or off >= self.size or n <= 0:
            return b""
        try:
            self.f.seek(off)
            return self.f.read(min(n, CHUNK))
        except OSError:
            return b""

    def close(self) -> None:
        self.f.close()


AMIGA_DOS = ("OFS", "FFS", "OFS, international", "FFS, international", "OFS, directory cache",
             "FFS, directory cache", "OFS, long names", "FFS, long names")


def fs_at(img: Img, off: int, size: int) -> dict | None:
    """The filesystem that starts `off` bytes into the image, if it is one
    known here: what it is, its name where the header has one, and whether
    it is encrypted where the header says."""
    b0, b1 = img.at(off, 4096), img.at(off + 1024, 512)
    if len(b0) < 512:
        return None
    if b0[:6] == b"LUKS\xba\xbe":
        return {"fs": "LUKS", "encrypted": True, "detail": "an encrypted Linux volume"}
    if b0[3:11] == b"-FVE-FS-":
        return {"fs": "BitLocker", "encrypted": True, "detail": "an encrypted Windows volume"}
    if b0[32:36] == b"NXSB":
        bs = u32(b0, 36)
        return {"fs": "APFS", "encrypted": None,
                "detail": f"an APFS container of {amount(bs * u64(b0, 40))}" if 4096 <= bs <= 65536 else ""}
    if b0[3:11] == b"NTFS    ":
        return {"fs": "NTFS", "encrypted": False}
    if b0[3:11] == b"EXFAT   ":
        return {"fs": "exFAT", "encrypted": False}
    if b0[:4] == b"XFSB":
        return {"fs": "XFS", "label": text_of(b0[108:120]), "encrypted": False}
    if b1[:2] in (b"H+", b"HX"):
        made, files, folders = mac_day(u32(b1, 16, True)), u32(b1, 32, True), u32(b1, 36, True)
        return {"fs": "HFS+" if b1[:2] == b"H+" else "HFSX", "encrypted": False, "created": made,
                "files": files, "folders": folders,
                "detail": ("journaled, " if u32(b1, 4, True) & 0x2000 else "")
                + f"{count(files, 'file')} in {count(folders, 'folder')}"}
    if b1[:2] == b"BD":
        name = text_of(b1[37:37 + min(b1[36], 27)], "mac_roman")
        made, files, folders = mac_day(u32(b1, 2, True)), u32(b1, 84, True), u32(b1, 88, True)
        if b1[124:126] == b"H+":
            return {"fs": "HFS+", "label": name, "encrypted": False, "created": made,
                    "detail": "HFS+ inside an HFS wrapper"}
        return {"fs": "HFS", "label": name, "encrypted": False, "created": made, "files": files, "folders": folders,
                "detail": f"{count(files, 'file')} in {count(folders, 'folder')}"}
    if b1[:2] == b"\xd2\xd7":
        return {"fs": "MFS", "label": text_of(b1[37:37 + min(b1[36], 27)], "mac_roman"), "encrypted": False,
                "created": mac_day(u32(b1, 2, True)), "detail": "the first Macintosh filesystem"}
    if len(b1) >= 136 and b1[56:58] == b"\x53\xef":
        incompat = u32(b1, 96)
        kind = "ext4" if incompat & 0x2C0 else "ext3" if u32(b1, 92) & 0x4 else "ext2"
        return {"fs": kind, "label": text_of(b1[120:136], "utf-8"), "encrypted": bool(incompat & 0x10000)}
    if b0[:3] == b"DOS" and b0[3] < 8:
        return {"fs": "Amiga " + AMIGA_DOS[b0[3]].split(",")[0], "label": amiga_name(img, off, size),
                "encrypted": False, "detail": "Amiga " + AMIGA_DOS[b0[3]], "bootable": any(b0[12:64])}
    if b0[:3] in (b"PFS", b"SFS", b"muF", b"AFS"):
        return {"fs": {"PFS": "Amiga PFS", "SFS": "Amiga SFS", "muF": "Amiga muFS", "AFS": "Amiga AFS"}[
            b0[:3].decode()], "encrypted": False}
    if b0[:4] == b"KICK":
        return {"fs": "Kickstart", "encrypted": False, "detail": "an Amiga Kickstart disk"}
    fat = fat_at(b0)
    if fat:
        return fat
    if img.at(off + 32769, 5) == b"CD001":
        return {"fs": "ISO 9660", "label": text_of(img.at(off + 32808, 32)), "encrypted": False}
    if img.at(off + 4086, 10) in (b"SWAPSPACE2", b"SWAP-SPACE"):
        return {"fs": "Linux swap", "encrypted": False}
    if img.at(off + 512, 8) == b"LABELONE":
        return {"fs": "LVM", "encrypted": None, "detail": "a Linux LVM physical volume"}
    if img.at(off + 65600, 8) == b"_BHRfS_M":
        return {"fs": "Btrfs", "encrypted": False}
    return None


def fat_at(b: bytes) -> dict | None:
    """FAT12, 16 or 32, told apart the way the specification does: by how
    many clusters there are, never by the label in the boot sector."""
    if len(b) < 512 or b[510:512] != b"\x55\xaa" or b[0] not in (0xEB, 0xE9):
        return None
    bps, spc, reserved, fats = u16(b, 11), b[13], u16(b, 14), b[16]
    if bps not in (512, 1024, 2048, 4096) or spc == 0 or spc & (spc - 1) or not reserved or fats not in (1, 2):
        return None
    roots, total, per = u16(b, 17), u16(b, 19) or u32(b, 32), u16(b, 22) or u32(b, 36)
    if not total or not per:
        return None
    clusters = (total - (reserved + fats * per + (roots * 32 + bps - 1) // bps)) // spc
    if clusters <= 0:
        return None
    kind = "FAT12" if clusters < 4085 else "FAT16" if clusters < 65525 else "FAT32"
    label = text_of(b[71:82] if kind == "FAT32" else b[43:54], "cp437")
    return {"fs": kind, "label": "" if label == "NO NAME" else label, "encrypted": False}


def amiga_name(img: Img, off: int, size: int) -> str:
    """An Amiga volume's name, from its root block in the middle of it."""
    blocks = size // 512
    if blocks < 4:
        return ""
    root = img.at(off + ((blocks + 1) // 2) * 512, 512)
    if len(root) < 512 or u32(root, 0, True) != 2 or u32(root, 508, True) != 1:
        return ""
    return text_of(root[433:433 + min(root[432], 30)])


GPT_TYPES = {
    "c12a7328-f81f-11d2-ba4b-00a0c93ec93b": "EFI system",
    "48465300-0000-11aa-aa11-00306543ecac": "Apple HFS+",
    "7c3457ef-0000-11aa-aa11-00306543ecac": "Apple APFS",
    "53746f72-6167-11aa-aa11-00306543ecac": "Apple Core Storage (FileVault 2 or a Fusion Drive)",
    "426f6f74-0000-11aa-aa11-00306543ecac": "Apple boot (Recovery)",
    "ebd0a0a2-b9e5-4433-87c0-68b6b72699c7": "Microsoft basic data",
    "e3c9e316-0b5c-4db8-817d-f92df00215ae": "Microsoft reserved",
    "de94bba4-06d1-4d40-a16a-bfd50179d6ac": "Windows recovery",
    "0fc63daf-8483-4772-8e79-3d69d8477de4": "Linux filesystem",
    "0657fd6d-a4ab-43c4-84e5-0933c84b4f4f": "Linux swap",
    "e6d6d379-f507-44c2-a23c-238f2a3df928": "Linux LVM",
}
MBR_TYPES = {0x01: "FAT12", 0x04: "FAT16", 0x06: "FAT16", 0x0E: "FAT16", 0x0B: "FAT32", 0x0C: "FAT32",
             0x07: "NTFS or exFAT", 0x82: "Linux swap", 0x83: "Linux", 0x8E: "Linux LVM", 0xA8: "Apple UFS",
             0xAB: "Apple boot", 0xAF: "Apple HFS or HFS+", 0xEE: "GPT protective", 0xEF: "EFI system"}
PARTS_MOST = 128


def part(img: Img, n: int, name: str, kind: str, start: int, size: int) -> dict:
    """One partition: where it is, and what is in it. One that reaches past
    the end of the image is said to, and what can be read of it is read."""
    over = start + size > img.size
    found = fs_at(img, start, min(size, max(0, img.size - start))) if 0 <= start < img.size else None
    return {"n": n, "name": tidy(name, 64), "type": tidy(kind, 64), "start": start, "size": size,
            "beyond": over, "fs": found}


def gpt(img: Img) -> list[dict] | None:
    for sector in (512, 4096):
        h = img.at(sector, 92)
        if h[:8] != b"EFI PART":
            continue
        at, n, each = u64(h, 72) * sector, min(u32(h, 80), PARTS_MOST), u32(h, 84)
        if not 128 <= each <= 512:
            return []
        out = []
        for i in range(n):
            e = img.at(at + i * each, each)
            if len(e) < 128 or not any(e[:16]):
                continue
            guid = str(uuid.UUID(bytes_le=e[:16]))
            first, last = u64(e, 32), u64(e, 40)
            if last < first:
                continue
            out.append(part(img, i + 1, e[56:128].decode("utf-16-le", "replace").split("\x00", 1)[0],
                            GPT_TYPES.get(guid, guid), first * sector, (last - first + 1) * sector))
        return out
    return None


def apm(img: Img) -> list[dict] | None:
    b0 = img.at(0, 512)
    sizes = [u16(b0, 2, True)] if b0[:2] == b"ER" and u16(b0, 2, True) in (512, 1024, 2048, 4096) else [512, 2048]
    for bs in sizes:
        first = img.at(bs, 512)
        if first[:2] != b"PM":
            continue
        out = []
        for i in range(1, min(u32(first, 4, True), PARTS_MOST) + 1):
            e = img.at(i * bs, 512)
            if e[:2] != b"PM":
                break
            out.append(part(img, i, text_of(e[16:48], "mac_roman"), text_of(e[48:80], "mac_roman"),
                            u32(e, 8, True) * bs, u32(e, 12, True) * bs))
        return out
    return None


def rdb(img: Img) -> list[dict] | None:
    for block in range(16):
        h = img.at(block * 512, 512)
        if h[:4] != b"RDSK":
            continue
        bs = u32(h, 16, True)
        if bs not in (512, 1024, 2048, 4096):
            return []
        out, nxt, seen = [], u32(h, 28, True), set()
        while nxt != 0xFFFFFFFF and nxt not in seen and len(out) < PARTS_MOST:
            seen.add(nxt)
            p = img.at(nxt * bs, 512)
            if p[:4] != b"PART":
                break
            env = [u32(p, 128 + 4 * i, True) for i in range(17)]
            per_cyl = env[3] * env[5] * (env[1] * 4 or bs)
            if env[10] >= env[9]:
                dos = p[192:196]
                kind = (dos[:3].decode("latin-1") + "\\" + str(dos[3])) if dos[:3].isalnum() and dos[3] < 10 else dos.hex()
                out.append(part(img, len(out) + 1, text_of(p[37:37 + min(p[36], 30)]), kind,
                                env[9] * per_cyl, (env[10] - env[9] + 1) * per_cyl))
            nxt = u32(p, 16, True)
        return out
    return None


def mbr(img: Img) -> list[dict] | None:
    b = img.at(0, 512)
    if len(b) < 512 or b[510:512] != b"\x55\xaa":
        return None
    rows = [(b[446 + 16 * i], b[450 + 16 * i], u32(b, 454 + 16 * i), u32(b, 458 + 16 * i)) for i in range(4)]
    live = [r for r in rows if r[1] and r[3]]
    if not live or any(r[0] not in (0, 0x80) for r in rows) or any(r[2] == 0 for r in live):
        return None
    out = []
    for i, (_boot, kind, lba, n) in enumerate(rows):
        if not kind or not n:
            continue
        if kind in (0x05, 0x0F, 0x85):                 # an extended partition: the chain inside it
            at, steps = lba, 0
            while at and steps < 64 and at * 512 < img.size:
                e = img.at(at * 512, 512)
                if len(e) < 512 or e[510:512] != b"\x55\xaa":
                    break
                k, s, c = e[450], u32(e, 454), u32(e, 458)
                if k and c:
                    out.append(part(img, 5 + steps, "", MBR_TYPES.get(k, f"type 0x{k:02x}"), (at + s) * 512, c * 512))
                more = u32(e, 470)
                at, steps = (lba + more if e[466] and more else 0), steps + 1
            continue
        out.append(part(img, i + 1, "", MBR_TYPES.get(kind, f"type 0x{kind:02x}"), lba * 512, n * 512))
    return out


ROMS = (("NES", 0, b"NES\x1a"), ("Nintendo 64", 0, b"\x80\x37\x12\x40"), ("Nintendo 64 (byte-swapped)", 0, b"\x37\x80\x40\x12"),
        ("Nintendo 64 (little-endian)", 0, b"\x40\x12\x37\x80"), ("Game Boy", 0x104, b"\xce\xed\x66\x66\xcc\x0d\x00\x0b"),
        ("Game Boy Advance", 4, b"\x24\xff\xae\x51\x69\x9a\xa2\x21"), ("Sega Genesis", 0x100, b"SEGA"),
        ("Sega Master System", 0x7FF0, b"TMR SEGA"))
ROM_EXT = {".sfc": "Super Nintendo", ".smc": "Super Nintendo", ".nes": "NES", ".z64": "Nintendo 64",
           ".n64": "Nintendo 64", ".v64": "Nintendo 64", ".gb": "Game Boy", ".gbc": "Game Boy Color",
           ".gba": "Game Boy Advance", ".sms": "Sega Master System", ".md": "Sega Genesis", ".gen": "Sega Genesis"}
PACKED = ((b"\x1f\x8b", "gzip"), (b"PK\x03\x04", "zip"), (b"BZh", "bzip2"), (b"\xfd7zXZ\x00", "xz"),
          (b"7z\xbc\xaf\x27\x1c", "7-Zip"), (b"Rar!", "RAR"), (b"QFI\xfb", "qcow2"), (b"KDMV", "VMDK"),
          (b"vhdxfile", "VHDX"))


def container(img: Img, name: str = "") -> tuple[str, str, int]:
    """What kind of file this is before anything is looked for inside it:
    (kind, what to say of it, where the disk's own bytes start)."""
    head = img.at(0, 0x8000)
    for magic, what in PACKED:
        if head.startswith(magic):
            return "packed", (f"It is a {what} file. It is kept as it is; what is inside is not looked at until "
                              "it has been unpacked and brought in again."), 0
    tail = img.at(img.size - 512, 512)
    if tail[:4] == b"koly":
        return "packed", "It is an Apple disk image (DMG). It is kept as it is; its contents are not read yet.", 0
    if tail[:8] == b"conectix":
        return "packed", "It is a VHD disk image. It is kept as it is; its contents are not read yet.", 0
    if (len(head) >= 84 and head[0x52:0x54] == b"\x01\x00" and 1 <= head[0] <= 63
            and 84 + u32(head, 0x40, True) + u32(head, 0x44, True) == img.size):
        return "diskcopy", f"It is a Disk Copy 4.2 image named {tidy(head[1:1 + head[0]].decode('mac_roman'), 64)}.", 84
    for platform, at, magic in ROMS:
        if head[at:at + len(magic)] == magic:
            return "rom", f"It is a {platform} cartridge image.", 0
    ext = os.path.splitext(name)[1].lower()
    if ext in ROM_EXT and img.size <= 128 << 20:
        return "rom", f"By its name it is a {ROM_EXT[ext]} cartridge image; nothing in it says so itself.", 0
    return "raw", "", 0


def inspect(path: str, name: str = "") -> dict:
    """What an image is: its container, its partition scheme, and the
    filesystem in each partition. Reads; changes nothing."""
    img = Img(path)
    try:
        kind, said, skip = container(img, name)
        out = {"size": img.size, "container": kind, "said": said, "scheme": None, "partitions": [], "fs": None}
        if kind in ("packed", "rom") or img.size < 512:
            return out
        if skip:                                   # the disk starts after a header: only a filesystem is looked for
            out["fs"] = fs_at(img, skip, img.size - skip)
            return out
        for scheme, read in (("GPT", gpt), ("Apple Partition Map", apm), ("Amiga Rigid Disk Block", rdb)):
            parts = read(img)
            if parts is not None:
                out.update(scheme=scheme, partitions=parts)
                return out
        out["fs"] = fs_at(img, 0, img.size)
        if out["fs"] is None:
            parts = mbr(img)
            if parts is not None:
                out.update(scheme="MBR", partitions=parts)
        if out["fs"] and out["fs"]["fs"].startswith("Amiga") and img.size in (901120, 1802240):
            out["container"] = "adf"
        return out
    finally:
        img.close()


def fs_said(fs: dict | None) -> str:
    if not fs:
        return "nothing recognised"
    s = fs["fs"] + (f" volume \"{fs['label']}\"" if fs.get("label") else "")
    more = [fs.get("detail") or "", f"created {fs['created']}" if fs.get("created") else "",
            "encrypted" if fs.get("encrypted") else
            "whether it is encrypted is not read yet" if fs.get("encrypted") is None else ""]
    more = [m for m in more if m]
    return s + (" (" + "; ".join(more) + ")" if more else "")


def inspect_said(found: dict) -> str:
    """That, in sentences."""
    lines = [found["said"]] if found.get("said") else []
    if found["container"] in ("packed", "rom"):
        return " ".join(lines) or "Nothing more is known of it."
    if found.get("scheme"):
        parts = found["partitions"]
        lines.append(f"Partition scheme: {found['scheme']}, {count(len(parts), 'partition')}.")
        for p in parts[:24]:
            lines.append(f"{p['n']}: " + (f"{p['name']}, " if p["name"] else "") + f"{p['type']}, {amount(p['size'])}: "
                         + fs_said(p["fs"]) + (". It reaches past the end of the image: the image is "
                                               "shorter than the disk it describes" if p["beyond"] else "") + ".")
        if len(parts) > 24:
            lines.append(f"And {len(parts) - 24} more.")
    elif found.get("fs"):
        lines.append(("An Amiga floppy image (ADF): " if found["container"] == "adf" else
                      "No partition table: the filesystem starts at the beginning. ") + fs_said(found["fs"]) + ".")
    else:
        lines.append("No partition table and no filesystem known here was found in it. It may be damaged, "
                     "encrypted without a header, or a format Retro Lab does not recognise yet.")
    return "\n".join(lines)


def kind_of(found: dict, name: str) -> str:
    """Which shelf an image goes on, when nobody said."""
    ext = os.path.splitext(name)[1].lower()
    fs = (found.get("fs") or {}).get("fs", "")
    if found["container"] == "rom":
        return "cartridges"
    if fs == "ISO 9660" or ext in (".iso", ".cue", ".toast", ".cdr"):
        return "optical"
    if found["container"] in ("adf", "diskcopy") or ext in (".adf", ".dsk", ".img", ".ima") and found["size"] <= 2949120:
        return "floppies"
    return "computers"


# ── ddrescue's map ───────────────────────────────────────────────────────────

def read_map(path: str) -> dict:
    """How far an acquisition has got, from ddrescue's own map of it: bytes
    read, bytes that could not be read and in how many places, bytes not
    tried yet."""
    got = {"rescued": 0, "bad": 0, "areas": 0, "pending": 0}
    try:
        with open(path, encoding="ascii", errors="replace") as f:
            rows = [ln.split() for ln in f.read(4 << 20).splitlines() if ln.strip() and not ln.startswith("#")]
    except OSError:
        return got
    for row in rows[1:]:                           # the first is where it is now, not a block
        if len(row) != 3:
            continue
        try:
            n = int(row[1], 0)
        except ValueError:
            continue
        if row[2] == "+":
            got["rescued"] += n
        elif row[2] == "-":
            got["bad"] += n
            got["areas"] += 1
        else:
            got["pending"] += n
    return got


# ── what can be done here ────────────────────────────────────────────────────

def which(*names: str) -> str:
    return next((p for p in (shutil.which(n) for n in names) if p), "")


def have_ddrescue() -> bool:
    return os.path.isfile(DDRESCUE) and os.access(DDRESCUE, os.X_OK)


# What later milestones will be built on: (what it is for, the programs any one
# of which will do, the package that brings it, the milestone).
PLANNED = (
    ("files", "listing and recovering files from Macintosh volumes (HFS, HFS+), with their resource forks",
     ("hmount", "fls"), "hfsutils or sleuthkit", 2),
    ("files_pc", "listing and recovering files from FAT, NTFS and ext volumes", ("fls",), "sleuthkit", 2),
    ("files_apfs", "reading APFS volumes", ("fsapfsinfo",), "libfsapfs-utils", 2),
    ("convert", "converting old documents (Word, ClarisWorks, MacWrite and the like)",
     ("soffice", "libreoffice"), "libreoffice", 2),
    ("convert_media", "converting pictures, sound and video", ("ffmpeg",), "ffmpeg", 2),
    ("ocr", "reading the words in a picture of a page", ("tesseract",), "tesseract-ocr", 2),
    ("search", "searching everything recovered, by its words and by its sense", (), "", 2),
    ("files_amiga", "listing and recovering files from Amiga disks", ("xdftool",), "amitools", 3),
    ("floppy", "reading Amiga and other floppies at the flux level", ("gw", "fluxengine"),
     "greaseweazle or fluxengine, and the hardware", 3),
    ("emulate_amiga", "running a recovered Amiga", ("fs-uae",), "fs-uae", 4),
    ("emulate_mac", "running a recovered Macintosh", ("BasiliskII", "SheepShaver", "qemu-system-ppc"),
     "basilisk2, sheepshaver or qemu-system-ppc", 4),
    ("emulate_pc", "running a recovered DOS or Windows PC", ("dosbox-x", "qemu-system-i386"), "dosbox-x or qemu", 4),
    ("games", "the game library, cartridge readers and saves", ("retroarch", "mame"), "retroarch", 5),
    ("fleet", "imaging a drive that is connected to another machine", (), "", 6),
)
# What Douglas may be asked to do that belongs to one of those.
LATER = {"files": "files", "recover": "files", "file": "files", "convert": "convert", "search": "search",
         "readers": "games", "cartridge": "games", "games": "games", "game": "games", "saves": "games",
         "save": "games", "emulators": "emulate_mac", "emulator": "emulate_mac", "start": "emulate_mac",
         "stop": "emulate_mac", "screenshot": "emulate_mac"}
RECOGNISED = ("Apple Partition Map, MBR, GPT and Amiga Rigid Disk Block partition tables; HFS, HFS+, HFSX, MFS, "
              "APFS, FAT12, FAT16, FAT32, exFAT, NTFS, ext2, ext3, ext4, XFS, Btrfs, Amiga OFS and FFS and their "
              "kin, ISO 9660; Disk Copy 4.2 and ADF images; NES, Nintendo 64, Game Boy, Game Boy Advance, "
              "Genesis and Master System cartridge images; LUKS and BitLocker volumes as encrypted")


# ── the drives that are connected ────────────────────────────────────────────

LSBLK_COLS = "NAME,PATH,TYPE,SIZE,MODEL,SERIAL,VENDOR,TRAN,RO,RM,HOTPLUG,FSTYPE,LABEL,MOUNTPOINTS,LOG-SEC"
SYSTEM_MOUNTS = ("/", "/boot", "/boot/efi", "/usr", "/var", "/home", "[SWAP]")


def mount_of(path: str) -> str:
    path = os.path.realpath(path)
    while path != "/" and not os.path.ismount(path):
        path = os.path.dirname(path)
    return path


def yes(v) -> bool:
    return v is True or v in (1, "1", "true")


def devices() -> list[dict]:
    """Every whole drive lsblk knows, as data: what it is, how it is
    connected, whether anything on it is mounted, and whether it can be
    imaged and if not why."""
    if not os.path.isfile(LSBLK):
        raise Problem("lsblk is not on this machine, so the connected drives cannot be listed.")
    try:
        got = json.loads(subprocess.run([LSBLK, "-J", "-b", "-o", LSBLK_COLS], capture_output=True, timeout=15,
                                        check=True).stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        raise Problem(f"lsblk could not list the drives ({type(e).__name__}).") from None
    archive, out = mount_of(RETRO_DIR), []
    for d in got.get("blockdevices") or []:
        if not isinstance(d, dict) or d.get("type") not in ("disk", "rom"):
            continue
        name = str(d.get("name") or "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", name) or name.startswith(("zram", "ram", "loop")):
            continue
        mounts, parts = [], []

        def walk(node: dict) -> None:
            mounts.extend(str(m) for m in (node.get("mountpoints") or [node.get("mountpoint")]) if m)
            for c in node.get("children") or []:
                if isinstance(c, dict):
                    parts.append({"name": tidy(c.get("name"), 32), "size": int(c.get("size") or 0),
                                  "fstype": tidy(c.get("fstype") or "", 24), "label": tidy(c.get("label") or "", 48)})
                    walk(c)
        walk(d)
        path = str(d.get("path") or "/dev/" + name)
        size = int(d.get("size") or 0)
        system = any(m in SYSTEM_MOUNTS or m == archive for m in mounts)
        why = ("it is the disk this system or the archive is on" if system else
               "nothing is in it" if not size else
               "it is mounted (" + ", ".join(tidy(m, 40) for m in mounts[:3]) + "): unmount it first, which is "
               "not done from here" if mounts else
               "GNU ddrescue is not installed (the package gddrescue)" if not have_ddrescue() else
               "this service may not read it (it is not in the group that may read drives)"
               if not os.access(path, os.R_OK) else "")
        out.append({"name": name, "path": path, "type": d["type"], "size": size,
                    "vendor": tidy(d.get("vendor") or "", 40), "model": tidy(d.get("model") or "", 60),
                    "serial": tidy(d.get("serial") or "", 60), "interface": tidy(d.get("tran") or "", 12),
                    "read_only": yes(d.get("ro")), "removable": yes(d.get("rm")) or yes(d.get("hotplug")),
                    "sector": int(d.get("log-sec") or 512), "mounted": [tidy(m, 80) for m in mounts],
                    "parts": parts[:32], "system": system, "can_image": not why, "why_not": why,
                    "methods": ["ddrescue"] if not why else []})
    return out


def device_said(d: dict) -> str:
    what = " ".join(x for x in (d["vendor"], d["model"]) if x) or "a drive that gives no name"
    return (f"{d['name']}: {what}, {amount(d['size'])}"
            + (f", serial {d['serial']}" if d["serial"] else "")
            + (f", connected by {d['interface'].upper()}" if d["interface"] else "")
            + (", an optical drive" if d["type"] == "rom" else "")
            + (f", with {count(len(d['parts']), 'partition')}" if d["parts"] else "")
            + (". It can be imaged with ddrescue" if d["can_image"] else f". It cannot be imaged: {d['why_not']}") + ".")


# ── the catalogue ────────────────────────────────────────────────────────────

SCHEMA = """
CREATE TABLE IF NOT EXISTS images (
    id INTEGER PRIMARY KEY, sha256 TEXT NOT NULL UNIQUE, kind TEXT NOT NULL, label TEXT NOT NULL,
    size INTEGER NOT NULL, path TEXT NOT NULL, source TEXT NOT NULL, origin TEXT NOT NULL DEFAULT '',
    machine TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', complete INTEGER NOT NULL DEFAULT 1,
    bad_bytes INTEGER NOT NULL DEFAULT 0, map TEXT NOT NULL DEFAULT '', format TEXT NOT NULL DEFAULT '{}',
    created REAL NOT NULL, verified REAL, sound INTEGER, removed REAL);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, kind TEXT NOT NULL, state TEXT NOT NULL, what TEXT NOT NULL DEFAULT '',
    args TEXT NOT NULL DEFAULT '{}', progress TEXT NOT NULL DEFAULT '{}', result TEXT NOT NULL DEFAULT '{}',
    error TEXT NOT NULL DEFAULT '', image INTEGER, attempts INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL, started REAL, ended REAL);
CREATE TABLE IF NOT EXISTS machines (
    name TEXT PRIMARY KEY, note TEXT NOT NULL DEFAULT '', created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS uploads (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, size INTEGER NOT NULL, sha256 TEXT NOT NULL DEFAULT '',
    received INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, ts REAL NOT NULL, who TEXT NOT NULL, what TEXT NOT NULL, ok INTEGER NOT NULL,
    detail TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS jobs_state ON jobs (state, created);
"""
JOB_STATES = ("queued", "running", "done", "partial", "failed", "cancelled")
OVER = ("done", "partial", "failed", "cancelled")


class Lab:
    """The archive and everything asked of it."""

    # What may be asked at Douglas's door, and what each is sent with.
    OPS = {"capabilities": (), "storage": (), "devices": (), "device": ("name",), "machines": (),
           "images": ("kind", "machine", "q"), "image": ("id",), "incoming": (),
           "import": ("name", "kind", "label", "machine"), "acquire": ("name", "kind", "label", "machine"),
           "inspect": ("id",), "jobs": ("state",), "job": ("id",), "cancel": ("id",), "verify": ("id",),
           "history": ("limit",)}
    # And what is the owner's alone.
    OWNERS = {"retry": ("id",), "keep": ("id",), "remove": ("id", "sure"),
              "rename": ("id", "label", "machine", "note", "kind"), "watch": (),
              "upload_begin": ("name", "size", "sha256"), "upload_piece": ("id", "offset", "data"),
              "upload_status": ("id",), "upload_end": ("id", "kind", "label", "machine")}
    QUIET = ("job", "jobs", "watch", "upload_piece", "upload_status", "storage")

    def __init__(self, root: str = "") -> None:
        self.root = root or RETRO_DIR
        for d in DIRS:
            os.makedirs(os.path.join(self.root, d), exist_ok=True)
        self.db = sqlite3.connect(os.path.join(self.root, "catalog", "retro.db"), check_same_thread=False,
                                  isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.lock = threading.RLock()
        self.wake = threading.Condition(self.lock)
        self.stops: dict[str, threading.Event] = {}
        self.live: dict[str, dict] = {}               # a running job's progress, as it is now
        # What was running when the service stopped is picked up again.
        again = self.q("SELECT id, kind FROM jobs WHERE state = 'running'")
        for row in again:
            self.x("UPDATE jobs SET state = 'queued', attempts = attempts + 1 WHERE id = ?", row["id"])
            self.note("service", f"job {row['id']} ({row['kind']}) picked up again after a restart")

    # ── the database, one statement at a time ──
    def q(self, sql: str, *args) -> list[sqlite3.Row]:
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def x(self, sql: str, *args) -> int:
        with self.lock:
            return self.db.execute(sql, args).lastrowid

    def note(self, who: str, what: str, ok: bool = True, detail: str = "") -> None:
        """A line in the history of what was done here."""
        self.x("INSERT INTO events (ts, who, what, ok, detail) VALUES (?,?,?,?,?)", time.time(), who,
               tidy(what, 300), int(ok), tidy(detail, 300))
        self.x("DELETE FROM events WHERE id <= (SELECT MAX(id) FROM events) - ?", EVENTS_KEPT)
        log(what + ("" if ok else " (failed)"))

    def path(self, *parts: str) -> str:
        return os.path.join(self.root, *parts)

    # ── room ──
    def held(self) -> int:
        """Bytes the archive holds: the masters, and what is still coming in."""
        n = self.q("SELECT COALESCE(SUM(size), 0) AS n FROM images WHERE removed IS NULL")[0]["n"]
        try:
            with os.scandir(self.path("originals", ".partial")) as it:
                n += sum(e.stat().st_size for e in it if e.is_file(follow_symlinks=False))
        except OSError:
            pass
        return n

    def room(self) -> dict:
        v = os.statvfs(self.root)
        free, total = v.f_bavail * v.f_frsize, v.f_blocks * v.f_frsize
        held = self.held()
        left = max(0, free - RESERVE)
        if QUOTA:
            left = min(left, max(0, QUOTA - held))
        return {"free": free, "total": total, "held": held, "reserve": RESERVE, "quota": QUOTA, "left": left,
                "low": left < max(1 << 30, total // 50)}

    def room_for(self, n: int, what: str) -> None:
        r = self.room()
        if n > r["left"]:
            raise Problem(
                f"There is not the room for {what}: it needs {amount(n)}, and the archive can take "
                f"{amount(r['left'])} more ({amount(r['free'])} is free on its disk, {amount(RESERVE)} of "
                "that is always left free"
                + (f", and the archive may hold {amount(QUOTA)} of which it holds {amount(r['held'])}" if QUOTA else "")
                + "). Nothing was started.")

    # ── images ──
    def image(self, ident) -> sqlite3.Row:
        try:
            rows = self.q("SELECT * FROM images WHERE id = ? AND removed IS NULL", int(ident))
        except (TypeError, ValueError):
            rows = []
        if not rows:
            raise Problem(f"There is no image {tidy(ident, 20)} in the archive. Ask for the images to see their numbers.")
        return rows[0]

    def image_view(self, r: sqlite3.Row, full: bool = False) -> dict:
        v = {"id": r["id"], "label": r["label"], "kind": r["kind"], "size": r["size"], "sha256": r["sha256"],
             "source": r["source"], "origin": r["origin"], "machine": r["machine"], "note": r["note"],
             "complete": bool(r["complete"]), "bad_bytes": r["bad_bytes"], "created": r["created"],
             "verified": r["verified"], "sound": None if r["sound"] is None else bool(r["sound"])}
        fmt = json.loads(r["format"] or "{}")
        v["summary"] = summary(fmt)
        if full:
            v["format"] = fmt
        return v

    def admit(self, part: str, sha: str, kind: str, label: str, source: str, origin: str, machine: str,
              complete: bool = True, bad: int = 0, mapfile: str = "") -> tuple[int, bool]:
        """A file that is whole becomes a master: named by what it hashes
        to, read-only, and written down. One the archive already has is not
        kept twice. Returns its number, and whether it was already there."""
        with self.lock:
            was = self.q("SELECT id FROM images WHERE sha256 = ? AND removed IS NULL", sha)
            if was:
                os.unlink(part)
                return was[0]["id"], True
            found = inspect(part, origin)
            kind = kind if kind in KINDS else kind_of(found, origin)
            rel = os.path.join("originals", kind, sha[:2], sha + ".img")
            os.makedirs(os.path.dirname(self.path(rel)), exist_ok=True)
            os.chmod(part, 0o440)
            os.rename(part, self.path(rel))
            if machine:
                self.x("INSERT OR IGNORE INTO machines (name, created) VALUES (?, ?)", machine, time.time())
            # One that was removed and is brought in again takes its old place.
            self.x("DELETE FROM images WHERE sha256 = ?", sha)
            ident = self.x(
                "INSERT INTO images (sha256, kind, label, size, path, source, origin, machine, complete, bad_bytes, "
                "map, format, created, verified, sound) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)",
                sha, kind, label, found["size"], rel, source, origin, machine, int(complete), bad, mapfile,
                json.dumps(found), time.time(), time.time())
            return ident, False

    # ── jobs ──
    def queue(self, kind: str, what: str, args: dict) -> str:
        ident = secrets.token_hex(4)
        with self.wake:
            self.x("INSERT INTO jobs (id, kind, state, what, args, created) VALUES (?,?,?,?,?,?)", ident, kind,
                   "queued", what, json.dumps(args), time.time())
            self.wake.notify_all()
        return ident

    def job(self, ident) -> sqlite3.Row:
        rows = self.q("SELECT * FROM jobs WHERE id = ?", str(ident)) if JOB_ID.fullmatch(str(ident or "")) else []
        if not rows:
            raise Problem(f"There is no job {tidy(ident, 20)}. Ask for the jobs to see which there are.")
        return rows[0]

    def job_view(self, r: sqlite3.Row) -> dict:
        return {"id": r["id"], "kind": r["kind"], "state": r["state"], "what": r["what"],
                "progress": {k: v for k, v in (self.live.get(r["id"]) or json.loads(r["progress"] or "{}")).items()
                             if not k.startswith("_")},
                "result": json.loads(r["result"] or "{}"), "error": r["error"], "image": r["image"],
                "attempts": r["attempts"], "created": r["created"], "started": r["started"], "ended": r["ended"]}

    def job_said(self, j: dict) -> str:
        p, verb = j["progress"], {"import": "Bringing in", "acquire": "Imaging", "verify": "Checking"}[j["kind"]]
        s = f"Job {j['id']}: {verb.lower()} {j['what']}. "
        if j["state"] == "queued":
            return s + "It is waiting its turn."
        if j["state"] == "running":
            s += f"It is under way ({p.get('phase') or 'working'})"
            if p.get("total"):
                s += f": {amount(p.get('done', 0))} of {amount(p['total'])}, {100 * p.get('done', 0) // p['total']}%"
            if p.get("rate"):
                s += f", at {amount(p['rate'])} a second"
            if p.get("eta"):
                s += f", about {span(p['eta'])} to go"
            if p.get("bad"):
                s += (f". {amount(p['bad'])} in {count(p.get('areas', 0), 'place')} could not be read so far: "
                      "the drive itself is failing there")
            return s + "."
        took = f" It took {span((j['ended'] or 0) - (j['started'] or j['ended'] or 0))}."
        if j["state"] == "done":
            return s + "It is done. " + (j["result"].get("said") or "") + took
        if j["state"] == "partial":
            return s + (j["result"].get("said") or "It ended with parts unread.") + took
        if j["state"] == "cancelled":
            return s + "It was stopped." + (" What it had read is kept, and it can be gone on with."
                                            if j["kind"] == "acquire" else "")
        return s + f"It failed: {j['error'] or 'no reason was given'}."

    def progress(self, ident: str, **fields) -> None:
        """A running job says where it is. Kept in memory, and written down
        every few seconds, so that a restart shows the last of it."""
        now = time.time()
        p = self.live.setdefault(ident, {})
        done, was = fields.get("done"), p.get("_done")
        if done is not None and (was is None or done < was or fields.get("phase")):
            p.update(_at=now, _done=done, rate=None, eta=None)      # a new count: no speed yet
        elif done is not None and now - p["_at"] >= 1:
            rate = (done - was) / (now - p["_at"])
            p["rate"] = rate if not p.get("rate") else 0.7 * p["rate"] + 0.3 * rate
            total = fields.get("total") or p.get("total")
            p.update(_at=now, _done=done, eta=(total - done) / p["rate"] if total and p["rate"] > 0 else None)
        p.update(fields)
        if now - p.get("_wrote", 0) >= 5:
            p["_wrote"] = now
            self.x("UPDATE jobs SET progress = ? WHERE id = ?",
                   json.dumps({k: v for k, v in p.items() if not k.startswith("_")}), ident)

    def work(self) -> None:
        """One worker: takes the oldest job that is waiting, and does it."""
        while True:
            with self.wake:
                rows = self.q("SELECT * FROM jobs WHERE state = 'queued' ORDER BY created LIMIT 1")
                if not rows:
                    self.wake.wait(30)
                    continue
                job = rows[0]
                self.x("UPDATE jobs SET state = 'running', started = COALESCE(started, ?), error = '' WHERE id = ?",
                       time.time(), job["id"])
                stop = self.stops[job["id"]] = threading.Event()
            self.run(job, stop)

    def run(self, job: sqlite3.Row, stop: threading.Event) -> None:
        ident, args = job["id"], json.loads(job["args"])
        state, result, error, image = "done", {}, "", None
        try:
            result = getattr(self, "do_" + job["kind"])(ident, args, stop)
            image = result.get("image")
            state = result.pop("state", "done")
        except Cancelled:
            state = "cancelled"
        except Problem as e:
            state, error = "failed", str(e)
        except Exception as e:                       # noqa: BLE001 - one job, not the service
            state, error = "failed", f"{type(e).__name__}: {tidy(e, 200)}"
        with self.lock:
            p = {k: v for k, v in (self.live.pop(ident, None) or {}).items() if not k.startswith("_")}
            self.stops.pop(ident, None)
            self.x("UPDATE jobs SET state = ?, result = ?, error = ?, image = ?, progress = ?, ended = ? WHERE id = ?",
                   state, json.dumps(result), error, image, json.dumps(p), time.time(), ident)
        self.note("service", f"job {ident} ({job['kind']}) {state}", state != "failed", error)

    def check(self, stop: threading.Event) -> None:
        if stop.is_set():
            raise Cancelled()

    def copy(self, src, dst, total: int, ident: str, stop: threading.Event, phase: str) -> str:
        """Bytes from one open file to another, a megabyte at a time, hashed
        on the way; what has been moved is written out and dropped from the
        page cache as it goes. `dst` may be None: then it is only read."""
        h, done, since, began = hashlib.sha256(), 0, 0, time.time()
        self.progress(ident, phase=phase, done=0, total=total)
        while True:
            self.check(stop)
            block = src.read(CHUNK)
            if not block:
                break
            h.update(block)
            if dst is not None:
                dst.write(block)
            done += len(block)
            since += len(block)
            if since >= FLUSH:
                since = 0
                if dst is not None:
                    dst.flush()
                    os.fdatasync(dst.fileno())
                for f in (src, dst):
                    if f is not None:
                        try:
                            os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
                        except OSError:
                            pass
            if MBPS and done / (MBPS * (1 << 20)) > time.time() - began:
                time.sleep(min(1.0, done / (MBPS * (1 << 20)) - (time.time() - began)))
            self.progress(ident, done=done, total=total)
        if dst is not None:
            dst.flush()
            os.fsync(dst.fileno())
        return h.hexdigest()

    def do_import(self, ident: str, args: dict, stop: threading.Event) -> dict:
        name = args["name"]
        src_path, part = self.path("incoming", name), self.path("originals", ".partial", ident + ".img")
        try:
            fd = os.open(src_path, os.O_RDONLY | os.O_NOFOLLOW)
        except OSError:
            raise Problem(f"{name} is no longer in the incoming directory.") from None
        try:
            with os.fdopen(fd, "rb", buffering=0) as src:
                st = os.fstat(src.fileno())
                if not stat.S_ISREG(st.st_mode):
                    raise Problem(f"{name} is not an ordinary file.")
                self.room_for(st.st_size, f"{name}")
                with open(part, "wb") as dst:
                    sha = self.copy(src, dst, st.st_size, ident, stop, "copying it into the archive")
            if args.get("sha256") and sha != args["sha256"]:
                raise Problem("What arrived is not what was sent: its checksum is not the one the sender gave. "
                              "It was not taken into the archive.")
            image, dup = self.admit(part, sha, args.get("kind") or "", args.get("label") or name, args.get("source")
                                    or "import", name, args.get("machine") or "")
        except BaseException:
            try:
                os.unlink(part)
            except OSError:
                pass
            raise
        if args.get("source") == "upload":             # ours to clear away: it came in through this program
            try:
                os.unlink(src_path)
            except OSError:
                pass
        row = self.image(image)
        return {"image": image, "sha256": sha, "duplicate": dup, "said": (
            f"The archive already had it, as image {image} ({row['label']}): it was not kept twice." if dup else
            f"It is image {image} in the archive, {amount(row['size'])}, on the {row['kind']} shelf. "
            + inspect_said(json.loads(row["format"])))
            + ("" if args.get("source") == "upload" else " The file in incoming is still there and can be deleted.")}

    def do_acquire(self, ident: str, args: dict, stop: threading.Event) -> dict:
        part, mapf = self.path("originals", ".partial", ident + ".img"), self.path("recovery-maps", ident + ".map")
        if args.get("keep"):                         # the owner's word: what was read is kept as it is
            return self.finish_acquire(ident, args, part, mapf, stop, complete=False, bad=args.get("bad", 0))
        # The drive that was asked for, and not whatever has that name now.
        now = next((d for d in devices() if d["name"] == args["name"]), None)
        if not now or now["size"] != args["size"] or now["serial"] != args["serial"]:
            raise Problem(f"The drive that was to be imaged ({args['what']}) is no longer connected as "
                          f"{args['name']}. What was read is kept: connect it again and have the job tried again.")
        if not now["can_image"]:
            raise Problem(f"{args['name']} cannot be imaged: {now['why_not']}.")
        size = args["size"]
        self.room_for(max(0, size - (os.path.getsize(part) if os.path.exists(part) else 0)), args["what"])
        self.progress(ident, phase="reading the drive", done=read_map(mapf)["rescued"], total=size, bad=0, areas=0)
        cmd = [DDRESCUE, f"--sector-size={now['sector']}", *DDRESCUE_ARGS, now["path"], part, mapf]
        with open(self.path("logs", ident + ".log"), "ab") as logf:
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=logf)
            try:
                while proc.poll() is None:
                    if stop.wait(2):
                        proc.send_signal(signal.SIGINT)        # it writes its map and stops
                        try:
                            proc.wait(30)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                        raise Cancelled()
                    m = read_map(mapf)
                    self.progress(ident, done=m["rescued"], total=size, bad=m["bad"], areas=m["areas"])
            finally:
                if proc.poll() is None:
                    proc.kill()
        m = read_map(mapf)
        if proc.returncode != 0 and not m["rescued"]:
            raise Problem(f"ddrescue could not read the drive (it ended with status {proc.returncode}): "
                          + (tail(self.path("logs", ident + ".log")) or "it said nothing."))
        if m["rescued"] < size:
            lost = size - m["rescued"]
            return {"state": "partial", "bad": lost, "areas": m["areas"], "rescued": m["rescued"], "said": (
                f"The drive was read except for {amount(lost)} in {count(max(1, m['areas']), 'place')}. That is "
                "the drive itself failing (a physical fault), not a damaged filesystem. What was read is kept "
                "with its map, and is not a master yet: it can be tried again, which reads only what is "
                "missing, or kept as it is. That is for the owner to say, in Mission Control.")}
        return self.finish_acquire(ident, args, part, mapf, stop, complete=True, bad=0, source=now)

    def finish_acquire(self, ident: str, args: dict, part: str, mapf: str, stop: threading.Event,
                       complete: bool, bad: int, source: dict | None = None) -> dict:
        size = os.path.getsize(part)
        with open(part, "rb", buffering=0) as f:
            sha = self.copy(f, None, size, ident, stop, "taking its checksum")
        verified = None
        if complete and VERIFY_SOURCE and source:
            with open(source["path"], "rb", buffering=0) as f:
                again = self.copy(f, None, size, ident, stop, "reading the drive a second time to compare")
            verified = again == sha
        image, dup = self.admit(part, sha, args.get("kind") or "", args["label"], "acquire", args["what"],
                                args.get("machine") or "", complete, bad, os.path.relpath(mapf, self.root))
        row = self.image(image)
        said = (f"The archive already had exactly this, as image {image} ({row['label']})." if dup else
                f"It is image {image} in the archive, {amount(row['size'])}. "
                + ("" if complete else f"{amount(bad)} of the drive could not be read and is zeros in the image. ")
                + inspect_said(json.loads(row["format"])))
        if verified is False:
            said += (" Read a second time, the drive did not give the same bytes: it is not reading reliably, "
                     "and the image may differ from the disk in places.")
        elif verified:
            said += " Read a second time, the drive gave the same bytes."
        return {"image": image, "sha256": sha, "duplicate": dup, "verified": verified, "said": said}

    def do_verify(self, ident: str, args: dict, stop: threading.Event) -> dict:
        rows = ([self.image(args["id"])] if args.get("id") else
                self.q("SELECT * FROM images WHERE removed IS NULL ORDER BY verified"))
        total, done, bad = sum(r["size"] for r in rows), 0, []
        for r in rows:
            try:
                with open(self.path(r["path"]), "rb", buffering=0) as f:
                    ok = self.copy(f, None, r["size"], ident, stop, f"checking {r['label']}") == r["sha256"]
            except OSError:
                ok = False
            self.x("UPDATE images SET verified = ?, sound = ? WHERE id = ?", time.time(), int(ok), r["id"])
            done += r["size"]
            self.progress(ident, checked=done, of=total)
            if not ok:
                bad.append({"id": r["id"], "label": r["label"]})
                self.note("service", f"image {r['id']} does not match its checksum", False)
        return {"checked": len(rows), "bad": bad, "said": (
            f"{count(len(rows), 'image')} checked against "
            f"{'its checksum' if len(rows) == 1 else 'their checksums'}: " + (
                "all as they were when they came in." if not bad else
                f"{len(bad)} no longer match: " + ", ".join(f"image {b['id']} ({b['label']})" for b in bad[:8])
                + ". The file on the disk has changed since it was archived."))}

    # ── what is asked ──
    def call(self, req, owner: bool) -> dict:
        if not isinstance(req, dict) or not isinstance(req.get("op"), str):
            return {"ok": False, "text": "That is not a question Retro Lab understands."}
        op = req["op"]
        if op in LATER and op not in self.OPS:
            return {"ok": False, "not_built": True, "text": self.later(LATER[op])}
        allowed = dict(self.OPS, **self.OWNERS) if owner else self.OPS
        if op not in allowed:
            if op in self.OWNERS:
                return {"ok": False, "text": "That is the owner's to do, in Mission Control: it cannot be done "
                                             "from a conversation. This is a restriction, not something missing."}
            return {"ok": False, "text": f"There is no such thing to ask of Retro Lab as {tidy(op, 30)!r}."}
        try:
            got = getattr(self, "op_" + op)(**{k: req[k] for k in allowed[op] if req.get(k) not in (None, "")})
        except Problem as e:
            return {"ok": False, "text": str(e)}
        text, more = got if isinstance(got, tuple) else (got, {})
        if op not in self.QUIET:
            log(f"{op}: answered" + (" (the owner's door)" if owner else ""))
        return dict(more, ok=True, text=text)

    def later(self, key: str) -> str:
        _k, what, programs, package, stone = next(p for p in PLANNED if p[0] == key)
        there = [p for p in programs if which(p)]
        return (f"Retro Lab does not do that yet: {what} is milestone {stone} of its plan, and is not built. "
                "That is a part of Retro Lab that is missing, not a limit of this machine or of you"
                + (f". Of the programs it will use, {', '.join(there)} "
                   f"{'is' if len(there) == 1 else 'are'} already installed here" if there else
                   f". The programs it will use ({package}) are not installed here yet" if package else "") + ".")

    def op_capabilities(self):
        caps = []

        def cap(key, what, state, why="", **more):
            caps.append(dict(more, id=key, what=what, state=state, why=why))

        cap("archive", "keeping images in the archive, each with its SHA-256, and checking them against it", "ready")
        cap("import", "bringing in an image from the incoming directory or by upload", "ready")
        cap("identify", "saying what an image is: " + RECOGNISED, "ready")
        try:
            drives = devices()
        except Problem as e:
            drives = None
            cap("devices", "seeing which drives are connected", "no_software", str(e))
        if drives is not None:
            cap("devices", "seeing which drives are connected", "ready")
            others = [d for d in drives if not d["system"]]
            if not have_ddrescue():
                cap("acquire", "imaging a drive", "no_software",
                    "GNU ddrescue is not installed: sudo apt install gddrescue")
            elif not others:
                cap("acquire", "imaging a drive", "no_hardware",
                    "no drive is connected besides the one this system is on")
            elif not any(d["can_image"] for d in others):
                locked = [d for d in others if "may not read" in d["why_not"]]
                cap("acquire", "imaging a drive", "no_permission" if locked else "no_hardware",
                    "; ".join(f"{d['name']}: {d['why_not']}" for d in others[:4]))
            else:
                cap("acquire", "imaging a drive with GNU ddrescue: resumable, with a recovery map", "ready")
        for key, what, programs, package, stone in PLANNED:
            there = [p for p in programs if which(p)]
            cap(key, what, "not_built", f"milestone {stone} of the plan", milestone=stone, installed=there,
                package=package)
        ready = [c for c in caps if c["state"] == "ready"]
        blocked = [c for c in caps if c["state"] in ("no_software", "no_hardware", "no_permission")]
        later = [c for c in caps if c["state"] == "not_built"]
        why = {"no_software": "a program is missing", "no_hardware": "the hardware is not connected",
               "no_permission": "this service is not allowed to"}
        lines = ["What Retro Lab can do on this machine, as probed just now."]
        lines += ["Working: " + "; ".join(c["what"] for c in ready) + "."]
        lines += [f"Not possible right now, because {why[c['state']]}: {c['what']} ({c['why']})." for c in blocked]
        lines += ["Not built yet (parts of Retro Lab that are still to come, not limits of this machine): "
                  + "; ".join(f"{c['what']} (milestone {c['milestone']}"
                              + (f"; {', '.join(c['installed'])} already installed" if c["installed"] else "") + ")"
                              for c in later) + "."]
        lines += ["Removing an image from the archive, and deciding what becomes of a drive that could not be "
                  "read whole, are the owner's, in Mission Control. Nothing here formats, repairs or writes to a "
                  "drive."]
        return "\n".join(lines), {"capabilities": caps}

    def op_storage(self):
        r = self.room()
        kinds = {k: {"count": 0, "bytes": 0} for k in KINDS}
        for row in self.q("SELECT kind, COUNT(*) AS n, SUM(size) AS b FROM images WHERE removed IS NULL GROUP BY kind"):
            kinds[row["kind"]] = {"count": row["n"], "bytes": row["b"]}
        n = sum(k["count"] for k in kinds.values())
        unsound = self.q("SELECT COUNT(*) AS n FROM images WHERE removed IS NULL AND sound = 0")[0]["n"]
        oldest = self.q("SELECT MIN(verified) AS t FROM images WHERE removed IS NULL")[0]["t"]
        text = (f"The archive holds {count(n, 'image')}, {amount(r['held'])} in all"
                + ("".join(f"; {k['count']} of {name}" for name, k in kinds.items() if k["count"]) if n else "")
                + f". Its disk has {amount(r['free'])} free of {amount(r['total'])}; {amount(RESERVE)} is always "
                "left free" + (f", and the archive may hold {amount(QUOTA)}" if QUOTA else "")
                + f", so there is room for {amount(r['left'])} more."
                + (" That is little: it is nearly full." if r["low"] else "")
                + (f" {count(unsound, 'image')} no longer "
                   f"match{'es' if unsound == 1 else ''} the checksum taken when it came in." if unsound else
                   f" Every image matched its checksum when last checked (the longest ago: {day(oldest)})."
                   if n else ""))
        return text, {"storage": dict(r, images=n, kinds=kinds, unsound=unsound, oldest_check=oldest,
                                      root=self.root)}

    def op_devices(self):
        ds = devices()
        others = [d for d in ds if not d["system"]]
        if not others:
            return ("No drive is connected besides the one this system is on. Connect one (by USB, or through "
                    "an IDE, SATA or SCSI adapter) and ask again."), {"devices": ds}
        return ("\n".join([f"{count(len(others), 'drive')} connected besides the system's own:"]
                          + [device_said(d) for d in others[:12]]), {"devices": ds})

    def device(self, name) -> dict:
        name = str(name or "").strip().removeprefix("/dev/")
        ds = devices()
        d = next((d for d in ds if d["name"] == name), None)
        if d is None:
            raise Problem(f"There is no drive called {tidy(name, 30)!r} here. The drives are: "
                          + (", ".join(x["name"] for x in ds) or "none") + ".")
        return d

    def op_device(self, name=""):
        d = self.device(name)
        lines = [device_said(d)]
        lines += [f"  {p['name']}: {amount(p['size'])}" + (f", {p['fstype']}" if p["fstype"] else "")
                  + (f" \"{p['label']}\"" if p["label"] else "") for p in d["parts"][:16]]
        if d["can_image"] or (not d["system"] and os.access(d["path"], os.R_OK)):
            try:                                   # a look at the drive itself: read, never written
                lines.append("Read from the drive itself: " + inspect_said(inspect(d["path"])))
            except OSError:
                lines.append("The drive could not be read to see what is on it.")
        return "\n".join(lines), {"device": d}

    def op_machines(self):
        rows = self.q("SELECT m.name, m.note, COUNT(i.id) AS n, COALESCE(SUM(i.size), 0) AS b FROM machines m "
                      "LEFT JOIN images i ON i.machine = m.name AND i.removed IS NULL GROUP BY m.name ORDER BY m.name")
        ms = [{"name": r["name"], "note": r["note"], "images": r["n"], "bytes": r["b"]} for r in rows]
        if not ms:
            return ("No computer has been named in the archive yet. An image is put with one when it is "
                    "brought in or imaged with a machine named."), {"machines": []}
        return ("The computers in the archive: " + "; ".join(
            f"{m['name']} ({count(m['images'], 'image')}, {amount(m['bytes'])})" for m in ms) + "."), {"machines": ms}

    def op_images(self, kind="", machine="", q=""):
        sql, args = "SELECT * FROM images WHERE removed IS NULL", []
        if kind:
            if kind not in KINDS:
                raise Problem("The shelves are: " + ", ".join(KINDS) + ".")
            sql, args = sql + " AND kind = ?", args + [kind]
        if machine:
            sql, args = sql + " AND machine = ? COLLATE NOCASE", args + [str(machine)[:80]]
        if q:
            like = "%" + str(q)[:80].replace("%", "").replace("_", " ") + "%"
            sql, args = sql + " AND (label LIKE ? OR origin LIKE ? OR machine LIKE ? OR format LIKE ?)", args + [like] * 4
        rows = self.q(sql + " ORDER BY created DESC LIMIT 200", *args)
        views = [self.image_view(r) for r in rows]
        if not views:
            return ("The archive has no image like that." if kind or machine or q else
                    "The archive is empty: no image has been brought in or taken from a drive yet."), {"images": []}
        return ("\n".join([f"{count(len(views), 'image')} in the archive" + (" like that" if kind or machine or q else "")
                           + ", newest first:"]
                          + [f"{v['id']}: {v['label']}, {amount(v['size'])}, {v['kind']}"
                             + (f", from {v['machine']}" if v["machine"] else "")
                             + (f". {v['summary']}" if v["summary"] else "")
                             + ("" if v["complete"] else f". {amount(v['bad_bytes'])} of it could not be read")
                             + (". It no longer matches its checksum" if v["sound"] is False else "") + "."
                             for v in views[:30]]
                          + ([f"And {len(views) - 30} more."] if len(views) > 30 else [])), {"images": views})

    def op_image(self, id=0):                        # noqa: A002 - the name it is asked by
        r = self.image(id)
        v = self.image_view(r, full=True)
        return ("\n".join([
            f"Image {v['id']}: {v['label']}. {amount(v['size'])}, on the {v['kind']} shelf"
            + (f", from the computer {v['machine']}" if v["machine"] else "") + ".",
            ("It was read from a drive: " if v["source"] == "acquire" else "It was brought in as the file ")
            + f"{v['origin']}, on {day(v['created'])}.",
            f"SHA-256 {v['sha256']}. " + (
                f"It matched when last checked, on {day(v['verified'])}." if v["sound"] else
                "It does NOT match any more: the file has changed since it was archived." if v["sound"] is False
                else "It has not been checked since."),
            "" if v["complete"] else f"{amount(v['bad_bytes'])} of the drive could not be read: that part is zeros.",
            inspect_said(v["format"]), f"Note: {v['note']}" if v["note"] else ""]).replace("\n\n", "\n").strip(),
                {"image": v})

    def op_inspect(self, id=0):                      # noqa: A002
        r = self.image(id)
        found = inspect(self.path(r["path"]), r["origin"])
        self.x("UPDATE images SET format = ? WHERE id = ?", json.dumps(found), r["id"])
        return (f"Image {r['id']} ({r['label']}), {amount(found['size'])}. " + inspect_said(found),
                {"image": self.image_view(self.image(r["id"]), full=True)})

    def incoming(self) -> list[dict]:
        out = []
        with os.scandir(self.path("incoming")) as it:
            for e in it:
                if e.name.startswith(".") or not e.is_file(follow_symlinks=False):
                    continue
                st = e.stat(follow_symlinks=False)
                # One that was brought in already, by its name and size: said, so it is not brought in twice.
                was = self.q("SELECT id FROM images WHERE origin = ? AND size = ? AND source = 'import' "
                             "AND removed IS NULL", e.name, st.st_size)
                out.append({"name": e.name, "size": st.st_size, "modified": st.st_mtime,
                            "image": was[0]["id"] if was else None})
        return sorted(out, key=lambda f: f["name"].lower())[:500]

    def op_incoming(self):
        files = self.incoming()
        if not files:
            return (f"Nothing is waiting in the incoming directory ({self.path('incoming')}). Images are put "
                    "there by SFTP or a copy, or uploaded in Mission Control."), {"incoming": []}
        return ("\n".join([f"{count(len(files), 'file')} waiting in the incoming directory:"]
                          + [f"{tidy(f['name'], 100)}, {amount(f['size'])}"
                             + (f" (already in the archive as image {f['image']})" if f["image"] else "")
                             for f in files[:40]]), {"incoming": files})

    def op_import(self, name="", kind="", label="", machine=""):
        files = {f["name"]: f for f in self.incoming()}
        name = str(name)
        if name not in files:                        # said nearly: one file whose name holds what was said
            near = [n for n in files if name.lower() in n.lower()] if name.strip() else []
            if len(near) != 1:
                raise Problem((f"There is no file called {tidy(name, 80)!r} in the incoming directory. "
                               if name else "Which file? ") + ("It has: " + ", ".join(tidy(n, 60) for n in list(files)[:20])
                                                               + "." if files else "It is empty."))
            name = near[0]
        if kind and kind not in KINDS:
            raise Problem("The shelves are: " + ", ".join(KINDS) + ".")
        self.room_for(files[name]["size"], tidy(name, 80))
        if self.q("SELECT 1 FROM jobs WHERE kind = 'import' AND state IN ('queued', 'running') AND what = ?", name):
            raise Problem(f"{tidy(name, 80)} is already being brought in.")
        job = self.queue("import", name, {"name": name, "kind": kind, "label": tidy(label or name, 120),
                                          "machine": tidy(machine, 80)})
        self.note("request", f"import of {name} asked for (job {job})")
        return (f"{tidy(name, 80)} ({amount(files[name]['size'])}) is being brought into the archive: job {job}. "
                "It is copied, its SHA-256 taken, and what is on it identified; that goes on by itself, and "
                "the job says how far it is."), {"job": job}

    def op_acquire(self, name="", kind="", label="", machine=""):
        d = self.device(name)
        if not d["can_image"]:
            raise Problem(f"{d['name']} cannot be imaged: {d['why_not']}. Nothing was started.")
        if kind and kind not in KINDS:
            raise Problem("The shelves are: " + ", ".join(KINDS) + ".")
        for r in self.q("SELECT id, args FROM jobs WHERE kind = 'acquire' AND state IN ('queued', 'running', 'partial')"):
            a = json.loads(r["args"])
            if a.get("serial") == d["serial"] and a.get("size") == d["size"] and (d["serial"] or a.get("name") == d["name"]):
                raise Problem(f"That drive already has a job: {r['id']}. Ask how it is doing, or have it "
                              "tried again in Mission Control.")
        self.room_for(d["size"], f"an image of {d['name']}")
        what = " ".join(x for x in (d["vendor"], d["model"], d["serial"]) if x) or d["name"]
        job = self.queue("acquire", what, {
            "name": d["name"], "size": d["size"], "serial": d["serial"], "what": what, "kind": kind or (
                "optical" if d["type"] == "rom" else ""), "label": tidy(label or what, 120), "machine": tidy(machine, 80)})
        self.note("request", f"acquisition of {d['name']} asked for (job {job})")
        return (f"{d['name']} ({what}, {amount(d['size'])}) is being imaged into the archive: job {job}. The "
                "drive is only read. It goes on by itself and can be stopped and gone on with; the job says how "
                "far it is, how fast, and whether anything could not be read."), {"job": job}

    def op_jobs(self, state=""):
        if state and state not in JOB_STATES + ("active",):
            raise Problem("A job is one of: " + ", ".join(JOB_STATES) + ".")
        rows = self.q("SELECT * FROM jobs ORDER BY created DESC LIMIT 100")
        js = [self.job_view(r) for r in rows]
        if state:
            js = [j for j in js if (j["state"] in ("queued", "running") if state == "active" else j["state"] == state)]
        if not js:
            return ("There is no such job." if state else "No job has been run yet."), {"jobs": []}
        live = [j for j in js if j["state"] in ("queued", "running")]
        return ("\n".join([f"{count(len(live), 'job')} under way or waiting"
                           + (f", {len(js) - len(live)} over" if len(js) > len(live) else "") + "."]
                          + [self.job_said(j) for j in (live + [j for j in js if j not in live])[:8]]), {"jobs": js})

    def op_job(self, id=""):                         # noqa: A002
        j = self.job_view(self.job(id))
        return self.job_said(j), {"job": j}

    def op_cancel(self, id=""):                      # noqa: A002
        with self.wake:
            r = self.job(id)
            if r["state"] == "queued":
                self.x("UPDATE jobs SET state = 'cancelled', ended = ? WHERE id = ?", time.time(), r["id"])
            elif r["state"] == "running" and r["id"] in self.stops:
                self.stops[r["id"]].set()
            else:
                raise Problem(f"Job {r['id']} is not under way: it is {r['state']}.")
        self.note("request", f"job {r['id']} stopped on request")
        return (f"Job {r['id']} is being stopped." + (" What it has read of the drive is kept with its map, "
                                                      "and it can be gone on with." if r["kind"] == "acquire" else ""),
                {"job": r["id"]})

    def op_verify(self, id=0):                       # noqa: A002
        if self.q("SELECT 1 FROM jobs WHERE kind = 'verify' AND state IN ('queued', 'running')"):
            raise Problem("The archive is being checked already.")
        what = "the whole archive"
        if id:
            r = self.image(id)
            what = f"image {r['id']} ({r['label']})"
        elif not self.q("SELECT 1 FROM images WHERE removed IS NULL"):
            raise Problem("There is nothing in the archive to check.")
        job = self.queue("verify", what, {"id": int(id) if id else 0})
        return f"Checking {what} against its checksums: job {job}. It reads every byte, so it takes a while.", {"job": job}

    def op_history(self, limit=40):
        try:
            limit = min(max(1, int(limit)), 200)
        except (TypeError, ValueError):
            limit = 40
        rows = [dict(r) for r in self.q("SELECT ts, who, what, ok, detail FROM events ORDER BY id DESC LIMIT ?", limit)]
        return ("\n".join(["What was done in Retro Lab, newest first:"] + [
            f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(e['ts']))}: {e['what']}"
            + ("" if e["ok"] else " (failed" + (f": {e['detail']}" if e["detail"] else "") + ")")
            for e in rows[:20]]) if rows else "Nothing has been done in Retro Lab yet."), {"events": rows}

    # ── the owner's alone ──
    def op_retry(self, id=""):                       # noqa: A002
        with self.wake:
            r = self.job(id)
            if r["state"] not in ("failed", "cancelled", "partial"):
                raise Problem(f"Job {r['id']} is {r['state']}: there is nothing to try again.")
            self.x("UPDATE jobs SET state = 'queued', attempts = attempts + 1, ended = NULL, error = '' WHERE id = ?",
                   r["id"])
            self.wake.notify_all()
        self.note("owner", f"job {r['id']} to be tried again")
        return (f"Job {r['id']} will be tried again." + (" It goes on from its map: only what is missing is read."
                                                         if r["kind"] == "acquire" else ""), {"job": r["id"]})

    def op_keep(self, id=""):                        # noqa: A002
        r = self.job(id)
        if r["kind"] != "acquire" or r["state"] != "partial":
            raise Problem("Only an acquisition that ended with parts unread can be kept as it is.")
        if not os.path.exists(self.path("originals", ".partial", r["id"] + ".img")):
            raise Problem("What that job read is no longer there.")
        args = dict(json.loads(r["args"]), keep=True, bad=json.loads(r["result"]).get("bad", 0))
        with self.wake:
            self.x("UPDATE jobs SET state = 'queued', args = ?, ended = NULL WHERE id = ?", json.dumps(args), r["id"])
            self.wake.notify_all()
        self.note("owner", f"job {r['id']} to be kept as it is")
        return (f"What job {r['id']} read is being made a master as it is: its checksum is taken first. The parts "
                "that could not be read are zeros in it, and it is marked as not whole."), {"job": r["id"]}

    def op_remove(self, id=0, sure=False):           # noqa: A002
        r = self.image(id)
        if sure is not True:
            raise Problem(f"Removing image {r['id']} ({r['label']}) deletes the master for good. It has to be "
                          "said to be meant.")
        try:
            os.unlink(self.path(r["path"]))
        except FileNotFoundError:
            pass
        self.x("UPDATE images SET removed = ? WHERE id = ?", time.time(), r["id"])
        self.note("owner", f"image {r['id']} removed from the archive")
        return f"Image {r['id']} ({r['label']}) is removed from the archive. Its recovery map and history are kept.", {}

    def op_rename(self, id=0, label="", machine=None, note=None, kind=""):   # noqa: A002
        r = self.image(id)
        if kind and kind not in KINDS:
            raise Problem("The shelves are: " + ", ".join(KINDS) + ".")
        machine = r["machine"] if machine is None else tidy(machine, 80)
        if machine:
            self.x("INSERT OR IGNORE INTO machines (name, created) VALUES (?, ?)", machine, time.time())
        # The shelf is a word in the catalogue: the file is named by its hash and stays where it is.
        self.x("UPDATE images SET label = ?, machine = ?, note = ?, kind = ? WHERE id = ?", tidy(label, 120) or r["label"],
               machine, r["note"] if note is None else tidy(note, 500), kind or r["kind"], r["id"])
        self.note("owner", f"image {r['id']} relabelled")
        return f"Image {r['id']} is put right.", {"image": self.image_view(self.image(r["id"]))}

    def op_watch(self):
        """What holds now that the owner would want to be told of: for
        douglas-agent's watch, which makes notices of it."""
        now = time.time()
        js = [self.job_view(r) for r in self.q("SELECT * FROM jobs WHERE ended > ? OR state = 'partial'", now - FAILED_S)]

        def brief(j: dict) -> dict:
            return {"id": j["id"], "kind": j["kind"], "what": j["what"], "ended": j["ended"], "image": j["image"]}
        return "", {
            "storage": self.room(),
            "unsound": [{"id": r["id"], "label": r["label"]} for r in
                        self.q("SELECT id, label FROM images WHERE removed IS NULL AND sound = 0")],
            "failed": [dict(brief(j), error=j["error"][:200]) for j in js if j["state"] == "failed"],
            "partial": [dict(brief(j), bad=j["result"].get("bad"), areas=j["result"].get("areas"))
                        for j in js if j["state"] == "partial"],
            "finished": [brief(j) for j in js if j["state"] == "done" and j["kind"] != "verify"
                         and now - (j["ended"] or 0) < RECENT_S]}

    def upload(self, ident) -> sqlite3.Row:
        rows = self.q("SELECT * FROM uploads WHERE id = ?", str(ident)) if JOB_ID.fullmatch(str(ident or "")) else []
        if not rows:
            raise Problem("There is no such upload: begin it again.")
        return rows[0]

    def op_upload_begin(self, name="", size=0, sha256=""):
        name = re.sub(r"[^A-Za-z0-9._ ()+-]", "_", os.path.basename(str(name))).strip(" .")[:120]
        try:
            size = int(size)
        except (TypeError, ValueError):
            size = 0
        if not name or size <= 0:
            raise Problem("An upload needs a file name and its size.")
        if sha256 and not re.fullmatch(r"[0-9a-f]{64}", str(sha256)):
            raise Problem("That is not a SHA-256.")
        self.room_for(2 * size, tidy(name, 80))        # it lies in incoming while it is copied into the archive
        ident = secrets.token_hex(4)
        open(self.path("incoming", f".upload-{ident}.part"), "wb").close()
        self.x("INSERT INTO uploads (id, name, size, sha256, created) VALUES (?,?,?,?,?)", ident, name, size,
               str(sha256), time.time())
        return "", {"upload": ident, "received": 0, "piece": UPLOAD_PIECE}

    def op_upload_piece(self, id="", offset=0, data=""):   # noqa: A002
        with self.lock:
            u = self.upload(id)
            # A piece is taken only where the last one ended. Sent again, or
            # out of turn, it is answered with where to go on from.
            if offset != u["received"]:
                return "", {"upload": u["id"], "received": u["received"], "taken": False}
            try:
                block = base64.b64decode(str(data), validate=True)
            except ValueError:
                raise Problem("That piece could not be read.") from None
            if not block or len(block) > UPLOAD_PIECE or u["received"] + len(block) > u["size"]:
                raise Problem("That piece is not the size a piece may be.")
            with open(self.path("incoming", f".upload-{u['id']}.part"), "r+b") as f:
                f.seek(u["received"])
                f.write(block)
            self.x("UPDATE uploads SET received = ? WHERE id = ?", u["received"] + len(block), u["id"])
            return "", {"upload": u["id"], "received": u["received"] + len(block), "taken": True}

    def op_upload_status(self, id=""):               # noqa: A002
        u = self.upload(id)
        return "", {"upload": u["id"], "received": u["received"], "size": u["size"], "name": u["name"]}

    def op_upload_end(self, id="", kind="", label="", machine=""):   # noqa: A002
        with self.lock:
            u = self.upload(id)
            if u["received"] != u["size"]:
                raise Problem(f"Only {amount(u['received'])} of {amount(u['size'])} has arrived.")
            name, n = u["name"], 1
            while os.path.exists(self.path("incoming", name)):
                stem, ext = os.path.splitext(u["name"])
                name, n = f"{stem}-{n}{ext}", n + 1
            os.rename(self.path("incoming", f".upload-{u['id']}.part"), self.path("incoming", name))
            self.x("DELETE FROM uploads WHERE id = ?", u["id"])
        job = self.queue("import", name, {"name": name, "kind": kind if kind in KINDS else "",
                                          "label": tidy(label or u["name"], 120), "machine": tidy(machine, 80),
                                          "sha256": u["sha256"], "source": "upload"})
        self.note("owner", f"upload of {name} complete (job {job})")
        return f"{tidy(name, 80)} has arrived and is being brought into the archive: job {job}.", {"job": job}

    # ── by itself ──
    def keep_house(self) -> None:
        """Every ten minutes: a master that has not been checked for long
        enough is checked, one at a time; an upload nobody finished in a
        week is cleared away."""
        while True:
            time.sleep(600)
            try:
                now = time.time()
                if VERIFY_DAYS > 0 and not self.q("SELECT 1 FROM jobs WHERE state IN ('queued', 'running')"):
                    due = self.q("SELECT id, label FROM images WHERE removed IS NULL AND COALESCE(verified, 0) < ? "
                                 "ORDER BY verified LIMIT 1", now - VERIFY_DAYS * 86400)
                    if due:
                        self.queue("verify", f"image {due[0]['id']} ({due[0]['label']})", {"id": due[0]["id"]})
                for u in self.q("SELECT id FROM uploads WHERE created < ?", now - 7 * 86400):
                    try:
                        os.unlink(self.path("incoming", f".upload-{u['id']}.part"))
                    except OSError:
                        pass
                    self.x("DELETE FROM uploads WHERE id = ?", u["id"])
            except Exception as e:                   # noqa: BLE001 - this thread outlives a bad round
                log(f"keeping house tripped: {type(e).__name__}: {e}")


def summary(fmt: dict) -> str:
    """What an image is, in a clause, for a list."""
    if not fmt:
        return ""
    if fmt.get("container") in ("packed", "rom"):
        return fmt.get("said", "").split(". ")[0].removeprefix("It is ").rstrip(".")
    if fmt.get("scheme"):
        kinds = [p["fs"]["fs"] + (f" \"{p['fs']['label']}\"" if p["fs"].get("label") else "")
                 for p in fmt.get("partitions") or [] if p.get("fs")]
        return f"{fmt['scheme']}" + (": " + ", ".join(kinds[:4]) if kinds else ", nothing in it recognised")
    if fmt.get("fs"):
        return fs_said(fmt["fs"])
    return "not recognised"


def tail(path: str, limit: int = 300) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path) - 2000))
            return tidy(f.read().decode("utf-8", "replace"), limit)
    except OSError:
        return ""


# ── the doors ────────────────────────────────────────────────────────────────

class Door(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        owner = self.server.role == "owner"
        try:
            _pid, uid, _gid = struct.unpack("3i", self.request.getsockopt(
                socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))
            if self.server.may is not None and uid not in self.server.may:
                reply = {"ok": False, "text": "Retro Lab does not answer that caller."}
            else:
                reply = self.server.lab.call(json.loads(self.rfile.readline(4_000_000 if owner else 65537) or b"null"),
                                             owner)
        except Exception as e:                       # noqa: BLE001 - one bad question, not the service
            log(f"a question tripped Retro Lab: {type(e).__name__}: {e}")
            reply = {"ok": False, "text": f"Retro Lab tripped over that ({type(e).__name__})."}
        try:
            self.wfile.write(json.dumps(reply).encode() + b"\n")
        except OSError:
            pass


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True
    allow_reuse_address = True


def uids(users: list[str]) -> set[int]:
    out = {0, os.getuid()}
    for user in users:
        try:
            out.add(pwd.getpwnam(user).pw_uid)
        except KeyError:
            log(f"there is no user {user} here")
    return out


def serve() -> None:
    os.umask(0o027)
    lab = Lab()
    servers = []
    names = (os.environ.get("LISTEN_FDNAMES") or "").split(":")
    if os.environ.get("LISTEN_PID") == str(os.getpid()) and int(os.environ.get("LISTEN_FDS") or 0) >= 1:
        for n, name in enumerate(names):             # systemd made the doors, and their groups say who may open them
            if name in ("assistant", "owner"):
                srv = Server(os.path.join(RUN, name + ".sock"), Door, bind_and_activate=False)
                srv.socket.close()
                srv.socket = socket.socket(fileno=3 + n)
                srv.role, srv.lab, srv.may = name, lab, None
                servers.append(srv)
    else:                                            # run by hand: the doors are made here
        os.makedirs(RUN, exist_ok=True)
        for name, users in (("assistant", CLIENTS), ("owner", OWNERS)):
            path = os.path.join(RUN, name + ".sock")
            try:
                os.unlink(path)
            except OSError:
                pass
            srv = Server(path, Door)
            os.chmod(path, 0o660)
            srv.role, srv.lab, srv.may = name, lab, uids(users)
            servers.append(srv)
    if not servers:
        sys.exit("douglas-retro: no door to answer at")
    for _ in range(WORKERS):
        threading.Thread(target=lab.work, daemon=True).start()
    threading.Thread(target=lab.keep_house, daemon=True).start()
    r = lab.room()
    log(f"the archive is {lab.root}: {r['held'] >> 20} MB held, room for {r['left'] >> 20} MB more; "
        f"{WORKERS} worker{'' if WORKERS == 1 else 's'}; ddrescue {'installed' if have_ddrescue() else 'not installed'}; "
        f"doors: {', '.join(s.role for s in servers)}")
    for srv in servers[1:]:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    servers[0].serve_forever()


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "inspect":
        print(inspect_said(inspect(sys.argv[2], sys.argv[2])))
    elif len(sys.argv) == 2 and sys.argv[1] == "serve":
        serve()
    else:
        sys.exit(__doc__.split("\n\nTwo doors")[0])


if __name__ == "__main__":
    main()
