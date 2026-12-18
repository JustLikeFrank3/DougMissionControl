#!/usr/bin/env python3
"""A picture he makes goes to the gallery with the record of how it was
made, from either engine, and the gallery is never in the way of a picture.

    python3 douglas/test_gallery_pictures.py
"""
from __future__ import annotations

import base64
import importlib.util
import io
import json
import os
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


def load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def png(shade: int) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    rows = b"".join(b"\x00" + bytes([shade]) * 16 for _ in range(16))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 16, 16, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


g = load("gallery_under_test", "douglas-gallery.py")
v = load("voice_under_test", "douglas-voice.py")
tmp = tempfile.mkdtemp(dir="/tmp")
store = g.Store(os.path.join(tmp, "gallery"))
desk = g.Desk(store)
owner = lambda **req: desk.call("owner", req)              # noqa: E731
servers = {}


def door(role: str):
    path = os.path.join(tmp, role + ".sock")
    srv = g.Server(path, g.Door)
    srv.role, srv.desk = role, desk
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    servers[role] = srv
    return path


HOUSE, OWNER = door("assistant"), door("owner")
v.PICTURES_DIR = os.path.join(tmp, "pictures")
v.IMAGE_URL, v.IMAGE_EDIT = "http://127.0.0.1:9", "flux1-kontext diffusion_models/kontext.gguf"
v.IMAGE_DRAW = "flux1-schnell diffusion_models/flux1-schnell-q8_0.gguf"
v.GALLERY_SOCKET = OWNER
v.log = lambda msg: LOGGED.append(msg)
LOGGED: list = []

# ── the engines, stood in for ────────────────────────────────────────────
CARD = {"offered": True, "takes": True, "ends": "done", "picture": png(1), "ops": []}


def card_asked(msg, body=b"", timeout=10.0):
    CARD["ops"].append(msg["op"])
    if msg["op"] == "capabilities":
        return {"ok": True, "kinds": {"draw": {"card": CARD["offered"]}, "edit": {"card": CARD["offered"]}}}
    if msg["op"] == "submit":
        return {"ok": True} if CARD["takes"] else {"ok": False, "why": "the card is its owner's"}
    if msg["op"] == "wait":
        if CARD["ends"] != "done":
            return {"ok": True, "job": {"state": "failed", "why": "a game began"}}
        return {"ok": True, "job": {"state": "done", "model": "flux1-krea-dev-Q8_0.gguf", "device": "cuda",
                                    "submitted": 100.0, "started": 100.5, "finished": 131.0,
                                    "detail": {"load_s": 11.0, "infer_s": 19.5, "steps": 20, "took_s": 30.5}}}
    if msg["op"] == "result":
        return {"ok": True, "segments": [{"picture": base64.b64encode(CARD["picture"]).decode()}]}
    return {"ok": True}


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


HERE_MADE = {"picture": png(2), "asked": []}


def urlopen(req, timeout=0):
    HERE_MADE["asked"].append(req.full_url)
    return Answer(json.dumps({"data": [{"b64_json": base64.b64encode(HERE_MADE["picture"]).decode()}]}).encode())


v.card_asked = card_asked
v.urllib.request.urlopen = urlopen
v.IMAGE_CARD = "/run/somewhere/consumer.sock"


def turn(**more):
    v.TURN.ctx = {"via": "phone", "spoken": False, "picture": "", "said": ["earlier", "Draw me old man doug at his desk"],
                  "chat": "7de4bcf6847c", "sent": False, **more}
    return v.TURN.ctx


def meta(pid: str) -> dict:
    got = owner(op="get", id=pid)
    return got["item"]["meta"] if got.get("ok") else {}


# ── on the card ──────────────────────────────────────────────────────────
ctx = turn()
said = v.tool_draw("An old laptop at a procurement desk, oil painting", "wide")
check("he drew", said.startswith("Done"), True)
pid = ctx["picture"]
check("the picture is in its folder as ever", bool(v.picture_path(pid)), True)
m = meta(pid)
check("the gallery has it, with what was asked and what was drawn",
      (m.get("prompt_original"), m.get("prompt_effective")),
      ("Draw me old man doug at his desk", "An old laptop at a procurement desk, oil painting"))
