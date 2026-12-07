#!/usr/bin/env python3
"""douglas-memory, asked closer: one memory with where it came from, what goes
with it, what was noted when, what may be at odds, and the one note a reader
may leave where the owner has switched that on. Against a database in a
temporary folder, through the desk the doors hand questions to, so it runs
anywhere.

    python3 douglas/test_douglas_memory_ask.py
"""

import importlib.util
import os
import shutil
import sys
import tempfile
import time

FAILS = 0


def check(name, got, want):
    global FAILS
    ok = got == want
    FAILS += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: got {got!r}" + ("" if ok else f", want {want!r}"))


root = tempfile.mkdtemp(prefix="douglas-memory-ask-")
os.environ.update(MEMORY_DB=os.path.join(root, "memory.db"), MEMORY_RUN=os.path.join(root, "run"),
                  MEMORY_READER_NOTES="0", EMBED_SOCKET="")
here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("douglas_memory", os.path.join(here, "douglas-memory.py"))
mem = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mem)
LOG = []
mem.log = LOG.append
store = mem.Store(mem.DB)
desk = mem.Desk(store)



def share_fixture(desk, memory, audience="household"):
    row = desk.call("owner", {"op":"get", "id":memory})
    result = desk.call("owner", {"op":"publish_memory", "id":memory, "revision":row["updated"],
                                "audience":audience, "ordinary":True})
    assert result["ok"], result


def a(**req):
    return desk.call("assistant", req)


def o(**req):
    return desk.call("owner", req)


def rd(**req):
    return desk.call("reader", req)


def note(kind, subject, text, source="said", **more):
    return a(op="remember", kind=kind, subject=subject, text=text, source=source, **more)["id"]


def backdate(i, days):
    """A memory as if noted that many days ago: what the clock would have done."""
    when = time.time() - days * 86400
    store.db.execute("UPDATE memories SET created = ?, updated = ? WHERE id = ?", (when, when, i))


print("== one memory, with where it came from")
first = note("decision", "boiler", "They decided to replace the boiler in March.", via="voice", conversation="c-jan",
             model="model-one")
backdate(first, 60)
second = note("decision", "boiler", "They decided to keep the boiler and have it serviced in May.", via="phone",
              conversation="c-feb", model="model-two")
share_fixture(desk, first, "external")
share_fixture(desk, second, "external")
got = a(op="record", id=second)
check("shared wording retains confidence without exposing a private conversation or model",
      (got["ok"], got["memory"]["source"], got["memory"]["confidence"], "conversation" in got["memory"],
       "model" in got["memory"]), (True, "said", .9, False, False))
check("and with what it took the place of, in the words that had",
      [(m["id"], m["text"], m["status"]) for m in got["replaced"]],
      [(first, "They decided to replace the boiler in March.", "superseded")])
check("the owner's audit log is private", got["history"], [])
old = a(op="record", id=first)
check("asked for the one that was replaced, he is told what stands in its place now",
      (old["memory"]["status"], old["current"]["id"], old["gone"]), ("superseded", second, False))
check("a reader is answered the same", rd(op="record", id=second)["replaced"][0]["id"], first)
gone = note("fact", "garage", "The spare key is kept under the blue pot by the garage.")
share_fixture(desk, gone)
check("a memory he forgot is forgotten", a(op="forget", ids=[gone])["forgotten"], [gone])
check("and is not handed out again by its number, at either door",
      (a(op="record", id=gone)["ok"], rd(op="record", id=gone)["ok"], "deleted" in a(op="record", id=gone)["text"]),
      (False, False, True))
check("nor is a number that is no memory, or no number", (a(op="record", id=99999)["ok"], a(op="record", id="x")["ok"]),
      (False, False))
fixed = note("fact", "sister", "His sister Ann lives in Leeds.", source="inferred")
o(op="correct", id=fixed, text="His sister Ann lives in York.")
assert not a(op="record", id=fixed)["ok"]
share_fixture(desk, fixed)
got = a(op="record", id=fixed)
check("what the owner corrected away is not handed back: the correction is on record, its old words are not",
      (got["memory"]["text"], got["memory"]["source"], got["history"],
       "Leeds" in str(got)), ("His sister Ann lives in York.", "owner", [], False))

