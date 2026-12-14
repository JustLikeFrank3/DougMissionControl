#!/usr/bin/env python3
"""Where a remembered thing is, and where it is not: a read-only trace for
Douglas's continuity across his lines (docs/memory/continuity.md).

    sudo python3 /opt/douglas/continuity-trace.py "Silent Partner"

It looks, read-only, in every place an exchange can be kept on Douglas and
says in which of them the words are, and in which they are not:

  - the Douglas Papers (exchanges.jsonl, journal.jsonl): his own record of
    the external line, with who was on it;
  - the house transcript (transcript.jsonl) and saved chats (VOICE_CHATS_DIR);
  - his memory's database, as it is (memory.db, opened read-only): active,
    deleted and superseded records, external-line episodes among them, and
    how each is shared (audience, sensitivity);
  - the full-text index his recall and memory_search read.

Nothing is changed and nothing is sent anywhere. It prints excerpts to the
terminal it was run in, for the owner. Paths are the services' defaults,
or as given: --papers, --transcript, --chats, --db.
"""
import argparse
import json
import os
import sqlite3
import sys

DEFAULTS = {
    "papers": "/var/lib/douglas/papers",
    "transcript": "/var/lib/douglas/transcript.jsonl",
    "chats": "",
    "db": "/var/lib/douglas-memory/memory.db",
}


def excerpt(text, phrase, room=110):
    text = " ".join(str(text or "").split())
    at = text.lower().find(phrase.lower())
    if at < 0:
        return text[:room]
    start = max(0, at - room // 2)
    return ("…" if start else "") + text[start:start + room] + ("…" if start + room < len(text) else "")


def jsonl(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for n, line in enumerate(f, 1):
                try:
                    yield n, json.loads(line)
                except ValueError:
                    continue
    except FileNotFoundError:
        return


def papers(dirname, phrase):
    found = []
    for n, row in jsonl(os.path.join(dirname, "exchanges.jsonl")):
        asked, answered = str(row.get("chatgpt") or ""), str(row.get("douglas") or "")
        if phrase.lower() in (asked + "\n" + answered).lower():
            who = row.get("participant") or "chatgpt (no participant field: from before it was kept)"
            found.append(f"  exchanges.jsonl line {n}: conversation {row.get('conversation')}, {who}, "
                         f"at {row.get('at')}, ok={row.get('ok')}\n"
                         f"    asked:    {excerpt(asked, phrase)}\n    answered: {excerpt(answered, phrase)}")
    for n, row in jsonl(os.path.join(dirname, "journal.jsonl")):
        if phrase.lower() in json.dumps(row).lower():
            found.append(f"  journal.jsonl line {n}: entry {row.get('id')}: {excerpt(row.get('text'), phrase)}")
    return found


def transcript(path, phrase):
    found = []
    for n, row in jsonl(path):
        if phrase.lower() in str(row.get("text") or "").lower():
            found.append(f"  transcript line {n}: via {row.get('via')}, {row.get('who')}, at {row.get('ts') or row.get('at')}: "
                         f"{excerpt(row.get('text'), phrase)}")
    return found


def chats(dirname, phrase):
    found = []
    if not dirname or not os.path.isdir(dirname):
        return found
    for name in sorted(os.listdir(dirname)):
        path = os.path.join(dirname, name)
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        if phrase.lower() in text.lower():
            found.append(f"  {name}: {excerpt(text, phrase)}")
    return found


def memory(path, phrase):
    found, indexed = [], []
    if not os.path.exists(path):
        return [f"  (no database at {path})"], indexed
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    like = f"%{phrase}%"
    cols = {r[1] for r in db.execute("PRAGMA table_info(memories)")}
    extra = [c for c in ("evidence", "narrative", "provenance") if c in cols]
    where = " OR ".join(f"{c} LIKE ?" for c in ("text", "subject", *extra))
    for r in db.execute(f"SELECT * FROM memories WHERE {where} ORDER BY id", (like,) * (2 + len(extra))):
        r = dict(r)
        found.append(f"  #{r['id']} {r['kind']} status={r['status']} via={r.get('via')} "
                     f"predicate={r.get('predicate')} audience={r.get('audience')} sensitivity={r.get('sensitivity')} "
                     f"subject_entity={r.get('subject_entity')} source_entity={r.get('source_entity')}\n"
                     f"    {excerpt(r['text'], phrase)}")
    words = [w for w in phrase.replace('"', " ").split() if w]
    if words:
        try:
            q = " ".join('"' + w + '"' for w in words)
            indexed = [row[0] for row in db.execute(
                "SELECT rowid FROM memories_fts WHERE memories_fts MATCH ? ORDER BY rowid", (q,))]
        except sqlite3.Error as e:
            indexed = [f"(index not readable: {e})"]
    counts = dict(db.execute("SELECT COALESCE(predicate,''), COUNT(*) FROM memories "
                             "WHERE predicate='external_exchange' GROUP BY predicate").fetchall())
    found.append(f"  external-line episodes kept so far: {counts.get('external_exchange', 0)}")
    db.close()
    return found, indexed


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("phrase", help="words to look for, as said (case is ignored)")
    for name, default in DEFAULTS.items():
        ap.add_argument("--" + name, default=os.environ.get({"papers": "DOUGLAS_PAPERS_DIR",
                                                               "transcript": "TRANSCRIPT_FILE",
                                                               "chats": "VOICE_CHATS_DIR",
                                                               "db": "MEMORY_DB"}[name]) or default)
    a = ap.parse_args(argv)
    sections = [
        ("The Douglas Papers (" + a.papers + ")", papers(a.papers, a.phrase)),
        ("House transcript (" + a.transcript + ")", transcript(a.transcript, a.phrase)),
        ("Saved chats (" + (a.chats or "not set") + ")", chats(a.chats, a.phrase)),
    ]
    found, indexed = memory(a.db, a.phrase)
    sections.append(("His memory (" + a.db + ", read-only)", found))
    sections.append(("Full-text index (what recall and memory_search read)",
                     [f"  records matching all the words: {indexed or 'none'}"]))
    for title, rows in sections:
        print(title)
        print("\n".join(rows) if rows else "  nothing")
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
