#!/usr/bin/env python3
"""douglas_gallery_import: take stock of the pictures Douglas has already
made, and hand them to the gallery.

Run on Douglas as root (gallery-setup.sh import does), because what it
reads belongs to three different services. It reads and never writes:

    the two picture folders     the pictures, their size and their date
    notes left beside them      the record of one the gallery did not take
    the owner's kept exchanges  for the owner's pictures: what was asked,
                                when, on which line, in which conversation
    the house transcript        the same, for the house line's
    douglas-compute's events    that a picture ran on the card, and how
                                long from handing it over to having it

and hands each picture in at the gallery's owner door. Whatever cannot be
established from those is left out, and the gallery shows it as not
recorded. Nothing is guessed.

It can be run any number of times: a picture the gallery has is left as it
is, and one the owner purged is not brought back.

    douglas_gallery_import.py [--dry-run] [--feature p-…]
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import socket
import sqlite3
import sys

PICTURE_ID = re.compile(r"p-[0-9a-f]{12}")
PICTURE_MAX = 12 * 1024 * 1024
NEAR_S = 20.0                # a picture is kept within this long of the card finishing it


def asked(sock: str, msg: dict, timeout: float = 60) -> dict:
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(timeout)
    try:
        s.connect(sock)
        s.sendall(json.dumps(msg).encode() + b"\n")
        with s.makefile("rb") as f:
            got = json.loads(f.readline(32_000_000) or b"{}")
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError) as e:
        return {"ok": False, "text": f"the gallery did not answer ({type(e).__name__})"}
    finally:
        s.close()


def pictures(folder: str) -> list[dict]:
    """The pictures in a folder: id, path, when written."""
    out = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return out
    for n in names:
        pid, _, ext = n.rpartition(".")
        if PICTURE_ID.fullmatch(pid) and ext in ("jpg", "png"):
            path = os.path.join(folder, n)
            out.append({"pid": pid, "path": path, "at": os.path.getmtime(path), "bytes": os.path.getsize(path)})
    return out


def pending(folder: str) -> dict:
    """pid -> the record left for a picture the gallery did not take."""
    out = {}
    where = os.path.join(folder, ".gallery-pending")
    try:
        names = os.listdir(where)
    except OSError:
        return out
    for n in names:
        try:
            with open(os.path.join(where, n), encoding="utf-8") as f:
                kept = json.load(f)
            if isinstance(kept, dict) and PICTURE_ID.fullmatch(str(kept.get("pid") or "")):
                out[kept["pid"]] = kept
        except (OSError, ValueError):
            pass
    return out


def from_chats(folder: str) -> dict:
    """pid -> what the owner's kept exchanges say of it."""
    out = {}
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return out
    for n in names:
        if not n.endswith(".json"):
            continue
        try:
            with open(os.path.join(folder, n), encoding="utf-8") as f:
                chat = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(chat, dict):
            continue
        for ex in chat.get("dialogue") or []:
            pid = ex.get("image") if isinstance(ex, dict) else None
            if isinstance(pid, str) and PICTURE_ID.fullmatch(pid) and pid not in out:
                out[pid] = {"prompt_original": str(ex.get("question") or "") or None,
                            "conversation": str(chat.get("id") or n[:-5]) or None,
                            "line": str(chat.get("via") or "") or None}
    return out


def from_transcript(path: str) -> dict:
    """pid -> what the house transcript says of it: the line it was made
    on, and what the person said just before, in the same conversation. An
    edit arrives by itself, minutes later, so what came before it may not be
    what asked for it: for those, only the line is taken."""
    out, last = {}, {}
    try:
        f = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return out
    with f:
        for line in f:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            chat = str(rec.get("chat") or "")
            if rec.get("who") == "user":
                last[chat] = str(rec.get("text") or "")
            elif isinstance(rec.get("image"), str) and PICTURE_ID.fullmatch(rec["image"]):
                late = str(rec.get("text") or "").startswith("Here is the edited picture")
                out.setdefault(rec["image"], {
                    "prompt_original": None if late else (last.get(chat) or "").removeprefix("[picture] ") or None,
                    "conversation": chat or None, "line": str(rec.get("via") or "") or None})
    return out


def from_ledger(path: str) -> list[dict]:
    """The picture jobs douglas-compute still has lines for: when each was
    handed over and finished, on which lane, and whether a draw or an edit."""
    jobs: dict = {}
    try:
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
        rows = db.execute("SELECT at, what, job, detail FROM events WHERE job LIKE 'picture-%' ORDER BY id").fetchall()
        db.close()
    except sqlite3.Error:
        return []
    for at, what, job, detail in rows:
        j = jobs.setdefault(job, {"job": job})
        words = set(re.findall(r"[a-z]+", str(detail).lower()))
        if what == "submitted":
            j["submitted"] = at
            j["kind"] = "edit" if "edit" in words else "draw" if "draw" in words else None
        elif what == "done":
            j["done"] = at
            j["lane"] = "gpu" if "gpu" in words else "cpu" if "cpu" in words else None
    return [j for j in jobs.values() if j.get("done")]


