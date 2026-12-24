#!/usr/bin/env bash
# dougacq/install.sh up to the point where it would erase, and never past it:
# which drives it may touch comes from a file outside the repository, and with
# that file missing or wrong, a drive that is not the one named, or the serial
# not typed again in ERASE, it stops. Stand-ins for lsblk and ip say what is in
# the machine; a stand-in for every program that writes to a drive records
# that it was called, and none ever is.
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
install="$repo_dir/dougacq/install.sh"

tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT

fail() { echo "$1" >&2; exit 1; }

# What the stand-in machine holds: name|serial|bus|model|mounted at. The names
# are of no device that exists.
machine() { printf '%s\n' "$@" > "$tmpdir/machine"; }
PRIMARY='nodrive-a|TESTSERIAL0PRIMARY|sata|Samsung SSD 850 EVO 500GB|'
RECOVERY='nodrive-b|TESTSERIAL0RECOVERY|sata|Samsung SSD 860 EVO 500GB|'
STICK='nodrive-c|TESTSERIAL0STICK|usb|Flash Drive|/cdrom'

mkdir "$tmpdir/bin"
cat > "$tmpdir/bin/lsblk" <<EOF
#!/usr/bin/env bash
echo lsblk >> "$tmpdir/looked"
dev="\${!#}"; cols=""
while [ \$# -gt 0 ]; do [ "\$1" = -o ] && cols=\$2; shift; done
while IFS='|' read -r name serial tran model mounts; do
    case "\$cols" in
        NAME,SERIAL,TRAN) echo "\$name \$serial \$tran" ;;
        MODEL) [ "\$dev" = "/dev/\$name" ] && echo "\$model" ;;
        MOUNTPOINTS) [ "\$dev" = "/dev/\$name" ] && echo "\$mounts" ;;
        MODEL,SERIAL,SIZE) [ "\$dev" = "/dev/\$name" ] && echo "\$model \$serial 465.8G" ;;
        NAME,SIZE,FSTYPE,LABEL) [ "\$dev" = "/dev/\$name" ] && printf '%s 465.8G\n%s1 200M vfat EFI\n' "\$name" "\$name" ;;
    esac
done < "$tmpdir/machine"
exit 0
EOF
cat > "$tmpdir/bin/ip" <<EOF
#!/usr/bin/env bash
cat "$tmpdir/cards"
EOF
for writer in wipefs sgdisk partprobe udevadm mkfs.vfat mkfs.ext4 mount umount debootstrap apt-get chroot; do
    printf '#!/usr/bin/env bash\necho %s >> "%s"\nexit 1\n' "$writer" "$tmpdir/written" > "$tmpdir/bin/$writer"
done
chmod +x "$tmpdir/bin"/*
export PATH="$tmpdir/bin:/usr/bin:/bin"

cards() {
    printf '%s\n' '1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536 state UNKNOWN\    link/loopback 00:00:00:00:00:00 brd 00:00:00:00:00:00' > "$tmpdir/cards"
    local n=2 mac
    for mac in "$@"; do
        printf '%s: nocard%s: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 state UP\    link/ether %s brd ff:ff:ff:ff:ff:ff\n' "$n" "$n" "$mac" >> "$tmpdir/cards"
        n=$((n + 1))
    done
}
CABLE=02:00:00:00:00:aa

export DRIVES="$tmpdir/drives.env" KEYS="$tmpdir/keys"
echo "ssh-ed25519 AAAA stand-in" > "$KEYS"
good() { printf 'PRIMARY_SERIAL=TESTSERIAL0PRIMARY\nRECOVERY_SERIAL=TESTSERIAL0RECOVERY\nCABLE_MAC=%s\n' "$CABLE" > "$DRIVES"; }

# Run it; it must stop, saying $1, having written nothing. $2... are its arguments.
stops() {
    local why=$1 out rc=0; shift
    rm -f "$tmpdir/written"
    out="$(bash "$install" "$@" 2>&1)" || rc=$?
    [ "$rc" -ne 0 ] || fail "it went on where it should have stopped ($why): $out"
    [[ "$out" == *"STOP: "*"$why"* ]] || fail "it stopped, but not for '$why': $out"
    [ ! -e "$tmpdir/written" ] || fail "something was written before it stopped ($why): $(cat "$tmpdir/written")"
}

machine "$PRIMARY" "$RECOVERY" "$STICK"; cards "$CABLE"

# --- no file: nothing is looked at, and what is in the environment does not stand in for it
rm -f "$DRIVES" "$tmpdir/looked"
stops "no $DRIVES" check
PRIMARY_SERIAL=TESTSERIAL0PRIMARY RECOVERY_SERIAL=TESTSERIAL0RECOVERY CABLE_MAC=$CABLE stops "no $DRIVES" check
ERASE=TESTSERIAL0PRIMARY PRIMARY_SERIAL=TESTSERIAL0PRIMARY RECOVERY_SERIAL=TESTSERIAL0RECOVERY CABLE_MAC=$CABLE \
    stops "no $DRIVES" primary
[ ! -e "$tmpdir/looked" ] || fail "with no file it still looked at the drives"

# --- a file with a line missing, given twice, or not what it should be
good; sed -i '/^PRIMARY_SERIAL=/d' "$DRIVES";  stops "PRIMARY_SERIAL is missing" check
PRIMARY_SERIAL=TESTSERIAL0PRIMARY stops "PRIMARY_SERIAL is missing" check
good; sed -i '/^RECOVERY_SERIAL=/d' "$DRIVES"; stops "RECOVERY_SERIAL is missing" check
good; sed -i '/^CABLE_MAC=/d' "$DRIVES";       stops "CABLE_MAC is missing" check
good; echo "PRIMARY_SERIAL=TESTSERIAL0STICK" >> "$DRIVES"; stops "gives PRIMARY_SERIAL twice" check
good; echo "ERASE=TESTSERIAL0PRIMARY" >> "$DRIVES";        stops "'ERASE' is not one of its three lines" check
for bad in '' '"TESTSERIAL0PRIMARY"' 'TESTSERIAL0PRIMARY  # the 850' 'SHORT' 'TEST SERIAL 0 PRIMARY' '*'; do
    good; sed -i '/^PRIMARY_SERIAL=/d' "$DRIVES"; printf 'PRIMARY_SERIAL=%s\n' "$bad" >> "$DRIVES"
    stops "PRIMARY_SERIAL is missing or not a serial number" check
done
good; sed -i 's/^RECOVERY_SERIAL=.*/RECOVERY_SERIAL=TESTSERIAL0PRIMARY/' "$DRIVES"; stops "the same serial number" check
for bad in '02-00-00-00-00-AA' '02:00:00:00:00:AA' '02:00:00:00:00' 'nocard2'; do
    good; sed -i "s/^CABLE_MAC=.*/CABLE_MAC=$bad/" "$DRIVES"; stops "CABLE_MAC is missing or not a hardware address" check
