#!/usr/bin/env python3
"""douglas-gallery: an older database is brought up to date and loses
nothing by it; a newer one is refused, not opened.

    python3 douglas/test_gallery_migration.py
"""
from __future__ import annotations

import hashlib
import importlib.util
import os
import sqlite3
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = 0


def check(name: str, got, want=True) -> None:
    global FAILS
    if got != want:
        FAILS += 1
        print(f"FAIL {name}: got {got!r}, want {want!r}")
    else:
        print(f"ok   {name}")


spec = importlib.util.spec_from_file_location("gallery_migrating", os.path.join(HERE, "douglas-gallery.py"))
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8 + (40).to_bytes(4, "big") + (30).to_bytes(4, "big") + b"an old picture"
SHA = hashlib.sha256(PNG).hexdigest()

root = os.path.join(tempfile.mkdtemp(), "gallery")
os.makedirs(os.path.join(root, "originals", SHA[:2]))
with open(os.path.join(root, "originals", SHA[:2], SHA + ".png"), "wb") as f:
    f.write(PNG)
db = sqlite3.connect(os.path.join(root, "gallery.db"))
db.executescript("BEGIN;" + g.STEPS[0] + "PRAGMA user_version=1;COMMIT;")
db.execute("INSERT INTO artworks (id, sha256, kind, ext, bytes, width, height, made, registered, audience, origin, "
           "prompt_original, backend, total_s, source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
           ("g-" + SHA[:16], SHA, "image/png", "png", len(PNG), 40, 30, 500.0, 600.0, "owner", "draw",
            "a portrait of the silent partner", "card", 31.0, "recorded"))
db.execute("INSERT INTO aliases VALUES ('p-0123456789ab', ?, 600.0)", ("g-" + SHA[:16],))
db.execute("INSERT INTO gone VALUES (?, 700.0)", ("f" * 64,))
db.commit()
before = [tuple(r) for r in db.execute("SELECT * FROM artworks")]
db.close()

check("there are three versions to speak of", len(g.STEPS), 3)
store = g.Store(root)
check("a version-1 gallery is brought to the current one", store.version, len(g.STEPS))
row = store.db.execute("SELECT * FROM artworks").fetchone()
check("every column it had is as it was", tuple(row)[:len(before[0])], before[0])
check("what is new starts empty", (row["favorite"], row["featured"], row["title"], row["caption"]), (0, 0, "", ""))
check("and a picture from before vector artwork is a picture and nothing else",
      (row["vector"], row["vector_bytes"], row["canvas"]), (None, None, None))
desk = g.Desk(store)
item = desk.call("owner", {"op": "get", "id": "p-0123456789ab"})["item"]
check("the artwork is there by its old id", (item["id"], item["meta"]["prompt_original"], item["meta"]["total_s"]),
      ("g-" + SHA[:16], "a portrait of the silent partner", 31.0))
check("and its picture", desk.call("owner", {"op": "image", "id": item["id"]})["ok"], True)
check("which says it has no source to give", (item["vector"], desk.call("owner", {"op": "image", "id": item["id"], "size": "svg"})["ok"]),
      (False, False))
check("what was purged is still purged", store.db.execute("SELECT COUNT(*) FROM gone").fetchone()[0], 1)
check("Fleet Portraits is made", [c["id"] for c in store.collections()], ["fleet-portraits"])
check("the database is sound", [r[0] for r in store.db.execute("PRAGMA integrity_check")], ["ok"])
check("and its links hold", store.db.execute("PRAGMA foreign_key_check").fetchall(), [])
store.db.close()
check("opened again, nothing more is done", g.Store(root).version, len(g.STEPS))

db = sqlite3.connect(os.path.join(root, "gallery.db"))
db.execute(f"PRAGMA user_version={len(g.STEPS) + 1}")
db.commit()
db.close()
try:
    g.Store(root)
    check("a gallery from a newer program is refused", False)
except SystemExit as e:
    check("a gallery from a newer program is refused", "newer" in str(e), True)
db = sqlite3.connect(os.path.join(root, "gallery.db"))
check("and left as it was", db.execute("SELECT COUNT(*) FROM artworks").fetchone()[0], 1)

# A step that fails leaves the version where it was: nothing half-done.
root2 = os.path.join(tempfile.mkdtemp(), "gallery")
try:
    g.Store(root2, steps=[g.STEPS[0], "CREATE TABLE x (a); CREATE TABLE artworks (b);"])
    check("a step that fails stops it", False)
except sqlite3.Error:
    check("a step that fails stops it", True)
db = sqlite3.connect(os.path.join(root2, "gallery.db"))
check("at the last version that held", db.execute("PRAGMA user_version").fetchone()[0], 1)
check("with none of the failed step", db.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='x'").fetchone()[0], 0)

print(f"\n{'FAILED: ' + str(FAILS) if FAILS else 'all passed'}")
sys.exit(1 if FAILS else 0)
