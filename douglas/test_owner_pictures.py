"""A picture he draws in the owner's conversation reaches the owner's screens.

The owner's conversation is drawn from its kept exchanges and from no
transcript, and its pictures are kept in a folder of its own that the house's
picture route never reads. On 2026-12-17 a picture was drawn twice, kept
there, and shown nowhere, while his reply said it was on the screen."""
import base64
import importlib.util
import os
from pathlib import Path
import tempfile
import threading

ROOT = Path(__file__).parent


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mem = load("test_pictures_memory", "douglas-memory.py")
broker = load("test_pictures_owner", "douglas_private_chat.py")
JPEG = b"\xff\xd8\xff\xe0" + b"synthetic picture " * 40
PNG = b"\x89PNG\r\n\x1a\n" + b"synthetic edit " * 40
passed = 0


def check(what, got, want=True):
    global passed
    assert got == want, f"{what}: got {got!r}, wanted {want!r}"
    passed += 1
    print("  PASS ", what)


with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    store = mem.Store(str(root / "fixture.db"))
    desk = mem.Desk(store)
    servers = []
    for role in ("owner", "assistant", "reader"):
        srv = mem.Server(str(root / (role + ".sock")), mem.Door)
        srv.desk, srv.role = desk, role
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
    os.environ["MEMORY_OWNER_SOCKET"] = str(root / "owner.sock")
    drawn = []

    def session():
        v = broker.load_runtime()
        v.MEMORY_HINTS = False
        v.JOBCONTEXT_URL = v.JOBCONTEXT_TOKEN = ""
        v.TONE_FILE = "/dev/null"
        v.INSTR_DIR = str(root / "empty")
        v.CAPS_ON = False
        v.switches_seen = lambda: None
        v.PICTURES_DIR = str(root / "owner" / "pictures")     # the owner's own, as on Douglas
        v.IMAGE_URL = "http://127.0.0.1:9"                    # he can draw; nothing is ever asked of it
        v.draw = lambda prompt, shape="square": drawn.append(prompt) or JPEG
        app = broker.OwnerConversation(v, directory=root / "owner", keep_history=True)

        def model(messages):
            said = str(messages[-1].get("content") or "")
            if said.startswith("Paint"):
                v.run_tool("draw", {"prompt": "a grumpy robot behind a cluttered desk, in oils"})
                return "Done. A grumpy robot behind a cluttered desk."
            return "Noted."
        app.pipe.llm = model
        return app, v

    app, v = session()

    def ask(text, ident, via="phone"):
        r = app.call(dict(op="turn", text=text, via=via, request_id=ident))
        assert r["ok"], r
        return r

    try:
        first = ask("Good evening.", "picture-fixture-01")
        check("a turn in which nothing was drawn carries no picture",
              [("image" in t) for t in first["turns"]], [False, False])
        got = ask("Paint a grumpy robot behind a cluttered desk, in oils.", "picture-fixture-02")
        pid = got["turns"][-1].get("image", "")
        check("the turn he drew in carries the picture's id, on his line and on no other",
              (bool(v.PICTURE_ID.fullmatch(pid)), [("image" in t) for t in got["turns"]], len(drawn)),
              (True, [False, False, False, True], 1))
        check("it is kept in the owner's own folder",
              sorted(p.name for p in (root / "owner" / "pictures").iterdir()), [pid + ".jpg"])
        pic = app.call({"op": "picture", "id": pid, "via": "phone"})
        check("asked for by its id, the owner's conversation hands the picture over, with its type",
              (pic.get("ok"), pic.get("id"), pic.get("kind"), base64.b64decode(pic.get("picture", "")) == JPEG),
              (True, pid, "image/jpeg", True))
        check("an id that names nothing, and one that is not an id, get no picture and no file",
              [(r.get("ok"), "picture" in r) for r in (
                  app.call({"op": "picture", "id": "p-0123456789ab"}),
                  app.call({"op": "picture", "id": "../../../etc/passwd"}),
                  app.call({"op": "picture", "id": ["p-0123456789ab"]}),
                  app.call({"op": "picture"}))],
              [(False, False)] * 4)
        # Asking for a picture is not talking: it does not keep a change that waits for a yes alive.
        touched = app.touched
        app.call({"op": "picture", "id": pid})
        check("asking for a picture does not count as the owner speaking", app.touched, touched)
        check("the same view again, without a turn, still has it", app.call({"op": "history"})["turns"][-1].get("image"), pid)

        # An edit comes a minute or two after its turn, as a line of his own, from another thread.
        late = v.keep_picture(PNG)
        t = threading.Thread(target=lambda: app.output.append("douglas", "Here is the edited picture.", "phone", late))
        t.start(); t.join(5)
        view = app.call({"op": "history"})
        check("a picture that comes after its turn is put on the newest exchange",
              (view["turns"][-1].get("image"), [("image" in t) for t in view["turns"]]),
              (late, [False, False, False, True]))
        check("and is handed over like the other, as what it is",
              (lambda r: (r.get("ok"), r.get("kind"), base64.b64decode(r.get("picture", "")) == PNG))(
                  app.call({"op": "picture", "id": late})), (True, "image/png", True))
        app.output.append("douglas", "Not a picture.", "phone", "../../somewhere")
        check("what is not a picture's id is put on nothing", app.call({"op": "history"})["turns"][-1].get("image"), late)

        # Douglas restarted: the conversation is put in front of him again, and the picture with it.
        app, v = session()
        again = app.call({"op": "history"})
        check("after a restart the kept conversation still says which picture goes with which line",
              ([t["text"] for t in again["turns"]][-1], again["turns"][-1].get("image")),
              ("Done. A grumpy robot behind a cluttered desk.", late))
        check("and the picture is still to be had",
              app.call({"op": "picture", "id": late}).get("kind"), "image/png")
        # A new conversation starts with no pictures of the last one.
        app.call({"op": "new"})
        fresh = ask("Good morning.", "picture-fixture-03")
        check("a new conversation has none of the last one's pictures",
              [("image" in t) for t in fresh["turns"]], [False, False])
    finally:
        for srv in servers:
            srv.shutdown()
print(f"owner pictures: {passed} checks passed")
