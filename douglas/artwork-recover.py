#!/usr/bin/env python3
"""The SVG drawings Douglas once wrote into a conversation, found and filed
in the gallery as artwork, exactly as he wrote them.

Before he had a drawing board (docs/agent/artwork.md) a drawing went into
his reply as code. Some of those are whole and some stop in the middle,
where the reply ran out of room. This reads the kept conversations, says
which is which, and hands the whole ones to the gallery:

    sudo python3 -I artwork-recover.py scan      what is there; nothing is filed
    sudo python3 -I artwork-recover.py file      the whole ones go to the gallery

What it holds to:

- Only his own words are read: the answers of a kept conversation and the
  lines of the transcript that are his. SVG in what somebody else said is
  not his artwork and is left where it is.
- A drawing is taken out of the reply as the exact characters from <svg to
  </svg>, and is filed as that. Nothing is repaired, completed or redrawn.
  One that is cut off is reported as cut off and stays where it is.
- The gallery checks it at its own door like any other drawing, and refuses
  what could run, load or link. A refusal is reported with its reason.
- Run twice, it files nothing twice: the same drawing is the same artwork.
  One the owner deleted stays deleted, one he purged stays gone.
- What is recovered is the owner's, whichever line it was written on, until
  he says otherwise; it is marked as recovered, with the conversation, the
  line and the time it was written.
- Nothing of what a drawing shows or what was asked is printed: where it is,
  how long, its hash, and what became of it.

The source records are read and never written.
"""
from __future__ import annotations

import glob
import hashlib
import importlib.util
import json
import os
import socket
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CHATS = [p for p in os.environ.get(
    "RECOVER_CHATS", "/var/lib/douglas-owner-chat/chats:/var/lib/douglas/chats").split(":") if p]
TRANSCRIPT = os.environ.get("RECOVER_TRANSCRIPT", "/var/lib/douglas/transcript.jsonl")
DOOR = os.environ.get("RECOVER_DOOR", "/run/douglas-gallery/owner.sock")
MOST_LINE = 4_000_000                    # of one row of the transcript


def library():
    spec = importlib.util.spec_from_file_location("douglas_svg", os.path.join(HERE, "douglas_svg.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def found(svg) -> list[dict]:
    """Every reply of his that has SVG in it: where, when, and the drawing
    if it is whole (None if it is cut off)."""
    out = []
    for folder in CHATS:
        for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
            try:
                with open(path, encoding="utf-8") as f:
                    chat = json.load(f)
            except (OSError, ValueError):
                continue
            rows = chat.get("dialogue") if isinstance(chat, dict) else None
            for n, row in enumerate(rows if isinstance(rows, list) else []):
                text = row.get("answer") if isinstance(row, dict) else None
                if isinstance(text, str) and "<svg" in text:
                    out.append({"where": f"{os.path.basename(folder.rstrip('/'))}/{os.path.basename(path)} exchange {n}",
                                "conversation": str(chat.get("id") or os.path.basename(path)[:-5])[:80],
                                "line": str(row.get("via") or chat.get("via") or "")[:20] or None,
                                "asked": row.get("question") if isinstance(row.get("question"), str) else None,
                                "at": row.get("at") if isinstance(row.get("at"), (int, float)) else None,
                                "chars": len(text), "svg": svg.block(text)})
    try:
        with open(TRANSCRIPT, encoding="utf-8", errors="replace") as f:
            for n, line in enumerate(f, 1):          # a row at a time: the record is never read whole
                if "<svg" not in line or len(line) > MOST_LINE:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                text = row.get("text") if isinstance(row, dict) else None
                if row.get("who") == "douglas" and isinstance(text, str) and "<svg" in text:
                    out.append({"where": f"transcript row {n}", "conversation": None,
                                "line": str(row.get("via") or "")[:20] or None, "asked": None,
                                "at": row.get("ts") if isinstance(row.get("ts"), (int, float)) else None,
                                "chars": len(text), "svg": svg.block(text)})
    except OSError:
        pass
    return out


def asked(msg: dict) -> dict:
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(120)
        s.connect(DOOR)
        s.sendall(json.dumps(msg).encode() + b"\n")
        with s.makefile("rb") as f:
            got = json.loads(f.readline(32_000_000) or b"{}")
    return got if isinstance(got, dict) else {}


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in ("scan", "file"):
        sys.exit(__doc__.split("\n\n")[2])
    svg = library()
    rows, seen, filed, lost = found(svg), set(), 0, 0
    for r in rows:
        when = f"written at {r['at']:.0f}" if r["at"] else "time not recorded"
        if r["svg"] is None:
            lost += 1
            print(f"CUT OFF   {r['where']} ({r['line'] or 'line not recorded'}, {when}): the reply is {r['chars']} "
                  "characters and the drawing never reaches </svg>. There is no whole source; nothing is filed.")
            continue
        sha = hashlib.sha256(r["svg"].encode()).hexdigest()
        head = (f"{r['where']} ({r['line'] or 'line not recorded'}, {when}): a whole drawing of "
                f"{len(r['svg'])} characters, sha256 {sha[:16]}")
        if sha in seen:
            print(f"SAME      {head}: the same drawing as one above")
            continue
        seen.add(sha)
        try:
            facts = svg.checked(r["svg"])
            verdict = f"passes the check ({facts['width']}x{facts['height']}, {facts['elements']} elements)"
        except svg.Refused as e:
            print(f"REFUSED   {head}: {e}")
            continue
        if argv[1] == "scan":
            print(f"WHOLE     {head}: {verdict}; not filed (scan)")
            continue
        record = {"source": "recovered", "decision": "recovered, unaltered", "conversation": r["conversation"],
                  "line": r["line"], "prompt_original": (r["asked"] or "")[:4000] or None}
        got = asked({"op": "register", "svg": r["svg"], "origin": "svg", "at": r["at"],
                     "record": {k: v for k, v in record.items() if v is not None}})
        if got.get("ok") and got.get("id") and (asked({"op": "get", "id": got["id"]}).get("item") or {}).get("deleted"):
            print(f"DELETED   {head}: it is {got['id']}, which the owner deleted, and it stays deleted")
        elif got.get("ok") and got.get("id"):
            back = asked({"op": "source", "id": got["id"]}).get("svg")
            same = "kept byte for byte" if back == r["svg"] else "KEPT DIFFERENTLY: look at this"
            filed += 1
            print(f"FILED     {head}: {got['id']} ({'new' if got.get('new') else 'already in the gallery'}), "
                  f"canvas {got.get('canvas')}, {same}")
        elif got.get("gone"):
            print(f"GONE      {head}: the owner purged that artwork, and it stays gone")
        else:
            print(f"NOT FILED {head}: {got.get('text') or 'the gallery did not answer'}")
    print(f"{len(rows)} replies with SVG in them: {len(seen)} whole and different, {lost} cut off"
          + (f", {filed} in the gallery" if argv[1] == "file" else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