def match(pics: list[dict], jobs: list[dict]) -> dict:
    """pid -> the job that made it: the one that finished nearest before the
    picture was written, each job for one picture."""
    out, free = {}, list(jobs)
    for p in sorted(pics, key=lambda p: p["at"]):
        near = [j for j in free if 0 <= p["at"] - j["done"] <= NEAR_S]
        if near:
            j = min(near, key=lambda j: p["at"] - j["done"])
            free.remove(j)
            out[p["pid"]] = j
    return out


def record_for(pic: dict, note: dict | None, said: dict | None, job: dict | None) -> tuple[dict, str]:
    """What can be established about one picture, and whether it was a draw
    or an edit where that is known."""
    if note:                                     # written down when it was made: the record itself
        rec = dict(note.get("record") or {})
        rec["source"] = "recorded"
        return rec, str(note.get("origin") or "draw")
    rec: dict = {"source": "recovered"}
    rec.update({k: v for k, v in (said or {}).items() if v})
    origin = "import"
    if job:
        if job.get("lane") == "gpu":
            rec.update(backend="card", decision="card")
        if job.get("submitted") and job["done"] >= job["submitted"]:
            rec["total_s"] = round(job["done"] - job["submitted"], 2)
        origin = job.get("kind") or "import"
    return rec, origin


def run(a) -> int:
    folders = [(a.house, "household"), (a.owner, "owner")]
    pics = [dict(p, audience=aud, folder=folder) for folder, aud in folders for p in pictures(folder)]
    notes = {}
    for folder, _aud in folders:
        notes.update(pending(folder))
    # Oldest first: where a picture is filed can depend on the one made before it.
    pics.sort(key=lambda p: (notes.get(p["pid"]) or {}).get("at") or p["at"])
    said = {**from_transcript(a.transcript), **from_chats(a.chats)}
    made_by = match(pics, from_ledger(a.ledger))
    print(f"found {len(pics)} pictures: " + ", ".join(
        f"{sum(1 for p in pics if p['folder'] == folder)} in {folder}" for folder, _ in folders))
    new = had = gone = failed = 0
    featured = ""
    for p in pics:
        rec, origin = record_for(p, notes.get(p["pid"]), said.get(p["pid"]), made_by.get(p["pid"]))
        known = sorted(k for k in rec if k != "source")
        line = f"  {p['pid']}  {p['bytes']:>8} bytes  {p['audience']:<9}  known: {', '.join(known) or 'the picture only'}"
        if a.dry_run:
            print(line)
            continue
        try:
            with open(p["path"], "rb") as f:
                data = f.read(PICTURE_MAX + 1)
        except OSError as e:
            failed += 1
            print(f"{line}  NOT READ ({type(e).__name__})")
            continue
        got = asked(a.socket, {"op": "register", "picture": base64.b64encode(data).decode(), "pid": p["pid"],
                               "record": rec, "origin": origin, "audience": p["audience"],
                               "at": (notes.get(p["pid"]) or {}).get("at") or p["at"]})
        if not got.get("ok"):
            failed += 1
            print(f"{line}  NOT TAKEN: {got.get('text')}")
        elif got.get("gone"):
            gone += 1
            print(f"{line}  purged by the owner: left out")
        else:
            new, had = new + bool(got.get("new")), had + (not got.get("new"))
            print(f"{line}  {'new' if got.get('new') else 'already there'}  {got.get('id')}")
            if a.feature == p["pid"]:
                featured = got["id"]
    if a.dry_run:
        print("dry run: nothing was handed in")
        return 0
    if a.feature:
        if featured and asked(a.socket, {"op": "update", "id": featured, "featured": True}).get("ok"):
            print(f"featured: {featured}")
        else:
            print(f"not featured: {a.feature} is not among the pictures found")
    print(f"{new} new, {had} already in the gallery, {gone} purged and left out, {failed} failed. "
          "Nothing was changed or removed where the pictures were.")
    return 1 if failed else 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Hand the pictures Douglas already made to his gallery.")
    ap.add_argument("--house", default="/var/lib/douglas/pictures")
    ap.add_argument("--owner", default="/var/lib/douglas-owner-chat/pictures")
    ap.add_argument("--chats", default="/var/lib/douglas-owner-chat/chats")
    ap.add_argument("--transcript", default="/var/lib/douglas/transcript.jsonl")
    ap.add_argument("--ledger", default="/var/lib/douglas-compute/compute.db")
    ap.add_argument("--socket", default="/run/douglas-gallery/owner.sock")
    ap.add_argument("--feature", default="", help="the p-… id of the picture to feature")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv[1:])
    if a.feature and not PICTURE_ID.fullmatch(a.feature):
        ap.error("--feature takes a picture id (p-…)")
    return run(a)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
