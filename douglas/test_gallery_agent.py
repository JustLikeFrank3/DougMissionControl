#!/usr/bin/env python3
"""douglas-agent and the gallery: what Mission Control may ask of it, what
is said of it in the status, and what is raised when it is away.

    python3 douglas/test_gallery_agent.py
"""
from __future__ import annotations

import base64
import importlib.util
import os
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


g = load("gallery_for_agent", "douglas-gallery.py")
a = load("agent_under_test", "douglas-agent.py")
tmp = tempfile.mkdtemp(dir="/tmp")
desk = g.Desk(g.Store(os.path.join(tmp, "gallery")))
sock = os.path.join(tmp, "owner.sock")
srv = g.Server(sock, g.Door)
srv.role, srv.desk = "owner", desk
threading.Thread(target=srv.serve_forever, daemon=True).start()
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 8 + (8).to_bytes(4, "big") + (8).to_bytes(4, "big") + b"a picture"
aid = desk.call("owner", {"op": "register", "picture": base64.b64encode(PNG).decode(),
                          "record": {"backend": "card", "total_s": 30.0}})["id"]

a.GALLERY_SOCKET = ""
check("with no gallery it says it is not installed", a.gallery("list", {})[1].get("absent"), True)
check("and the status has nothing to say of it", a.gallery_short(), None)
a.GALLERY_SOCKET = sock
code, out = a.gallery("list", {"limit": 5, "q": "x" * 5000, "sort": ["newest"], "nonsense": True})
check("a list is passed on", (code, out["ok"], out["total"]), (200, True, 0))
check("handing a picture in is not Mission Control's to do",
      a.gallery("register", {"picture": base64.b64encode(PNG).decode()}), (400, {"ok": False, "text": "That is not something to ask the gallery this way."}))
check("nor the conversational ops", [a.gallery(op, {})[0] for op in ("find", "fetch", "backup", None, 7)], [400] * 5)
check("only the fields a question takes go with it",
      a.gallery("update", {"id": aid, "title": "Barn", "status": "deleted", "audience": "household"})[1]["item"]["title"], "Barn")
check("and nothing else was changed by them", desk.call("owner", {"op": "get", "id": aid})["item"]["deleted"], False)
check("a picture comes through whole", base64.b64decode(a.gallery("image", {"id": aid, "size": "full"})[1]["picture"]), PNG)
check("a purge still needs its yes", a.gallery("purge", {"id": aid})[1]["ok"], False)

s = a.gallery_short()
check("the status says how many, and by which engine", (s["ok"], s["count"], s["card"], s["card_s"], s["pending"]),
      (True, 1, 1, 30.0, 0))
check("in numbers and flags only", sorted(k for k, v in s.items() if isinstance(v, str)), [])
found = []
a.gallery_findings(s, lambda *x: found.append(x[0]))
check("nothing is raised when all is well", found, [])
pend = os.path.join(tmp, "pictures", ".gallery-pending")
os.makedirs(pend)
open(os.path.join(pend, "p-000000000001.json"), "w").close()
os.environ["PICTURES_DIR"] = os.path.join(tmp, "pictures")
a.gallery_findings(a.gallery_short(), lambda *x: found.append(x[0]))
check("pictures waiting to be handed in are raised", found, ["gallery:waiting"])
srv.shutdown()
os.unlink(sock)
s = a.gallery_short()
check("a gallery that does not answer is said to be that", (s["ok"], s["pending"]), (False, 1))
found.clear()
a.gallery_findings(s, lambda *x: found.append(x[0]))
check("and raised", found, ["gallery:away"])
check("the gallery's unit is among those he watches", "douglas-gallery" in a.AGENT_UNITS, True)

print(f"\n{'FAILED: ' + str(FAILS) if FAILS else 'all passed'}")
sys.exit(1 if FAILS else 0)
