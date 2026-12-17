# DougAcq on Old Man Douglas

The primary Ubuntu system runs both jobs. It reaches Douglas over Tailscale
using wired Ethernet on switch port 7. Keep that cable connected. The
standalone recovery boot, Wi-Fi and a direct transfer cable are unverified.

## Research

Ask Douglas a public question as usual. For a quick check, ask him to look
up the Python documentation for Path.read_text and cite the page. His
existing gate decides what can leave. Search falls back to his local Brave
client on a transport failure. Text-page reads fail closed. He handles
pictures himself. DougAcq checks robots.txt, validates each redirect and
connects to the checked public IPv4 address. It cannot render JavaScript.

The owner can also run these commands **on Douglas**. Supply public terms
only. This direct interface bypasses conversation filtering. The extra tools
are available here and via authenticated MCP, outside Douglas's normal chat
tool list.

```sh
echo '{"query":"USB 3.0 SATA adapters"}' | sudo python3 -I /opt/dougacq/ask.py research
echo '{"urls":["https://www.adafruit.com/product/5812","https://www.sparkfun.com/raspberry-pi-5-8gb.html"]}' | sudo python3 -I /opt/dougacq/ask.py compare
sudo python3 -I /opt/dougacq/ask.py watches
```

Check model numbers, currency, shipping and availability before comparing
prices. The two examples have different memory capacities. Missing data
means unknown. The compatible tool finds passages in supplied documents.
A matching word alone cannot establish compatibility. Verify it in the
manufacturer's text. Treat page content as untrusted evidence.

| Tool | JSON fields |
|---|---|
| search, products, research | query |
| fetch | url and optional find |
| compare, compatible | urls and optional find |
| prices | url |
| watch | url alone for stock, or url, currency and numeric below |
| watches | none |

A watch replaces the previous rule for that URL. The timer checks up to ten
due pages per hour. Read watches for matches. There are no push alerts or
purchase actions. Product data comes from JSON-LD. Price history and watch
URLs persist in /var/lib/dougacq-research/research.db. Never supply signed
or private URLs. No user profiles or conversation transcripts are required.

## Imaging a USB drive

On DougAcq, check the current limit **before** attaching a large drive.

```sh
sudo python3 -I /opt/dougacq/recover.py capacity
findmnt /srv/recovery
lsblk -b -o NAME,TRAN,SIZE,MODEL,SERIAL,MOUNTPOINTS
ls -l /dev/disk/by-id/usb-*
```

Identify the source by model, serial and byte count. Use a hardware write
blocker for irreplaceable media. The job refuses internal disks, partitions,
unknown serials and mounted devices. It never unmounts or formats a drive.
For a failing drive, consider professional recovery before powering it up.

Set ID to the whole USB drive's by-id basename. On the MacBook run

```sh
ID='usb-REPLACE_WITH_THE_WHOLE_DRIVE_ID'
unit=$(systemd-escape --template=dougacq-recover@.service "$ID")
sudo systemctl start --no-block "$unit"
sudo journalctl -fu "$unit"
```

One job at a time. Stop the named service to pause imaging. Restart with
the same source and ID to resume. A job already publishing can finish on
Douglas independently. Check its state before unplugging the drive.
The client keeps a pointer derived from drive ID, serial, size and the
first 64 KiB. Reusing a USB bridge for another disk with the same identifying
data requires care. Never swap disks during a pending job. For a fresh
capture after completion use the CLI with --new. The optional --verify
rereads each extent and increases wear on fragile media.

Each 64 MiB extent uses its own ddrescue map. Complete extents leave the
buffer after Douglas confirms SHA-256. Incomplete ones remain for retry.
The receiver holds the job until every extent is verified. It rehashes
the assembled file, uploads it over the local owner socket and checks
Retro Lab's final digest. Look for archived and the image number. Use
Retro Lab's recovery action to extract and index files separately.

Space is reserved conservatively for staging, incoming and the master,
plus a 2 GiB margin above Retro Lab's own reserve. No space on Silent
Partner is assumed. If a job reports held, check the receiver journal
and free space. Preserve both the staging directory and local maps.
There is no automatic discard of an unfinished acquisition.

## Services and verification

On DougAcq run the following when no job is pending. The trial uses random
data and never asks the production archive to import it.

```sh
sudo systemctl start dougacq-recover@trial
sudo journalctl -u dougacq-recover@trial -n 12
systemctl is-active dougacq-research dougacq-watch.timer
```

On Douglas check dougacq-receive, douglas-agent, douglas-voice and
douglas-retro. The receiver listens on the Tailscale interface at port
9137 and accepts only DougAcq. The research service listens on the same
private interface on DougAcq at port 9136 and accepts only Douglas.
Each direction has a different random bearer secret. The MacBook holds
no owner or deck credential for uploads.

Unit files live in /etc/systemd/system. Python files live in /opt/dougacq.
Research needs transport.py and copies of douglas-voice.py,
douglas_knowledge.py, douglas_papers.py and douglas_attribution.py.
Recovery needs GNU ddrescue. Douglas needs receive.py, transport.py,
ask.py and the patched /opt/douglas/douglas-voice.py. Before any general
Douglas update, check that its source includes the acquisition hook.
The 40-dougacq.conf systemd drop-ins load /etc/dougacq/client.env for
voice and agent. Removing these drop-ins, reloading systemd and restarting
both services restores the built-in lookup path.

Keep /etc/dougacq root-only on both hosts. The research.env and receive.env
files use BIND, PEER and ACCESS_TOKEN. Research also uses SEARCH_KEY.
The matching client.env uses DOUGACQ_TOKEN and upload.token contains only
the receiver secret. Generate credentials on the hosts and rotate both
ends together. Never commit them.

Run python3 dougacq/test_services.py from the checkout for the offline
suite including a disposable Retro Lab import. A real USB acquisition
and recovery into a searchable filesystem still need a physical test.
