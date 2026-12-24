# Deck peer monitoring

Node1 runs deck-peers.timer every 10 seconds as a separate collector. Install
collect.py as /usr/local/lib/deck-collect.py and the matching service and
timer in /etc/systemd/system. The service runs as fvm3. The deck reads only
allowlisted values from /run/deck-peers and drops reports older than 90 seconds
or when SSH goes down. Disable the timer to return to reachability alone.

Generate a dedicated Ed25519 key on Node1 at ~/.ssh/deck-metrics. Pin the
two independently verified host keys in ~/.ssh/deck-hosts by short hostname.
On each Ubuntu peer install report.py at ~/.local/lib/deck-report.py for fvm3.
Prefix the public key entry in ~/.ssh/authorized_keys with the following,
substituting Node1's single Tailscale IPv4 address.

    restrict,from="<Node1 IP>",command="/usr/bin/python3 -I /home/fvm3/.local/lib/deck-report.py"

On dougacq only, install ssd.py root-owned at /usr/local/lib/deck-ssd.py
and install deck-ssd.service and deck-ssd.timer in /etc/systemd/system.
Run systemctl daemon-reload and enable --now the applicable timer on each
collector host. Check the two report files on Node1 and /api/fleet.
Remove the dedicated public key lines to revoke access.

On dougacq, install acq.py root-owned at /usr/local/lib/deck-acq.py and
deck-acq.service in /etc/systemd/system, then enable --now the service. It
is a loop, every five seconds, that counts the jobs in the two workers'
ledgers (the shopping worker's and the lookup service's), which only root
may read: how many are running and waiting, how the last day's ended, how
long they take, the lookups counted, the watches kept, and whether the two
workers are up. It opens the ledgers read-only and may write nowhere but
/run/deck-acq. What it writes is numbers, and of a job only its kind, its
stage and how it ended, each from a fixed list: never a product, a query, a
price or an address. With the counts goes a list of the last six jobs, each
as the first eight characters of its id (random, and the name Douglas gives
the owner for a job he handed over), its kind, its state and stage, how long
ago it was queued and ended, how long it took, and whether it was begun again
after a restart. report.py passes that file on while it is fresh, and
deck-api keeps its own list of what it will take (ACQ_NUMBERS, ACQ_WORDS,
and for a job ACQ_JOB_NUMBERS and ACQ_JOB_WORDS).
Stop the service to return to the laptop's health alone.

The laptop measures the hottest coretemp reading, memory used and BAT0,
its processor's load, how full its two drives are and how long it has been up.
SMART health covers sda and sdb every five minutes. Sleeping or unreadable
disks give incomplete coverage. Job detection uses Linux process names
(truncated to 15 characters), including ddrescue, photorec and testdisk.
Register new worker names in report.py when deploying research workloads.

Silent Partner counts attached disks excluding the known boot SSD by serial.
Raw TB includes excluded and untested disks. It is not usable or free space.
MD status covers Linux software RAID only. MB/s samples reads and writes
for half a second, so it can miss short bursts. No SMART commands run here.
The latest silent-partner-test scan supplies test outcomes and SMART warnings
(health failure, failed test, reallocated, pending or uncorrectable sectors).
The warning count only covers scanned disks. Skips and test errors appear
separately. All three count only drives still attached, matched by serial
number: a drive that failed or was left out and has since been pulled is no
longer counted. If an attached disk gives no serial number, nothing can be
ruled out as gone and every drive in the results counts. Temperature and running counts expire after 15 minutes.
Completed results persist as the last scan. Update the boot disk exclusion
and disk inventory assumptions if the storage layout changes.
