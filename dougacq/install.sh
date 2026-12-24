#!/bin/bash
# DougAquisitions: install the 2012 MacBook Pro's two systems (docs/DOUGACQUISITIONS-PLAN.md, section 2).
#
# Run as root on the MacBook, booted from the Ubuntu 24.04 live stick, with a network:
#
#   install.sh check                                         what it would erase, and nothing else
#   ERASE=<the recovery drive's serial> install.sh recovery  (first: the primary mounts its buffer)
#   ERASE=<the primary drive's serial>  install.sh primary
#
# Which two drives, and which network card the cable is on, belong to this one
# MacBook and are not kept in the repository. They are read from
# /root/dougacq-drives.env (or the file named in DRIVES; drives.env.example
# beside this script shows its three lines), and from nowhere else. With that
# file missing, or a line of it missing, given twice or not in the form of a
# serial number or a hardware address, it stops before it has looked at a drive.
#
# A drive is chosen by its serial number and model, never by its letter, and the
# serial must also be given in ERASE: the same word, once in the file and once
# typed, for a change that cannot be undone. A drive with anything mounted from
# it (the live stick) is refused whatever is asked.
#
# Each drive gets its own EFI partition and a complete Ubuntu, so either boots
# without the other (hold Option at the chime). GRUB is installed as the
# firmware's fallback loader (EFI/BOOT/BOOTX64.EFI): nothing is written to the
# Mac's NVRAM, and each finds its own system by UUID.
set -euo pipefail

PRIMARY_MODEL="Samsung SSD 850"
RECOVERY_MODEL="Samsung SSD 860"
DRIVES=${DRIVES:-/root/dougacq-drives.env}
PRIMARY_SERIAL=""; RECOVERY_SERIAL=""; CABLE_MAC=""   # from $DRIVES alone: see settings
MIRROR=http://archive.ubuntu.com/ubuntu
SUITE=noble
CACHE=/root/dougacq-cache        # packages fetched once, used for both drives
KEYS=${KEYS:-/root/dougacq-authorized_keys}
T=/mnt/dougacq

say() { printf '== %s\n' "$*"; }
die() { printf 'STOP: %s\n' "$*" >&2; exit 1; }

