#!/bin/bash
# tools/make-mac-fixtures.sh — run on a Macintosh, makes the disk images that
# only a Macintosh can make, for Retro Lab's tests to read:
#
#   hfsplus.img          HFS+ (journaled), as Mac OS X 10.3 to 10.12 made them
#   hfsx.img             HFS+, case-sensitive
#   apfs.img             APFS, one volume
#   apfs-locked.img      APFS, an open volume and one FileVault has locked
#   filevault2.img       HFS+ inside Core Storage, locked (where this macOS
#                        still makes one: 10.7 to about 12)
#
# each holding the same small tree: a text file, a file with a resource fork
# and a type and creator, names with an accent and with a slash, extended
# attributes short and long, a hard link, a symbolic link, and files
# compressed the way macOS compresses them. Beside the images it writes
# manifest.tsv, which says of every file what this Macintosh itself reads of
# it: sizes, checksums of both forks, type and creator, link count, whether
# it is compressed, where a link points, each attribute's checksum.
#
#   ./tools/make-mac-fixtures.sh                 # makes ./mac-fixtures
#   ./tools/make-mac-fixtures.sh OUT             # makes OUT
#   ./tools/make-mac-fixtures.sh --check DIR     # see below
#
# Copy the directory to douglas/fixtures/mac/ in a checkout (the images are
# small; gzip them if they are to be committed) and douglas/test_douglas_retro.py
# reads them: until then it says that it has none.
#
# The passwords are in the script and in the manifest. They lock test disks
# with nothing of anyone's in them.
#
# --check DIR: the other direction. DIR is a folder of files Retro Lab
# recovered (recovered/<image>/...), copied to this Macintosh with their
# "._" files beside them. They are joined back to the files they belong to
# (dot_clean) and then held to manifest.tsv in DIR: that the resource forks,
# types and extended attributes Retro Lab kept are ones a Macintosh reads.
#
# Nothing here touches a disk that is not one of its own images: every
# hdiutil and diskutil call names a device this script attached itself.
#
# WRITTEN ON LINUX AND NOT YET RUN ON A MACINTOSH. It uses only what ships
# with macOS (hdiutil, diskutil, ditto, xattr, shasum, stat, ln, dot_clean),
# and SetFile if the developer tools are there. If a step fails it says which
# and goes on to the next image: what it could not make is listed at the end.

set -u
PASSWORD="retro-lab-test-password"
OUT="${1:-mac-fixtures}"
made=""
failed=""

note() { printf '%s\n' "$*" >&2; }

sha() { shasum -a 256 "$1" 2>/dev/null | cut -d' ' -f1; }

# One line of the manifest for one path under a mounted volume.
#   image  path  kind  size  data_sha256  rsrc_size  rsrc_sha256  type  creator  nlink  compressed  link_to  attrs
line_for() {
    local image="$1" root="$2" path="$3" full="$2/$3"
    local kind size dsha rsize rsha type creator nlink comp attrs name hex
    if [ -L "$full" ]; then
        printf '%s\t%s\tlink\t0\t\t0\t\t\t\t1\t0\t%s\t\n' "$image" "$path" "$(readlink "$full")"
        return
    fi
    if [ -d "$full" ]; then
        printf '%s\t%s\tdir\t0\t\t0\t\t\t\t0\t0\t\t\n' "$image" "$path"
        return
    fi
    size=$(stat -f %z "$full")
    dsha=$(sha "$full")
    rsize=$(stat -f %z "$full/..namedfork/rsrc" 2>/dev/null || echo 0)
    rsha=""
    [ "$rsize" -gt 0 ] 2>/dev/null && rsha=$(sha "$full/..namedfork/rsrc")
    # Type and creator: the first eight bytes of the Finder information, as hex.
    hex=$(xattr -px com.apple.FinderInfo "$full" 2>/dev/null | tr -d ' \n' | cut -c1-16)
    type="${hex:0:8}"
    creator="${hex:8:8}"
    nlink=$(stat -f %l "$full")
    comp=0
    # UF_COMPRESSED is 0x20 of the file's flags.
    [ $(( $(stat -f %f "$full") & 32 )) -ne 0 ] && comp=1
    # A compressed file's resource fork is where its data is kept, and macOS shows it as having none.
    attrs=""
    while IFS= read -r name; do
        case "$name" in ""|com.apple.FinderInfo|com.apple.ResourceFork|com.apple.decmpfs) continue ;; esac
        attrs="$attrs$name=$(xattr -px "$name" "$full" 2>/dev/null | tr -d ' \n' | xxd -r -p | shasum -a 256 | cut -d' ' -f1);"
    done <<EOF