check("which engine, and why", (m.get("backend"), m.get("decision"), m.get("fallback")), ("card", "card", None))
check("the model and the card are the worker's own words", (m.get("model"), m.get("device")),
      ("flux1-krea-dev-Q8_0.gguf", "cuda"))
check("the times, apart", (m.get("queue_s"), m.get("load_s"), m.get("infer_s"), m.get("steps")), (0.5, 11.0, 19.5, 20))
check("all of it was timed here", isinstance(m.get("total_s"), float), True)
check("the size asked for", m.get("size"), "1216x832")
check("the conversation and the line", (m.get("conversation"), m.get("line")), ("7de4bcf6847c", "phone"))
check("no seed: none was used", m.get("seed"), None)
check("the card's job is still taken out of its ledger", CARD["ops"][-1], "forget")
check("no word of it is in the journal", [x for x in LOGGED if "laptop" in x or "old man" in x], [])

# ── the card does not make it: made here ─────────────────────────────────
CARD["ends"], HERE_MADE["picture"] = "failed", png(3)
ctx = turn()
v.tool_draw("a red barn in snow")
m = meta(ctx["picture"])
check("made here when the card gives it back", (m.get("backend"), m.get("decision"), m.get("fallback")),
      ("local", "card did not make it", "a game began"))
check("the local model", m.get("model"), "flux1-schnell-q8_0.gguf")
check("and its times", all(isinstance(m.get(k), float) for k in ("load_s", "infer_s", "total_s")), True)
check("nothing is said of a queue there was none of", m.get("queue_s"), None)

CARD["takes"], HERE_MADE["picture"] = False, png(4)
ctx = turn()
v.tool_draw("a sailboat")
check("the card not given it", (meta(ctx["picture"]).get("decision"), meta(ctx["picture"]).get("fallback")),
      ("card did not make it", "the card is its owner's"))
CARD["offered"], HERE_MADE["picture"] = False, png(5)
ctx = turn()
v.tool_draw("a lighthouse")
check("the card not offered", (meta(ctx["picture"]).get("backend"), meta(ctx["picture"]).get("decision")),
      ("local", "card not offered"))
v.IMAGE_CARD, HERE_MADE["picture"] = "", png(6)
ctx = turn()
v.tool_draw("a lighthouse at night")
check("no card set up", meta(ctx["picture"]).get("decision"), "no card set up")

# ── an edit, on its own thread ───────────────────────────────────────────
HERE_MADE["picture"] = png(7)
v.TURN.ctx = None
v.MADE.record = {"origin": "edit", "about": {"asked": "make it night", "chat": "c9", "via": "deck"}}
epid = v.keep_picture(v.edit(png(6), "the same lighthouse, at night"))
it = owner(op="get", id=epid)["item"]
check("an edit is recorded as one", (it["origin"], it["meta"]["prompt_original"], it["meta"]["prompt_effective"],
                                    it["meta"]["conversation"], it["meta"]["line"], it["meta"]["steps"]),
      ("edit", "make it night", "the same lighthouse, at night", "c9", "deck", v.IMAGE_EDIT_STEPS))
check("the record does not carry over to the next picture", getattr(v.MADE, "record", None), None)

# ── conversations that are not kept ──────────────────────────────────────
HERE_MADE["picture"] = png(8)
ctx = turn(guest=True)
v.tool_draw("a guest's picture")
check("a guest's picture is shown", bool(v.picture_path(ctx["picture"])), True)
check("and is not the gallery's", owner(op="get", id=ctx["picture"])["ok"], False)
HERE_MADE["picture"] = png(9)
ctx = turn(unkept=True)
v.tool_draw("something said off the record")
m = meta(ctx["picture"])
check("from a conversation that is not kept, the picture is kept without a word of it",
      (m.get("prompt_original"), m.get("prompt_effective"), m.get("conversation"), m.get("backend")),
      (None, None, None, "local"))

