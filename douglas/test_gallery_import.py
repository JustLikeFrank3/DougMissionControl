#!/usr/bin/env python3
"""The import: what exists is found and handed in, with what can still be
established about it and nothing else; run twice it changes nothing; what
the owner purged stays gone; and where the pictures were is not touched.

    python3 douglas/test_gallery_import.py
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import sqlite3
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = 0


def check(name: str, got, want=True) -> None:
    global FAILS
    if got != want:
        FAILS += 1
        print(f"FAIL {name}: got {got!r}, want {want!r}")
    else:
        print(f"ok   {name}")


def load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


g = load("gallery_for_import", "douglas-gallery.py")
imp = load("gallery_import", "douglas_gallery_import.py")
tmp = tempfile.mkdtemp(dir="/tmp")
store = g.Store(os.path.join(tmp, "gallery"))
desk = g.Desk(store)
sock = os.path.join(tmp, "owner.sock")
srv = g.Server(sock, g.Door)
srv.role, srv.desk = "owner", desk
threading.Thread(target=srv.serve_forever, daemon=True).start()
owner = lambda **req: desk.call("owner", req)              # noqa: E731


def jpeg(n: int) -> bytes:
    return b"\xff\xd8\xff\xe0" + b"\x00\x10JFIF\x00" + bytes([n]) * 64


house, mine, chats = (os.path.join(tmp, d) for d in ("house", "owner", "chats"))
for d in (house, mine, chats, os.path.join(mine, ".gallery-pending")):
    os.makedirs(d)


def put(folder: str, pid: str, data: bytes, at: float) -> None:
    path = os.path.join(folder, pid + ".jpg")
    with open(path, "wb") as f:
        f.write(data)
    os.utime(path, (at, at))


put(house, "p-aaaaaaaaaaa1", jpeg(1), 1000.0)      # a draw on the house line, in the transcript and the ledger
put(house, "p-aaaaaaaaaaa2", jpeg(2), 1100.0)      # an edit that came by itself
put(house, "p-aaaaaaaaaaa3", jpeg(3), 5000.0)      # nothing known of it at all
put(mine, "p-bbbbbbbbbbb1", jpeg(4), 2004.0)       # the owner's, on a kept exchange, made on the card
put(mine, "p-bbbbbbbbbbb2", jpeg(4), 2100.0)       # the same picture under another id
put(mine, "p-bbbbbbbbbbb3", jpeg(5), 3000.0)       # one the gallery did not take when it was made
with open(os.path.join(house, "notes.txt"), "w") as f:
    f.write("not a picture")
with open(os.path.join(mine, ".gallery-pending", "p-bbbbbbbbbbb3.json"), "w") as f:
    json.dump({"pid": "p-bbbbbbbbbbb3", "origin": "draw", "at": 2999.0,
               "record": {"prompt_effective": "Douglas painting in his studio", "backend": "local",
                          "model": "flux1-schnell-q8_0.gguf", "total_s": 44.0}}, f)
with open(os.path.join(chats, "7de4bcf6847c.json"), "w") as f:
    json.dump({"id": "7de4bcf6847c", "via": "phone", "dialogue": [
        {"question": "hello", "answer": "hello"},
        {"question": "Draw the Silent Partner in the archive", "answer": "Done.", "at": 2005.0,
         "image": "p-bbbbbbbbbbb1"}]}, f)
with open(os.path.join(chats, "broken.json"), "w") as f:
    f.write("{not json")
transcript = os.path.join(tmp, "transcript.jsonl")
with open(transcript, "w") as f:
    for rec in ({"ts": 990, "who": "user", "text": "draw a lighthouse at dusk", "via": "deck", "chat": "h1"},
                {"ts": 1000, "who": "douglas", "text": "A lighthouse.", "via": "deck", "chat": "h1", "image": "p-aaaaaaaaaaa1"},
                {"ts": 1050, "who": "user", "text": "what is the weather", "via": "deck", "chat": "h1"},
                {"ts": 1100, "who": "douglas", "text": "Here is the edited picture.", "via": "deck", "chat": "h1",
                 "image": "p-aaaaaaaaaaa2"}):
        f.write(json.dumps(rec) + "\n")
    f.write("half a li")
ledger = os.path.join(tmp, "compute.db")
db = sqlite3.connect(ledger)
db.execute("CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, what TEXT, job TEXT, detail TEXT)")
db.executemany("INSERT INTO events (at, what, job, detail) VALUES (?,?,?,?)", [
    (970.0, "submitted", "picture-1111", "draw, interactive, 90 bytes"), (998.5, "done", "picture-1111", "gpu, 80 bytes"),
    (998.6, "forgotten", "picture-1111", ""),
    (1070.0, "submitted", "picture-2222", "edit, interactive, 900 bytes"), (1099.0, "done", "picture-2222", "gpu, 80 bytes"),
    (1970.0, "submitted", "picture-3333", "draw, interactive, 90 bytes"), (2001.0, "done", "picture-3333", "gpu, 80 bytes"),
    (4000.0, "submitted", "picture-4444", "draw, interactive, 90 bytes"),          # never finished
    (2500.0, "done", "transcribe-9", "gpu")])
db.commit()
db.close()
ARGS = ["x", "--house", house, "--owner", mine, "--chats", chats, "--transcript", transcript, "--ledger", ledger,
        "--socket", sock]


def snapshot() -> dict:
    out = {}
    for where, _d, names in os.walk(tmp):
        if os.path.join(tmp, "gallery") in where:
            continue
        for n in names:
            p = os.path.join(where, n)
            if not n.endswith((".sock", "-wal", "-shm")):
                out[p] = (hashlib.sha256(open(p, "rb").read()).hexdigest(), os.path.getmtime(p))
    return out


def run(*more) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = imp.main(ARGS + list(more))
    return code, out.getvalue()


was = snapshot()
code, said = run("--dry-run")
check("a dry run hands nothing in", (code, owner(op="list")["total"], "dry run" in said), (0, 0, True))
code, said = run("--feature", "p-bbbbbbbbbbb3")
check("the import runs", code, 0)
check("it says what it found", "found 6 pictures" in said and "5 new, 1 already" in said, True)
check("the same picture twice is one artwork", owner(op="list")["total"], 5)
check("nothing where the pictures were is changed", snapshot(), was)

get = lambda pid: owner(op="get", id=pid)["item"]          # noqa: E731
a1 = get("p-aaaaaaaaaaa1")
check("the house line's is the household's", a1["audience"], "household")
check("what was asked, from the transcript", (a1["meta"]["prompt_original"], a1["meta"]["conversation"], a1["meta"]["line"]),
      ("draw a lighthouse at dusk", "h1", "deck"))
check("the card and the time, from the ledger", (a1["meta"]["backend"], a1["meta"]["total_s"], a1["origin"]),
      ("card", 28.5, "draw"))
check("when it was made is when it was written", a1["at"], 1000.0)
check("and it says it was recovered", a1["meta"]["source"], "recovered")
check("what nobody wrote down is not there",
      [a1["meta"][k] for k in ("prompt_effective", "model", "seed", "steps", "queue_s", "load_s", "infer_s")], [None] * 7)
a2 = get("p-aaaaaaaaaaa2")
check("an edit that came by itself is not given the line before it",
      (a2["meta"]["prompt_original"], a2["meta"]["line"], a2["origin"]), (None, "deck", "edit"))
a3 = get("p-aaaaaaaaaaa3")
check("one nothing is known of has only itself", ([k for k, x in a3["meta"].items() if x is not None], a3["origin"]),
      (["source"], "import"))
b1 = get("p-bbbbbbbbbbb1")
check("the owner's is the owner's, with its exchange",
      (b1["audience"], b1["meta"]["prompt_original"], b1["meta"]["conversation"], b1["meta"]["line"]),
      ("owner", "Draw the Silent Partner in the archive", "7de4bcf6847c", "phone"))
check("both its ids lead to it", b1["pids"], ["p-bbbbbbbbbbb1", "p-bbbbbbbbbbb2"])
check("a portrait of the fleet is filed as one", b1["collections"], ["fleet-portraits"])
b3 = get("p-bbbbbbbbbbb3")
check("one that was waiting comes with its own record",
      (b3["meta"]["source"], b3["meta"]["backend"], b3["meta"]["model"], b3["meta"]["total_s"], b3["at"]),
      ("recorded", "local", "flux1-schnell-q8_0.gguf", 44.0, 2999.0))
check("the one asked for is featured", (owner(op="list")["featured"] or {}).get("id"), b3["id"])

# ── again ────────────────────────────────────────────────────────────────
owner(op="update", id=a1["id"], title="Lighthouse", favorite=True)
before = json.dumps(owner(op="list", limit=200)["items"], sort_keys=True)
code, said = run()
check("run again, nothing is new", "0 new, 6 already" in said, True)
check("and nothing is changed, the owner's own changes least of all",
      json.dumps(owner(op="list", limit=200)["items"], sort_keys=True), before)
check("the featured one is still featured", owner(op="list")["featured"]["id"], b3["id"])

# ── what the owner purged ────────────────────────────────────────────────
owner(op="delete", id=a3["id"]), owner(op="purge", id=a3["id"], confirm=True)
owner(op="delete", id=a2["id"])
code, said = run()
check("a purged picture is left out, and said to be", ("1 purged and left out" in said, owner(op="get", id=a3["id"])["ok"]),
      (True, False))
check("a deleted one stays deleted", get("p-aaaaaaaaaaa2")["deleted"], True)
check("and the pictures are all still where they were", snapshot(), was)

# ── another go at a portrait, whichever file comes first ─────────────────
none, again, talk = (os.path.join(tmp, d) for d in ("none", "again", "talk"))
for d in (none, again, talk):
    os.makedirs(d)
put(again, "p-ccccccccccc1", jpeg(7), 7100.0)      # the second go: first by its name, second by its time
put(again, "p-ccccccccccc2", jpeg(8), 7000.0)      # the portrait it was another go at
with open(os.path.join(talk, "0123456789ab.json"), "w") as f:
    json.dump({"id": "0123456789ab", "via": "phone", "dialogue": [
        {"question": "Draw a formal oil portrait of DougGate at his gate", "answer": "Done.", "at": 7001.0,
         "image": "p-ccccccccccc2"},
        {"question": "Yes please", "answer": "Again.", "at": 7101.0, "image": "p-ccccccccccc1"}]}, f)
out = io.StringIO()
with contextlib.redirect_stdout(out):
    code = imp.main(["x", "--house", none, "--owner", again, "--chats", talk, "--transcript", os.path.join(tmp, "no.jsonl"),
                     "--ledger", ledger, "--socket", sock])
check("the second go is filed with its portrait, though its file is listed first",
      (code, get("p-ccccccccccc2")["collections"], get("p-ccccccccccc1")["collections"]),
      (0, ["fleet-portraits"], ["fleet-portraits"]))

# ── a gallery that is not there ──────────────────────────────────────────
srv.shutdown()
os.unlink(sock)
code, said = run()
check("with no gallery it says so and fails", (code, "NOT TAKEN" in said), (1, True))
check("a feature that is not a picture id is refused", (lambda: imp.PICTURE_ID.fullmatch("../etc/passwd"))(), None)

print(f"\n{'FAILED: ' + str(FAILS) if FAILS else 'all passed'}")
sys.exit(1 if FAILS else 0)
