#!/usr/bin/env python3
"""Who has the house's microphone, and what may be done while they have it:
douglas_audio.py, which has no I/O in it, so nothing here needs a
microphone, a clock or anything else.

    python3 douglas/test_douglas_audio.py
"""

import array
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
spec = importlib.util.spec_from_file_location("douglas_audio", os.path.join(here, "douglas_audio.py"))
au = importlib.util.module_from_spec(spec)
spec.loader.exec_module(au)

print("what douglas-secretary says of a recording")
NOW = 1_800_000_000.0
told = {"ts": NOW - 2, "recording": True, "state": "recording", "scope": "house", "id": "m1", "started": NOW - 62,
        "elapsed_s": 60.0, "next": 3}
check("a recording under way, said two seconds ago, is one", au.recording_of(told, NOW),
      {"state": "recording", "scope": "house", "id": "m1", "elapsed_s": 60.0, "started": NOW - 62, "next": 3})
check("one said to be paused is paused", au.recording_of(dict(told, state="paused"), NOW)["state"], "paused")
check("none is none", au.recording_of({"ts": NOW, "recording": False}, NOW), None)
check("one said half a minute ago is not trusted: the service that kept it has stopped",
      au.recording_of(dict(told, ts=NOW - 30), NOW), None)
check("nor one with no time on it", au.recording_of({"recording": True}, NOW), None)
check("nor one from a clock that is far ahead", au.recording_of(dict(told, ts=NOW + 60), NOW), None)
check("nor anything that is not what it writes", [au.recording_of(x, NOW) for x in (None, "yes", [], {"recording": 1})],
      [None] * 4)
check("a scope it does not have is the phone's: the house's microphone is not taken on a guess",
      au.recording_of(dict(told, scope="everywhere"), NOW)["scope"], "phone")

print("the seven modes")
check("with nothing going on and no wake word, it is standby: the idle there always was",
      au.mode("idle"), "standby")
check("muted, it is muted", au.mode("idle", muted=True), "muted")
check("a turn is what it always was", [au.mode(s) for s in ("listening", "thinking", "speaking")],
      ["listening", "thinking", "speaking"])
check("a typed turn while muted is still a turn", au.mode("thinking", muted=True), "thinking")
rec = au.recording_of(told, NOW)
check("a meeting comes before all of it", [au.mode(s, m, rec) for s in ("idle", "speaking", "thinking")
                                           for m in (False, True)], ["recording"] * 6)
check("and paused is its own", au.mode("idle", False, dict(rec, state="paused")), "recording_paused")
check("every mode is one of the seven", {au.mode(s, m, r) for s in ("idle", "listening", "thinking", "speaking", "odd")
                                         for m in (False, True) for r in (None, rec, dict(rec, state="paused"))}
      <= set(au.MODES), True)

print("who has the microphone")
check("a turn has it while it listens", au.holder("listening"), "turn")
check("the detector has it in standby, where there is one", (au.holder("standby", wake=True), au.holder("standby")),
      ("wake", ""))
check("a meeting recorded by the house has it; one recorded by a phone has the phone's",
      (au.holder("recording", scope="house"), au.holder("recording", scope="phone")), ("session", ""))
check("nobody has it muted, thinking, speaking or paused",
      [au.holder(m, wake=True, scope="house") for m in ("muted", "thinking", "speaking", "recording_paused")], [""] * 4)

print("what is refused")
check("push-to-talk is refused while a meeting is recorded, and while it is paused",
      (au.ptt_refused("recording"), au.ptt_refused("recording_paused")), ("a meeting is being recorded",) * 2)
check("and muted", au.ptt_refused("muted"), "the microphone is muted")
check("and not otherwise", [au.ptt_refused(m) for m in ("standby", "listening", "thinking", "speaking")], [""] * 4)
check("letting go and cancelling are never refused", [au.ptt_refused(m, a) for m in au.MODES for a in ("stop", "cancel")],
      [""] * 14)
check("a turn spoken into a phone is refused during a meeting, and not for the house being muted",
      (au.heard_refused("recording"), au.heard_refused("recording_paused"), au.heard_refused("muted")),
      ("a meeting is being recorded", "a meeting is being recorded", ""))
