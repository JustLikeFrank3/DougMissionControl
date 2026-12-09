# Which OS a cold boot lands in

**Status:** Deployed. See the [status legend](../README.md#status-legend).

A powered-off machine has nobody left to ask. Whatever the last running OS
wrote down is what a Wake-on-LAN packet boots into, so the only real
question is where that setting lives.

It cannot live in GRUB, because only one of the two boots can write it.
Linux runs `grub-reboot`; Windows has no ext4 writer, so it can neither do
that nor edit `grubenv`. That asymmetry used to show up as a two-boot cold
start: GRUB's saved default is Linux, so "boot Windows" from cold **booted
Linux**, waited for it to answer, and only then rebooted into Windows —
a GRUB countdown showing the wrong OS, several minutes, and a real chance
of exhausting `POLL_SECS`.

The UEFI boot variables are the one switch both sides can throw, so the
cold default lives there instead, pointed at Windows:

| From | To | How |
| --- | --- | --- |
| off | Windows | firmware `BootOrder[0]` = Windows Boot Manager |
| Linux | Windows | `efibootmgr -n <windows>` (`boot-to-windows`) |
| Windows | Linux | `bcdedit /set {fwbootmgr} bootsequence <ubuntu>` → GRUB |
| off | Linux | WOL into Windows, then the row above |

`linux/setup.sh` applies this via `linux/set-boot-order.sh`; run that alone
(`sudo ./linux/set-boot-order.sh`, or `--print` to look first) after
reinstalling either bootloader, because the entry numbers change.
GRUB's own configuration is untouched — its saved default stays Linux,
which is exactly what the Windows → Linux leg needs once the firmware has
handed over.

Two things follow from this. Powering the machine on **by hand** now goes
straight to Windows without showing the GRUB menu; use the firmware's
one-time boot menu (F8/F11/F12, board-dependent) to reach Linux that way.
And a cold boot to *Linux* is now the two-boot direction — deliberately,
since Linux is the rare target here.

Neither step is required. On a legacy-BIOS install, or a firmware whose
boot list has no Windows entry, `set-boot-order.sh` refuses and says why,
and both agents fall back to the old GRUB-default behaviour.
