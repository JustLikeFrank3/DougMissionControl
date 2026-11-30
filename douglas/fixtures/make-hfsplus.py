#!/usr/bin/env python3
"""douglas/fixtures/make-hfsplus.py — makes macintosh-hd.hfsplus.gz and
macintosh-hd.json, the reference HFS+ volume douglas/test_douglas_retro.py
reads.

    apt install hfsprogs sleuthkit && python3 douglas/fixtures/make-hfsplus.py

Nothing on this machine will write files into an HFS+ volume and leave it
sound (libhfsp's tools do not), so the volume is written here, from Apple's
Technical Note TN1150. A volume and a reader by the same hand prove only that
the hand is consistent, so two others are asked:

  * Apple's own checker (fsck.hfsplus, from hfsprogs) has to find the volume
    sound: both trees, the allocation file, every count.
  * The Sleuth Kit reads it (fls, istat, icat), and what IT finds is what is
    written down as expected: every file's path, sizes, type, creator, dates
    and both forks' checksums.

Retro Lab's reader is then held to The Sleuth Kit's reading of a volume
Apple's checker passes. It is laid out the way a drive from Mac OS 8.1 to 9
is: HFS+ inside an HFS wrapper. The result is committed, so the tests need
none of these programs.
"""

import gzip
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
BS = 4096                       # allocation block
NODE = 4096                     # B-tree node
BLOCKS = 2048                   # 8 MB
T0 = 3_000_000_000              # 1999, in seconds since 1904
WRAP = 8192                     # where the HFS+ volume starts inside its wrapper