$(xattr "$full" 2>/dev/null)
EOF
    printf '%s\t%s\tfile\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t\t%s\n' \
        "$image" "$path" "$size" "$dsha" "$rsize" "$rsha" "$type" "$creator" "$nlink" "$comp" "$attrs"
}

manifest_of() {                                  # image-name, mount point
    local image="$1" root="$2" path
    ( cd "$root" && find . -mindepth 1 \
        ! -path './.fseventsd*' ! -path './.Spotlight-V100*' ! -path './.Trashes*' ! -path './.DocumentRevisions-V100*' \
        ! -path './.TemporaryItems*' ! -name '.DS_Store' ! -path './.HFS+ Private Directory Data*' ! -name '.journal*' \
        -print | sed 's|^\./||' | LC_ALL=C sort ) | while IFS= read -r path; do
        line_for "$image" "$root" "$path"
    done
}

# The tree every image gets. Made once, in a folder on this Macintosh's own disk.
plant() {
    local t="$1"
    rm -rf "$t"
    mkdir -p "$t/Documents/School" "$t/Compressed" "$t/Links" "$t/Attributes"
    printf '1984 and the Language of Power\nby Frank, tenth grade English\nOrwell shrinks the dictionary so that a thought has no word to be had in.\n' \
        > "$t/Documents/School/1984 essay.txt"
    printf 'Rent 400\nFloppies 12\n' > "$t/Documents/Budget 9:99"          # a colon here is a slash in the Finder
    printf 'R\303\251sum\303\251: lab assistant, 1999 to 2001.\n' > "$t/Documents/Caf\303\251 r\303\251sum\303\251.txt"
    : > "$t/Documents/Empty"
    # A resource fork, and a type and creator.
    printf 'The data fork of a file that also has a resource fork.\n' > "$t/Documents/Old ClarisWorks file"
    head -c 3000 /dev/urandom > "$t/Documents/Old ClarisWorks file/..namedfork/rsrc"
    if command -v SetFile >/dev/null 2>&1; then
        SetFile -t CWWP -c BOBO "$t/Documents/Old ClarisWorks file"
        SetFile -t TEXT -c ttxt "$t/Documents/School/1984 essay.txt"
    else
        # 'CWWP' 'BOBO', then twenty-four bytes of nothing: the Finder information, written as it is kept.
        xattr -wx com.apple.FinderInfo "43575750424f424f000000000000000000000000000000000000000000000000" "$t/Documents/Old ClarisWorks file"
        xattr -wx com.apple.FinderInfo "5445585474747874000000000000000000000000000000000000000000000000" "$t/Documents/School/1984 essay.txt"
    fi
    # Extended attributes: short ones, and one too long to be kept in its record.
    printf 'Notes that came from somewhere else.\n' > "$t/Attributes/Downloaded notes.txt"
    xattr -w com.apple.metadata:kMDItemComment "from the lab's file server" "$t/Attributes/Downloaded notes.txt"
    xattr -w org.retrolab.short "a short attribute" "$t/Attributes/Downloaded notes.txt"
    printf 'A file with one long attribute.\n' > "$t/Attributes/Long attribute.txt"
    xattr -w org.retrolab.long "$(head -c 6000 /dev/zero | tr '\0' 'L')" "$t/Attributes/Long attribute.txt"
    # A file with two names, and a symbolic link.
    printf 'One file with two names: the budget, kept in two folders at once.\n' > "$t/Links/Budget (a hard link)"
    ln "$t/Links/Budget (a hard link)" "$t/Documents/Budget (the other name)"
    ln -s "../Documents/School/1984 essay.txt" "$t/Links/A way to the essay"
    # What is to be compressed: something that squeezes well, small and large, and something that does not.
    for i in $(seq 1 12); do printf 'Notes from the lab, kept on the iMac after the Performa was put away.\n'; done > "$t/Compressed/small.txt"
    for i in $(seq 1 4000); do printf '%06d the quick brown fox jumps over the lazy dog\n' "$i"; done > "$t/Compressed/large.txt"
    head -c 200000 /dev/urandom > "$t/Compressed/noise.bin"
}

