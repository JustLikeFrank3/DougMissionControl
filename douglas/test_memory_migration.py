#!/usr/bin/env python3
"""A database built by main's memory service (schema 3), carried to the current schema and back.

    python3 douglas/test_memory_migration.py

Schema 3 is main's own: the first three steps of Store.migrate are the whole of it, so
that is how a stand-in is built here, with plain SQL and no service running. Every
name and sentence is synthetic.
"""
import ast
import hashlib
import importlib.util
import inspect
import sqlite3
import sys
import tempfile
import textwrap
import time
from pathlib import Path

FAILS = 0


def check(name, got, want):
    global FAILS
    ok = got == want
    FAILS += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: got {got!r}" + ("" if ok else f", want {want!r}"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mem = load("memory", "douglas-memory.py")
gate = load("gate", "check_memory_migration.py")
mem.log = lambda message: None
fn = ast.parse(textwrap.dedent(inspect.getsource(mem.Store.migrate))).body[0]
STEPS = next(ast.literal_eval(x.value) for x in fn.body if isinstance(x, ast.Assign))
DAY = 86400


def old_database(path, version=3):
    """What main's service leaves behind: a standing fact, a stale fleet reading
    on the same subject, and an earlier word on a colour."""
    now = time.time()
    db = sqlite3.connect(path)
    db.executescript("".join(STEPS[:3]) + "PRAGMA user_version=3;")
    for kind, subject, text, source, age in (
            ("fact", "favorite color", "My favorite color is red.", "owner", 2),
            ("fact", "garage door", "The garage door opener is the standing fixture.", "owner", 365),
            ("fleet", "garage door", "The garage door opener reading is normal.", "observed", 120),
            ("fact", "tea", "Tea is taken without milk.", "said", 30)):
        db.execute("INSERT INTO memories(kind,subject,subject_key,text,source,confidence,created,updated) "
                   "VALUES(?,?,?,?,?,1,?,?)", (kind, subject, mem.key_of(subject), text, source,
                                                now - age * DAY, now - age * DAY))
    db.execute("INSERT INTO memories_fts(rowid,subject,text) SELECT id,subject,text FROM memories")
    db.commit()
    if version > 3:
        db.executescript("".join(STEPS[3:version]) + f"PRAGMA user_version={version};")
    db.close()


def ids(store, subject):
    return {r["text"].split()[-1].strip("."): (r["status"], r["id"]) for r in store.db.execute(
        "SELECT * FROM memories WHERE subject=?", (subject,))}


def rehearsed(path):
    try:
        return gate.rehearse(Path(path))
    except AssertionError as e:
        return f"AssertionError: {e}"


def fingerprint(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


with tempfile.TemporaryDirectory() as root:
    path = str(Path(root) / "main.db")
    old_database(path)
    store = mem.Store(path)
    desk = mem.Desk(store)
    owner = lambda **req: desk.call("owner", req)
    assistant = lambda **req: desk.call("assistant", req)
    rows = store.db.execute("SELECT * FROM memories ORDER BY id").fetchall()

    print("what the migration does to what was there")
    check("schema version", store.db.execute("PRAGMA user_version").fetchone()[0], 7)
    check("every old row is marked for review", {r["verified"] for r in rows}, {"legacy-review"})
    check("every old row stays the owner's alone", {r["audience"] for r in rows}, {"owner"})
    check("no old row is given a durability floor or a prune exemption", {r["durable"] for r in rows}, {0})

    print("recall keeps the order main gave it")
    order = [r["kind"] for r in store.recall("garage door opener")]
    check("a standing fact outranks a 120-day-old fleet reading", order, ["fact", "fleet"])

    print("a newer owner statement replaces an old fact, as it did before the migration")
    check("blue replaces red", owner(op="add", kind="fact", subject="favorite color",
                                     text="My favorite color is blue.")["what"], "replaced")
    check("green replaces blue", owner(op="add", kind="fact", subject="favorite color",
                                       text="My favorite color is green.")["what"], "replaced")
    got = ids(store, "favorite color")
    check("only green is active", {k: v[0] for k, v in got.items()},
          {"red": "superseded", "blue": "superseded", "green": "active"})
    check("red points at what replaced it", store.get(got["red"][1])["superseded_by"], got["blue"][1])

    print("a stranger's capture still cannot replace what is awaiting review")
    capture = assistant(op="remember", kind="fact", subject="tea", text="Tea is taken with lemon.", source="said")
    check("the capture is kept beside it", capture["what"], "kept")
    got = ids(store, "tea")
    check("the old note is untouched", {k: v[0] for k, v in got.items()}, {"milk": "active", "lemon": "active"})
    check("the old note is still marked for review",
          store.db.execute("SELECT verified FROM memories WHERE text LIKE '%without milk%'").fetchone()[0],
          "legacy-review")
    store.rd.close()
    store.db.close()

    print("the cutover gate on a database built by main")
    path = str(Path(root) / "gate3.db")
    old_database(path)
    before = fingerprint(path)
    check("passes on schema 3 and goes forward to 7 and back to 5", rehearsed(path), True)
    check("leaves the input as it was", fingerprint(path) == before, True)
    path5 = str(Path(root) / "gate5.db")
    old_database(path5, version=5)
    check("still passes on schema 5, which comes back unchanged", rehearsed(path5), True)
    path7 = str(Path(root) / "gate7.db")
    old_database(path7, version=7)
    check("refuses a backup that is already at 7", rehearsed(path7).startswith("AssertionError"), True)

print(f"\n{'FAILED' if FAILS else 'all passed'}")
sys.exit(1 if FAILS else 0)
