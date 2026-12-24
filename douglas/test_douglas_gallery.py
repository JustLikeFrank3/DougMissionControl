#!/usr/bin/env python3
"""douglas-gallery: the store, its two doors, deleting, and the backup.
Standard library only (thumbnails are checked where Pillow is installed).

    python3 douglas/test_douglas_gallery.py
"""
from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
import socket
import struct
import sys
import tempfile
import threading
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = 0


def check(name: str, got, want=True) -> None:
    global FAILS
    if got != want:
        FAILS += 1
        print(f"FAIL {name}: got {got!r}, want {want!r}")
    else:
        print(f"ok   {name}")


def load():
    spec = importlib.util.spec_from_file_location("douglas_gallery", os.path.join(HERE, "douglas-gallery.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def png(w: int, h: int, shade: int = 0) -> bytes:
    """A real PNG, w by h, of one grey: different shades are different pictures."""
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    rows = b"".join(b"\x00" + bytes([shade]) * w for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


g = load()
tmp = tempfile.mkdtemp()
store = g.Store(os.path.join(tmp, "gallery"))
desk = g.Desk(store)
owner = lambda **req: desk.call("owner", req)              # noqa: E731
house = lambda **req: desk.call("assistant", req)          # noqa: E731

# ── handing in, and the record ───────────────────────────────────────────
one = png(64, 48, 1)
full = {"prompt_original": "draw old man doug at his desk", "prompt_effective": "An old laptop named Old Man Doug at a desk",
        "model": "flux1-krea-dev", "steps": 20, "guidance": 0, "size": "1024x1024", "backend": "card",
        "device": "cuda", "decision": "card", "queue_s": 0.4, "load_s": 11.0, "infer_s": 19.5, "total_s": 31.2,
        "conversation": "7de4bcf6847c", "line": "phone"}
got = owner(op="register", picture=b64(one), record=full, at=1000.0, pid="p-aaaaaaaaaaaa", origin="draw")
check("a picture handed in is kept", (got["ok"], got["new"]), (True, True))
aid = got["id"]
check("its id is its content", aid, "g-" + hashlib.sha256(one).hexdigest()[:16])
item = owner(op="get", id=aid)["item"]
check("its size is read from the picture", (item["width"], item["height"], item["bytes"]), (64, 48, len(one)))
check("the record is kept as given", {k: item["meta"][k] for k in full}, dict(full, guidance=0.0))
check("no seed was given, so none is kept", item["meta"]["seed"], None)
check("made at the time it says", item["at"], 1000.0)
check("the owner's door makes the owner's artwork", item["audience"], "owner")
check("a portrait of the fleet is filed as one", item["collections"], ["fleet-portraits"])
check("found by the id the screens knew it by", owner(op="get", id="p-aaaaaaaaaaaa")["item"]["id"], aid)
path = store.path(hashlib.sha256(one).hexdigest(), "png")
check("the original is on disk, read-only", (os.path.isfile(path), oct(os.stat(path).st_mode & 0o777)), (True, "0o400"))

# ── the same picture again ───────────────────────────────────────────────
again = owner(op="register", picture=b64(one), record={"prompt_original": "something else", "seed": 7}, pid="p-bbbbbbbbbbbb")
check("the same picture is the same artwork", (again["id"], again["new"]), (aid, False))
item = owner(op="get", id=aid)["item"]
check("what was known stays", item["meta"]["prompt_original"], full["prompt_original"])
check("what was not known is filled in", item["meta"]["seed"], 7)
check("both ids lead to it", item["pids"], ["p-aaaaaaaaaaaa", "p-bbbbbbbbbbbb"])
check("still one artwork", owner(op="list")["total"], 1)

# ── an unrecorded one says so, by saying nothing ─────────────────────────
bare = png(32, 32, 2)
bid = owner(op="register", picture=b64(bare), record={"source": "recovered", "backend": "the moon", "steps": "many"},
            origin="import")["id"]
meta = owner(op="get", id=bid)["item"]["meta"]
check("nothing is made up for a recovered picture",
      [k for k, v in meta.items() if v is not None], ["source"])
check("and it says it was recovered", meta["source"], "recovered")
check("no date is no date", owner(op="get", id=bid)["item"]["at"], None)

# ── the doors ────────────────────────────────────────────────────────────
theirs = png(40, 30, 3)
hid = house(op="register", picture=b64(theirs), record={"prompt_effective": "a lighthouse at dusk", "backend": "local"},
            audience="owner", origin="import", featured=True)["id"]
it = owner(op="get", id=hid)["item"]
check("the house door makes household artwork whatever it says", (it["audience"], it["origin"], it["featured"]),
      ("household", "draw", False))
check("the house line finds its own", [x["id"] for x in house(op="find", q="lighthouse")["items"]], [hid])
check("and not the owner's", house(op="find", q="desk")["items"], [])
check("nor fetches it", house(op="fetch", id=aid)["ok"], False)
check("the owner's door finds both", sorted(x["id"] for x in owner(op="find", q="")["items"]), sorted([aid, bid, hid]))
fetched = house(op="fetch", id=hid)
check("a fetch is the picture itself", base64.b64decode(fetched["picture"]), theirs)
for op in ("list", "get", "image", "update", "delete", "purge", "collect", "collection_new"):
    check(f"the house door does not do {op}", house(op=op, id=hid)["ok"], False)
check("the house door is told only how many", house(op="stats")["stats"], {"count": 3})
check("a thing that is not a picture is refused", owner(op="register", picture=b64(b"hello"))["ok"], False)
check("nonsense is refused", desk.call("owner", ["list"])["ok"], False)

# ── looking through it ───────────────────────────────────────────────────
owner(op="update", id=bid, title="Barn", caption="A red barn in snow", favorite=True)
owner(op="update", id=hid, title="Lighthouse")
check("search by caption", [x["id"] for x in owner(op="list", q="red barn")["items"]], [bid])
check("search by what was asked", [x["id"] for x in owner(op="list", q="old man")["items"]], [aid])
check("search by collection", [x["id"] for x in owner(op="list", q="fleet")["items"]], [aid])
check("a % is a %", owner(op="list", q="%")["total"], 0)
check("favorites", [x["id"] for x in owner(op="list", favorites=True)["items"]], [bid])
check("by title, the untitled last", [x["id"] for x in owner(op="list", sort="title")["items"]], [bid, hid, aid])
check("oldest first, the undated by when they came", owner(op="list", sort="oldest")["items"][0]["id"], aid)
check("largest first", owner(op="list", sort="largest")["items"][0]["id"], max(
    (aid, len(one)), (bid, len(bare)), (hid, len(theirs)), key=lambda p: p[1])[0])
page = owner(op="list", limit=2, offset=2)
check("a page at a time", (page["total"], len(page["items"])), (3, 1))
check("a page that is not a number is refused", owner(op="list", limit="all")["ok"], False)
check("a long title is cut", len(owner(op="update", id=bid, title="x" * 500)["item"]["title"]), 120)

# ── featured, and collections ────────────────────────────────────────────
owner(op="update", id=aid, featured=True)
owner(op="update", id=hid, featured=True)
check("one featured artwork at a time", (owner(op="list")["featured"]["id"],
      owner(op="get", id=aid)["item"]["featured"]), (hid, False))
col = owner(op="collection_new", name="Sea & Sky")["collection"]
check("a collection is made", (col["id"], col["name"]), ("sea-sky", "Sea & Sky"))
check("not twice", owner(op="collection_new", name="sea & sky")["ok"], False)
owner(op="collect", id=hid, collection="sea-sky")
owner(op="collect", id=hid, collection="sea-sky")
check("an artwork is put in it, once", [(c["id"], c["count"]) for c in owner(op="list")["collections"]],
      [("fleet-portraits", 1), ("sea-sky", 1)])
check("and listed by it", [x["id"] for x in owner(op="list", collection="sea-sky")["items"]], [hid])
owner(op="collect", id=hid, collection="sea-sky", on=False)
check("and taken out", owner(op="list", collection="sea-sky")["total"], 0)
check("a collection that is not there", owner(op="collect", id=hid, collection="nope")["ok"], False)
check("renamed", owner(op="collection_rename", collection="sea-sky", name="Seascapes")["collection"]["name"], "Seascapes")
check("the gallery's own keeps its name", owner(op="collection_rename", collection="fleet-portraits", name="x")["ok"], False)
check("and stays", owner(op="collection_delete", collection="fleet-portraits")["ok"], False)
owner(op="collect", id=hid, collection="sea-sky")
check("a collection is deleted", owner(op="collection_delete", collection="sea-sky")["ok"], True)
check("and its artwork is not", owner(op="get", id=hid)["item"]["collections"], [])

# ── delete, restore, purge ───────────────────────────────────────────────
check("purge needs a delete first", owner(op="purge", id=hid, confirm=True)["ok"], False)
gone = owner(op="delete", id=hid)["item"]
check("deleted is out of the gallery", (gone["deleted"], gone["featured"], owner(op="list")["total"]), (True, False, 2))
check("and in the deleted view", [x["id"] for x in owner(op="list", deleted=True)["items"]], [hid])
check("and out of his reach", (house(op="find", q="lighthouse")["items"], house(op="fetch", id=hid)["ok"]), ([], False))
check("its picture is still kept", owner(op="image", id=hid)["ok"], True)
check("handing it in again does not bring it back", (house(op="register", picture=b64(theirs))["new"],
      owner(op="get", id=hid)["item"]["deleted"]), (False, True))
check("restored", (owner(op="restore", id=hid)["item"]["deleted"], owner(op="list")["total"]), (False, 3))
owner(op="delete", id=hid)
check("a purge needs a yes", owner(op="purge", id=hid)["ok"], False)
hsha = hashlib.sha256(theirs).hexdigest()
check("purged", owner(op="purge", id=hid, confirm=True)["ok"], True)
check("the row is gone", owner(op="get", id=hid)["ok"], False)
check("the picture is gone", os.path.exists(store.path(hsha, "png")), False)
check("its events are gone", store.db.execute("SELECT COUNT(*) FROM events WHERE artwork=?", (hid,)).fetchone()[0], 0)
back = owner(op="register", picture=b64(theirs), record={"prompt_effective": "a lighthouse"})
check("a purged picture is not taken again", (back["ok"], back.get("gone"), back.get("id")), (True, True, None))
check("by either door", house(op="register", picture=b64(theirs)).get("gone"), True)
check("and is still not there", (owner(op="list")["total"], os.path.exists(store.path(hsha, "png"))), (2, False))

# ── pictures and their smaller copies ────────────────────────────────────
img = owner(op="image", id=aid, size="full")
check("the full picture is the picture", (base64.b64decode(img["picture"]), img["kind"], img["name"]),
      (one, "image/png", f"photolab-{aid}.png"))
if g.PILImage is not None:
    big = png(900, 600, 9)
    xid = owner(op="register", picture=b64(big))["id"]
    small = owner(op="image", id=xid, size="thumb")
    check("a smaller copy is made", (owner(op="get", id=xid)["item"]["thumb"], small["kind"]), (True, "image/jpeg"))
    check("no bigger than asked", max(g.picture_size(base64.b64decode(small["picture"]))) <= g.THUMB, True)
    owner(op="delete", id=xid), owner(op="purge", id=xid, confirm=True)
    check("and goes with a purge", os.path.exists(store.path(hashlib.sha256(big).hexdigest(), "png", thumb=True)), False)
else:
    print("SKIP thumbnails: no Pillow here")
    check("without one, the original is given", base64.b64decode(owner(op="image", id=aid, size="thumb")["picture"]), one)
os.chmod(store.path(hashlib.sha256(bare).hexdigest(), "png"), 0o600)
with open(store.path(hashlib.sha256(bare).hexdigest(), "png"), "ab") as f:
    f.write(b"x")
check("a picture that is not what it was is not handed out", owner(op="image", id=bid)["ok"], False)
with open(store.path(hashlib.sha256(bare).hexdigest(), "png"), "wb") as f:
    f.write(bare)

# ── what it says of itself ───────────────────────────────────────────────
s = owner(op="stats")
check("the count", (s["stats"]["count"], s["stats"]["deleted"], s["stats"]["card"], s["stats"]["unrecorded"]), (2, 0, 1, 1))
check("how long the card takes", s["stats"]["card_s"], 31.2)
check("no backup place, and it says so", (s["health"]["backup"]["configured"], bool(s["health"]["backup"]["why"])), (False, True))

# ── a backup, and back ───────────────────────────────────────────────────
dest = os.path.join(tmp, "backup")
os.makedirs(dest)
m = g.backup(store.root, dest)
check("backed up", (m["artworks"], m["copied"]), (2, 2))
check("again copies nothing", g.backup(store.root, dest)["copied"], 0)
owner(op="delete", id=bid), owner(op="purge", id=bid, confirm=True)
m = g.backup(store.root, dest)
check("a purge reaches the backup", (m["artworks"], m["purged_removed"]), (1, 1))
try:
    g.backup(store.root, os.path.join(tmp, "not-mounted"))
    check("a place that is not there is said", False)
except g.Problem:
    check("a place that is not there is said", True)
try:
    g.restore(store.root, dest)
    check("never over a gallery that exists", False)
except g.Problem:
    check("never over a gallery that exists", True)
fresh = os.path.join(tmp, "fresh")
check("restored into an empty one", g.restore(fresh, dest), 1)
check("and whole", g.check(fresh), [])
again = g.Desk(g.Store(fresh))
check("with its record", again.call("owner", {"op": "get", "id": aid})["item"]["meta"]["model"], "flux1-krea-dev")
check("and its tombstones", again.call("owner", {"op": "register", "picture": b64(theirs)}).get("gone"), True)

# ── a write cut short ────────────────────────────────────────────────────
part = os.path.join(fresh, "originals", "ab", "half.png.part")
os.makedirs(os.path.dirname(part), exist_ok=True)
open(part, "wb").close()
g.Store(fresh)
check("a half-written picture is cleared away at the start", os.path.exists(part), False)

# ── what goes into Fleet Portraits ───────────────────────────────────────
shelf = g.Desk(g.Store(os.path.join(tmp, "shelf")))
SHADE = [100]


def filed(said, at=None, given=None, chat="c1", door="owner") -> bool:
    """Hand in a new picture asked for in these words, and say whether it
    went into Fleet Portraits."""
    SHADE[0] += 1
    rec = {"prompt_original": said, "prompt_effective": given, "conversation": chat}
    got = shelf.call(door, {"op": "register", "picture": b64(png(8, 8, SHADE[0])), "record": rec, "at": at})
    return "fleet-portraits" in shelf.call("owner", {"op": "get", "id": got["id"]})["item"]["collections"]


check("a name nobody listed, of the house's pattern", filed("Douglas, draw a formal oil portrait of DougGate, the fiber gateway"))
check("a name that is listed", filed("Draw Mission Control at his console"))
check("one of your fleet, whatever it is called", filed("Draw the Workstation, the engineering specialist of your fleet"))
check("in the style of the fleet portraits", filed("A brass robot at a bench. Match the existing fleet portraits."))
check("a picture of himself", filed("Douglas, paint a self-portrait in oils"))
check("the name he is called by is not a subject", filed("Douglas, draw a lighthouse at dusk"), False)
check("nor at the end of what was said", filed("Can you draw a cat, Douglas?"), False)
check("a fleet of ships is not his fleet", filed("Draw a fleet of sailing ships at dawn"), False)
check("nor is a tree", filed("Draw a Douglas fir in the snow"), False)
check("nor bread", filed("Draw a sourdough loaf beside a doughnut"), False)
check("a name that only begins like bread is still a name", filed("Draw DougHub, the dock on the desk"))
check("his own words say it when the model's do not",
      filed("Draw a robot with a camera lens for an eye, consistent with the Douglas fleet portraits.",
            given="A small robot with a camera lens for an eye, classical oil painting"))
check("and the model's when his own do not", filed("Ok.", given="Old Man Doug at his procurement desk", chat="c9"))

check("a portrait, to begin a sitting", filed("Draw a formal oil portrait of DougOperator, the switch", at=50_000.0, chat="c2"))
check("a bare yes to another go follows it", filed("Yes please", at=50_120.0, chat="c2"))
check("so does the robot described again, unnamed",
      filed("Draw a small friendly robot with eight Ethernet sockets across his chest", at=50_300.0, chat="c2"))
check("something else asked for in the same sitting does not", filed("Draw a Christmas card with a robin", at=50_400.0, chat="c2"), False)
check("and nothing follows that", filed("Yes please", at=50_500.0, chat="c2"), False)
check("a yes that goes on to ask for something else is not bare",
      (filed("Draw DougVoice at his radio", at=60_000.0, chat="c2"), filed("Ok, now draw a harbour at dawn", at=60_100.0, chat="c2")),
      (True, False))
check("a robot long after the portrait is its own picture", filed("Draw a small friendly robot", at=60_000.0 + g.SITTING_S + 200, chat="c2"), False)
check("nor does one in another conversation follow",
      (filed("Draw DougGate at his gate", at=70_000.0, chat="c3"), filed("Yes please", at=70_060.0, chat="c4")), (True, False))
check("nor on the other line",
      (filed("Draw DougGate again", at=80_000.0, chat="c5"), filed("Yes please", at=80_060.0, chat="c5", door="assistant")),
      (True, False))

# ── through a real door ──────────────────────────────────────────────────
run = tempfile.mkdtemp(dir="/tmp")
srv = g.Server(os.path.join(run, "a.sock"), g.Door)
srv.role, srv.desk = "assistant", desk
threading.Thread(target=srv.serve_forever, daemon=True).start()


def asked(msg) -> dict:
    s = socket.socket(socket.AF_UNIX)
    s.connect(os.path.join(run, "a.sock"))
    s.sendall((msg if isinstance(msg, bytes) else json.dumps(msg).encode()) + b"\n")
    with s.makefile("rb") as f:
        return json.loads(f.readline())


check("a line in, a line out", asked({"op": "stats"}), {"stats": {"count": 1}, "ok": True})
check("a broken question is one bad question", asked(b"{nope")["ok"], False)
check("the door is the role", asked({"op": "list"})["ok"], False)
srv.shutdown()

print(f"\n{'FAILED: ' + str(FAILS) if FAILS else 'all passed'}")
sys.exit(1 if FAILS else 0)