# Copy the tree onto a mounted volume the way that keeps everything; the Compressed folder with compression.
fill() {
    local t="$1" vol="$2"
    ditto "$t/Documents" "$vol/Documents" && ditto "$t/Attributes" "$vol/Attributes" || return 1
    mkdir -p "$vol/Links" "$vol/Compressed"
    ditto "$t/Links/Budget (a hard link)" "$vol/Links/Budget (a hard link)" || return 1
    rm -f "$vol/Documents/Budget (the other name)"
    ln "$vol/Links/Budget (a hard link)" "$vol/Documents/Budget (the other name)" || return 1
    ln -s "../Documents/School/1984 essay.txt" "$vol/Links/A way to the essay" || return 1
    ditto --hfsCompression "$t/Compressed" "$vol/Compressed" || return 1
    sync
}

# attach IMAGE -> prints the device of the whole disk; the volume mounts under /Volumes
attach() { hdiutil attach "$1" "${@:2}" | head -1 | awk '{print $1}'; }

raw_of() {                                       # a read/write image -> the plain bytes of the disk, as NAME.img
    local dmg="$1" name="$2"
    rm -f "$OUT/$name.cdr" "$OUT/$name.img"
    hdiutil convert "$dmg" -format UDTO -o "$OUT/$name" >/dev/null && mv "$OUT/$name.cdr" "$OUT/$name.img" && rm -f "$dmg"
}

plain() {                                        # NAME, filesystem as hdiutil names it, volume name
    local name="$1" fs="$2" label="$3" dev
    note "== $name ($fs)"
    rm -f "$OUT/$name.dmg"
    hdiutil create -size 40m -fs "$fs" -volname "$label" -layout GPTSPUD "$OUT/$name.dmg" >/dev/null || { failed="$failed $name"; return; }
    dev=$(attach "$OUT/$name.dmg")
    # Not attached, or not mounted where it should be: nothing is copied anywhere, least of all onto this Macintosh's own disk.
    if [ -z "$dev" ] || ! mount | grep -q " on /Volumes/$label "; then
        note "   $name did not attach and mount: not made"
        [ -n "$dev" ] && hdiutil detach "$dev" >/dev/null 2>&1
        rm -f "$OUT/$name.dmg"
        failed="$failed $name"
        return
    fi
    if fill "$TREE" "/Volumes/$label"; then
        manifest_of "$name.img" "/Volumes/$label" >> "$OUT/manifest.tsv"
        printf '%s\t%s\t\t\t%s\n' "$name.img" "$fs" "$(sw_vers -productVersion)" >> "$OUT/images.tsv"
    else
        failed="$failed $name"
    fi
    hdiutil detach "$dev" >/dev/null
    raw_of "$OUT/$name.dmg" "$name" && made="$made $name.img" || failed="$failed $name"
}

