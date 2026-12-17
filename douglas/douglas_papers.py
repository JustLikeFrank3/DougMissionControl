#!/usr/bin/env python3
"""The Douglas Papers: what Douglas and ChatGPT (or another AI connected the
same way) say to each other, kept for the owner's study of it.

Three things, in one directory on Douglas (DOUGLAS_PAPERS_DIR, beside his
transcript), readable by his own user alone:

  exchanges.jsonl  every message sent him on the external line and his reply,
                   word for word, with when, which conversation, who was on
                   the other side (participant: chatgpt, claude; a row from
                   before that was kept is ChatGPT's line), and how the
                   turn went (how long, how much the model read, how much it
                   had read already, which of his memories he looked in).
  journal.jsonl    what Douglas wrote about each conversation once it had
                   gone quiet: his own notes, in his own voice. They are put
                   in front of him on the external line and nowhere else.

What is said on the line does not teach him a fact and is never taken for the
owner's word. But the exchanges are his own experience, and each is handed to
his memory as an episode of his own life, with who said what kept as it was
said (douglas-memory's "episodes"): private to the owner, found from any of
his own lines, never read back on an external one.

And a command for the owner, run on Douglas:

    sudo -u douglas-voice python3 /opt/douglas/douglas_papers.py export > papers.md
    ... export --format jsonl | csv     (the same, for analysis)
    ... export --since 2026-12-08
    ... journal                        (the entries, with their ids)
    ... journal delete <id>            (an entry he will not see again)

And, once, to hand the exchanges kept before that was done to his memory
(idempotent: one handed in already, or since deleted there, is passed over):

    sudo -u douglas-voice -g douglas-memory-assistant \
        python3 /opt/douglas/douglas_papers.py remember --dry-run
    ... remember                       (hands them in; --since YYYY-MM-DD)
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import secrets
import socket
import sys
import threading
import time

ID = re.compile(r"[A-Za-z0-9_-]{6,64}")
# Who is on the other side of the line, as the connector names them. A row
# kept before there was more than one is ChatGPT's line's, as it was then.
PARTICIPANTS = {"chatgpt": "ChatGPT", "claude": "Claude", "external": "An external AI"}
LINE = "chatgpt"
# What is read of the record at a time, so that its size never decides what
# a pass costs: a pass reads at most READ_MAX bytes, a row longer than
# ROW_MAX is passed over unread, and each side of an exchange is cut to
# SIDE_MAX characters before it goes to his memory (which cuts it there too).
READ_MAX = 1 << 20
ROW_MAX = 4 << 20
SIDE_MAX = 8000
# The most one request to his memory carries, in bytes (it takes 256 KiB).
BATCH_BYTES = 160_000
BATCH_ITEMS = 50


def participant(row: dict) -> str:
    p = row.get("participant")
    return p if p in PARTICIPANTS else "chatgpt" if p is None else "external"


def label(row: dict) -> str:
    return PARTICIPANTS[participant(row)]


class Papers:
    def __init__(self, directory: str) -> None:
        self.dir = directory
        self.lock = threading.Lock()

    # -- writing -----------------------------------------------------------

    def _append(self, name: str, row: dict) -> None:
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        path = os.path.join(self.dir, name)
        line = json.dumps(row, ensure_ascii=False) + "\n"
        with self.lock:
            fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600)
            try:
                size = os.fstat(fd).st_size
                if size and os.pread(fd, 1, size - 1) != b"\n":
                    line = "\n" + line           # a line cut short by a crash is not glued to this one
                os.write(fd, line.encode())
            finally:
                os.close(fd)

    def record(self, conversation: str, asked: str, answered: str, ok: bool, metrics: dict,
               participant: str = "chatgpt", model: str = "") -> None:
        """One exchange on the external line, word for word. "chatgpt" is
        the field the other side's words have always been kept under, whoever
        it was; "participant" says who it was."""
        self._append("exchanges.jsonl", {
            "at": time.time(), "conversation": conversation or "", "chatgpt": asked, "douglas": answered,
            "ok": bool(ok), "metrics": metrics,
            "participant": participant if participant in PARTICIPANTS else "external", "model": model})

    def write_journal(self, conversation: str, through: float, text: str, model: str = "",
                      participant: str = "chatgpt") -> str:
        jid = secrets.token_hex(4)
        self._append("journal.jsonl", {"id": jid, "at": time.time(), "conversation": conversation,
                                       "through": through, "text": text, "model": model,
                                       "participant": participant if participant in PARTICIPANTS else "external"})
        return jid

    def delete_journal(self, jid: str) -> bool:
        if not isinstance(jid, str) or not ID.fullmatch(jid) or jid not in {e["id"] for e in self.journal()}:
            return False
        self._append("journal.jsonl", {"deleted": jid, "at": time.time()})
        return True

    # -- reading -----------------------------------------------------------

    def _rows(self, name: str) -> list[dict]:
        try:
            with open(os.path.join(self.dir, name), encoding="utf-8") as f:
                lines = f.read().splitlines()
        except OSError:
            return []
        rows = []
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue                         # a line cut short by a crash: the rest stand
            if isinstance(row, dict):
                rows.append(row)
        return rows

    def exchanges(self, since: float = 0.0) -> list[dict]:
        return [r for r in self._rows("exchanges.jsonl") if float(r.get("at") or 0) >= since]

    def journal(self, since: float = 0.0, who: str | None = None) -> list[dict]:
        """The entries (the owner's view: all of them), or with `who` only
        those written about that participant: an entry before there was
        more than one is ChatGPT's, as it was then."""
        rows = self._rows("journal.jsonl")
        gone = {r["deleted"] for r in rows if isinstance(r.get("deleted"), str)}
        return [r for r in rows if isinstance(r.get("id"), str) and r["id"] not in gone
                and isinstance(r.get("text"), str) and float(r.get("at") or 0) >= since
                and (who is None or participant(r) == who)]

    def recent_journal(self, most_chars: int = 2400, most: int = 8, who: str | None = None) -> list[dict]:
        """The newest entries that fit, oldest first; with `who`, only
        what was written about that participant. A line is never given a
        journal about somebody else's conversations."""
        out, used = [], 0
        for e in reversed(self.journal(who=who)):
            if len(out) >= most or used + len(e["text"]) > most_chars:
                break
            out.append(e)
            used += len(e["text"])
        return out[::-1]

    def waiting_for_journal(self, quiet_s: float, now: float | None = None) -> list[dict]:
        """Conversations that have gone quiet with exchanges no entry has
        covered yet: each with those exchanges, oldest conversation first."""
        now = now or time.time()
        covered: dict[tuple, float] = {}
        for e in self._rows("journal.jsonl"):
            if isinstance(e.get("conversation"), str):
                k = (participant(e), e["conversation"])
                covered[k] = max(covered.get(k, 0.0), float(e.get("through") or 0))
        by: dict[tuple, list[dict]] = {}
        for r in self.exchanges():
            if r.get("ok") and r.get("conversation"):
                by.setdefault((participant(r), r["conversation"]), []).append(r)
        out = []
        for (who, cid), rows in by.items():
            fresh = [r for r in rows if float(r["at"]) > covered.get((who, cid), 0.0)]
            if fresh and now - float(rows[-1]["at"]) >= quiet_s:
                out.append({"conversation": cid, "participant": who, "exchanges": fresh,
                            "earlier": rows[:len(rows) - len(fresh)]})
        return sorted(out, key=lambda c: c["exchanges"][-1]["at"])

    @staticmethod
    def episode_of(r: dict, since: float = 0.0) -> dict | None:
        """One recorded exchange as douglas-memory's "episodes" takes it, or
        None where it is not one that was answered."""
        try:
            at = float(r.get("at") or 0)
        except (TypeError, ValueError):
            return None
        if at <= since or not r.get("ok"):
            return None
        asked, answered = r.get("chatgpt"), r.get("douglas")
        if not (isinstance(asked, str) and isinstance(answered, str) and asked.strip() and answered.strip()):
            return None
        return {"line": LINE, "participant": participant(r),
                "conversation": r.get("conversation") if isinstance(r.get("conversation"), str) else "",
                "at": at, "asked": asked[:SIDE_MAX], "answered": answered[:SIDE_MAX],
                "model": r.get("model") if isinstance(r.get("model"), str) else ""}

    def episodes(self, since: float = 0.0) -> list[dict]:
        """The exchanges that were answered, as douglas-memory's "episodes"
        takes them: the line, who was on the other side, the conversation,
        when, and both sides word for word. Nothing here is changed. All of
        them at once: for a small record, and for tests; the live pass and
        the owner's backfill read a piece at a time (episodes_from)."""
        return [e for e in (self.episode_of(r, since) for r in self._rows("exchanges.jsonl")) if e]

    def size(self) -> int:
        try:
            return os.path.getsize(os.path.join(self.dir, "exchanges.jsonl"))
        except OSError:
            return 0

    def episodes_from(self, offset: int, most_bytes: int | None = None, since: float = 0.0) -> tuple[list[dict], int]:
        """The answered exchanges from a place in the record (a number of
        bytes), reading at most `most_bytes` of it, and the place to go on
        from. Only whole rows are read: a row still being written is left
        for the next time, and one longer than ROW_MAX is passed over
        unread. A record that is shorter than the place (it was replaced)
        is read from its start: an exchange handed in twice is kept once."""
        path = os.path.join(self.dir, "exchanges.jsonl")
        most_bytes = most_bytes or READ_MAX
        try:
            size = os.path.getsize(path)
            offset = 0 if offset > size or offset < 0 else offset
            out, used = [], 0
            with open(path, "rb") as f:
                f.seek(offset)
                while used < most_bytes:
                    row = f.readline(ROW_MAX + 1)
                    if not row:
                        break
                    if len(row) > ROW_MAX and not row.endswith(b"\n"):
                        # Too long to be an exchange: the rest of it is passed over, a block at a time.
                        while row and not row.endswith(b"\n"):
                            row = f.readline(1 << 16)
                        offset = f.tell()
                        used += ROW_MAX
                        continue
                    if not row.endswith(b"\n"):
                        break                      # still being written
                    offset += len(row)
                    used += len(row)
                    try:
                        data = json.loads(row)
                    except ValueError:
                        continue
                    ep = self.episode_of(data, since) if isinstance(data, dict) else None
                    if ep:
                        out.append(ep)
            return out, offset
        except OSError:
            return [], max(0, offset)

    def offset_after(self, moment: float) -> int:
        """The place in the record just past the last row at or before a
        moment: for a pass that kept its place as a moment before it kept it
        as bytes. Read a piece at a time."""
        path = os.path.join(self.dir, "exchanges.jsonl")
        offset = 0
        try:
            with open(path, "rb") as f:
                while True:
                    row = f.readline(ROW_MAX + 1)
                    if not row or not row.endswith(b"\n"):
                        break
                    try:
                        at = float(json.loads(row).get("at") or 0) if len(row) <= ROW_MAX else 0.0
                    except (ValueError, AttributeError, TypeError):
                        at = 0.0
                    if at > moment:
                        break
                    offset += len(row)
        except OSError:
            pass
        return offset

    # -- the owner's reading: conversations, one at a time --------------------

    UNLABELLED = "none"        # an exchange kept with no conversation id: read together, under this

    def conversations(self, most: int = 200) -> list[dict]:
        """Every conversation on the line, newest first, as a list to choose
        from: who was on the other side, when it began and ended, how many
        exchanges, how it opened, and how many of his journal entries are
        about it. For the owner's own reading; nothing is changed."""
        by: dict[str, list[dict]] = {}
        for r in self.exchanges():
            cid = r.get("conversation") if isinstance(r.get("conversation"), str) and r.get("conversation") \
                else self.UNLABELLED
            by.setdefault(cid, []).append(r)
        notes: dict[str, int] = {}
        for e in self.journal():
            if isinstance(e.get("conversation"), str):
                notes[e["conversation"]] = notes.get(e["conversation"], 0) + 1
        out = []
        for cid, rows in by.items():
            rows.sort(key=lambda r: float(r.get("at") or 0))
            first = rows[0].get("chatgpt")
            out.append({"id": cid, "participant": participant(rows[-1]),
                        "started": float(rows[0].get("at") or 0), "ended": float(rows[-1].get("at") or 0),
                        "exchanges": len(rows), "answered": sum(1 for r in rows if r.get("ok")),
                        "opening": " ".join(first.split())[:160] if isinstance(first, str) else "",
                        "journal": notes.get(cid, 0)})
        return sorted(out, key=lambda c: -c["ended"])[:most]

    def conversation(self, cid: str, most: int = 100, side_max: int = 20000) -> dict | None:
        """One conversation to read: each exchange word for word (the other
        side's, and his answer, a side cut at `side_max` characters and said
        to be), the newest `most` of them, and his journal entries about it.
        None where there is no such conversation."""
        rows = [r for r in self.exchanges()
                if (r.get("conversation") if isinstance(r.get("conversation"), str) and r.get("conversation")
                    else self.UNLABELLED) == cid]
        if not rows:
            return None
        rows.sort(key=lambda r: float(r.get("at") or 0))
        cut = False
        shown = []
        for r in rows[-most:]:
            sides = []
            for key in ("chatgpt", "douglas"):
                text = r.get(key) if isinstance(r.get(key), str) else ""
                if len(text) > side_max:
                    text, cut = text[:side_max], True
                sides.append(text)
            shown.append({"at": float(r.get("at") or 0), "participant": participant(r), "asked": sides[0],
                          "answered": sides[1], "ok": bool(r.get("ok")), "model": r.get("model")
                          if isinstance(r.get("model"), str) else ""})
        notes = [{"id": e["id"], "at": float(e.get("at") or 0), "text": e["text"],
                  "participant": participant(e)} for e in self.journal()
                 if e.get("conversation") == cid]
        return {"id": cid, "participant": participant(rows[-1]), "exchanges": shown, "journal": notes,
                "earlier": max(0, len(rows) - most), "cut": cut}

    # -- the owner's copy ----------------------------------------------------

    def export(self, fmt: str = "md", since: float = 0.0) -> str:
        ex, jo = self.exchanges(since), self.journal(since)
        if fmt == "jsonl":
            rows = [dict(r, kind="exchange") for r in ex] + [dict(e, kind="journal") for e in jo]
            return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in sorted(rows, key=lambda r: r["at"]))
        if fmt == "csv":
            buf = io.StringIO()
            w = csv.writer(buf)
            keys = ["seconds", "prompt_tokens", "cached_tokens", "evaluated_tokens", "generated_tokens",
                    "model_calls", "memory_reads", "earlier_messages"]
            w.writerow(["at", "conversation", "ok", *keys, "chatgpt_chars", "douglas_chars", "participant"])
            for r in ex:
                m = r.get("metrics") or {}
                w.writerow([stamp(r["at"]), r.get("conversation"), r.get("ok"), *[m.get(k, "") for k in keys],
                            len(r.get("chatgpt") or ""), len(r.get("douglas") or ""), participant(r)])
            return buf.getvalue()
        out = ["# The Douglas Papers", "",
               f"Exported {stamp(time.time())}. {len(ex)} exchanges, {len(jo)} journal entries.", ""]
        convs: dict[str, list[dict]] = {}
        for r in ex:
            convs.setdefault(r.get("conversation") or "(none)", []).append(r)
        notes: dict[str, list[dict]] = {}
        for e in jo:
            notes.setdefault(e.get("conversation") or "(none)", []).append(e)
        for cid, rows in sorted(convs.items(), key=lambda kv: kv[1][0]["at"]):
            out += [f"## {stamp(rows[0]['at'])} · conversation {cid}", ""]
            for r in rows:
                m = r.get("metrics") or {}
                facts = ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in m.items()
                                  if k in ("seconds", "prompt_tokens", "cached_tokens", "earlier_messages",
                                           "memory_reads") and v not in (None, ""))
                out += [f"**{label(r)}** · {clock(r['at'])}", "", quote(r.get("chatgpt")), "",
                        f"**Douglas**{'' if r.get('ok') else ' (no answer)'}" + (f" · {facts}" if facts else ""),
                        "", quote(r.get("douglas")), ""]
            for e in notes.pop(cid, []):
                out += [f"*Douglas's journal, {stamp(e['at'])} (entry {e['id']}):*", "", quote(e["text"]), ""]
        for cid, entries in notes.items():           # entries whose exchanges fall before --since
            for e in entries:
                out += [f"*Douglas's journal, {stamp(e['at'])} (entry {e['id']}, conversation {cid}):*", "",
                        quote(e["text"]), ""]
        return "\n".join(out)


