#!/usr/bin/env bash
# douglas/fixtures/make-amiga.sh — makes the Amiga disks
# douglas/test_douglas_retro.py recovers files from, and amiga.json: what was
# put on each, and what amitools itself reads back of it.
#
#     pip install amitools && bash douglas/fixtures/make-amiga.sh
#
# The disks are made and filled by amitools' xdftool, not by anything of
# Retro Lab's: a floppy in the old filesystem (OFS, where every data block
# has a header of its own), bootable; a floppy in the fast one with
# international names; and a hard-drive partition in the fast one. On each: a
# file long enough to need an extension block, a comment, protection bits,
# dates, and a name with an accent. What is expected is the files as they
# were before xdftool touched them, and xdftool's own listing of each disk
# for the dates, the bits and the comments. The result is committed, so the
# tests need no amitools.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT
t="$work/tree"; mkdir -p "$t"
printf 'Dear diary,\n\nToday I finished Shadow of the Beast on the A500. Jonathan brought his copy of Deluxe Paint.\n' > "$t/diary.txt"
printf 'echo "Workbench 1.3"\nLoadWB\nEndCLI >NIL:\n' > "$t/Startup-Sequence"
python3 -c "
import struct, sys
body = bytes(range(256)) * 180                      # 46,080 bytes: past the 72 blocks one header holds
sys.stdout.buffer.write(b'FORM' + struct.pack('>I', len(body) + 4) + b'ILBM' + body)" > "$t/Castle.iff"
python3 -c "
import sys
sys.stdout.buffer.write(b'my first tune'.ljust(20, b'\0') + bytes(1060) + b'M.K.' + bytes(range(256)) * 8)" > "$t/mod.firsttune"
printf 'Caf\xe9 menu: espresso, cr\xeape.\n' > "$t/Menu"
: > "$t/Empty"

make() {   # make IMAGE "create args" NAME FILESYSTEM
    local img="$1"; rm -f "$img"
    xdftool "$img" create $2 + format "$3" $4 >/dev/null
    xdftool "$img" makedir S + makedir Docs + makedir Docs/Letters + makedir Music + makedir Pictures >/dev/null
    xdftool "$img" write "$t/Startup-Sequence" S/Startup-Sequence + write "$t/diary.txt" Docs/diary.txt \
        + write "$t/Menu" "Docs/Letters/Café menu" + write "$t/Castle.iff" Pictures/Castle.iff \
        + write "$t/mod.firsttune" Music/mod.firsttune + write "$t/Empty" Empty >/dev/null
    xdftool "$img" comment Docs/diary.txt "do not delete" + protect Docs/diary.txt "rw-d" \
        + protect S/Startup-Sequence "srwed" >/dev/null
    xdftool "$img" time Docs/diary.txt "14.07.1991 21:30:00.00" + time Pictures/Castle.iff "02.01.1992 10:00:00.00" >/dev/null 2>&1 \
        || echo "xdftool here sets no dates on $img: they are as it made them"
}
make "$work/workbench.adf" "" "Workbench1.3" ofs
xdftool "$work/workbench.adf" boot install >/dev/null
make "$work/games.adf" "" "Franks-Games" DOS3
make "$work/work.hdf" "size=4M" "Work" ffs

python3 - "$t" "$work" "$here/amiga.json" <<'PY'
import hashlib, json, os, re, subprocess, sys
tree, work, out = sys.argv[1:]
src = {n: open(os.path.join(tree, n), "rb").read() for n in os.listdir(tree)}
where = {"S/Startup-Sequence": "Startup-Sequence", "Docs/diary.txt": "diary.txt", "Docs/Letters/Caf\u00e9 menu": "Menu",
         "Pictures/Castle.iff": "Castle.iff", "Music/mod.firsttune": "mod.firsttune", "Empty": "Empty"}
disks = {}
for img in ("workbench.adf", "games.adf", "work.hdf"):
    said = subprocess.run(["xdftool", os.path.join(work, img), "list"], capture_output=True, check=True).stdout.decode("utf-8", "replace")
    listed, stack = {}, []
    for line in said.splitlines():
        m = re.match(r"^( *)(.+?)\s{2,}(DIR|VOLUME|\d+)\s+([-hsparwed]{8})\s+(\d\d\.\d\d\.\d{4} \d\d:\d\d:\d\d)\.\d\d\s*(.*)$", line)
        if not m or m.group(3) == "VOLUME":
            continue
        depth = len(m.group(1)) // 2 - 1
        stack = stack[:depth] + [m.group(2)]
        if m.group(3) != "DIR":
            listed["/".join(stack)] = {"bits": m.group(4), "when": m.group(5), "comment": m.group(6).strip()}
    disks[img] = {p: dict(listed[p], size=len(src[n]), sha256=hashlib.sha256(src[n]).hexdigest()) for p, n in where.items()}
json.dump({"made_by": "amitools (xdftool)", "disks": disks}, open(out, "w"), indent=1, sort_keys=True, ensure_ascii=False)
print({k: len(v) for k, v in disks.items()})
PY
for f in workbench.adf games.adf work.hdf; do gzip -9n -c "$work/$f" > "$here/$f.gz"; done
ls -la "$here"/*.adf.gz "$here"/*.hdf.gz