def name_bytes(name: str) -> bytes:
    u = unicodedata.normalize("NFD", name).encode("utf-16-be")
    return struct.pack(">H", len(u) // 2) + u


def fold(name: str) -> list[int]:
    """The order HFS+ keeps names in, for names of this fixture's kind:
    decomposed, compared case-folded, unit by unit."""
    return [ord(c) for c in unicodedata.normalize("NFD", name).lower()]


def fork(length: int, extents: list[tuple[int, int]]) -> bytes:
    ext = b"".join(struct.pack(">II", s, n) for s, n in extents[:8]).ljust(64, b"\x00")
    return struct.pack(">QII", length, 0, sum(n for _s, n in extents)) + ext


def perms(mode: int) -> bytes:
    return struct.pack(">IIBBHI", 501, 20, 0, 0, mode, 0)


def tree(records: list[bytes], max_key: int, attributes: int, compare: int, nodes_total: int) -> bytes:
    """A B-tree file from its leaf records, already in key order: leaves
    packed in order, an index level over each level until one node is left."""
    def pack(kind: int, height: int, recs: list[bytes]) -> bytearray:
        node = bytearray(NODE)
        struct.pack_into(">IIbBHH", node, 0, 0, 0, kind, height, len(recs), 0)
        at = 14
        for i, r in enumerate(recs):
            node[at:at + len(r)] = r
            struct.pack_into(">H", node, NODE - 2 * (i + 1), at)
            at += len(r)
        struct.pack_into(">H", node, NODE - 2 * (len(recs) + 1), at)
        return node

    def level(recs: list[bytes], kind: int, height: int) -> list[list[bytes]]:
        out, cur, used = [], [], 14
        # A leaf is left 600 bytes short of full. The volume is as sound either way; but The Sleuth Kit (4.12)
        # takes a thread record to be as long as the longest there could be, and refuses one that sits in the
        # last 520 bytes of its node. It is the reader this volume is held to, so its leaves are packed for it.
        room = NODE - (600 if kind == -1 else 0)
        for r in recs:
            if used + len(r) + 2 * (len(cur) + 2) > room:
                out.append(cur)
                cur, used = [], 14
            cur.append(r)
            used += len(r)
        return out + [cur] if cur else out

    def key_of(rec: bytes) -> bytes:
        return rec[:2 + struct.unpack(">H", rec[:2])[0]]

    nodes: list[bytearray] = [bytearray(NODE)]          # the header node, filled in last
    groups, height, first_leaf, last_leaf, root = level(records, -1, 1), 1, 0, 0, 0
    kind = -1
    while True:
        start = len(nodes)
        for g in groups:
            nodes.append(pack(kind, height, g))
        for i in range(start, len(nodes)):               # the nodes of one level know their neighbours
            struct.pack_into(">II", nodes[i], 0, i + 1 if i + 1 < len(nodes) else 0, i - 1 if i > start else 0)
        if kind == -1:
            first_leaf, last_leaf = (start, len(nodes) - 1) if groups else (0, 0)
        if len(groups) <= 1:
            root = start if groups else 0
            break
        groups = level([key_of(g[0]) + struct.pack(">I", start + i) for i, g in enumerate(groups)], 0, height + 1)
        kind, height = 0, height + 1
    assert len(nodes) <= nodes_total, "the tree does not fit its file"
    head = struct.pack(">HIIIIHHIIHIBBI", height if records else 0, root, len(records), first_leaf, last_leaf, NODE,
                       max_key, nodes_total, nodes_total - len(nodes), 0, NODE, 0, compare, attributes).ljust(106, b"\x00")
    bitmap = bytearray(NODE - 14 - 106 - 128 - 8)
    for i in range(len(nodes)):
        bitmap[i // 8] |= 0x80 >> (i % 8)
    nodes[0] = pack(1, 0, [head, bytes(128), bytes(bitmap)])
    return b"".join(bytes(n) for n in nodes).ljust(nodes_total * NODE, b"\x00")


def build() -> bytes:
    vol = bytearray(BLOCKS * BS)
    used = [False] * BLOCKS
    free_at = [0]

    def take(n: int, at: int | None = None) -> int:
        start = free_at[0] if at is None else at
        assert not any(used[start:start + n]) and start + n <= BLOCKS - 1
        used[start:start + n] = [True] * n
        if at is None:
            free_at[0] = start + n
        return start

    take(1)                                             # the boot blocks and the volume header
    used[BLOCKS - 1] = True                             # the spare header, at the far end
    alloc_at = take(1)
    ext_nodes, cat_nodes = 4, 24
    ext_at, cat_at = take(ext_nodes), take(cat_nodes)

    next_id = [16]
    cat: list[tuple[tuple, bytes]] = []
    overflow: list[tuple[tuple, bytes]] = []
    kids: dict[int, int] = {}
    counts = {"files": 0, "folders": 0}

    def key(parent: int, name: str) -> bytes:
        nb = name_bytes(name)
        return struct.pack(">HI", 4 + len(nb), parent) + nb

    def thread(kind: int, ident: int, parent: int, name: str) -> None:
        cat.append(((ident, []), key(ident, "") + struct.pack(">hhI", kind, 0, parent) + name_bytes(name)))

    def folder(parent: int, name: str, ident: int | None = None, when: int = T0) -> int:
        ident = ident or next_id[0]
        if ident >= 16:
            next_id[0] += 1
            counts["folders"] += 1
        kids[parent] = kids.get(parent, 0) + 1
        cat.append(((parent, fold(name)), [ident, when]))          # the record is made at the end, with its valence
        folders[ident] = (parent, name, when)
        thread(3, ident, parent, name)
        return ident

    def put(data: bytes, pieces: int = 1) -> list[tuple[int, int]]:
        """A fork's bytes on the disk: in one run, or in `pieces`, with a
        block left between them so that they are apart."""
        blocks = -(-len(data) // BS)
        if not blocks:
            return []
        sizes = [blocks // pieces + (1 if i < blocks % pieces else 0) for i in range(pieces)]
        out, at = [], 0
        for n in [s for s in sizes if s]:
            start = take(n)
            if pieces > 1:
                free_at[0] += 1                                    # a gap, left free
            vol[start * BS:start * BS + n * BS] = data[at:at + n * BS].ljust(n * BS, b"\x00")
            out.append((start, n))
            at += n * BS
        return out

    def file(parent: int, name: str, ftype: bytes, creator: bytes, data: bytes, rsrc: bytes = b"", pieces: int = 1,
             made: int = T0, changed: int = T0) -> int:
        ident = next_id[0]
        next_id[0] += 1
        counts["files"] += 1
        kids[parent] = kids.get(parent, 0) + 1
        dext, rext = put(data, pieces), put(rsrc)
        for which, ext in ((0x00, dext), (0xFF, rext)):
            done = sum(n for _s, n in ext[:8])
            for i in range(8, len(ext), 8):
                chunk = ext[i:i + 8]
                overflow.append(((ident, which, done), struct.pack(">HBBII", 10, which, 0, ident, done)
                                 + b"".join(struct.pack(">II", s, n) for s, n in chunk).ljust(64, b"\x00")))
                done += sum(n for _s, n in chunk)
        rec = (struct.pack(">hHII", 2, 0x0002, 0, ident) + struct.pack(">IIIII", made, changed, changed, changed, 0)
               + perms(0o100644) + ftype + creator + bytes(8) + bytes(16) + struct.pack(">II", 0, 0)
               + fork(len(data), dext) + fork(len(rsrc), rext))
        assert len(rec) == 248
        cat.append(((parent, fold(name)), key(parent, name) + rec))
        thread(4, ident, parent, name)
        return ident

    folders: dict[int, tuple] = {}
    root = folder(1, "Macintosh HD", 2)
    docs = folder(root, "Documents")
    school = folder(docs, "School")
    music = folder(root, "Music")
    apps = folder(root, "Applications")
    filler = folder(root, "Filler")
    essay = ("1984 and the Language of Power\r\rby Frank, tenth grade English\r\rOrwell's Newspeak shrinks the "
             "dictionary so that a thought has no word to be had in. Winston's diary is his first crime. "
             "The café at the end is where he learns to love Big Brother.\r").encode("mac_roman")
    file(school, "1984 essay", b"TEXT", b"ttxt", essay, bytes(range(256)) * 5 + b"vers" + b"Monaco" * 30,
         made=T0 + 1000, changed=T0 + 86400)
    word = (bytes([0xD0, 0xCF, 0x11, 0xE0]) * 30 + b"College application essay draft\rI have been building computers "
            b"since the Performa my family bought in 1995. Jonathan Finkel taught me to write clearly."
            + bytes([0, 1, 0xFE, 0x13]) * 80 + b"The lab closes at nine on weekdays." + bytes(700))
    file(docs, "College essay", b"W8BN", b"MSWD", word, made=T0 + 5_000_000, changed=T0 + 5_100_000)
    file(docs, "Café résumé.txt", b"TEXT", b"ttxt", "Résumé: lab assistant, 1999 to 2001.\r".encode("mac_roman"),
         made=T0 + 9_000_000, changed=T0 + 9_000_500)
    file(docs, "Budget 9/99", b"TEXT", b"R*ch", b"Rent 400\rFloppies 12\r", made=T0 + 100, changed=T0 + 200)
    # Two real documents, written by LibreOffice (Word 97, and RTF) from the same story. In the Word file the
    # text is kept sixteen bits a letter, so no run of words is to be found among its bytes: it has to be converted.
    with open(os.path.join(HERE, "lighthouse-story.doc"), "rb") as f:
        file(docs, "Lighthouse story", b"W8BN", b"MSWD", f.read(), made=T0 + 20_000_000, changed=T0 + 20_000_900)
    with open(os.path.join(HERE, "lighthouse-story.rtf"), "rb") as f:
        file(docs, "Lighthouse story.rtf", b"RTF ", b"MSWD", f.read(), made=T0 + 20_001_000, changed=T0 + 20_001_000)
    file(docs, "Not a document", b"W8BN", b"MSWD", bytes(range(256)) * 9, made=T0, changed=T0)
    file(music, "Tenth Grade Song.mid", b"Midi", b"TVOD", b"MThd" + bytes([0, 0, 0, 6, 0, 1, 0, 3, 1, 224]) + b"MTrk" + bytes(900))
    file(apps, "SimpleText", b"APPL", b"ttxt", b"", b"CODE" + bytes(range(256)) * 40, made=T0 - 50_000_000, changed=T0 - 50_000_000)
    file(root, "Big Fragmented File", b"BINA", b"????", b"".join(struct.pack(">I", i * 7) for i in range(45000)), pieces=20)
    file(root, "Empty", b"TEXT", b"ttxt", b"")
    for i in range(70):                                  # enough records for a tree of more than one level
        file(filler, f"filler {i:02d}", b"TEXT", b"ttxt", (f"filler number {i:02d}\r" * 20).encode(), changed=T0 + i)

    records = []
    for sort_key, rec in cat:
        if isinstance(rec, list):                        # a folder: its record, now that its children are counted
            ident, when = rec
            parent, name, _w = folders[ident]
            rec = key(parent, name) + (struct.pack(">hHII", 1, 0, kids.get(ident, 0), ident)
                                       + struct.pack(">IIIII", when, when, when, when, 0) + perms(0o040755)
                                       + bytes(16) + bytes(16) + struct.pack(">II", 0, 0))
        records.append((sort_key, rec))
    records.sort(key=lambda r: r[0])
    overflow.sort(key=lambda r: (r[0][1], r[0][0], r[0][2]))
    cat_file = tree([r for _k, r in records], 516, 0x6, 0xCF, cat_nodes)
    ext_file = tree([r for _k, r in overflow], 10, 0x2, 0, ext_nodes)
    vol[cat_at * BS:(cat_at + cat_nodes) * BS] = cat_file
    vol[ext_at * BS:(ext_at + ext_nodes) * BS] = ext_file
    bitmap = bytearray(BS)
    for i, u in enumerate(used):
        if u:
            bitmap[i // 8] |= 0x80 >> (i % 8)
    vol[alloc_at * BS:(alloc_at + 1) * BS] = bitmap
    head = (struct.pack(">2sHI4sI", b"H+", 4, 0x100, b"10.0", 0) + struct.pack(">IIII", T0 - 60_000_000, T0 + 9_000_500, 0, T0)
            + struct.pack(">IIIIIIIIIIQ", counts["files"], counts["folders"], BS, BLOCKS, used.count(False), free_at[0],
                          65536, 65536, next_id[0], 1, 1)
            + bytes(32) + fork(BS, [(alloc_at, 1)]) + fork(ext_nodes * NODE, [(ext_at, ext_nodes)])
            + fork(cat_nodes * NODE, [(cat_at, cat_nodes)]) + bytes(80) + bytes(80)).ljust(512, b"\x00")
    vol[1024:1536] = head
    vol[len(vol) - 1024:len(vol) - 512] = head

    # The wrapper: an HFS master directory block that says an HFS+ volume is inside.
    out = bytearray(WRAP) + vol + bytearray(4096)
    mdb = bytearray(512)
    name = b"Macintosh HD"
    struct.pack_into(">2sIIH", mdb, 0, b"BD", T0 - 60_000_000, T0, 0x100)
    struct.pack_into(">HIIH", mdb, 18, BLOCKS, BS, BS, WRAP // 512)
    mdb[36] = len(name)
    mdb[37:37 + len(name)] = name
    struct.pack_into(">2sHH", mdb, 124, b"H+", 0, BLOCKS)
    out[1024:1536] = mdb
    out[len(out) - 1024:len(out) - 512] = mdb
    return bytes(out)


def main() -> None:
    image = build()
    work = tempfile.mkdtemp()
    whole, inner = os.path.join(work, "wrapped.img"), os.path.join(work, "inner.img")
    with open(whole, "wb") as f:
        f.write(image)
    with open(inner, "wb") as f:
        f.write(image[WRAP:WRAP + BLOCKS * BS])
    said = subprocess.run(["fsck.hfsplus", "-n", "-f", inner], capture_output=True, text=True)
    print(said.stdout.strip().splitlines()[-1] if said.stdout.strip() else said.stderr.strip())
    if "appears to be OK" not in said.stdout:
        print(said.stdout + said.stderr)
        sys.exit("Apple's checker does not find the volume sound: nothing was written")

    def tsk(*cmd: str) -> bytes:
        return subprocess.run(list(cmd), capture_output=True, check=True).stdout

    files = {}
    for line in tsk("fls", "-r", "-p", "-f", "hfs", inner).decode().splitlines():
        m = re.match(r"r/r (\d+):\t(.*)$", line)
        if not m or m.group(2).startswith("$") or "HFS+ Private" in m.group(2) or m.group(2).startswith("^^^^"):
            continue
        inode, path = m.group(1), m.group(2)
        info = tsk("istat", "-f", "hfs", inner, inode).decode()
        data = tsk("icat", "-f", "hfs", inner, inode)
        rsrc = b""
        if re.search(r"RSRC|Resource", info, re.I) and re.search(r"Type: RSRC.*size: (\d+)", info):
            rsrc = tsk("icat", "-f", "hfs", inner, f"{inode}-4353")
        type_m, creator_m = re.search(r"File type:\s*(?:[0-9a-fA-F]+\s+)?(\S.*)", info), re.search(r"File creator:\s*(?:[0-9a-fA-F]+\s+)?(\S.*)", info)
        files[path] = {"data": len(data), "rsrc": len(rsrc), "data_sha256": hashlib.sha256(data).hexdigest(),
                       "rsrc_sha256": hashlib.sha256(rsrc).hexdigest(),
                       "type": type_m.group(1).strip() if type_m else "", "creator": creator_m.group(1).strip() if creator_m else "",
                       "created": re.search(r"Created:\t(\S+ \S+)", info).group(1),
                       "modified": re.search(r"Content Modified:\t(\S+ \S+)", info).group(1)}
    with open(os.path.join(HERE, "macintosh-hd.json"), "w") as f:
        json.dump({"read_by": "The Sleuth Kit (fls, istat, icat)", "checked_by": "fsck.hfsplus (hfsprogs): "
                   + said.stdout.strip().splitlines()[-1], "volume": "Macintosh HD", "inner_offset": WRAP,
                   "inner_size": BLOCKS * BS, "files": files}, f, indent=1, sort_keys=True)
    with gzip.GzipFile(os.path.join(HERE, "macintosh-hd.hfsplus.gz"), "wb", 9, mtime=0) as f:
        f.write(image)
    print(len(files), "files, as The Sleuth Kit reads them, written down")


if __name__ == "__main__":
    main()
