#!/usr/bin/env python3
"""The Douglas Papers: what Douglas and ChatGPT say to each other, kept for
the owner's study of it.

Three things, in one directory on Douglas (DOUGLAS_PAPERS_DIR, beside his
transcript), readable by his own user alone:

  exchanges.jsonl  every message ChatGPT sent him on its line and his reply,
                   word for word, with when, which conversation, and how the
                   turn went (how long, how much the model read, how much it
                   had read already, which of his memories he looked in).
  journal.jsonl    what Douglas wrote about each conversation once it had
                   gone quiet: his own notes, in his own voice. They are put
                   in front of him on ChatGPT's line and nowhere else, and
                   nothing ChatGPT says goes into his memory.

And a command for the owner, run on Douglas:

    sudo -u douglas-voice python3 /opt/douglas/douglas_papers.py export > papers.md
    ... export --format jsonl | csv     (the same, for analysis)
    ... export --since 2026-12-08
    ... journal                        (the entries, with their ids)
    ... journal delete <id>            (an entry he will not see again)
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import secrets
import sys
import threading
import time

ID = re.compile(r"[A-Za-z0-9_-]{6,64}")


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

    def record(self, conversation: str, asked: str, answered: str, ok: bool, metrics: dict) -> None:
        """One exchange on ChatGPT's line, word for word."""
        self._append("exchanges.jsonl", {
            "at": time.time(), "conversation": conversation or "", "chatgpt": asked, "douglas": answered,
            "ok": bool(ok), "metrics": metrics})

    def write_journal(self, conversation: str, through: float, text: str, model: str = "") -> str:
        jid = secrets.token_hex(4)
        self._append("journal.jsonl", {"id": jid, "at": time.time(), "conversation": conversation,
                                       "through": through, "text": text, "model": model})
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

    def journal(self, since: float = 0.0) -> list[dict]:
        rows = self._rows("journal.jsonl")
        gone = {r["deleted"] for r in rows if isinstance(r.get("deleted"), str)}
        return [r for r in rows if isinstance(r.get("id"), str) and r["id"] not in gone
                and isinstance(r.get("text"), str) and float(r.get("at") or 0) >= since]

    def recent_journal(self, most_chars: int = 2400, most: int = 8) -> list[dict]:
        """The newest entries that fit, oldest first."""
        out, used = [], 0
        for e in reversed(self.journal()):
            if len(out) >= most or used + len(e["text"]) > most_chars:
                break
            out.append(e)
            used += len(e["text"])
        return out[::-1]

    def waiting_for_journal(self, quiet_s: float, now: float | None = None) -> list[dict]:
        """Conversations that have gone quiet with exchanges no entry has
        covered yet: each with those exchanges, oldest conversation first."""
        now = now or time.time()
        covered: dict[str, float] = {}
        for e in self._rows("journal.jsonl"):
            if isinstance(e.get("conversation"), str):
                covered[e["conversation"]] = max(covered.get(e["conversation"], 0.0), float(e.get("through") or 0))
        by: dict[str, list[dict]] = {}
        for r in self.exchanges():
            if r.get("ok") and r.get("conversation"):
                by.setdefault(r["conversation"], []).append(r)
        out = []
        for cid, rows in by.items():
            fresh = [r for r in rows if float(r["at"]) > covered.get(cid, 0.0)]
            if fresh and now - float(rows[-1]["at"]) >= quiet_s:
                out.append({"conversation": cid, "exchanges": fresh, "earlier": rows[:len(rows) - len(fresh)]})
        return sorted(out, key=lambda c: c["exchanges"][-1]["at"])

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
            w.writerow(["at", "conversation", "ok", *keys, "chatgpt_chars", "douglas_chars"])
            for r in ex:
                m = r.get("metrics") or {}
                w.writerow([stamp(r["at"]), r.get("conversation"), r.get("ok"), *[m.get(k, "") for k in keys],
                            len(r.get("chatgpt") or ""), len(r.get("douglas") or "")])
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
                out += [f"**ChatGPT** · {clock(r['at'])}", "", quote(r.get("chatgpt")), "",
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


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="The Douglas Papers: his conversations with ChatGPT.")
    p.add_argument("--dir", default=os.environ.get("DOUGLAS_PAPERS_DIR") or "/var/lib/douglas/papers")
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export")
    e.add_argument("--format", choices=("md", "jsonl", "csv"), default="md")
    e.add_argument("--since", help="YYYY-MM-DD")
    j = sub.add_parser("journal")
    j.add_argument("action", nargs="?", choices=("list", "delete"), default="list")
    j.add_argument("id", nargs="?")
    a = p.parse_args(argv)
    papers = Papers(a.dir)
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
