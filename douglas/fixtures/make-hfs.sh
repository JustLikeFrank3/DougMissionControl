#!/usr/bin/env bash
# douglas/fixtures/make-hfs.sh — makes performa.hfs.gz and performa.json, the
# reference Macintosh volume douglas/test_douglas_retro.py reads.
#
# The volume is written by hfsutils (hformat, hmkdir, hcopy, hattrib), not by
# anything of Retro Lab's: the reader is held to a disk somebody else made.
# What is expected of it (performa.json) is what hfsutils itself reads back
# out (hls, and hcopy of each fork), so the two implementations are compared
# and neither is taken at its own word.
#
#     apt install hfsutils && bash douglas/fixtures/make-hfs.sh
#
# The result is committed, so the tests need no hfsutils. Run again only to
# change what is on the volume.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
export HOME="$work"                       # hfsutils keeps which volume is mounted in ~/.hcwd
img="$work/performa.hfs"
dd if=/dev/zero of="$img" bs=1024 count=1440 status=none
hformat -l "Performa HD" "$img" >/dev/null
hmount "$img" >/dev/null
python3 - "$work" <<'PY'
import struct, sys, os
work = sys.argv[1]
def crc(data):
    c = 0
    for b in data:
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c
def macbinary(name, ftype, creator, data, rsrc, created, modified):
    h = bytearray(128)
    h[1] = len(name); h[2:2 + len(name)] = name
    h[65:69] = ftype; h[69:73] = creator
    struct.pack_into(">II", h, 83, len(data), len(rsrc))
    struct.pack_into(">II", h, 91, created, modified)
    h[122] = h[123] = 129
    struct.pack_into(">H", h, 124, crc(h[:124]))
    pad = lambda b: b + bytes(-len(b) % 128)
    return bytes(h) + pad(data) + pad(rsrc)
T = 2082844800
essay = ("Fahrenheit 451 and the Fear of Books\r\rby Frank, ninth grade English, Mr. Finkel's class\r\r"
         "Ray Bradbury's novel imagines firemen who burn books instead of saving houses. Montag begins to "
         "doubt his work when he meets Clarisse. The caf\x8e scene shows how \xd2happiness\xd3 has been "
         "replaced by noise.\r").encode("latin-1")
rsrc = bytes(range(256)) * 3 + b"STR " + b"Geneva" * 20
open(os.path.join(work, "essay.bin"), "wb").write(
    macbinary(b"Fahrenheit 451 essay", b"TEXT", b"ttxt", essay, rsrc, T + 811_000_000, T + 811_090_000))
# A word processor's file: text in runs between binary, as ClarisWorks and MacWrite kept it.
cw = (bytes([1, 0x80, 0, 7]) * 40 + b"Brave New World book report\rAldous Huxley wrote about a society "
      b"that trades freedom for comfort. Jonathan Finkel asked us to compare it with 1984."
      + bytes([0, 0xFF, 3, 0x11]) * 60 + b"The soma holidays are the saddest part of the book." + bytes(300))
open(os.path.join(work, "report.bin"), "wb").write(
    macbinary(b"Brave New World report", b"CWWP", b"BOBO", cw, b"", T + 820_000_000, T + 820_500_000))
open(os.path.join(work, "song.bin"), "wb").write(
    macbinary(b"Ninth Grade Song.mid", b"Midi", b"TVOD", b"MThd" + bytes([0, 0, 0, 6, 0, 1, 0, 2, 1, 224]) + b"MTrk" + bytes(500),
              b"", T + 812_000_000, T + 812_000_500))
open(os.path.join(work, "app.bin"), "wb").write(
    macbinary(b"SimpleText", b"APPL", b"ttxt", b"", b"CODE" + bytes(range(256)) * 20, T + 780_000_000, T + 780_000_000))
open(os.path.join(work, "slash.bin"), "wb").write(
    macbinary(b"Notes 9/14/95", b"TEXT", b"ttxt", b"Buy floppies.\rCall Jonathan about the band.\r", b"", T + 811_100_000, T + 811_100_000))
for i in range(80):
    open(os.path.join(work, f"f{i:02d}"), "wb").write((f"filler {i:02d} " * 2000).encode()[:16384])
big = b"".join(struct.pack(">I", i) for i in range(75000))          # 300,000 bytes, each part of it different
open(os.path.join(work, "big.bin"), "wb").write(
    macbinary(b"Big Fragmented File", b"BINA", b"????", big, b"", T + 830_000_000, T + 830_000_000))
PY
hmkdir ":School" ":School:English" ":Music" ":Applications" ":Filler" >/dev/null
hcopy -m "$work/essay.bin" ":School:English:"
hcopy -m "$work/report.bin" ":School:English:"
hcopy -m "$work/song.bin" ":Music:"
hcopy -m "$work/app.bin" ":Applications:"
hcopy -m "$work/slash.bin" ":School:"
for i in $(seq -w 0 79); do hcopy -r "$work/f$i" ":Filler:f$i"; done
for i in $(seq -w 0 2 79); do hdel ":Filler:f$i"; done       # holes, so that the next file is in pieces
hcopy -m "$work/big.bin" ":"
# What hfsutils reads back: the listing, and each fork of each file.
python3 - "$work" "$here/performa.json" <<'PY'
import hashlib, json, os, subprocess, sys
work, out = sys.argv[1], sys.argv[2]
env = dict(os.environ, HOME=work)
def run(*cmd): return subprocess.run(cmd, env=env, capture_output=True, check=True).stdout
files = {}
def walk(path):
    for line in run("hls", "-1", "-a", "-F", path).decode("mac_roman").splitlines():
        name = line.rstrip()
        if name.endswith(":"):
            walk(path + name)
            continue
        name = name.rstrip("*")
        full = path + name
        run("hcopy", "-m", full, os.path.join(work, "out.bin"))
        mb = open(os.path.join(work, "out.bin"), "rb").read()
        dlen, rlen = int.from_bytes(mb[83:87], "big"), int.from_bytes(mb[87:91], "big")
        data = mb[128:128 + dlen]
        roff = 128 + dlen + (-dlen % 128)
        files[full] = {"type": mb[65:69].decode("mac_roman"), "creator": mb[69:73].decode("mac_roman"),
                       "data": dlen, "rsrc": rlen, "data_sha256": hashlib.sha256(data).hexdigest(),
                       "rsrc_sha256": hashlib.sha256(mb[roff:roff + rlen]).hexdigest(),
                       "created": int.from_bytes(mb[91:95], "big"), "modified": int.from_bytes(mb[95:99], "big")}
walk(":")
json.dump({"made_by": run("hformat", "--version").decode().strip() if False else "hfsutils (hformat, hcopy, hls)",
           "volume": "Performa HD", "files": files}, open(out, "w"), indent=1, sort_keys=True)
print(len(files), "files written down")
PY
humount >/dev/null
gzip -9n -c "$img" > "$here/performa.hfs.gz"
ls -la "$here/performa.hfs.gz" "$here/performa.json"