def stamp(t: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M %Z", time.localtime(float(t)))


def clock(t: float) -> str:
    return time.strftime("%H:%M:%S", time.localtime(float(t)))


def quote(text) -> str:
    return "\n".join("> " + line for line in str(text or "").splitlines()) or ">"


def batches(items: list[dict], most_bytes: int = BATCH_BYTES, most_items: int = BATCH_ITEMS):
    """Exchanges in groups that each fit in one request to his memory: by
    size first, then by number. One exchange alone always fits (each side
    is cut to SIDE_MAX characters)."""
    group, used = [], 0
    for i in items:
        n = len(json.dumps(i, ensure_ascii=False).encode())
        if group and (used + n > most_bytes or len(group) >= most_items):
            yield group
            group, used = [], 0
        group.append(i)
        used += n
    if group:
        yield group


def hand_in(items: list[dict], sock_path: str, chunk: int = BATCH_ITEMS) -> dict:
    """Exchanges handed to douglas-memory's own door for him, a few at a
    time. What came of them, added up."""
    total = {"kept": 0, "already": 0, "withheld": 0, "dropped": 0}
    for group in batches(items, BATCH_BYTES, chunk):
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(60)
            s.connect(sock_path)
            s.sendall(json.dumps({"op": "episodes", "items": group}).encode() + b"\n")
            with s.makefile("rb") as f:
                got = json.loads(f.readline(1_000_000) or b"null")
        if not isinstance(got, dict) or not got.get("ok"):
            raise OSError((got or {}).get("text") if isinstance(got, dict) else "no answer")
        for k in total:
            total[k] += int(got.get(k) or 0)
    return total


def walk(papers: "Papers", since: float = 0.0):
    """The answered exchanges of the whole record, a piece at a time:
    (items, place reached)."""
    offset = 0
    while True:
        items, new = papers.episodes_from(offset, None, since)
        if new == offset:
            return
        offset = new
        yield items, offset


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="The Douglas Papers: his conversations on the external line.")
    p.add_argument("--dir", default=os.environ.get("DOUGLAS_PAPERS_DIR") or "/var/lib/douglas/papers")
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--format", choices=("md", "jsonl", "csv"), default="md")
    e.add_argument("--since", help="YYYY-MM-DD")
    j = sub.add_parser("journal")
    j.add_argument("action", nargs="?", choices=("list", "delete"), default="list")
    j.add_argument("id", nargs="?")
    r = sub.add_parser("remember", help="hand the kept exchanges to his memory as his own episodes")
    r.add_argument("--since", help="YYYY-MM-DD")
    r.add_argument("--dry-run", action="store_true", help="say what would be handed in, and hand in nothing")
    r.add_argument("--socket", default=os.environ.get("MEMORY_SOCKET") or "/run/douglas-memory/assistant.sock")
    a = p.parse_args(argv)
    papers = Papers(a.dir)
    if a.cmd == "remember":
        since = time.mktime(time.strptime(a.since, "%Y-%m-%d")) if a.since else 0.0
        who: dict[str, int] = {}
        convs: set[str] = set()
        total, shown, got = 0, 0, {"kept": 0, "already": 0, "withheld": 0, "dropped": 0}
        lines = []
        for items, _place in walk(papers, since):
            for i in items:
                total += 1
                who[i["participant"]] = who.get(i["participant"], 0) + 1
                convs.add(i["conversation"])
                if len(lines) < 20:
                    lines.append(f"  {stamp(i['at'])}  {PARTICIPANTS[i['participant']]}  conversation "
                                 f"{i['conversation'] or '(none)'}  {len(i['asked'])}/{len(i['answered'])} characters")
            if a.dry_run or not items:
                continue
            try:
                part = hand_in(items, a.socket)
            except (OSError, ValueError) as e:
                print(f"his memory did not take them: {e}", file=sys.stderr)
                return 1
            for k in got:
                got[k] += part[k]
        print(f"{total} answered exchanges in {len(convs)} conversations ("
              + (", ".join(f"{n} {PARTICIPANTS[k]}" for k, n in sorted(who.items())) or "none") + ")")
        if a.dry_run or not total:
            print("\n".join(lines))
            return 0
        print(f"kept {got['kept']}, already there {got['already']}, withheld as secret-looking "
              f"{got['withheld']}, not exchanges {got['dropped']}")
        return 0
    if a.cmd == "export":
        since = time.mktime(time.strptime(a.since, "%Y-%m-%d")) if a.since else 0.0
        sys.stdout.write(papers.export(a.format, since))
        return 0
    if a.action == "delete":
        ok = papers.delete_journal(a.id or "")
        print("deleted" if ok else "no such entry")
        return 0 if ok else 1
    for entry in papers.journal():
        print(f"{entry['id']}  {stamp(entry['at'])}  {entry['text']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
