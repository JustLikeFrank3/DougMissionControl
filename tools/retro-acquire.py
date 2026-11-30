#!/usr/bin/env python3
"""retro-acquire — image a drive on THIS machine and send it to Retro Lab.

For a drive that is connected somewhere other than Douglas: the Linux
workstation, a MacBook, a Raspberry Pi with a USB adapter on it. Stdlib only,
Python 3.9 or later, Linux or macOS. It needs the deck's address and token,
as the phone has them, and to be run by someone who may read the drive (root,
usually).

    retro-acquire.py drives
        the drives on this machine, and which is the system's own

    retro-acquire.py send /dev/sdb --machine "Performa 6400" --label "Performa hard drive"
        read the drive into a file here (GNU ddrescue where it is installed,
        with its recovery map, so that it can be gone on with; a plain read
        where it is not), take its SHA-256, and send it to Retro Lab in
        pieces. Run again with the same arguments after an interruption of
        either half: it goes on from where it was.

    retro-acquire.py send-file disk.img --machine "Amiga 1200"
        an image that exists already

    retro-acquire.py status JOB
        how Retro Lab's job with it is doing

    --deck URL        deck-api's address (or RETRO_DECK), e.g. https://node1.example.ts.net
    --token-file F    a file with the deck token in it (or RETRO_DECK_TOKEN); never an argument,
                      so that it is in no shell history and no process list
    --buffer DIR      where the image is kept here until it has arrived (~/.retro-acquire)
    --keep            do not delete the local image once Retro Lab has it

The drive is only ever read: it is opened for reading, and ddrescue is given
it as its input and a file in the buffer as its output. The system's own disk
is refused. What arrives is checked by Retro Lab against the checksum taken
here before the drive was let go of: an image that changed on the way is not
taken into the archive.

The local image is deleted only when Retro Lab has said that it has all of
it. Until then it and its recovery map stay in the buffer.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

PIECE = 512 * 1024              # of an upload: what the relays carry in one request
CHUNK = 1 << 20


def say(msg: str) -> None:
    print(msg, flush=True)


def amount(n: float) -> str:
    for unit, size in (("TB", 1 << 40), ("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if n >= size:
            return f"{n / size:.1f} {unit}"
    return f"{n:.0f} bytes"


# ── the deck ─────────────────────────────────────────────────────────────────

class Deck:
    def __init__(self, base: str, token: str) -> None:
        self.base, self.token = base.rstrip("/"), token

    def ask(self, body: dict | None = None, query: str = "", timeout: float = 60, tries: int = 6) -> dict:
        """One question to Retro Lab through deck-api. A request that does not
        get through is tried again, a little later each time: a tailnet link
        drops and comes back."""
        url = self.base + "/api/douglas/retro" + ("?" + query if query else "")
        data = json.dumps(body).encode() if body is not None else None
        for attempt in range(tries):
            req = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET",
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.token})
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    got = json.loads(r.read(16 << 20))
                if isinstance(got, dict):
                    return got
            except urllib.error.HTTPError as e:
                if e.code in (401, 403):
                    sys.exit("The deck would not take the token (403). Check --token-file.")
                if e.code == 400:
                    try:
                        return json.loads(e.read(1 << 20))
                    except ValueError:
                        return {"ok": False, "text": "The deck did not take the request."}
            except (urllib.error.URLError, OSError, ValueError):
                pass
            if attempt + 1 < tries:
                time.sleep(min(30, 2 ** attempt))
        return {"ok": False, "text": "The deck did not answer.", "gone": True}


# ── the drives here ──────────────────────────────────────────────────────────

def drives() -> list[dict]:
    """The whole drives on this machine: name, path, size, what it calls
    itself, whether it is the system's own, whether anything on it is mounted."""
    out = []
    if platform.system() == "Darwin":
        import plistlib
        try:
            listed = plistlib.loads(subprocess.run(["diskutil", "list", "-plist", "physical"], capture_output=True, check=True).stdout)
            for name in listed.get("WholeDisks", []):
                info = plistlib.loads(subprocess.run(["diskutil", "info", "-plist", name], capture_output=True, check=True).stdout)
                parts = next((d.get("Partitions", []) for d in listed.get("AllDisksAndPartitions", []) if d.get("DeviceIdentifier") == name), [])
                mounts = [p["MountPoint"] for p in parts if p.get("MountPoint")]
                out.append({"name": name, "path": "/dev/r" + name, "size": int(info.get("TotalSize") or info.get("Size") or 0),
                            "model": str(info.get("MediaName") or info.get("IORegistryEntryName") or "").strip(),
                            "serial": "", "system": bool(info.get("Internal")) and not info.get("Ejectable") or "/" in mounts,
                            "mounted": mounts})
        except (OSError, subprocess.SubprocessError, ValueError) as e:
            sys.exit(f"diskutil could not list the drives ({type(e).__name__}).")
        return out
    try:
        got = json.loads(subprocess.run(["lsblk", "-J", "-b", "-o", "NAME,PATH,TYPE,SIZE,MODEL,SERIAL,VENDOR,MOUNTPOINTS"],
                                        capture_output=True, check=True).stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        sys.exit(f"lsblk could not list the drives ({type(e).__name__}).")
    for d in got.get("blockdevices") or []:
        if d.get("type") not in ("disk", "rom") or str(d.get("name", "")).startswith(("loop", "zram", "ram")):
            continue
        mounts: list[str] = []

        def walk(node: dict) -> None:
            mounts.extend(m for m in (node.get("mountpoints") or []) if m)
            for c in node.get("children") or []:
                walk(c)
        walk(d)
        out.append({"name": d["name"], "path": d.get("path") or "/dev/" + d["name"], "size": int(d.get("size") or 0),
                    "model": " ".join(str(d.get(k) or "").strip() for k in ("vendor", "model")).strip(),
                    "serial": str(d.get("serial") or ""), "mounted": mounts,
                    "system": any(m in ("/", "/boot", "/boot/efi", "/usr", "/var", "/home", "[SWAP]") for m in mounts)})
    return out


def drive_for(path: str) -> dict:
    """The drive a path names, or the reason it will not be read."""
    name = os.path.basename(path).removeprefix("r") if platform.system() == "Darwin" else os.path.basename(path)
    d = next((d for d in drives() if d["name"] == name), None)
    if d is None:
        sys.exit(f"{path} is not a whole drive on this machine. `retro-acquire.py drives` lists them.")
    if d["system"]:
        sys.exit(f"{path} is the disk this system is on: it is not imaged from here.")
    if d["mounted"]:
        sys.exit(f"{path} is mounted ({', '.join(d['mounted'][:3])}). Unmount it first: a mounted disk changes while it is read.")
    if not d["size"]:
        sys.exit(f"Nothing is in {path}.")
    return d


# ── reading it ───────────────────────────────────────────────────────────────

def read_map(path: str) -> tuple[int, int]:
    """Bytes read and bytes that could not be, from ddrescue's map."""
    good = bad = 0
    try:
        rows = [ln.split() for ln in open(path, encoding="ascii", errors="replace") if ln.strip() and not ln.startswith("#")]
    except OSError:
        return 0, 0
    for row in rows[1:]:
        if len(row) == 3:
            try:
                n = int(row[1], 0)
            except ValueError:
                continue
            good += n if row[2] == "+" else 0
            bad += n if row[2] == "-" else 0
    return good, bad


class Station:
    """This machine, as Retro Lab is told of it while it works: how far the
    reading or the sending is. Said every few seconds and no oftener; if the
    deck does not hear, nothing is lost but the saying."""

    def __init__(self, deck: "Deck | None", what: str = "") -> None:
        self.deck, self.what, self.last = deck, what, 0.0
        self.name = socket.gethostname().split(".")[0][:60] or "a station"

    def tell(self, phase: str, done: int = 0, total: int = 0, bad: int = 0, drives: str = "", now: bool = False) -> bool:
        if not self.deck or (not now and time.time() - self.last < 5):
            return False
        self.last = time.time()
        try:
            self.deck.ask({"op": "station", "name": self.name, "label": self.what, "state": phase, "done": int(done),
                           "total": int(total), "bad": int(bad), "drives": drives}, timeout=5, tries=1)
            return True
        except (Exception, SystemExit):      # noqa: BLE001 - the work goes on whether or not it was heard
            return False


def image(d: dict, dest: str, ddrescue: str, station: "Station | None" = None) -> int:
    """The drive read into `dest`. How many bytes could not be read."""
    station = station or Station(None)
    if ddrescue:
        say(f"Reading {d['path']} ({amount(d['size'])}) with ddrescue. It can be interrupted and run again.")
        proc = subprocess.Popen([ddrescue, "--idirect", "--retry-passes=1", d["path"], dest, dest + ".map"])
        while proc.poll() is None:                           # how far it is, from its own map, said as it goes
            time.sleep(1)
            good, bad = read_map(dest + ".map")
            station.tell("reading", good, d["size"], bad)
        good, bad = read_map(dest + ".map")
        if proc.returncode:
            # It stopped before it was through: the adapter came loose, or it was interrupted. What it read is in
            # the buffer with its map, and the same command goes on from there: it is not sent as it is, with the
            # rest of the drive as zeros.
            station.tell("failed", good, d["size"], bad, now=True)
            sys.exit("ddrescue could not read the drive." if not good else
                     f"ddrescue stopped before it was through, at {amount(good)} of {amount(d['size'])}. What it read is kept: "
                     "run the same command again to go on.")
        return d["size"] - good
    say(f"ddrescue is not installed here, so {d['path']} is read plainly: a part that cannot be read becomes zeros, and "
        "nothing is tried twice. For a drive that is failing, install ddrescue (gddrescue) first.")
    done = os.path.getsize(dest) if os.path.exists(dest) else 0
    lost, began = 0, time.time()
    with open(d["path"], "rb", buffering=0) as src, open(dest, "r+b" if done else "wb") as out:
        src.seek(done)
        out.seek(done)
        while done < d["size"]:
            want = min(CHUNK, d["size"] - done)
            try:
                block = src.read(want)
            except OSError:
                block, lost = bytes(want), lost + want          # unreadable: zeros in its place, and counted
                src.seek(done + want)
            if not block:
                break
            out.write(block)
            done += len(block)
            station.tell("reading", done, d["size"], lost)
            if time.time() - began > 5:
                began = time.time()
                say(f"  {amount(done)} of {amount(d['size'])}")
    return lost


def checksum(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


# ── sending it ───────────────────────────────────────────────────────────────

def send(deck: Deck, path: str, name: str, args: argparse.Namespace, station: "Station | None" = None) -> str:
    """The image sent in pieces. What was begun before is gone on with: the
    upload's number is kept beside the image, and Retro Lab says how much of
    it has arrived. Returns the job that takes it into the archive."""
    size, state = os.path.getsize(path), path + ".upload"
    say("Taking its checksum.")
    digest = checksum(path)
    upload, at = "", 0
    try:
        was = json.load(open(state))
        if was.get("sha256") == digest:
            got = deck.ask(query="op=upload_status&id=" + was["upload"])
            if got.get("ok"):
                upload, at = was["upload"], int(got["received"])
                say(f"Going on with the upload from {amount(at)}.")
    except (OSError, ValueError, KeyError):
        pass
    if not upload:
        got = deck.ask({"op": "upload_begin", "name": name, "size": size, "sha256": digest})
        if not got.get("ok"):
            sys.exit("Retro Lab would not take it: " + str(got.get("text")))
        upload = got["upload"]
        with open(state, "w") as f:
            json.dump({"upload": upload, "sha256": digest}, f)
    began, last = time.time(), 0.0
    with open(path, "rb") as f:
        while at < size:
            f.seek(at)
            block = f.read(PIECE)
            got = deck.ask({"op": "upload_piece", "id": upload, "offset": at, "data": base64.b64encode(block).decode()})
            if not got.get("ok"):
                if got.get("gone"):
                    sys.exit(f"The deck stopped answering at {amount(at)} of {amount(size)}. What arrived is kept for a week: "
                             "run the same command again to go on.")
                sys.exit("Retro Lab refused a piece: " + str(got.get("text")))
            at = int(got["received"])                          # taken, or had already: either way, where to go on from
            if station:
                station.tell("sending", at, size)
            if time.time() - last > 5:
                last = time.time()
                rate = at / max(1.0, time.time() - began)
                say(f"  sent {amount(at)} of {amount(size)}" + (f", about {int((size - at) / rate / 60)} minutes to go" if rate else ""))
    got = deck.ask({"op": "upload_end", "id": upload, "label": args.label or name, "machine": args.machine or "",
                    "kind": args.shelf or ""})
    if not got.get("ok"):
        sys.exit("Retro Lab did not take the image at the end: " + str(got.get("text")))
    os.unlink(state)
    return got["job"]


def follow(deck: Deck, job: str, quiet: bool = False) -> dict:
    while True:
        got = deck.ask(query="op=job&id=" + job)
        if not got.get("ok"):
            sys.exit(str(got.get("text")))
        if got["job"]["state"] not in ("queued", "running"):
            if not quiet:
                say(got["text"])
            return got["job"]
        time.sleep(2)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Image a drive here and send it to Retro Lab.", epilog="See the top of this file.")
    ap.add_argument("--deck", default=os.environ.get("RETRO_DECK", ""))
    ap.add_argument("--token-file", default="")
    ap.add_argument("--buffer", default=os.path.expanduser("~/.retro-acquire"))
    ap.add_argument("--keep", action="store_true")
    sub = ap.add_subparsers(dest="do", required=True)
    sub.add_parser("drives")
    for name in ("send", "send-file"):
        p = sub.add_parser(name)
        p.add_argument("what")
        p.add_argument("--label", default="")
        p.add_argument("--machine", default="")
        p.add_argument("--shelf", default="", choices=["", "computers", "cartridges", "optical", "floppies"])
    sub.add_parser("status").add_argument("job")
    args = ap.parse_args(argv)

    token = os.environ.get("RETRO_DECK_TOKEN", "")
    if args.token_file:
        try:
            token = open(args.token_file).read().strip()
        except OSError as e:
            sys.exit(f"The token file could not be read ({e.strerror}).")
    if args.do == "drives":
        found = drives()
        for d in found:
            say(f"{d['path']}: {d['model'] or 'a drive that gives no name'}, {amount(d['size'])}"
                + (f", serial {d['serial']}" if d["serial"] else "")
                + (" - the system's own disk: not imaged" if d["system"] else
                   f" - mounted ({', '.join(d['mounted'][:2])}): unmount it first" if d["mounted"] else " - can be imaged"))
        if args.deck and token:                              # Retro Lab is told which drives are here, to be asked for
            can = [f"{d['name']} ({d['model'] or 'no name'}, {amount(d['size'])})" for d in found if not d["system"]]
            told = Station(Deck(args.deck, token)).tell("idle", drives="; ".join(can[:6]), now=True)
            say("Retro Lab has been told which drives are connected here." if told else
                "Retro Lab could not be told which drives are connected here: the deck did not take it.")
        return 0
    if not args.deck or not token:
        sys.exit("The deck's address (--deck or RETRO_DECK) and its token (--token-file or RETRO_DECK_TOKEN) are needed.")
    deck = Deck(args.deck, token)
    station = Station(deck)

    if args.do == "status":
        got = deck.ask(query="op=job&id=" + args.job)
        say(str(got.get("text")))
        return 0 if got.get("ok") else 1

    if args.do == "send-file":
        path, name, lost = args.what, os.path.basename(args.what), 0
        if not os.path.isfile(path):
            sys.exit(f"{path} is not a file.")
    else:
        d = drive_for(args.what)
        os.makedirs(args.buffer, mode=0o700, exist_ok=True)
        slug = re.sub(r"[^A-Za-z0-9._-]+", "-", (d["model"] + "-" + d["serial"]).strip("-") or d["name"])[:80]
        path, name = os.path.join(args.buffer, slug + ".img"), slug + ".img"
        if shutil.disk_usage(args.buffer).free < d["size"] - (os.path.getsize(path) if os.path.exists(path) else 0) + (1 << 30):
            sys.exit(f"There is not the room in {args.buffer} for an image of {amount(d['size'])}. --buffer names another place.")
        station.what = (d["model"] or d["name"])[:120]
        if not os.path.exists(path + ".read"):               # not yet read whole: read it, or go on reading it
            lost = image(d, path, shutil.which("ddrescue") or "", station)
            with open(path + ".read", "w") as f:
                json.dump({"lost": lost}, f)
        else:
            lost = json.load(open(path + ".read")).get("lost", 0)
            say("The drive was read before: sending what is in the buffer.")
        if lost:
            say(f"{amount(lost)} of the drive could not be read, and is zeros in the image. That is the drive failing. "
                "It is sent as it is; say so in its note in Mission Control.")
    station.what = station.what or name
    job = send(deck, path, name, args, station)
    say(f"It has arrived: Retro Lab's job {job} is taking it into the archive.")
    done = follow(deck, job)
    station.tell("done" if done["state"] == "done" else "failed", now=True)
    if done["state"] != "done":
        say("The image is still in the buffer here: " + path)
        return 1
    if args.do == "send" and not args.keep:
        for extra in ("", ".map", ".read"):
            try:
                os.unlink(path + extra)
            except OSError:
                pass
        say("Retro Lab has all of it, checked against the checksum taken here: the copy in the buffer is deleted.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
