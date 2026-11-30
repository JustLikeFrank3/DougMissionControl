#!/usr/bin/env python3
"""tools/retro-eval.py against stand-ins for the model: that it counts
right, says the right thing about RETRO_ROUTE, runs nothing the model asks
for, and that the questions it carries are ones Douglas's tool and router
can be asked at all.

    python3 douglas/test_retro_eval.py

What the real model does with these questions is what the tool is for, on
Douglas. Nothing here says.
"""

import importlib.util
import json
import os
import sys
import tempfile

FAILS = 0


def check(name, got, want):
    global FAILS
    ok = got == want
    FAILS += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: got {str(got)[:300]!r}" + ("" if ok else f", want {str(want)[:300]!r}"))


here = os.path.dirname(os.path.abspath(__file__))
tmp = tempfile.mkdtemp(prefix="retro-eval-test-", dir="/var/tmp" if os.access("/var/tmp", os.W_OK) else None)
os.environ.update(DOUGLAS_STATE=os.path.join(tmp, "state"), RETRO_SOCKET=os.path.join(tmp, "nowhere.sock"),
                  RETRO_RESERVE_GB="0")
os.environ.pop("RETRO_EMBED_SOCKET", None)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ev = load("retro_eval", os.path.join(os.path.dirname(here), "tools", "retro-eval.py"))
voice = load("voice", os.path.join(here, "douglas-voice.py"))
voice.log = lambda msg: None
voice.offer_tools()
quiet = lambda *a: None      # noqa: E731

print("== the questions it carries")
check("every lookup a question wants is one the router can make, and every call that would be right is one the tool has",
      (sorted({c[1] for c in ev.CASES if c[1]} - set(voice.RETRO_ROUTES.values())),
       sorted({d for c in ev.CASES for d in c[2]} - set(voice.RETRO_DO))), ([], []))
check("every question about Retro Lab has a word in it that gets it asked about at all",
      [c[0] for c in ev.CASES if c[1] and not voice.RETRO_WORDS.search(c[0])], [])
check("there are enough of each kind to mean something: about Retro Lab, and about something else",
      (sum(1 for c in ev.CASES if c[1]) >= 50, sum(1 for c in ev.CASES if not c[1]) >= 15,
       len({c[0] for c in ev.CASES}) == len(ev.CASES)), (True, True, True))

print("== the router, with a model that is always right, one that is always wrong, and one that is slow to no purpose")
by_said = {c[0]: c for c in ev.CASES}
names = {v: k for k, v in voice.RETRO_ROUTES.items()}


def right(msgs, tools=None, most=0, temp=0.0):
    want = by_said[msgs[-1]["content"].split("The message: ", 1)[1]][1]
    return {"content": "NONE" if not want else "SEARCH the words" if want == "search" else names[want]}


def games(msgs, tools=None, most=0, temp=0.0):
    return {"content": "GAMES"}


r = ev.router(voice, ask=right, out=quiet)
check("always right: every one counted right, none reached for wrongly", (r["right"], r["of"], r["wrongly_reached_for"], r["accuracy"]),
      (sum(1 for c in ev.CASES if c[1]), sum(1 for c in ev.CASES if c[1]), 0, 1.0))
check("and the verdict is to switch it on", ev.verdict({"router": r}).startswith("RETRO_ROUTE=on is worth setting in /etc/douglas/voice.env"), True)
w = ev.router(voice, ask=games, out=quiet)
check("always GAMES: right only where games were wanted, and wrong about every other message it was asked about",
      (w["right"], w["wrongly_reached_for"] > 0, w["accuracy"] < 0.2), (sum(1 for c in ev.CASES if c[1] == "games"), True, True))
said = ev.verdict({"router": w})
check("and the verdict is to leave it off, with why", (said[:21], "it is right only" in said, "messages about something else" in said),
      ("Leave RETRO_ROUTE off", True, True))
slow = dict(r, seconds={"median": 3.4, "p90": 5.0})
check("right but slow is also left off", "it takes 3.4 s" in ev.verdict({"router": slow}), True)
check("and so is right, where the model by itself is better", "the model by itself does better (100%)"
      in ev.verdict({"router": dict(r, accuracy=0.92), "tools": {"accuracy": 1.0}}), True)
check("with no router measured, nothing is said of it", ev.verdict({})[:28], "The router was not measured:")

print("== the model by itself: what it calls is written down, and never run")
ran = []
real_run, voice.run_tool = voice.run_tool, lambda *a, **k: ran.append(a) or "should not have been run"


def calls_first(msgs, tools=None, most=0, temp=0.0):
    dos = by_said[msgs[-1]["content"]][2]
    if not dos:
        return {"content": "It is sunny."}
    return {"content": "", "tool_calls": [{"function": {"name": "retro", "arguments": json.dumps({"do": dos[0]})}}]}


def calls_acquire(msgs, tools=None, most=0, temp=0.0):
    return {"content": "", "tool_calls": [{"function": {"name": "retro", "arguments": json.dumps({"do": "acquire", "name": "sda"})}}]}


t = ev.unaided(voice, ask=calls_first, out=quiet)
check("a model that makes a right first call every time", (t["right"], t["of"], t["wrongly_reached_for"], t["accuracy"]),
      (sum(1 for c in ev.CASES if c[2]), sum(1 for c in ev.CASES if c[2]), 0, 1.0))
t2 = ev.unaided(voice, ask=calls_acquire, out=quiet)
check("one that would image a drive whatever it is asked: counted wrong nearly everywhere, and wrong about every other message",
      (t2["accuracy"] < 0.1, t2["wrongly_reached_for"]), (True, sum(1 for c in ev.CASES if not c[2])))
check("and not one of those calls was run: the drive it named was never touched", ran, [])
check("he was shown his own instructions and his own tools",
      (t["rows"][0]["said"], "retro" in [x["function"]["name"] for x in voice.TOOL_SPECS]), (ev.CASES[0][0], True))
voice.run_tool = real_run

print("== the service through his tool, where there is none: said, and counted as not answered")
lv = ev.live(voice, out=quiet)
check("every lookup is tried, none answers, and each says why", (lv["of"], lv["answered"], "service that is down" in lv["rows"][0]["said"]),
      (len(ev.LOOKUPS), 0, True))
check("and only looking is ever asked for", [d for d in ev.LOOKUPS if d in ("acquire", "import", "recover", "convert", "start", "play",
                                                                             "stop", "backup", "export", "cancel", "verify")], [])

print("== search, in a scratch archive that is gone afterwards")
before = set(os.listdir("/var/tmp")) if os.path.isdir("/var/tmp") else set()
s = ev.search(os.path.join(here, "douglas-retro.py"), out=quiet)
check("the reference volumes are recovered there and asked about; with no embedding service that is said, and the count is what words alone find",
      (s["tried"], s["sense"], s["of"], s["vectors"], isinstance(s["found_in_3"], int)), (True, False, len(ev.SENSE), 0, True))
check("and nothing of it is left behind", sorted(n for n in (set(os.listdir("/var/tmp")) - before) if n.startswith("retro-eval-")
                                                 and not n.startswith("retro-eval-test-")), [])

print("retro-eval tests passed" if not FAILS else f"{FAILS} FAILED")
sys.exit(1 if FAILS else 0)
