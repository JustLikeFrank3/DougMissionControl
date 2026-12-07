#!/usr/bin/env python3
"""A question the owner asks from a phone or Flight Deck is answered by the owner's pipeline, inside
douglas-agent, and that pipeline's state is not the voice pipeline's file. The Secretary must still give
the model up to it, as it does to a turn in the house: while one is being answered it makes no request
and drops one under way; when it is over, it goes on.

This runs the real owner conversation (with a model that waits to be let go) and the real Secretary's
talking(), which the summary worker asks before every request to the model.

    python3 douglas/test_owner_turn_yield.py
"""
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).parent
FAILS = 0


def check(name, got, want):
    global FAILS
    ok = got == want
    FAILS += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: got {got!r}" + ("" if ok else f", want {want!r}"))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    beacon = root / "agent-state" / "owner-turn.json"
    beacon.parent.mkdir()
    house = root / "run" / "voice.json"                       # the house's pipeline: not running
    # What the unit gives each of them (douglas-agent.service, and the Secretary's default).
    os.environ["DOUGLAS_OWNER_TURN_STATE"] = str(beacon)
    os.environ["SECRETARY_OWNER_STATE"] = str(beacon)
    os.environ["SECRETARY_VOICE_STATE"] = str(house)
    os.environ["MEMORY_OWNER_SOCKET"] = ""
    secretary = load("owner_turn_secretary", "douglas-secretary.py")
    secretary.DIR, secretary.AUDIO = str(root / "secretary"), str(root / "secretary" / "audio")
    ledger = secretary.Secretary()
    broker = load("owner_turn_broker", "douglas_private_chat.py")

    v = broker.load_runtime()
    v.MEMORY_ROUTING, v.MEMORY_HINTS, v.CAPS_ON = "legacy", False, False
    v.JOBCONTEXT_URL = v.JOBCONTEXT_TOKEN = ""
    v.TONE_FILE = "/dev/null"
    v.INSTR_DIR = str(root / "empty")
    v.switches_seen = lambda: None
    v.HEARTBEAT_S = 0.1                                       # so that "again, while it lasts" can be watched
    app = broker.OwnerConversation(v, directory=root / "owner", keep_history=True)

    inside, release = threading.Event(), threading.Event()

    def model(messages):
        inside.set()
        release.wait(20)
        return "Nothing remarkable."
    app.pipe.llm = model

    def talking():
        time.sleep(0.3)                                       # it looks at the file four times a second at most
        return ledger.talking()

    def said_now():
        try:
            return beacon.read_text()
        except OSError:
            return ""

    def asked():
        try:
            return json.loads(said_now())
        except ValueError:
            return {}

    print("== nobody is asking")
    check("the Secretary does not take it for a turn", talking(), False)

    print("== the owner asks from a phone, and the answer is being made")
    reply = {}
    question = "What colour is the zephyrine ledger?"
    thread = threading.Thread(target=lambda: reply.update(app.call(
        dict(op="turn", text=question, via="phone", request_id="owner-turn-00001"))), daemon=True)
    thread.start()
    check("the model is in use", inside.wait(10), True)
    check("the Secretary sees someone talking to Douglas: it makes no request and drops one under way",
          talking(), True)
    said = said_now()
    check("the file says only that, and when: nothing of the question, where it came from or what was heard",
          (sorted(asked()), asked().get("state"), "zephyrine" in said, "phone" in said),
          (["state", "ts"], "thinking", False, False))
    first = asked().get("ts", 0)
    time.sleep(0.5)
    check("it is said again while the turn lasts, so that a long turn is not taken for a program that died",
          asked().get("ts", 0) > first, True)
    check("and the house's own file, which the screens show, has nothing of it", house.exists(), False)

    print("== the answer is made")
    release.set()
    thread.join(20)
    check("the owner has the answer", (reply.get("ok"), reply.get("text")), (True, "Nothing remarkable."))
    check("the file says the model is free", asked().get("state"), "idle")
    check("and the Secretary may use it again", talking(), False)

    print("== a state too old to be a turn in hand is not one")
    beacon.write_text(json.dumps({"state": "thinking", "ts": time.time() - 120}))
    check("a program that died mid-turn does not hold the model for good", talking(), False)
    beacon.write_text("{not json")
    check("nor does a file that cannot be read", talking(), False)

print("owner-turn back-off tests passed" if not FAILS else f"{FAILS} FAILED")
sys.exit(1 if FAILS else 0)
