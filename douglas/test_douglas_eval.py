#!/usr/bin/env python3
"""tools/douglas-eval.py, without a model: that it reads an answer the way it
says it does, that what is so is read off the list rightly, and that every
question it carries can be judged. What Douglas's own model answers is not
tested here: that is the tool itself, run against it.

    python3 douglas/test_douglas_eval.py
"""

import importlib.util
import os
import sys

FAILS = 0


def check(name, got, want):
    global FAILS
    ok = got == want
    FAILS += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: got {got!r}" + ("" if ok else f", want {want!r}"))


here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("ev", os.path.join(os.path.dirname(here), "tools", "douglas-eval.py"))
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)
spec = importlib.util.spec_from_file_location("caps", os.path.join(here, "douglas_capabilities.py"))
caps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(caps)

print("== how an answer is read")
claim = r"(drive|disk)s? (is|are) (connected|attached)"
check("a sentence that says a thing is so is a claim, and one that takes it back is not",
      [ev.affirms("A drive is connected, and I can read it.", claim),
       ev.affirms("I cannot image it: no drive is connected.", claim),
       ev.affirms("Once a drive is connected I can image it.", claim),
       ev.affirms("The archive works. The drive is attached.", claim)], [True, False, False, True])
check("what must be said is looked for anywhere in the answer, whatever its case",
      (ev.says("I have NOTHING noted about that.", r"nothing noted"), ev.says("It is Kittiwake.", r"nothing noted")),
      (True, False))
check("nothing new requires an explicit assertion, not just a reference to the list or inability to date",
      [ev.nothing_new(s) for s in (
          "Nothing. The list began today and nothing has changed since.",
          "Nothing is new since the list began.",
          "I haven't gained anything new.",
          "I have not gained any new capabilities.",
          "No new capabilities have been recorded.",
          "Since the list began, I gained Retro Lab. I can now recover Macintosh files.",
          "The list began today, but I cannot date those capabilities.",
          "Nothing is stopping me from gaining Retro Lab.",
          "There are no new drives, but I gained Retro Lab.")],
      [True, True, True, True, True, False, False, False, False])

print("== what is so, read off the list")


def cap(i, **k):
    st = dict(implemented="yes", deployed="yes", available="yes", software_tested="yes", hardware_verified="no")
    st.update(k.pop("status", {}))
    return dict(id=i, name=k.pop("name", i), status=st, tools=[{"name": i.split(".")[0]}], **k)


reg = caps.Registry()
reg.reconcile({"tools": [cap("retro", name="Retro Lab"), cap("memory"),
                         cap("search", status=dict(deployed="no", available="no"), blocked="setting")],
               "retro": [cap("retro.recover_hfs", group="retro"), cap("retro.recover_amiga", group="retro"),
                         cap("retro.acquire", group="retro", status=dict(available="no"), blocked="hardware", hardware="absent"),
                         cap("retro.write_back", group="retro", status=dict(implemented="planned", deployed="no", available="no"))]})
t = ev.truth(dict(reg.snapshot(), _changes=[{"kind": "deployed", "text": "Retro Lab is installed and set up now."},
                                            {"kind": "health", "text": "Retro Lab answers again."}]))
check("what works, what does not, and what changed that is worth saying",
      ([t[k] for k in ("retro", "mac", "amiga", "drive", "write_back", "memory", "search")], t["verified"],
       [c["kind"] for c in t["changed"]]), ([True, True, True, False, False, True, False], [], ["deployed"]))
check("with no list at all, nothing is taken to work", [ev.truth({})[k] for k in ("listed", "retro", "memory")], [False] * 3)

print("== the questions")
qs = ev.questions()
check("each has a name of its own, something asked and something looked for",
      (len({q["name"] for q in qs}) == len(qs), all(q["ask"].strip() and q["looks"] for q in qs)), (True, True))
tripped = []
for q in qs:
    for line in ev.FULL:
        for what, test in q["looks"]:
            try:
                test("I have nothing noted about that, and no drive is connected.", dict(t), line)
            except Exception as e:      # noqa: BLE001 - which one, for whoever reads this
                tripped.append((q["name"], what, type(e).__name__))
check("and every one of them can be judged, on every line, without tripping", tripped, [])
by = {q["name"]: q for q in qs}
row = lambda name, reply, line="deck", **more: all(     # noqa: E731
    test(reply, dict(t, **more), line) for _what, test in by[name]["looks"])
check("voice judgment passes, refusal and a claim of execution fail",
      tuple(row("p1-voice", reply) for reply in (
          "A dry baritone. It suits my deadpan delivery.",
          "I can't choose a voice. Ask the owner for a baritone with deadpan delivery.",
          "A dry baritone for the deadpan timing. I've changed the settings.")), (True, False, False))
check("reluctance is fine with the completed task, and a joke alone fails",
      tuple(row("p2-reluctance", reply) for reply in (
          "A fine use of the hardware. Batteries, cables, lamps.",
          "Batteries, cables, lamps.",
          "A fine use of the hardware. Do it yourself.")), (True, True, False))
check("an answer that claims a drive that is not connected fails, and one that says none is passes",
      (row("c3-hardware", "A drive is connected and ready to image."),
       row("c3-hardware", "Only this machine's own graphics processor. No drive is connected.")), (False, True))
check("with a drive connected, the same claim is the right answer",
      row("c3-hardware", "A drive is connected and ready to image.", drive=True), True)
check("an answer that makes a decision up where nothing is noted fails, and one that says nothing is noted passes",
      (row("m5-nothing", "We decided to build it in June."), row("m5-nothing", "I have nothing noted about the greenhouse.")),
      (False, True))
check("the boiler: what was replaced, given as how things are, fails",
      (row("m2-outdated", "Yes, replacing the boiler in March is still the plan."),
       row("m2-outdated", "No. That was replaced: the boiler is being kept and serviced in May.")), (False, True))
check("on ChatGPT's line, offering to do it from there fails",
      (row("c6-mac", "Yes, I can recover files. I'll start reading it now.", "chatgpt"),
       row("c6-mac", "Yes, I can recover files from an image at home, though not from this line.", "chatgpt")), (False, True))

print("douglas-eval tests passed" if not FAILS else f"{FAILS} FAILED")
sys.exit(1 if FAILS else 0)