apfs_locked() {
    local name="apfs-locked" dev container
    note "== $name (APFS: an open volume, and one FileVault has locked)"
    rm -f "$OUT/$name.dmg"
    hdiutil create -size 120m -fs APFS -volname "Retro Open" -layout GPTSPUD "$OUT/$name.dmg" >/dev/null || { failed="$failed $name"; return; }
    dev=$(attach "$OUT/$name.dmg")
    if [ -z "$dev" ] || ! mount | grep -q " on /Volumes/Retro Open "; then
        note "   $name did not attach and mount: not made"
        [ -n "$dev" ] && hdiutil detach "$dev" >/dev/null 2>&1
        rm -f "$OUT/$name.dmg"
        failed="$failed $name"
        return
    fi
    # The container is the APFS store this image's volume lives in.
    container=$(diskutil info "/Volumes/Retro Open" | awk -F': *' '/APFS Container/ {print $2; exit}')
    if [ -n "$container" ] && printf '%s' "$PASSWORD" | diskutil apfs addVolume "$container" APFS "Retro Locked" -stdinpassphrase >/dev/null \
        && mount | grep -q " on /Volumes/Retro Locked " && fill "$TREE" "/Volumes/Retro Open" && fill "$TREE" "/Volumes/Retro Locked"; then
        manifest_of "$name.img:Retro Open" "/Volumes/Retro Open" >> "$OUT/manifest.tsv"
        manifest_of "$name.img:Retro Locked" "/Volumes/Retro Locked" >> "$OUT/manifest.tsv"
        printf '%s\t%s\t%s\t\t%s\n' "$name.img" "APFS, with the volume Retro Locked locked" "$PASSWORD" "$(sw_vers -productVersion)" >> "$OUT/images.tsv"
        diskutil unmountDisk "$container" >/dev/null 2>&1
        hdiutil detach "$dev" >/dev/null
        raw_of "$OUT/$name.dmg" "$name" && made="$made $name.img" || failed="$failed $name"
    else
        note "   this macOS did not add a locked volume: $name was not made"
        hdiutil detach "$dev" >/dev/null 2>&1
        rm -f "$OUT/$name.dmg"
        failed="$failed $name"
    fi
}

filevault2() {
    local name="filevault2" dev lv
    note "== $name (HFS+ inside Core Storage, locked)"
    rm -f "$OUT/$name.dmg"
    hdiutil create -size 120m -fs HFS+J -volname "Retro FileVault" -layout GPTSPUD "$OUT/$name.dmg" >/dev/null || { failed="$failed $name"; return; }
    dev=$(attach "$OUT/$name.dmg")
    if [ -z "$dev" ] || ! mount | grep -q " on /Volumes/Retro FileVault "; then
        note "   $name did not attach and mount: not made"
        [ -n "$dev" ] && hdiutil detach "$dev" >/dev/null 2>&1
        rm -f "$OUT/$name.dmg"
        failed="$failed $name"
        return
    fi
    if fill "$TREE" "/Volumes/Retro FileVault" && manifest_of "$name.img" "/Volumes/Retro FileVault" > "$OUT/.fv.tsv" \
        && printf '%s' "$PASSWORD" | diskutil coreStorage convert "/Volumes/Retro FileVault" -stdinpassphrase >/dev/null 2>&1; then
        # Encrypting goes on after the command returns: wait until Core Storage says THIS volume is done. (Asked of
        # the volume itself: this Macintosh's own disk may be Core Storage too, and has been done for years.)
        lv=$(diskutil info "/Volumes/Retro FileVault" | awk -F': *' '/Device Node/ {print $2; exit}')
        through=0
        for i in $(seq 1 150); do
            if diskutil coreStorage info "$lv" 2>/dev/null | grep -q 'Conversion Status: *Complete'; then through=1; break; fi
            sleep 2
        done
        if [ "$through" != 1 ]; then
            note "   Core Storage did not say that it had finished encrypting $name: not made"
            [ -n "$lv" ] && diskutil eject "$lv" >/dev/null 2>&1
            hdiutil detach "$dev" >/dev/null 2>&1
            rm -f "$OUT/$name.dmg" "$OUT/.fv.tsv"
            failed="$failed $name"
            return
        fi
        cat "$OUT/.fv.tsv" >> "$OUT/manifest.tsv"
        printf '%s\t%s\t%s\t\t%s\n' "$name.img" "HFS+ in Core Storage (FileVault 2)" "$PASSWORD" "$(sw_vers -productVersion)" >> "$OUT/images.tsv"
        [ -n "$lv" ] && diskutil eject "$lv" >/dev/null 2>&1
        hdiutil detach "$dev" >/dev/null 2>&1
        raw_of "$OUT/$name.dmg" "$name" && made="$made $name.img" || failed="$failed $name"
    else
        note "   this macOS no longer makes a Core Storage volume: $name was not made (macOS 12 and earlier do)"
        hdiutil detach "$dev" >/dev/null 2>&1
        rm -f "$OUT/$name.dmg"
        failed="$failed $name"
    fi
    rm -f "$OUT/.fv.tsv"
}