settings() {  # this MacBook's own values, from $DRIVES and never from the environment; anything missing or odd stops
    [ -f "$DRIVES" ] || die "no $DRIVES: the drives' serial numbers and the cable's hardware address are not in the repository (see drives.env.example)"
    local key value seen=" "
    while IFS='=' read -r key value || [ -n "$key" ]; do
        [[ "$key" =~ ^[[:space:]]*(#.*)?$ ]] && continue
        case "$key" in
            PRIMARY_SERIAL|RECOVERY_SERIAL|CABLE_MAC) ;;
            *) die "$DRIVES: '$key' is not one of its three lines" ;;
        esac
        [[ "$seen" != *" $key "* ]] || die "$DRIVES gives $key twice"
        seen+="$key "
        printf -v "$key" '%s' "$value"
    done < "$DRIVES"
    local serial='^[A-Za-z0-9_-]{8,40}$'
    [[ "$PRIMARY_SERIAL" =~ $serial ]] || die "$DRIVES: PRIMARY_SERIAL is missing or not a serial number"
    [[ "$RECOVERY_SERIAL" =~ $serial ]] || die "$DRIVES: RECOVERY_SERIAL is missing or not a serial number"
    [ "$PRIMARY_SERIAL" != "$RECOVERY_SERIAL" ] || die "$DRIVES: both drives have the same serial number"
    [[ "$CABLE_MAC" =~ ^([0-9a-f]{2}:){5}[0-9a-f]{2}$ ]] || die "$DRIVES: CABLE_MAC is missing or not a hardware address (lower case, colons)"
}

card() {  # hardware address -> the network card that has it, or stop
    local name
    name=$(ip -o link 2>/dev/null | awk -v mac="$1" 'index($0, "link/ether " mac " ") { sub(/:$/, "", $2); print $2; exit }') || true
    [ -n "$name" ] || die "no network card here has the hardware address $1"
    echo "$name"
}

drive() {  # serial model -> /dev/sdX, or stop
    local serial=$1 model=$2 name found=""
    while read -r name s tran; do
        [ "$s" = "$serial" ] || continue
        [ "$tran" = sata ] || die "$serial is on $tran, not SATA"
        [ -z "$found" ] || die "two drives say they are $serial"
        found=/dev/$name
    done < <(lsblk -dn -o NAME,SERIAL,TRAN)
    [ -n "$found" ] || die "no drive with serial $serial"
    local m; m=$(lsblk -dn -o MODEL "$found")
    [[ "$m" == "$model"* ]] || die "$found is '$m', not $model"
    if lsblk -n -o MOUNTPOINTS "$found" | grep -q '[^[:space:]]'; then die "$found has something mounted from it"; fi
    echo "$found"
}

part() { local d=$1 n=$2; [[ $d == *[0-9] ]] && echo "${d}p$n" || echo "$d$n"; }

check() {
    local p r c
    p=$(drive "$PRIMARY_SERIAL" "$PRIMARY_MODEL"); r=$(drive "$RECOVERY_SERIAL" "$RECOVERY_MODEL"); c=$(card "$CABLE_MAC")
    say "primary  $p: $(lsblk -dn -o MODEL,SERIAL,SIZE "$p")"; lsblk -n -o NAME,SIZE,FSTYPE,LABEL "$p" | tail -n +2
    say "recovery $r: $(lsblk -dn -o MODEL,SERIAL,SIZE "$r")"; lsblk -n -o NAME,SIZE,FSTYPE,LABEL "$r" | tail -n +2
    say "cable    $c: $CABLE_MAC"
}

erase_and_partition() {  # dev serial role
    local d=$1 serial=$2 role=$3
    [ "${ERASE:-}" = "$serial" ] || die "set ERASE=$serial to erase $d ($serial)"
    say "erasing $d ($serial)"
    wipefs -a "$d"* >/dev/null 2>&1 || true
    sgdisk --zap-all "$d" >/dev/null
    if [ "$role" = primary ]; then
        sgdisk -n1:1MiB:+512MiB -t1:ef00 -c1:EFI -n2:0:0 -t2:8304 -c2:dougacq-root "$d" >/dev/null
    else
        sgdisk -n1:1MiB:+512MiB -t1:ef00 -c1:EFI -n2:0:+40GiB -t2:8304 -c2:recovery-root \
               -n3:0:0 -t3:8300 -c3:recovery-buffer "$d" >/dev/null
    fi
    partprobe "$d"; udevadm settle
    mkfs.vfat -F32 -n "$([ "$role" = primary ] && echo DOUGACQEFI || echo RECOVEFI)" "$(part "$d" 1)" >/dev/null
    mkfs.ext4 -q -F -L "$([ "$role" = primary ] && echo dougacq-root || echo recovery-root)" "$(part "$d" 2)"
    [ "$role" = recovery ] && mkfs.ext4 -q -F -m 0 -L recovery-buffer "$(part "$d" 3)"
    return 0
}

in_target() { chroot "$T" env DEBIAN_FRONTEND=noninteractive LC_ALL=C "$@"; }

install_system() {  # dev role hostname
    local d=$1 role=$2 host=$3 root efi
    root=$(part "$d" 2); efi=$(part "$d" 1)
    mkdir -p "$T"; mount "$root" "$T"; mkdir -p "$T/boot/efi"; mount "$efi" "$T/boot/efi"
    mkdir -p "$CACHE/debs" "$CACHE/archives"
    say "debootstrap $SUITE into $root"
    debootstrap --arch=amd64 --cache-dir="$CACHE/debs" --components=main,restricted,universe,multiverse \
        --include=ca-certificates,curl,gnupg "$SUITE" "$T" "$MIRROR" >/dev/null
    for m in proc sys dev dev/pts run; do mount --bind "/$m" "$T/$m"; done
    mount --bind "$CACHE/archives" "$T/var/cache/apt/archives"
    mount -t efivarfs efivarfs "$T/sys/firmware/efi/efivars" 2>/dev/null || true

    rm -f "$T/etc/apt/sources.list"
    cat > "$T/etc/apt/sources.list.d/ubuntu.sources" <<EOF
Types: deb
URIs: $MIRROR
Suites: $SUITE $SUITE-updates $SUITE-backports
Components: main restricted universe multiverse
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg

Types: deb
URIs: http://security.ubuntu.com/ubuntu
Suites: $SUITE-security
Components: main restricted universe multiverse
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg
EOF
    curl -fsSL https://pkgs.tailscale.com/stable/ubuntu/noble.noarmor.gpg -o "$T/usr/share/keyrings/tailscale-archive-keyring.gpg"
    echo "deb [signed-by=/usr/share/keyrings/tailscale-archive-keyring.gpg] https://pkgs.tailscale.com/stable/ubuntu noble main" \
        > "$T/etc/apt/sources.list.d/tailscale.list"

    say "packages"
    in_target apt-get update -q >/dev/null
    in_target apt-get install -y -q --no-install-recommends \
        linux-generic linux-firmware initramfs-tools grub-efi-amd64 efibootmgr \
        systemd-resolved netplan.io openssh-server sudo locales tzdata bash-completion less nano \
        wpasupplicant iw wireless-regdb b43-fwcutter \
        mbpfan lm-sensors smartmontools nvme-cli gddrescue sleuthkit hfsprogs hfsutils \
        rsync tmux htop pv python3 tailscale >/dev/null
    in_target apt-get -y -q full-upgrade >/dev/null
    # The Wi-Fi's firmware is cut from Broadcom's driver, downloaded as it installs.
    in_target apt-get install -y -q firmware-b43-installer >/dev/null 2>&1 || say "WARNING: no b43 firmware: Wi-Fi will not work until it is installed"

    say "settings"
    echo "$host" > "$T/etc/hostname"
    printf '127.0.0.1 localhost\n127.0.1.1 %s\n10.77.0.1 douglas-cable\n' "$host" > "$T/etc/hosts"
    echo "en_US.UTF-8 UTF-8" > "$T/etc/locale.gen"; in_target locale-gen >/dev/null
    echo 'LANG=en_US.UTF-8' > "$T/etc/default/locale"
    ln -sf /usr/share/zoneinfo/America/New_York "$T/etc/localtime"; echo America/New_York > "$T/etc/timezone"
    echo "$role" > "$T/etc/dougacq-role"

    local ru eu bu; ru=$(blkid -s UUID -o value "$root"); eu=$(blkid -s UUID -o value "$efi")
    bu=$(blkid -s UUID -o value "$(blkid -L recovery-buffer)" 2>/dev/null || true)
    {
        echo "UUID=$ru / ext4 errors=remount-ro 0 1"
        echo "UUID=$eu /boot/efi vfat umask=0077 0 1"
        [ -n "$bu" ] && echo "UUID=$bu /srv/recovery ext4 nofail,x-systemd.device-timeout=10s 0 2"
        [ "$role" = primary ] && echo "/swapfile none swap sw 0 0"
        true
    } > "$T/etc/fstab"
    mkdir -p "$T/srv/recovery"
    if [ "$role" = primary ]; then
        fallocate -l 8G "$T/swapfile"; chmod 600 "$T/swapfile"; mkswap -q "$T/swapfile"
    fi

    cat > "$T/etc/netplan/01-cable.yaml" <<EOF
# The direct cable to Douglas. The default route through it is a fallback
# (Douglas forwards only while asked to); Wi-Fi, once set, is preferred.
network:
  version: 2
  renderer: networkd
  ethernets:
    cable:
      match: {macaddress: "$CABLE_MAC"}
      set-name: cable
      addresses: [10.77.0.2/30]
      routes: [{to: default, via: 10.77.0.1, metric: 1000}]
      nameservers: {addresses: [1.1.1.1, 9.9.9.9]}
EOF
    chmod 600 "$T/etc/netplan/01-cable.yaml"
    install -m 755 "$(dirname "$0")/wifi.sh" "$T/usr/local/sbin/dougacq-wifi"

    mkdir -p "$T/etc/systemd/logind.conf.d"
    printf '[Login]\nHandleLidSwitch=ignore\nHandleLidSwitchExternalPower=ignore\nHandleLidSwitchDocked=ignore\n' \
        > "$T/etc/systemd/logind.conf.d/lid.conf"
    in_target systemctl enable mbpfan systemd-networkd systemd-resolved ssh tailscaled >/dev/null 2>&1
    ln -sf /run/systemd/resolve/stub-resolv.conf "$T/etc/resolv.conf"

    in_target useradd -m -s /bin/bash -G sudo,adm fvm3 2>/dev/null || true
    in_target passwd -l fvm3 >/dev/null; in_target passwd -l root >/dev/null
    echo 'fvm3 ALL=(ALL) NOPASSWD:ALL' > "$T/etc/sudoers.d/fvm3"; chmod 440 "$T/etc/sudoers.d/fvm3"
    install -d -m 700 -o 1000 -g 1000 "$T/home/fvm3/.ssh"
    install -m 600 -o 1000 -g 1000 "$KEYS" "$T/home/fvm3/.ssh/authorized_keys"
    printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin no\n' \
        > "$T/etc/ssh/sshd_config.d/10-dougacq.conf"

    say "boot loader"
    sed -i 's/^GRUB_CMDLINE_LINUX_DEFAULT=.*/GRUB_CMDLINE_LINUX_DEFAULT=""/; s/^GRUB_TIMEOUT_STYLE=.*/GRUB_TIMEOUT_STYLE=menu/; s/^GRUB_TIMEOUT=.*/GRUB_TIMEOUT=3/' \
        "$T/etc/default/grub"
    in_target grub-install --target=x86_64-efi --efi-directory=/boot/efi --removable --no-nvram >/dev/null 2>&1
    in_target update-initramfs -u -k all >/dev/null 2>&1
    in_target update-grub >/dev/null 2>&1
    [ -f "$T/boot/efi/EFI/BOOT/BOOTX64.EFI" ] || die "no BOOTX64.EFI on $efi"

    for m in var/cache/apt/archives sys/firmware/efi/efivars run dev/pts dev sys proc boot/efi; do
        umount "$T/$m" 2>/dev/null || true
    done
    umount "$T"
    say "$role installed on $d ($host)"
}

case "${1:-}" in
    check) settings; check ;;
    primary)
        settings
        d=$(drive "$PRIMARY_SERIAL" "$PRIMARY_MODEL"); card "$CABLE_MAC" >/dev/null
        [ -s "$KEYS" ] || die "no keys at $KEYS"
        command -v debootstrap >/dev/null || apt-get install -y -q debootstrap >/dev/null
        erase_and_partition "$d" "$PRIMARY_SERIAL" primary
        install_system "$d" primary dougacq ;;
    recovery)
        settings
        d=$(drive "$RECOVERY_SERIAL" "$RECOVERY_MODEL"); card "$CABLE_MAC" >/dev/null
        [ -s "$KEYS" ] || die "no keys at $KEYS"
        command -v debootstrap >/dev/null || apt-get install -y -q debootstrap >/dev/null
        erase_and_partition "$d" "$RECOVERY_SERIAL" recovery
        install_system "$d" recovery dougacq-recovery ;;
    *) sed -n '2,25p' "$0"; exit 2 ;;
esac