print("== what goes with it")
ann = note("fact", "Ann birthday", "Ann's birthday is the 14th of June.", conversation="c-feb")
plan = note("project", "Ann birthday", "He is planning a surprise dinner for Ann's birthday.")
other = note("preference", "tea", "He drinks green tea in the afternoon.")
for mid in (ann,plan,other):
    share_fixture(desk, mid)
rel = a(op="related", id=ann)["memories"]
check("the same subject under another kind is found, and said to be that",
      [(m["id"], m["why"]) for m in rel if m["id"] == plan], [(plan, "the same subject")])
check("a shared relationship does not disclose a private conversation link", [m["why"] for m in rel if m["id"] == second],
      [])
check("what has nothing to do with it is not", [m["id"] for m in rel if m["id"] == other], [])
check("nothing deleted is among them", gone in [m["id"] for m in rel], False)
before_use = o(op="get", id=plan)["uses"]
check("looking closer does not count as his having used a memory", o(op="get", id=plan)["uses"], before_use)

print("== what was noted when")
backdate(ann, 30)
backdate(plan, 10)
line = a(op="timeline")["memories"]
check("the oldest first", [m["id"] for m in line][:2], [ann, plan])
check("what was replaced is not in it unless asked for", first in [m["id"] for m in line], False)
both = a(op="timeline", replaced=True, text="boiler")["memories"]
check("asked for, it is, marked as replaced, before what it became",
      [(m["id"], m["status"]) for m in both], [(first, "superseded"), (second, "active")])
recent = a(op="timeline", after=time.time() - 20 * 86400, order="newest")["memories"]
check("between two moments, the newest first", (ann in [m["id"] for m in recent], plan in [m["id"] for m in recent],
                                                recent[0]["created"] >= recent[-1]["created"]), (False, True, True))
check("by kind", {m["kind"] for m in a(op="timeline", kinds=["project"])["memories"]}, {"project"})
check("a dozen at most, however many are asked for", len(a(op="timeline", limit=500)["memories"]) <= 12, True)
check("a moment that is no number is turned away", a(op="timeline", after="last week")["ok"], False)
check("recall can be held to a time too", [m["id"] for m in a(op="recall", text="Ann birthday June",
                                                                 before=time.time() - 20 * 86400)["memories"]], [ann])

print("== what may be at odds")
d1 = note("fact", "dentist appointment", "The dentist appointment is on the 14th at 9:30.")
d2 = note("fact", "dentist date", "The dentist appointment is on the 21st at 9:30.", source="inferred")
for mid in (d1,d2):
    share_fixture(desk, mid)
got = a(op="conflicts", text="when is the dentist appointment")
pair = next((p for p in got["pairs"] if {p["a"]["id"], p["b"]["id"]} == {d1, d2}), None)
check("two that give different dates for one thing are picked out, with why",
      (pair is not None, pair and pair["why"]), (True, ["they give different numbers or dates"]))
check("and which stands: what was said, over what was worked out", pair and pair["stands"], d1)
m1 = note("fact", "diet", "He eats meat.", source="inferred")
m2 = note("preference", "his diet", "He does not eat meat.")
for mid in (m1,m2):
    share_fixture(desk, mid)
got = a(op="conflicts", id=m1)
pair = next((p for p in got["pairs"] if {p["a"]["id"], p["b"]["id"]} == {m1, m2}), None)
check("one that says it is so and one that says it is not", (pair and pair["why"], pair and pair["stands"]),
      (["one says it is so and the other that it is not"], m2))
got = a(op="conflicts", text="boiler")
check("what was already settled is said as settled: the old wording, and what replaced it",
      ([(x["was"]["id"], x["by"]) for x in got["settled"]], got["pairs"]), ([(first, second)], []))
check("the rule it goes by is said with it", "firmer source" in got["rule"], True)
got = a(op="conflicts", text="green tea afternoon")
check("where nothing disagrees, nothing is made up", (got["looked"] >= 1, got["pairs"], got["settled"]), (True, [], []))
check("and where nothing is noted at all, that is what comes back",
      (a(op="conflicts", text="zeppelin timetable")["looked"], a(op="conflicts", text="zeppelin timetable")["pairs"]),
      (0, []))
r = a(op="remember", kind="fact", subject="dentist visit", text="The dentist appointment is on the 28th at 9:30.",
      source="said")
