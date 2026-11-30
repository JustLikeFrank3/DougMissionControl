#!/usr/bin/env python3
"""douglas/fixtures/make-hfsplus.py — makes the two reference HFS+ volumes
douglas/test_douglas_retro.py reads, each with what is expected of it:

    macintosh-hd.hfsplus.gz, macintosh-hd.json   a drive from Mac OS 8.1 to 9
    macosx.hfsplus.gz, macosx.json               a drive from Mac OS X: files it
                                                 compressed, hard links, a
                                                 symbolic link, extended attributes

    apt install hfsprogs sleuthkit lzfse && python3 douglas/fixtures/make-hfsplus.py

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

The Mac OS X volume has what TN1150 and Apple's published sources describe
and no Linux tool writes: an attributes tree, files compressed the way Mac
OS X 10.6 and later compress them (decmpfs: zlib, LZVN and LZFSE, in the
attribute and in the resource fork), hard links with their chain, and a
symbolic link. Apple's checker has to pass it too. The Sleuth Kit reads the
zlib and LZVN files and the hard links, and is the witness for those; it
does not read LZFSE, so for those what is written down is what was put in,
and the manifest says which is which. None of it was made by a Macintosh:
tools/make-mac-fixtures.sh makes the same on a real one.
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
import zlib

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
    return [ord(c) or 0xFFFF for c in unicodedata.normalize("NFD", name).lower()]     # a NUL sorts last: Apple's table says so


def fork(length: int, extents: list[tuple[int, int]], clump: int = 0) -> bytes:
    ext = b"".join(struct.pack(">II", s, n) for s, n in extents[:8]).ljust(64, b"\x00")
    return struct.pack(">QII", length, clump, sum(n for _s, n in extents)) + ext


def perms(mode: int, owner: int = 501, group: int = 20, oflags: int = 0, special: int = 0) -> bytes:
    return struct.pack(">IIBBHI", owner, group, 0, oflags, mode, special)


def lzfse(data: bytes) -> bytes:
    return subprocess.run(["lzfse", "-encode"], input=data, capture_output=True, check=True).stdout


def lzvn(data: bytes) -> bytes:
    """One LZVN stream, as Mac OS X puts in a compressed file: what the lzfse
    tool makes of something small, without the block it wraps it in."""
    out = lzfse(data)
    assert out[:4] == b"bvxn" and out[-4:] == b"bvx$" and len(data) < 4096, "lzfse did not use LZVN for this"
    raw, packed = struct.unpack("<II", out[4:12])
    assert raw == len(data) and packed == len(out) - 16
    return out[12:-4]


def decmpfs(kind: int, size: int, payload: bytes = b"") -> bytes:
    return b"fpmc" + struct.pack("<IQ", kind, size) + payload


def zlib_fork(data: bytes) -> bytes:
    """A resource fork holding a file's data as Mac OS X compresses it with
    zlib (type 4): a table of blocks, each 64 KB of the file, and the
    resource map Apple writes after them. A block zlib cannot make smaller is
    kept as it is, behind a byte that says so."""
    chunks = [data[i:i + 65536] for i in range(0, len(data), 65536)]
    blocks = [min((zlib.compress(c, 9), b"\xff" + c), key=len) if n != 1 else b"\xff" + c for n, c in enumerate(chunks)]
    table, at = b"", 4 + 8 * len(blocks)
    for b in blocks:
        table += struct.pack("<II", at, len(b))
        at += len(b)
    body = struct.pack("<I", len(blocks)) + table + b"".join(blocks)
    res_map = (bytes(16) + bytes(4) + bytes(2) + bytes(2) + struct.pack(">HH", 0x1C, 0x32) + struct.pack(">H", 0) + b"cmpf"
               + struct.pack(">HH", 0, 0x0A) + struct.pack(">HhB", 1, -1, 0) + bytes(3) + bytes(4))
    assert len(res_map) == 50
    return (struct.pack(">IIII", 0x100, 0x100 + 4 + len(body), 4 + len(body), 50).ljust(0x100, b"\x00")
            + struct.pack(">I", len(body)) + body + res_map)


def lz_fork(blocks: list[bytes]) -> bytes:
    """A resource fork holding a file's data as LZVN or LZFSE blocks (types
    8 and 12): where each block begins, then the blocks."""
    at, table = 4 * (len(blocks) + 1), b""
    for b in blocks:
        table += struct.pack("<I", at)
        at += len(b)
    return table + struct.pack("<I", at) + b"".join(blocks)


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


def build(modern: bool = False) -> tuple[bytes, dict]:
    """The volume, and of what a Macintosh would show on it, what was put there."""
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
    ext_nodes, cat_nodes, attr_nodes = 4, 24, 8 if modern else 0
    ext_at, cat_at = take(ext_nodes), take(cat_nodes)
    attr_at = take(attr_nodes) if modern else 0
    attrs: list[tuple[tuple, bytes]] = []
    put_in: dict = {}

    def attr(ident: int, name: str, value: bytes, in_fork: bool = False) -> None:
        """An extended attribute: in its record, or in blocks of its own."""
        u = name.encode("utf-16-be")
        k = struct.pack(">HHIIH", 12 + len(u), 0, ident, 0, len(u) // 2) + u
        if in_fork:
            rec = struct.pack(">II", 0x20, 0) + fork(len(value), put(value))
        else:
            rec = struct.pack(">IIII", 0x10, 0, 0, len(value)) + value + bytes(len(value) % 2)
        attrs.append(((ident, list(u), 0), k + rec))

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

    def folder(parent: int, name: str, ident: int | None = None, when: int = T0, finder: int = 0) -> int:
        ident = ident or next_id[0]
        if ident >= 16:
            next_id[0] += 1
            counts["folders"] += 1
        kids[parent] = kids.get(parent, 0) + 1
        cat.append(((parent, fold(name)), [ident, when, finder]))  # the record is made at the end, with its valence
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
             made: int = T0, changed: int = T0, mode: int = 0o100644, flags: int = 0, first_link: int = 0, finder: int = 0,
             xattrs: dict | None = None, **bsd: int) -> int:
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
        for n, v in (xattrs or {}).items():
            attr(ident, n, v, in_fork=len(v) > 3000)
        rec = (struct.pack(">hHII", 2, 0x0002 | flags | (0x0004 if xattrs else 0), first_link, ident)
               + struct.pack(">IIIII", made, changed, changed, changed, 0)
               + perms(mode, **bsd) + ftype + creator + struct.pack(">H", finder) + bytes(6) + bytes(16) + struct.pack(">II", 0, 0)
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
    if modern:
        made = T0 - 60_000_000                           # when the volume was made: what a hard link's dates are
        osx = folder(root, "Mac OS X")
        packed = folder(osx, "Compressed")
        links = folder(osx, "Links")
        tagged = folder(osx, "Attributes")
        words = ("Notes from the lab, kept on the iMac after the Performa was put away.\n"
                 "The backup drive is in the second drawer. The Zip disks are labelled by year.\n").encode() * 3

        def squeezed(name: str, kind: int, data: bytes, payload: bytes = b"", rsrc: bytes = b"", witness: str = "tsk") -> None:
            file(packed, name, b"TEXT", b"ttxt", b"", rsrc, oflags=0x20, xattrs={"com.apple.decmpfs": decmpfs(kind, len(data), payload)})
            put_in["Mac OS X/Compressed/" + name] = {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data),
                                                     "packed": kind, "witness": witness}

        big = b"".join(b"%06d the quick brown fox jumps over the lazy dog\n" % i for i in range(1500)) \
            + bytes(range(256)) * 300 + b"and the end of the long file\n"                 # three blocks; the second kept as it is
        squeezed("zlib in the attribute.txt", 3, words, zlib.compress(words, 9))
        squeezed("kept as it is in the attribute.txt", 3, b"too short to squeeze\n", b"\xff" + b"too short to squeeze\n")
        squeezed("zlib in the resource fork.txt", 4, big, rsrc=zlib_fork(big))
        squeezed("LZVN in the attribute.txt", 7, words, lzvn(words))
        squeezed("LZVN in the resource fork.txt", 8, words * 4, rsrc=lz_fork([lzvn(words * 4)]))
        squeezed("LZFSE in the attribute.txt", 11, words, lzfse(words), witness="source")
        squeezed("LZFSE in the resource fork.txt", 12, big, rsrc=lz_fork([lzfse(big[i:i + 65536]) for i in range(0, len(big), 65536)]),
                 witness="source")
        squeezed("empty.txt", 3, b"", b"\xff")
        # A file with two names. The file itself is in a folder no Macintosh shows; each name is a small file that
        # says which one it is, and the names are kept in a chain.
        private = folder(root, "\x00\x00\x00\x00HFS+ Private Data", when=made, finder=0x5000)
        shared = b"One file with two names: the budget, kept in two folders at once.\n" * 40
        node = next_id[0]
        first, second = node + 1, node + 2
        file(private, f"iNode{node}", b"TEXT", b"ttxt", shared, made=T0 + 300, changed=T0 + 400, flags=0x0020, first_link=first,
             special=2, xattrs={"com.apple.metadata:kMDItemComment": b"shared between two folders"})
        file(links, "Budget (a hard link)", b"hlnk", b"hfs+", b"", made=made, changed=made, mode=0o100444, flags=0x0020,
             finder=0x0100, owner=0, group=second, special=node)
        file(docs, "Budget (the other name)", b"hlnk", b"hfs+", b"", made=made, changed=made, mode=0o100444, flags=0x0020,
             finder=0x0100, owner=first, group=0, special=node)
        for where_, name in (("Mac OS X/Links/Budget (a hard link)", 0), ("Documents/Budget (the other name)", 0)):
            put_in[where_] = {"sha256": hashlib.sha256(shared).hexdigest(), "size": len(shared), "link": "hard",
                              "xattrs": {"com.apple.metadata:kMDItemComment": "shared between two folders"}}
        file(links, "A way to the essay", b"slnk", b"rhap", b"../../Documents/School/1984 essay", mode=0o120755)
        put_in["Mac OS X/Links/A way to the essay"] = {"symlink": "../../Documents/School/1984 essay"}
        where_from = b"bplist00\xa1\x01_\x10\x1ehttp://example.invalid/lab-notes\x08\n\x00\x00\x00\x00\x00\x00\x01\x01" + bytes(20)
        long_one = ("A long attribute, of the kind that is kept in blocks of its own. " * 80).encode()
        notes = b"Notes that came from somewhere else.\n"
        file(tagged, "Downloaded notes.txt", b"TEXT", b"ttxt", notes,
             xattrs={"com.apple.quarantine": b"0002;4a2b3c4d;Safari;", "com.apple.metadata:kMDItemWhereFroms": where_from})
        put_in["Mac OS X/Attributes/Downloaded notes.txt"] = {"xattrs_sha256": {
            n: hashlib.sha256(v).hexdigest() for n, v in (("com.apple.quarantine", b"0002;4a2b3c4d;Safari;"),
                                                           ("com.apple.metadata:kMDItemWhereFroms", where_from))}}
        # An attribute too long for its record is kept in blocks of its own. The Sleuth Kit (4.12) reads no file
        # that has one, so for this file what is written down is what was put in.
        file(tagged, "Long attribute.txt", b"TEXT", b"ttxt", notes, xattrs={"org.example.long": long_one})
        put_in["Mac OS X/Attributes/Long attribute.txt"] = {
            "source": {"data": len(notes), "rsrc": 0, "data_sha256": hashlib.sha256(notes).hexdigest(), "type": "TEXT", "creator": "ttxt",
                       "witness": "what was put in (The Sleuth Kit reads no file with an attribute kept in blocks of its own)"},
            "xattrs_sha256": {"org.example.long": hashlib.sha256(long_one).hexdigest()}}

    records = []
    for sort_key, rec in cat:
        if isinstance(rec, list):                        # a folder: its record, now that its children are counted
            ident, when, finder = rec
            parent, name, _w = folders[ident]
            rec = key(parent, name) + (struct.pack(">hHII", 1, 0, kids.get(ident, 0), ident)
                                       + struct.pack(">IIIII", when, when, when, when, 0) + perms(0o040755)
                                       + bytes(8) + struct.pack(">H", finder) + bytes(6) + bytes(16) + struct.pack(">II", 0, 0))
        records.append((sort_key, rec))
    records.sort(key=lambda r: r[0])
    overflow.sort(key=lambda r: (r[0][1], r[0][0], r[0][2]))
    cat_file = tree([r for _k, r in records], 516, 0x6, 0xCF, cat_nodes)
    ext_file = tree([r for _k, r in overflow], 10, 0x2, 0, ext_nodes)
    vol[cat_at * BS:(cat_at + cat_nodes) * BS] = cat_file
    vol[ext_at * BS:(ext_at + ext_nodes) * BS] = ext_file
    if modern:
        attrs.sort(key=lambda r: r[0])
        vol[attr_at * BS:(attr_at + attr_nodes) * BS] = tree([r for _k, r in attrs], 266, 0x6, 0, attr_nodes)
    bitmap = bytearray(BS)
    for i, u in enumerate(used):
        if u:
            bitmap[i // 8] |= 0x80 >> (i % 8)
    vol[alloc_at * BS:(alloc_at + 1) * BS] = bitmap
    head = (struct.pack(">2sHI4sI", b"H+", 4, 0x100, b"10.0", 0) + struct.pack(">IIII", T0 - 60_000_000, T0 + 9_000_500, 0, T0)
            + struct.pack(">IIIIIIIIIIQ", counts["files"], counts["folders"], BS, BLOCKS, used.count(False), free_at[0],
                          65536, 65536, next_id[0], 1, 1)
            + bytes(32) + fork(BS, [(alloc_at, 1)]) + fork(ext_nodes * NODE, [(ext_at, ext_nodes)])
            + fork(cat_nodes * NODE, [(cat_at, cat_nodes)])
            + (fork(attr_nodes * NODE, [(attr_at, attr_nodes)], attr_nodes * NODE) if modern else bytes(80)) + bytes(80)).ljust(512, b"\x00")
    vol[1024:1536] = head
    vol[len(vol) - 1024:len(vol) - 512] = head
    if modern:                                           # a Mac OS X volume has no wrapper round it
        return bytes(vol), put_in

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
    return bytes(out), put_in


def main() -> None:
    made(False, "macintosh-hd", "Macintosh HD")
    made(True, "macosx", "Macintosh HD")


def made(modern: bool, stem: str, volume: str) -> None:
    image, put_in = build(modern)
    work = tempfile.mkdtemp()
    inner = os.path.join(work, "inner.img")
    with open(inner, "wb") as f:
        f.write(image if modern else image[WRAP:WRAP + BLOCKS * BS])
    said = subprocess.run(["fsck.hfsplus", "-n", "-f", inner], capture_output=True, text=True)
    print(said.stdout.strip().splitlines()[-1] if said.stdout.strip() else said.stderr.strip())
    if "appears to be OK" not in said.stdout:
        print(said.stdout + said.stderr)
        sys.exit("Apple's checker does not find the volume sound: nothing was written")

    def tsk(*cmd: str) -> bytes:
        got = subprocess.run(list(cmd), capture_output=True)
        return got.stdout if got.returncode == 0 else b""

    files = {}
    for line in tsk("fls", "-r", "-p", "-f", "hfs", inner).decode().splitlines():
        m = re.match(r"(?:r/r|l/l) (\d+):\t(.*)$", line)
        if not m or m.group(2).startswith("$") or "HFS+ Private" in m.group(2) or m.group(2).startswith("^^^^"):
            continue
        inode, path = m.group(1), m.group(2)
        info = tsk("istat", "-f", "hfs", inner, inode).decode()
        data = tsk("icat", "-f", "hfs", inner, inode)
        want = put_in.get(path)
        if want and "symlink" in want:                   # written down, and not a file to be read
            files[path] = {"symlink": want["symlink"], "tsk_reads": data.decode()}
            continue
        if want and "source" in want:
            files[path] = dict(want["source"], xattrs_sha256=want["xattrs_sha256"])
            continue
        if want and "packed" in want:
            agrees = hashlib.sha256(data).hexdigest() == want["sha256"]
            assert agrees or want["witness"] == "source", f"The Sleuth Kit reads {path} otherwise than it was written"
            files[path] = {"data": want["size"], "rsrc": 0, "data_sha256": want["sha256"], "packed": want["packed"],
                           "witness": "The Sleuth Kit" if agrees else "what was put in (The Sleuth Kit does not read this kind)",
                           "type": "TEXT", "creator": "ttxt"}
            continue
        rsrc = b""
        if re.search(r"RSRC|Resource", info, re.I) and re.search(r"Type: RSRC.*size: (\d+)", info):
            rsrc = tsk("icat", "-f", "hfs", inner, f"{inode}-4353")
        type_m, creator_m = re.search(r"File type:\s*(?:[0-9a-fA-F]+\s+)?(\S.*)", info), re.search(r"File creator:\s*(?:[0-9a-fA-F]+\s+)?(\S.*)", info)
        files[path] = {"data": len(data), "rsrc": len(rsrc), "data_sha256": hashlib.sha256(data).hexdigest(),
                       "rsrc_sha256": hashlib.sha256(rsrc).hexdigest(),
                       "type": type_m.group(1).strip() if type_m else "", "creator": creator_m.group(1).strip() if creator_m else "",
                       "created": re.search(r"Created:\t(\S+ \S+)", info).group(1),
                       "modified": re.search(r"Content Modified:\t(\S+ \S+)", info).group(1)}
        if want and want.get("link"):
            assert files[path]["data_sha256"] == want["sha256"], f"The Sleuth Kit reads the link {path} otherwise than it was written"
            files[path].update(link=want["link"], xattrs=want["xattrs"])
        if want and "xattrs_sha256" in want:
            files[path]["xattrs_sha256"] = want["xattrs_sha256"]
    missing = sorted(set(put_in) - set(files))
    assert not missing, f"The Sleuth Kit does not list {missing}"
    with open(os.path.join(HERE, stem + ".json"), "w") as f:
        json.dump({"read_by": "The Sleuth Kit (fls, istat, icat)", "checked_by": "fsck.hfsplus (hfsprogs): "
                   + said.stdout.strip().splitlines()[-1], "volume": volume, "inner_offset": 0 if modern else WRAP,
                   "inner_size": BLOCKS * BS, "files": files}, f, indent=1, sort_keys=True)
    with gzip.GzipFile(os.path.join(HERE, stem + ".hfsplus.gz"), "wb", 9, mtime=0) as f:
        f.write(image)
    print(stem + ":", len(files), "files, as The Sleuth Kit reads them, written down")


if __name__ == "__main__":
    main()