check("he is not heard in the house during a meeting, paused or not",
      [au.may_voice(m) for m in au.MODES], [True, True, True, True, True, False, False])
check("a recording is not begun over somebody who is being listened to",
      au.may_record("listening"), "Douglas is listening to someone: try again in a moment")
check("anything else it may begin over", [au.may_record(s) for s in ("idle", "thinking", "speaking")], [""] * 3)
check("and a state nobody has written lately is not a reason", au.may_record("listening", fresh=False), "")

print("a wake word")
w = au.Wake(cooldown_s=1.5, tail_s=1.5)
check("in standby it is accepted", w.verdict("standby", 100.0), "accepted")
check("not while he listens or thinks", (w.verdict("listening", 100.5), w.verdict("thinking", 101.0)), ("busy", "busy"))
check("while he speaks it is counted and not acted on", w.verdict("speaking", 102.0), "speaking")
w.spoken(103.0)
check("nor for a moment after: the end of his own voice in the room", w.verdict("standby", 104.0), "speaking")
check("after that it is", w.verdict("standby", 104.6), "accepted")
w.over(110.0)
check("just after a listen it began has ended, it is not", w.verdict("standby", 111.0), "cooldown")
check("and then it is", w.verdict("standby", 111.6), "accepted")
check("never muted", w.verdict("muted", 120.0), "muted")
check("never during a meeting, paused or not",
      (w.verdict("recording", 121.0), w.verdict("recording_paused", 122.0)), ("recording", "recording"))
check("never where it is switched off", w.verdict("standby", 130.0, on=False), "off")
w.lost(2)
check("every one is counted, under what became of it", w.counts,
      {"heard": 14, "accepted": 3, "off": 1, "muted": 1, "recording": 2, "busy": 2, "speaking": 2, "cooldown": 1,
       "outvoiced": 2})
check("and the counts add up", sum(v for k, v in w.counts.items() if k != "heard"), w.counts["heard"])

print("one wake word, several microphones")
a = au.Arbiter(window_s=0.5, known=1)
a.offer("dougvoice", 10.0, -30.0)
check("with one microphone there is no wait", a.due(10.0), ("dougvoice", []))
check("and nothing is left over", a.due(10.1), None)
a = au.Arbiter(window_s=0.5, known=3)
a.offer("kitchen", 10.00, -32.0)
a.offer("hall", 10.20, -24.0)
check("with more, it waits for the others", a.due(10.3), None)
check("and the loudest answers, the others told nothing", a.due(10.5), ("hall", ["kitchen"]))
a.offer("kitchen", 20.0, -30.0)
a.offer("hall", 20.1, -30.0)
a.offer("study", 20.2, -41.0)
check("every microphone heard from: no more waiting; between equals, the first to hear it",
      a.due(20.2), ("kitchen", ["hall", "study"]))
a.offer("kitchen", 30.0, -30.0)
a.offer("hall", 31.0, -10.0)
check("one that comes after the window is of another utterance, and has no say in this one",
      a.due(30.6), ("kitchen", []))
a.offer("hall", 40.0, -30.0)
a.offer("hall", 40.1, -20.0)
check("one microphone hearing it twice is one microphone", a.due(40.5), ("hall", []))

print("the ring: all that standby keeps")
FMT = (16000, 2, 1)


def chunk(value: int, ms: int = 100) -> bytes:
    return array.array("h", [value] * (16 * ms)).tobytes()


r = au.Ring(seconds=2.0)
check("it begins with nothing", (r.held(), r.take()), (0.0, b""))
for i in range(50):                              # five seconds of it
    r.add(chunk(i), FMT)
check("after five seconds it holds two", r.held(), 2.0)
got = array.array("h", r.take())
check("the last two, oldest first", (len(got), got[0], got[-1]), (32000, 30, 49))
check("and taken, it holds nothing", (r.held(), r.take()), (0.0, b""))
r.add(chunk(1, 30), FMT)
r.add(chunk(2, 30), FMT)
check("less than two seconds is what there is", len(r.take()), 2 * 16 * 60)
r = au.Ring(seconds=1.0)
for i in range(30):
    r.add(chunk(i, 70), FMT)                     # chunks that do not divide into a second