done
good; printf 'PRIMARY_SERIAL=TESTSERIAL0PRIMARY\r\nRECOVERY_SERIAL=TESTSERIAL0RECOVERY\r\nCABLE_MAC=%s\r\n' "$CABLE" > "$DRIVES"
stops "not a serial number" check
[ ! -e "$tmpdir/looked" ] || fail "with a wrong file it still looked at the drives"

# --- the example beside the script names no drive
cp "$repo_dir/dougacq/drives.env.example" "$DRIVES"; stops "no drive with serial" check

# --- a good file: check says what it would erase, and writes nothing
good; rm -f "$tmpdir/written"
out="$(bash "$install" check)" || fail "check stopped on a good file: $out"
[[ "$out" == *"primary  /dev/nodrive-a: Samsung SSD 850 EVO 500GB TESTSERIAL0PRIMARY"* ]] || fail "check did not show the primary: $out"
[[ "$out" == *"recovery /dev/nodrive-b: Samsung SSD 860 EVO 500GB TESTSERIAL0RECOVERY"* ]] || fail "check did not show the recovery drive: $out"
[[ "$out" == *"cable    nocard2: $CABLE"* ]] || fail "check did not show the cable's card: $out"
[ ! -e "$tmpdir/written" ] || fail "check wrote something: $(cat "$tmpdir/written")"
printf 'PRIMARY_SERIAL=TESTSERIAL0PRIMARY\n\n  \n# the 860\n  # CABLE_MAC=02:00:00:00:00:bb\nRECOVERY_SERIAL=TESTSERIAL0RECOVERY\nCABLE_MAC=%s' "$CABLE" > "$DRIVES"
bash "$install" check > /dev/null || fail "a comment, an empty line or no last newline stopped it"

# --- the drive named is not there, or is not what the file says it is
good
machine "$RECOVERY" "$STICK";                                   stops "no drive with serial TESTSERIAL0PRIMARY" check
machine 'nodrive-a|TESTSERIAL0PRIMARY|sata|WDC WD20EZRZ|' "$RECOVERY";              stops "not Samsung SSD 850" check
machine "$PRIMARY" 'nodrive-b|TESTSERIAL0RECOVERY|sata|Samsung SSD 850 EVO 500GB|'; stops "not Samsung SSD 860" check
machine 'nodrive-a|TESTSERIAL0PRIMARY|usb|Samsung SSD 850 EVO 500GB|' "$RECOVERY"; stops "is on usb, not SATA" check
machine "$PRIMARY" 'nodrive-d|TESTSERIAL0PRIMARY|sata|Samsung SSD 850 EVO 500GB|' "$RECOVERY"; stops "two drives say they are" check
machine 'nodrive-a|TESTSERIAL0PRIMARY|sata|Samsung SSD 850 EVO 500GB|/mnt' "$RECOVERY";       stops "has something mounted" check
machine "$PRIMARY" "$RECOVERY" "$STICK"
cards 02:00:00:00:00:bb; stops "no network card here has the hardware address $CABLE" check
stops "no network card here" primary
cards 02:00:00:00:00:bb "$CABLE"

# --- everything right, and still nothing is erased until the serial is typed again, and the right one
stops "set ERASE=TESTSERIAL0PRIMARY" primary
stops "set ERASE=TESTSERIAL0RECOVERY" recovery
ERASE=TESTSERIAL0RECOVERY stops "set ERASE=TESTSERIAL0PRIMARY" primary
ERASE=TESTSERIAL0PRIMARY  stops "set ERASE=TESTSERIAL0RECOVERY" recovery
ERASE=yes stops "set ERASE=TESTSERIAL0PRIMARY" primary
: > "$KEYS"; ERASE=TESTSERIAL0PRIMARY stops "no keys" primary

# --- and no drive's serial number or card's address is kept in the script itself
if grep -nE '(SERIAL|MAC)=["'"'"']?[A-Za-z0-9:]' "$install"; then fail "install.sh has a serial number or a hardware address written into it"; fi

echo "dougacq install: the guard holds"
