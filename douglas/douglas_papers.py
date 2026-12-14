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

    def episodes(self, since: float = 0.0) -> list[dict]:
        """The exchanges that were answered, as douglas-memory's "episodes"
        takes them: the line, who was on the other side, the conversation,
        when, and both sides word for word. Nothing here is changed."""
        out = []
        for r in self.exchanges():
            try:
                at = float(r.get("at") or 0)
            except (TypeError, ValueError):
                continue
            if at <= since or not r.get("ok"):
                continue
            asked, answered = r.get("chatgpt"), r.get("douglas")
            if not (isinstance(asked, str) and isinstance(answered, str) and asked.strip() and answered.strip()):
                continue
            out.append({"line": LINE, "participant": participant(r),
                        "conversation": r.get("conversation") if isinstance(r.get("conversation"), str) else "",
                        "at": at, "asked": asked, "answered": answered,
                        "model": r.get("model") if isinstance(r.get("model"), str) else ""})
        return out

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


def hand_in(items: list[dict], sock_path: str, chunk: int = 50) -> dict:
    """Exchanges handed to douglas-memory's own door for him, a few at a
    time. What came of them, added up."""
    total = {"kept": 0, "already": 0, "withheld": 0, "dropped": 0}
    for n in range(0, len(items), chunk):
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(60)
            s.connect(sock_path)
            s.sendall(json.dumps({"op": "episodes", "items": items[n:n + chunk]}).encode() + b"\n")
            with s.makefile("rb") as f:
                got = json.loads(f.readline(1_000_000) or b"null")
        if not isinstance(got, dict) or not got.get("ok"):
            raise OSError((got or {}).get("text") if isinstance(got, dict) else "no answer")
        for k in total:
            total[k] += int(got.get(k) or 0)
    return total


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
        items = papers.episodes(since)
        who: dict[str, int] = {}
        for i in items:
            who[i["participant"]] = who.get(i["participant"], 0) + 1
        convs = len({i["conversation"] for i in items})
        print(f"{len(items)} answered exchanges in {convs} conversations ("
              + (", ".join(f"{n} {PARTICIPANTS[k]}" for k, n in sorted(who.items())) or "none") + ")")
        if a.dry_run or not items:
            for i in items[:20]:
                print(f"  {stamp(i['at'])}  {PARTICIPANTS[i['participant']]}  conversation "
                      f"{i['conversation'] or '(none)'}  {len(i['asked'])}/{len(i['answered'])} characters")
            return 0
        try:
            got = hand_in(items, a.socket)
        except (OSError, ValueError) as e:
            print(f"his memory did not take them: {e}", file=sys.stderr)
            return 1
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
