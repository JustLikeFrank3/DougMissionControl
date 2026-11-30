#!/usr/bin/env bash
# douglas/fixtures/make-pc.sh — makes the DOS, Windows, Linux and CD volumes
# douglas/test_douglas_retro.py recovers files from, and pc.json: what was
# put on each.
#
#     apt install mtools dosfstools e2fsprogs ntfs-3g genisoimage
#     bash douglas/fixtures/make-pc.sh
#
# Each volume is made and filled by the programs everybody makes such volumes
# with (mkfs.fat and mcopy, mke2fs -d, mkntfs and ntfscp, genisoimage), from
# one small tree of files. What is expected is that tree: the checksum of
# each file as it was before any of those programs touched it. The result is
# committed, so the tests need none of them.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
tree="$work/tree"; mkdir -p "$tree/LETTERS" "$tree/GAMES/DOOM" "$tree/School Work"
printf '@ECHO OFF\r\nPROMPT $P$G\r\nPATH C:\\DOS;C:\\WINDOWS\r\n' > "$tree/AUTOEXEC.BAT"
printf 'Dear Mom,\r\n\r\nThe 486 arrived on Tuesday. Windows 3.1 takes eleven floppies. I named the hard drive Gandalf.\r\n\r\nLove, Frank\r\n' > "$tree/LETTERS/MOM.TXT"
printf 'R\xe9sum\xe9 \x96 summer 1998\r\nLab assistant, caf\xe9 dishwasher.\r\n' > "$tree/LETTERS/RESUME.TXT"     # as Windows wrote it: cp1252
python3 -c "import sys; sys.stdout.buffer.write(bytes(range(256)) * 40)" > "$tree/GAMES/DOOM/DOOMSAV0.DSG"
printf 'The Great Gatsby and the Green Light\n\nFitzgerald keeps the light at the end of the dock just out of reach.\n' > "$tree/School Work/Gatsby essay, final draft.txt"
cp "$here/lighthouse-story.doc" "$tree/School Work/Lighthouse story.doc"
# A scanned page, a Macintosh picture, a photograph, a sound and a film: made by ImageMagick and FFmpeg
# (douglas/fixtures/media, kept so that this script needs neither).
mkdir -p "$tree/MEDIA"
cp "$here/media/scan.tif" "$tree/MEDIA/SCAN.TIF"; cp "$here/media/page.pct" "$tree/MEDIA/PAGE.PCT"
cp "$here/media/photo.jpg" "$tree/MEDIA/PHOTO.JPG"; cp "$here/media/tone.aif" "$tree/MEDIA/TONE.AIF"
cp "$here/media/clip.mov" "$tree/MEDIA/CLIP.MOV"
: > "$tree/EMPTY.TXT"
export SOURCE_DATE_EPOCH=915148800 TZ=UTC
find "$tree" -exec touch -d '1999-01-01 12:00:00' {} +
touch -d '1994-03-05 09:30:00' "$tree/LETTERS/MOM.TXT"

# A DOS floppy: FAT12, with long names beside the short ones.
dd if=/dev/zero of="$work/dos-floppy.img" bs=1024 count=1440 status=none
mkfs.fat -F 12 -n "FRANK 486" -i 19940305 "$work/dos-floppy.img" >/dev/null
( cd "$tree" && MTOOLS_SKIP_CHECK=1 mcopy -s -m -i "$work/dos-floppy.img" ./* :: )
# A Windows partition: FAT16, the same tree.
dd if=/dev/zero of="$work/win95.img" bs=1M count=20 status=none
mkfs.fat -F 16 -n "WIN95" -i 19950824 "$work/win95.img" >/dev/null
( cd "$tree" && MTOOLS_SKIP_CHECK=1 mcopy -s -m -i "$work/win95.img" ./* :: )
# A Linux volume: ext2, filled by mke2fs itself.
dd if=/dev/zero of="$work/slackware.img" bs=1M count=4 status=none
mke2fs -q -t ext2 -L slackware -d "$tree" -E root_owner=1000:100 "$work/slackware.img"
# A later one: ext4.
dd if=/dev/zero of="$work/debian.img" bs=1M count=8 status=none
mke2fs -q -t ext4 -L debian -d "$tree" "$work/debian.img"
# A Windows NT volume: NTFS, filled by ntfscp.
dd if=/dev/zero of="$work/winxp.img" bs=1M count=8 status=none
mkntfs -q -F -L WINXP "$work/winxp.img" >/dev/null
# ntfscp makes no folders, so this one has its files at the top, each under its own name.
( cd "$tree" && find . -type f | sort | while read -r f; do ntfscp -q -f "$work/winxp.img" "$f" "$(basename "$f")"; done )
# A CD: ISO 9660 with Joliet, so that the long names are on it.
genisoimage -quiet -J -r -V "FRANKS_BACKUP_1999" -o "$work/backup-cd.iso" "$tree"

# What a cartridge reader shows (a Retrode, a GB Operator): a small FAT volume with the game in the cartridge
# as a file, and its save beside it. The game is a made-up one with a real Super Nintendo header.
python3 - "$work" <<'PY'
import struct, sys, os
rom = bytearray(os.urandom(0) + bytes(range(256)) * 1024)            # 256 KB
h = bytearray(0x20)
h[:21] = b"FRANKS TEST QUEST".ljust(21)
h[0x15], h[0x17], h[0x19], h[0x1B] = 0x20, 8, 1, 2                    # LoROM, 256 KB, USA, revision 2
struct.pack_into("<HH", h, 0x1C, 0xFFFF ^ 0x1234, 0x1234)
rom[0x7FC0:0x7FE0] = h
open(os.path.join(sys.argv[1], "FRANKS TEST QUEST.sfc"), "wb").write(rom)
open(os.path.join(sys.argv[1], "FRANKS TEST QUEST.srm"), "wb").write(b"SAVE: three hearts, the lamp" + bytes(8164))
PY
dd if=/dev/zero of="$work/retrode.img" bs=1024 count=1024 status=none
mkfs.fat -F 12 -n "RETRODE" -i 20100101 "$work/retrode.img" >/dev/null
MTOOLS_SKIP_CHECK=1 mcopy -i "$work/retrode.img" "$work/FRANKS TEST QUEST.sfc" "$work/FRANKS TEST QUEST.srm" ::

python3 - "$tree" "$here/pc.json" <<'PY'
import hashlib, json, os, sys
tree, out = sys.argv[1], sys.argv[2]
files = {}
for folder, _d, names in os.walk(tree):
    for n in names:
        p = os.path.join(folder, n)
        data = open(p, "rb").read()
        files[os.path.relpath(p, tree)] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "modified": int(os.stat(p).st_mtime)}
json.dump({"made_by": "mkfs.fat and mcopy, mke2fs -d, mkntfs and ntfscp, genisoimage", "files": files}, open(out, "w"), indent=1, sort_keys=True)
print(len(files), "files written down")
PY
for f in dos-floppy.img win95.img slackware.img debian.img winxp.img backup-cd.iso retrode.img; do gzip -9n -c "$work/$f" > "$here/$f.gz"; done
ls -la "$here"/*.img.gz "$here"/*.iso.gz