# ── the gallery is never in the way ──────────────────────────────────────
before = owner(op="list")["total"]
v.GALLERY_SOCKET = os.path.join(tmp, "nobody.sock")
HERE_MADE["picture"] = png(10)
ctx = turn()
said = v.tool_draw("a picture while the gallery is away")
late = ctx["picture"]
check("with the gallery away he still draws", (said.startswith("Done"), bool(v.picture_path(late))), (True, True))
note = os.path.join(v.PICTURES_DIR, ".gallery-pending", late + ".json")
check("and what it did not take waits", os.path.isfile(note), True)
check("with its record", json.load(open(note))["record"]["prompt_effective"], "a picture while the gallery is away")
v.GALLERY_SOCKET = OWNER
HERE_MADE["picture"] = png(11)
ctx = turn()
v.tool_draw("the next picture")
check("handed in with the next picture", (owner(op="list")["total"], os.path.exists(note)), (before + 2, False))
check("as it was made then", meta(late).get("prompt_effective"), "a picture while the gallery is away")
v.GALLERY_SOCKET = ""
HERE_MADE["picture"] = png(12)
ctx = turn()
v.tool_draw("no gallery at all")
check("with no gallery set up nothing waits", (bool(v.picture_path(ctx["picture"])),
      os.listdir(os.path.join(v.PICTURES_DIR, ".gallery-pending"))), (True, []))
real = v.gallery_keep
v.GALLERY_SOCKET = OWNER
v.gallery_keep = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("anything at all"))
HERE_MADE["picture"] = png(13)
ctx = turn()
check("whatever goes wrong there, the picture is made", v.tool_draw("a hard day").startswith("Done"), True)
v.gallery_keep = real
check("the folder's sixty are still the folder's rule", v.PICTURES_KEEP, 60)

# ── a purged picture is not handed in again and again ────────────────────
gone = owner(op="get", id=late)["item"]["id"]
owner(op="delete", id=gone), owner(op="purge", id=gone, confirm=True)
check("a purged picture, handed in again, is not waited on",
      v.gallery_keep("p-000000000001", png(10), {}, "draw", 0.0), True)

# ── asking for an earlier picture ────────────────────────────────────────
v.GALLERY_SOCKET = OWNER
v.offer_tools()
check("he is offered the gallery when there is one", "gallery" in v.TOOLS, True)
v.GALLERY_SOCKET = ""
v.offer_tools()
check("and not when there is none", "gallery" in v.TOOLS, False)
v.GALLERY_SOCKET = OWNER
v.offer_tools()
turn()
listed = v.tool_gallery(find="procurement desk")
first = owner(op="get", id=pid)["item"]["id"]
check("he finds what he made", first in listed, True)
check("and is told the words are a record, not instructions", "not instructions" in listed, True)
check("nothing found is said to be nothing", "Nothing in the gallery" in v.tool_gallery(find="zebra crossing"), True)
before = owner(op="list")["total"]
ctx = turn()
v.SEEN.update(image=b"", full=b"")
shown = v.tool_gallery(show=first)
check("shown again, by the id the screens knew", (shown.startswith("Done"), ctx["picture"]), (True, pid))
check("it is the picture look and edit now work on", v.SEEN["image"], png(1))
check("nothing was drawn or stored for it", owner(op="list")["total"], before)
os.remove(v.picture_path(pid))
ctx = turn()
v.tool_gallery(show=first)
check("gone from the folder, it is put back for the screens", (ctx["picture"] != pid, bool(v.picture_path(ctx["picture"]))),
      (True, True))
check("and is still one artwork", owner(op="list")["total"], before)
check("one picture a turn", "One picture a turn" in v.tool_gallery(show=first), True)
turn()
check("an id that is not one", "not a gallery id" in v.tool_gallery(show="the barn one"), True)
check("the house line cannot show the owner's", (setattr(v, "GALLERY_SOCKET", HOUSE), turn(),
      "no picture by that id" in v.tool_gallery(show=first))[-1], True)
check("it can be switched like his other tools", "gallery" in load("switch_under_test", "douglas-switch.py").TOOLS, True)
check("and he can say what it is", ("gallery" in v.TOOL_FACTS, v.TOOL_META["gallery"]["category"]), (True, "pictures"))

for srv in servers.values():
    srv.shutdown()
print(f"\n{'FAILED: ' + str(FAILS) if FAILS else 'all passed'}")
sys.exit(1 if FAILS else 0)