got = array.array("h", r.take())
check("it is cut to the length, on a whole sample, whatever the chunks were", (len(got), got[-1]), (16000, 29))
r.add(chunk(7), FMT)
r.add(array.array("h", [9] * 4410).tobytes(), (22050, 2, 2))
check("sound of another kind is not joined to what was held", (r.fmt, len(r.take())), ((22050, 2, 2), 8820))
r.add(chunk(7), FMT)
r.clear()
check("cleared, it holds nothing", r.take(), b"")

print("is it speech, by level alone")
lv = au.Level(margin_db=10.0, least_db=-50.0)
check("a quiet room is not", [lv.speech(-58.0, 0.1) for _ in range(20)], [False] * 20)
check("a voice in it is", lv.speech(-25.0, 0.1), True)
check("and goes on being, for as long as an utterance", all(lv.speech(-25.0, 0.1) for _ in range(40)), True)
check("the quiet after it is not", lv.speech(-57.0, 0.1), False)
lv = au.Level()
for _ in range(600):
    lv.speech(-30.0, 0.1)                        # a minute of a loud room
check("a room that stays loud becomes the room", lv.speech(-30.0, 0.1), False)
check("and a voice over it is still a voice", lv.speech(-15.0, 0.1), True)
lv = au.Level()
check("nothing as quiet as a hiss is speech, whatever went before", [lv.speech(-80.0, 0.1), lv.speech(-62.0, 0.1)],
      [False, False])

print("where an utterance ends")


def run(e, flags, step=0.1):
    for i, f in enumerate(flags):
        got = e.feed(step, f)
        if got:
            return got, round((i + 1) * step, 2)
    return "", round(len(flags) * step, 2)


check("eight tenths of quiet after speech", run(au.Endpoint(), [True] * 12 + [False] * 20), ("end", 2.0))
check("a breath in the middle is not the end", run(au.Endpoint(), [True] * 10 + [False] * 6 + [True] * 10 + [False] * 20),
      ("end", 3.4))
check("nothing said in five seconds", run(au.Endpoint(), [False] * 80), ("nothing", 5.0))
check("a click is not something said", run(au.Endpoint(), [True] + [False] * 80), ("nothing", 5.0))
check("twenty seconds at most, whatever is being said", run(au.Endpoint(), [True] * 400), ("long", 20.0))
check("quiet before the first word is not the end of it", run(au.Endpoint(), [False] * 30 + [True] * 10 + [False] * 20),
      ("end", 4.8))
check("until then, nothing", run(au.Endpoint(), [True] * 10 + [False] * 5), ("", 1.5))
check("a word or two is enough to end on", run(au.Endpoint(), [True] * 3 + [False] * 20), ("end", 1.1))
check("less than that does not end it at the first pause: whoever said the word may be drawing breath",
      run(au.Endpoint(), [True] * 2 + [False] * 20 + [True] * 10 + [False] * 20), ("end", 4.0))
check("and if nothing follows it, it is taken for what was said, when silence would have been given up on",
      run(au.Endpoint(), [True] * 2 + [False] * 80), ("end", 5.0))
check("said late, it is still given its pause", run(au.Endpoint(), [False] * 47 + [True] * 2 + [False] * 20), ("end", 5.7))

print("what the screens are told")
check("standby, with the wake word on", au.shown("standby", muted=False, wake=True),
      {"mode": "standby", "mic": "wake", "muted": False, "wake": True})
out = au.shown("recording", muted=False, wake=True, scope="house", recording=rec, counts=dict(w.counts, odd="x"))
check("a meeting: that there is one, and whose microphone; not its id", out["session"],
      {"scope": "house", "state": "recording"})
check("who has the microphone", out["mic"], "session")
check("counts are numbers and nothing else", out["counts"], w.counts)
check("a mode nobody knows is not passed on", au.shown("odd", muted=True, wake=False)["mode"], "standby")

print("douglas audio tests passed" if not FAILS else f"{FAILS} FAILED")
sys.exit(1 if FAILS else 0)