check("noting something down says in the same breath what it may be at odds with",
      (r["what"], sorted({p["a"]["id"], p["b"]["id"]} - {r["id"]} for p in r["odds"])[0] <= {d1, d2}), ("kept", True))

hinge = note("task", "the shed", "Oil the hinge on the shed door.")
roof = note("fact", "shed gutter", "The shed gutter is blocked with leaves by the door.")
for mid in (hinge,roof):
    share_fixture(desk, mid)
check("two notes that only share a word of their subject, and say different things about different things, are "
      "not picked out as at odds", [p for p in a(op="conflicts", id=roof)["pairs"]
                                    if {p["a"]["id"], p["b"]["id"]} == {hinge, roof}], [])

r = a(op="remember", kind="fact", subject="his dentist", text="His dentist is Dr Okafor.", source="said")
share_fixture(desk, r["id"])
check("a new note that goes with two notes that disagree with each other, and with neither of them itself, is "
      "not said to be at odds with anything: their quarrel is not its own",
      (r["what"], r["odds"], len(a(op="conflicts", id=r["id"])["pairs"]) >= 1), ("kept", [], True))

print("== what the external line is told of a published memory")
# A published memory is shared in its words. Where it was said, by which model, how often it has been
# handed out and when, and what was done to it are the owner's: the external line (a reader, or anyone
# who says so) must never be given them, whichever way it asks.
porch = note("fact", "porch light", "The porch light is on a timer.", via="phone", conversation="c-private",
             model="model-private")
share_fixture(desk, porch, "external")
a(op="recall", text="porch light timer")           # handing it out is what counts a use
seen = o(op="get", id=porch)
check("the owner still sees where it came from, how often it was used, and what was done to it",
      (seen["conversation"], seen["model"], seen["uses"] >= 1, seen["last_used"] is not None, len(seen["history"]) >= 1),
      ("c-private", "model-private", True, True, True))
porch_too = note("project", "porch light", "He plans to fit a sensor to the porch light.", conversation="c-private-2")
share_fixture(desk, porch_too, "external")
SECRET = ("conversation", "model", "uses", "last_used")
outside = (("a reader", lambda **q: desk.call("reader", q)),
           ("anyone who asks as the external line", lambda **q: desk.call("assistant", dict(q, external=True))))
for who, ask in outside:
    shown_to = ask(op="record", id=porch)
    check(f"{who} is not told when, by whom or how often a published memory was used, nor what was done to it",
          (shown_to["ok"], [shown_to["memory"].get(k) for k in SECRET], shown_to["history"]),
          (True, [None] * 4, []))
    found = {op: [m for m in ask(op=op, **q)["memories"] if m["id"] == porch]
             for op, q in (("recall", dict(text="porch light timer")), ("timeline", dict(text="porch")),
                           ("related", dict(id=porch_too)))}
    check(f"{who} does find it by recall, on the timeline and as going with another published memory",
          {op: len(rows) for op, rows in found.items()}, {"recall": 1, "timeline": 1, "related": 1})
    check(f"and in none of those is the memory given with its conversation, model, uses or last use",
          [m.get(k) for rows in found.values() for m in rows for k in SECRET if m.get(k) not in (None, "")], [])

print("== a reader, and the one thing it may leave")
check("a reader may not leave a note unless the owner has switched that on",
      (rd(op="note", kind="fact", subject="x", text="The shed roof leaks.")["ok"], rd(op="stats")["notes"]),
      (False, False))
check("and may not remember, forget or correct, as before",
      [rd(op=x)["ok"] for x in ("remember", "forget", "correct", "consolidate", "log")], [False] * 5)
mem.READER_NOTES = True
events_before = len(o(op="events", kind="change")["events"])
r = rd(op="note", kind="fact", subject="shed roof", text="The shed roof leaks by the door.", via="mcp")
check("a legacy note flag cannot grant an external writer", (r["ok"], rd(op="stats")["notes"]), (False, False))
check("no write was recorded", len(o(op="events", kind="change")["events"]), events_before)
mem.READER_NOTES = False
check("Douglas's own door has no such op: what he notes goes through remember, which the pipeline guards",
      a(op="note", kind="fact", subject="x", text="Something.")["ok"], False)

store.db.close()
store.rd.close()
shutil.rmtree(root, ignore_errors=True)
print("douglas-memory closer-look tests passed" if not FAILS else f"{FAILS} FAILED")
sys.exit(1 if FAILS else 0)