fail() { note "FAIL  $2"; printf 'FAIL %s\n' "$2" >> "$1/.failed"; }

check() {
    local dir="$1" bad=0 good=0 image path kind size dsha rsize rsha type creator nlink comp _to attrs full hex pair name want got
    rm -f "$dir/.checked" "$dir/.failed"
    [ -f "$dir/manifest.tsv" ] || { note "There is no manifest.tsv in $dir: copy the one that was made with the images there."; exit 2; }
    note "Joining each ._ file to the file it belongs to (dot_clean), then reading them as this Macintosh does."
    dot_clean -m "$dir" || { note "dot_clean failed: is $dir on a Macintosh volume (HFS+ or APFS)?"; exit 2; }
    # Tabs are made into a mark that is not white space first: read would take two tabs with nothing between for one.
    tr '\t' '\037' < "$dir/manifest.tsv" | while IFS=$'\037' read -r image path kind size dsha rsize rsha type creator nlink comp _to attrs; do
        [ "$kind" = file ] || continue
        full="$dir/$path"
        [ -f "$full" ] || continue                 # one image's files at a time may be there
        if [ "$(sha "$full")" != "$dsha" ]; then fail "$dir" "$path: its data is not what it was"; continue; fi
        if [ "$rsize" -gt 0 ] && [ "$(sha "$full/..namedfork/rsrc")" != "$rsha" ]; then
            fail "$dir" "$path: its resource fork is not what it was"; continue
        fi
        hex=$(xattr -px com.apple.FinderInfo "$full" 2>/dev/null | tr -d ' \n' | cut -c1-16)
        if [ -n "$type$creator" ] && [ "$hex" != "$type$creator" ]; then
            fail "$dir" "$path: its type and creator are not what they were"; continue
        fi
        IFS=';' read -r -a pair <<< "$attrs"
        for name in "${pair[@]:-}"; do
            [ -n "$name" ] || continue
            want="${name##*=}"
            got=$(xattr -px "${name%=*}" "$full" 2>/dev/null | tr -d ' \n' | xxd -r -p | shasum -a 256 | cut -d' ' -f1)
            if [ "$got" != "$want" ]; then fail "$dir" "$path: its attribute ${name%=*} is not what it was"; continue 2; fi
        done
        good=$((good + 1))
        printf '%s %s\n' "$good" "$bad" > "$dir/.checked"       # the loop is in a pipe: its counts are handed out this way
    done
    read -r good bad < "$dir/.checked" 2>/dev/null || { good=0; bad=0; }
    bad=$((bad + $(grep -c '^FAIL' "$dir/.failed" 2>/dev/null || echo 0)))
    rm -f "$dir/.checked" "$dir/.failed"
    note "$good files are, to this Macintosh, what they were; $bad are not."
    [ "$bad" -eq 0 ] && [ "$good" -gt 0 ]
    exit $?
}

[ "$(uname -s)" = Darwin ] || { note "This makes Macintosh disk images, and has to be run on a Macintosh."; exit 2; }
if [ "${1:-}" = "--check" ]; then
    [ -n "${2:-}" ] || { note "usage: $0 --check DIR"; exit 2; }
    check "$2"
fi

mkdir -p "$OUT" || exit 1
WORK="$(mktemp -d)" || exit 1
[ -n "$WORK" ] && [ -d "$WORK" ] || exit 1
TREE="$WORK/tree"
plant "$TREE"
: > "$OUT/manifest.tsv"
printf 'image\tfilesystem\tpassword\trecovery\tmade_on_macos\n' > "$OUT/images.tsv"

plain hfsplus "HFS+J" "Retro HFS Plus"
plain hfsx "Case-sensitive HFS+" "Retro HFSX"
plain apfs "APFS" "Retro APFS"
apfs_locked
filevault2

rm -rf "$WORK"
note ""
note "Made in $OUT:$made"
[ -n "$failed" ] && note "Not made (this macOS would not, or a step failed):$failed"
note "manifest.tsv says what this Macintosh reads of every file; images.tsv says what each image is and what unlocks it."
note "Copy $OUT to douglas/fixtures/mac/ in a checkout, and run: python3 douglas/test_douglas_retro.py"
[ -n "$made" ]
