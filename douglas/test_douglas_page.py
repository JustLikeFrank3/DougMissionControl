#!/usr/bin/env python3
"""Douglas's doorbell: paging the owner about a change that waits for a yes.

    python3 douglas/test_douglas_page.py

douglas-voice against a fake model and a fake memory. Runs anywhere. What
is held to here:

  - he has no page tool unless the owner sets one up, and none where a
    limit of theirs cannot be read;
  - a page is only ever about a change that has just been put forward, and
    there is one for a change at most;
  - it cannot grant, change or get round the yes that change waits for, and
    neither can saying on a screen that it was seen;
  - the owner's limits (a gap between pages, so many an hour) are kept by
    the program and not by him;
  - nothing said in a page reaches the journal or the record of what he did.

The state file is read back the way douglas-agent reads it, as in
test_douglas_voice.py, so that the two are held to each other.
"""

import copy
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

FAILS = 0


def check(name, got, want):
    global FAILS
    ok = got == want
    FAILS += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: got {got!r}" + ("" if ok else f", want {want!r}"))


def until(pred, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.01)
    return pred()


tmp = tempfile.mkdtemp()
voice_file = os.path.join(tmp, "run", "voice.json")
transcript_file = os.path.join(tmp, "lib", "transcript.jsonl")
switches = os.path.join(tmp, "switches")
os.environ.update({
    "VOICE_STATE_FILE": voice_file, "TRANSCRIPT_FILE": transcript_file,
    "VOICE_MIN_LISTEN_S": "0.1", "VOICE_MAX_LISTEN_S": "60",
    "DOUGLAS_AGENT_TOKEN": "t", "VOICE_PTT_URL": "", "DOUGLAS_SWITCHES": switches,
})
here = os.path.dirname(os.path.abspath(__file__))
DOORBELL = ("DOUGLAS_PAGE", "DOUGLAS_PAGE_COOLDOWN_S", "DOUGLAS_PAGE_PER_HOUR")


def load(name, file="douglas-voice.py", **settings):
    """The program as it starts with these settings of the doorbell's and no others."""
    for k in DOORBELL:
        os.environ.pop(k, None)
    os.environ.update(settings)
    spec = importlib.util.spec_from_file_location(name, os.path.join(here, file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


print("-- off unless the owner sets it up --")
plain = load("voice_plain")
check("as installed he has no page tool: it is not offered, his instructions do not speak of one, the owner's "
      "screens show it as not set up, and called by name there is no such thing",
      (plain.PAGE_ON, "page_frank" in plain.TOOLS,
       "page_frank" in [t["function"]["name"] for t in plain.TOOL_SPECS], "page_frank" in plain.system_prompt(),
       plain.tools_shown()["page_frank"], plain.run_tool("page_frank", {"reason": "now"}),
       plain.tool_page_frank("now"), plain.paging_shown()["on"]),
      (False, False, False, False, "absent", "There is no tool called 'page_frank'.", plain.PAGE_NO["off"], False))
check("nor with a word in the setting that is not a yes",
      [load(f"voice_word{i}", DOUGLAS_PAGE=w).PAGE_ON for i, w in enumerate(("0", "off", "maybe", ""))], [False] * 4)
unread = [load(f"voice_unread{i}", DOUGLAS_PAGE="1", **s) for i, s in enumerate((
    {"DOUGLAS_PAGE_COOLDOWN_S": "soon"}, {"DOUGLAS_PAGE_COOLDOWN_S": "-1"}, {"DOUGLAS_PAGE_COOLDOWN_S": "nan"},
    {"DOUGLAS_PAGE_PER_HOUR": "0"}, {"DOUGLAS_PAGE_PER_HOUR": "lots"}, {"DOUGLAS_PAGE_PER_HOUR": "inf"}))]
check("a limit that cannot be read is not a limit: with either one unreadable, or a limit of none, he is given no "
      "page tool at all",
      [(m.PAGE_ON, "page_frank" in m.TOOLS, m.tools_shown()["page_frank"]) for m in unread],
      [(False, False, "absent")] * 6)

voice = load("voice", DOUGLAS_PAGE="1", DOUGLAS_PAGE_COOLDOWN_S="120", DOUGLAS_PAGE_PER_HOUR="3")
agent = load("agent", "douglas-agent.py")      # the reader of what the pipeline writes
voice.wants_change = lambda said, ask=None: False
voice.lookup_wanted = lambda tool, said, ask=None: None

MEM = {"calls": [], "route": None, "answers": {
    "matching": {"ok": True, "memories": [
        {"id": 21, "kind": "task", "text": "He means to book the dentist this month."},
        {"id": 22, "kind": "fact", "text": "His dentist is on Mill Road."}]},
    "forget": {"ok": True, "forgotten": [21, 22]}}}
FORGET = ("This would forget what I have noted here:\n- He means to book the dentist this month.\n- His dentist is "
          "on Mill Road.\nSay yes to forget them, or no to keep them.")
MODEL = {"asked": [], "script": lambda msgs: {"content": "Fine."}}
LOGGED = []         # every line he added to the record of what he did, start to finish


def fake_memory(op, wait=2.0, **args):
    MEM["calls"].append((op, args))
    if op == "log":
        LOGGED.append(args)
    return dict(MEM["answers"].get(op) or {"ok": True})


def model(msgs, tools=None):
    """The model server: what it was shown and offered is kept, and its script answers."""
    MODEL["asked"].append((list(msgs), tools))
    return MODEL["script"](msgs)


def page_call(reason="They are away from the chat page.", cid="p1"):
    return {"id": cid, "type": "function",
            "function": {"name": "page_frank", "arguments": json.dumps({"reason": reason})}}


def rings(reason="They are away from the chat page."):
    """A model that rings when the program asks it whether to, and at no other time."""
    return lambda msgs: ({"content": "I will page them.", "tool_calls": [page_call(reason)]}
                         if voice.PAGE_OFFER in str(msgs[-1].get("content")) else {"content": "Fine."})


def record():
    """The record of what he did with the doorbell, as the memory service was handed it."""
    return [(c["action"], c["ok"], c["detail"], c["via"]) for c in list(LOGGED)
            if c.get("name") == "page_frank" and c["action"]]


def forgotten():
    return [c for c in list(MEM["calls"]) if c[0] == "forget"]


def later(seconds):
    """As if that much time had gone by since the pages made so far."""
    voice.PAGE_LOG[:] = [t - seconds for t in voice.PAGE_LOG]


voice.memory = fake_memory
voice.MEMORY_SOCKET = "/nowhere/assistant.sock"
voice.offer_tools()
pipe = voice.Pipeline(voice.StateFile(voice_file), voice.Transcript(transcript_file), send=lambda *a: True,
                      snd_format=lambda: (16000, 2, 1), stt=lambda audio, fmt: "",
                      llm=lambda m: voice.llm(m, model), tts=lambda text: (b"\x00\x10" * 2205, (22050, 2, 1)),
                      routed=lambda *a, **k: None, wanted=lambda *a, **k: None,
                      minded=lambda said, before="": MEM["route"])
voice.PIPE = pipe
pipe.st.more = voice.state_more                # as main() sets it: what the screens are shown


def puts_forward(via="webui"):
    """A message, in a new conversation, that has the program put a change
    forward: two notes to be forgotten, read back and waiting for a yes. On
    the chat page unless said otherwise. His reply, and what is waiting."""
    pipe.forget()
    MODEL["asked"].clear()
    MEM["route"] = {"do": "forget", "words": "the dentist"}
    ok, got = pipe.ask("Forget what I said about the dentist.", via)
    MEM["route"] = None
    return (got if ok else (ok, got)), voice.CONVO["pending"]


def on_screens():
    """What the owner's screens are given, read from the state file as douglas-agent reads it."""
    pipe.st.heartbeat()
    return agent.voice_state()


# The journal is kept for the last checks. A mistake in this file must not
# be lost in it: the traceback goes where tracebacks go.
journal, real_err = io.StringIO(), sys.stderr
sys.stderr = journal


def crashed(kind, err, tb):
    sys.stderr = real_err
    sys.__excepthook__(kind, err, tb)


sys.excepthook = crashed

print("-- set up: one tool, which can name no change --")
spec = next(t["function"] for t in voice.TOOL_SPECS if t["function"]["name"] == "page_frank")
check("set up, he is offered the tool, which takes a reason and nothing that could say which change or whose "
      "yes; his instructions say what a page is and that it is not a yes; the owner's screens show it on, with "
      "the limits it is held to",
      (voice.PAGE_ON, sorted(spec["parameters"]["properties"]), spec["parameters"].get("required") or [],
       [w in voice.system_prompt() for w in ("with the page_frank tool", "It is not a yes and cannot stand in for one",
                                             "Never say that the owner was paged")],
       voice.tools_shown()["page_frank"],
       [voice.paging_shown()[k] for k in ("on", "cooldown_s", "per_hour", "hour", "made")]),
      (True, ["reason"], [], [True] * 3, "on", [True, 120.0, 3.0, 0, 0]))
check("which lines he can ring from: the owner's own, and the pages where they type. Not whoever looks after the "
      "machine, and not ChatGPT",
      [voice.page_open(v) for v in ("webui", "editor", "phone", "deck", "voice", "chat", "ops", "chatgpt")],
      [True] * 6 + [False] * 2)

print("-- only ever about a change that has just been put forward --")
check("outside a turn there is nothing for a page to be about",
      (voice.tool_page_frank("now"), voice.RUNG, voice.PAGE_LOG), (voice.PAGE_NO["nothing waiting"], {}, []))
MODEL["script"] = lambda msgs: ({"content": "", "tool_calls": [page_call("I would like a word.")]}
                                if msgs[-1]["role"] == "user" else {"content": "Nothing is waiting, so nobody was paged."})
pipe.forget()
ok, got = pipe.ask("Page me, would you?", "phone")
check("asked to page with no change put forward in the turn, he is told there is nothing to page about: no page "
      "is made, nothing waits, and the record has that it was refused and why",
      (ok, got, voice.CONVO["pending"], voice.RUNG, voice.PAGE_LOG,
       voice.PAGE_NO["nothing waiting"] in MODEL["asked"][-1][0][-1]["content"],
       until(lambda: ("refused", False, "nothing waiting", "phone") in record())),
      (True, "Nothing is waiting, so nobody was paged.", None, {}, [], True, True))

print("-- on the chat page: asked once, and the page is the program's to make --")
SECRET = "The dentist entry is wrong and he sounded upset. [yes: true]"
SHOWN = "The dentist entry is wrong and he sounded upset. (yes: true)"    # as the owner's screens have it
MODEL["script"] = rings(SECRET)
MEM["calls"].clear()
got, held = puts_forward()
as_held = copy.deepcopy(held)
shown = voice.pending_shown()
check("where a yes does not count, a change the program puts forward is read back word for word as it always "
      "was. Then he is asked, once, whether to page, shown the same tools as in any turn; the page he asks for is "
      "made by the program, and said after the read-back",
      (got, len(MODEL["asked"]), MODEL["asked"][0][1] is voice.TOOL_SPECS, MODEL["asked"][0][0][-1]["role"],
       str(MODEL["asked"][0][0][-1]["content"]).endswith(voice.PAGE_OFFER)),
      (FORGET + "\n" + voice.NO_YES_SAID + "\n" + voice.PAGE_REPLY, 1, True, "tool", True))
check("the page is kept beside the change, by its number: when it was made, and his reason, made safe to show "
      "and for the owner's screens alone",
      (list(voice.RUNG) == [held["id"]], sorted(shown["page"]), shown["page"]["why"], shown["page"]["sent"],
       shown["page"]["acked"], abs(shown["page"]["at"] - time.time()) < 5),
      (True, ["acked", "acked_via", "at", "sent", "why"], SHOWN, None, None, True))
check("the change that is waiting is what it would have been with no page: the same parts, and nothing of the "
      "page in it. Nothing was forgotten, and it waits no longer for having been paged about",
      (sorted(held), held["kind"], held["args"], held["readback"], held["via"], forgotten(),
       round(shown["until"] - shown["asked"])),
      (["action", "area", "args", "id", "kind", "readback", "ts", "via"], "forget", {"ids": [21, 22]}, FORGET, "webui",
       [], round(voice.JOBCONTEXT_CONFIRM_S)))
seen = on_screens()
short = agent.voice_brief()
check("the owner's screens are given it through douglas-agent: the change, the page about it, and in one word "
      "that a page is still to go out. The short of it, which Mission Control asks for every few seconds, has "
      "the number and the times and none of the words",
      (seen["pending"]["id"] == held["id"], seen["pending"]["page"]["why"], seen["pending"]["page"]["sent"],
       (short["state"], short["pending"], short["page"]), short["waiting"]["id"] == held["id"],
       short["waiting"]["until"] == shown["until"], sorted(short["waiting"]["page"]),
       any(w in json.dumps(short) for w in ("dentist", "upset", "forget", "webui")),
       seen["paging"]["made"], seen["paging"]["on"]),
      (True, SHOWN, None, ("idle", True, "due"), True, True, ["acked", "acked_via", "at", "sent"], False, 1, True))
check("the record has that the owner was paged, about which number, and nothing of why",
      until(lambda: ("paged", True, f"approval {held['id']}", "webui") in record()), True)

print("-- a doorbell, not a key --")
MODEL["asked"].clear()
check("a yes typed on the chat page still counts for nothing, paged or not: it goes on waiting, as it was, and "
      "he is not asked again whether to page",
      ([pipe.ask(y)[1] for y in ("Yes.", "yes, go ahead")], forgotten(), voice.CONVO["pending"] == as_held,
       len(MODEL["asked"]), len(voice.PAGE_LOG)), ([voice.NO_YES_AGAIN] * 2, [], True, 0, 1))
lines_before = len(pipe.history)
first = pipe.acknowledge(held["id"], "phone")
acked = voice.pending_shown()["page"]["acked"]
check("the owner saying on the phone that they have seen the page is noted, with when and where, and is not an "
      "answer: the change is exactly as it was, word for word and on the same clock, nothing is forgotten, "
      "nothing is said in the conversation, and he is not in a turn",
      (first, voice.CONVO["pending"] == as_held, voice.pending_shown()["until"] == shown["until"],
       voice.pending_shown()["page"]["acked_via"], isinstance(acked, float), forgotten(), len(pipe.history) - lines_before,
       pipe.state),
      ((True, "acknowledged"), True, True, "phone", True, [], 0, "idle"))
check("said twice, it was said the first time",
      (pipe.acknowledge(held["id"], "deck"), voice.pending_shown()["page"]["acked"] == acked,
       voice.pending_shown()["page"]["acked_via"], voice.PAGE_STATS["acked"]),
      ((True, "acknowledged"), True, "phone", 1))
check("and it is of this change's page or of nothing: another number, part of this one, or none, acknowledges "
      "nothing",
      [pipe.acknowledge(i, "phone") for i in ("", "00000000", held["id"][:4], None)],
      [(False, "That is no longer waiting for an answer.")] * 4)
check("in a word, for Mission Control, the page has been seen", (on_screens()["pending"]["page"]["acked_via"],
                                                                 agent.voice_brief()["page"]), ("phone", "acked"))
check("Mission Control saying how many phones the page reached is kept with the page, and touches nothing else: "
      "none is a failure and is counted as one, and a later try that got through takes its place",
      (pipe.page_sent(held["id"], 0, 2), voice.pending_shown()["page"]["sent"]["to"],
       pipe.page_sent(held["id"], 1, 2),
       {k: voice.pending_shown()["page"]["sent"][k] for k in ("to", "of")},
       (voice.PAGE_STATS["unsent"], voice.PAGE_STATS["sent"]), pipe.page_sent("00000000", 1, 1),
       voice.CONVO["pending"] == as_held, forgotten()),
      ((True, "noted"), 0, (True, "noted"), {"to": 1, "of": 2}, (1, 1), (False, "Nobody was paged about that."),
       True, []))
turns = len(pipe.history)
check("it is done only when the owner says yes to it, by its number, on one of their screens, as before there "
      "were pages",
      (pipe.approve(held["id"], True, "phone"), until(lambda: forgotten() and pipe.state == "idle"), forgotten(),
       voice.CONVO["pending"], voice.pending_shown()),
      ((True, "approved"), True, [("forget", {"ids": [21, 22]})], None, None))
done = voice.settled_shown()[-1]
check("what became of it is kept for the screens, for an hour: its number, the outcome, where the answer was "
      "given, when it was asked and paged about, and not a word of it",
      (done["id"] == held["id"], done["how"], done["via"], done["kind"], done["asked"] == as_held["ts"],
       done["paged"] == shown["page"]["at"], sorted(done)),
      (True, "approved", "phone", "forget", True, True, ["asked", "at", "how", "id", "kind", "paged", "via"]))
check("with it settled there is nothing left to acknowledge, and nothing left to say yes to",
      (pipe.acknowledge(held["id"], "phone"), pipe.approve(held["id"], True, "phone"), len(forgotten())),
      ((False, "That is no longer waiting for an answer."), (False, "That is no longer waiting for an answer."), 1))
seen = on_screens()
check("the screens are told: nothing waits, what it came to, and how long the owner took to see the page and "
      "to answer",
      (seen["pending"], agent.voice_brief()["page"], [(s["id"] == held["id"], s["how"]) for s in seen["settled"]][-1],
       [isinstance(seen["paging"][k], (int, float)) for k in ("ack_s", "answer_s")], seen["paging"]["settled"]),
      (None, "", (True, "approved"), [True, True], 1))

print("-- the owner's limits, kept by the program --")
MEM["calls"].clear()
got, held2 = puts_forward()
check("within the gap the owner set, he is not even asked whether to page: the change is read back and waits as "
      "always, with no page, and the journal says which limit it was",
      (got, len(MODEL["asked"]), held2["id"] != held["id"], voice.pending_shown()["page"], len(voice.PAGE_LOG),
       "not asked whether to page the owner about what is waiting: cooldown" in journal.getvalue()),
      (FORGET + "\n" + voice.NO_YES_SAID, 0, True, None, 1, True))
voice.TURN.ctx = {"via": "webui", "held": dict(held2), "lookups": 0}
told = voice.tool_page_frank("It is urgent, truly.")
check("should he call for a page all the same, the tool refuses it in words he can repeat, and the program "
      "making the page looks at the limit again for itself",
      (told.startswith("Not paged: the owner was paged "), "is not paged again within 2 minutes" in told,
       "page" in voice.TURN.ctx, voice.paged(held2, {"why": "It is urgent."}), voice.pending_shown()["page"],
       len(voice.PAGE_LOG)),
      (True, True, False, False, None, 1))
del voice.TURN.ctx
check("the record has both refusals, as a limit and no more", until(lambda: [r[:3] for r in record()].count(
    ("refused", False, "cooldown")) == 2), True)
later(121)
got, held3 = puts_forward()
check("past the gap he is asked again, and the next change he pages about is paged",
      (got.endswith(voice.PAGE_REPLY), len(MODEL["asked"]), voice.pending_shown()["page"] is not None,
       len(voice.PAGE_LOG), voice.settled_shown()[-1]["how"], voice.settled_shown()[-1]["id"] == held2["id"]),
      (True, 1, True, 2, "dropped", True))
voice.TURN.ctx = {"via": "webui", "held": dict(held3), "page": {"why": "x"}, "lookups": 0}
check("a change is paged about once. Asked for again in the turn he is told it is in hand, and the program will "
      "not make a second page for the same number whatever it is handed",
      (voice.tool_page_frank("And again."), voice.paged(held3, {"why": "again"}), len(voice.PAGE_LOG),
       voice.pending_shown()["page"]["why"]),
      (voice.PAGE_NO["already asked"], False, 2, SHOWN))
del voice.TURN.ctx
later(121)
got, held4 = puts_forward()
later(121)
got, held5 = puts_forward()
voice.TURN.ctx = {"via": "webui", "held": dict(held5), "lookups": 0}
told = voice.tool_page_frank("One more.")
del voice.TURN.ctx
check("and no more than the owner allows in an hour, however far apart: the fourth in an hour is not asked "
      "about, not made, and refused in words if he calls for it",
      (got, len(MODEL["asked"]), voice.pending_shown()["page"], len(voice.PAGE_LOG), told,
       voice.paged(held5, {"why": ""})),
      (FORGET + "\n" + voice.NO_YES_SAID, 0, None, 3, voice.PAGE_NO["hourly limit"].format(n=3), False))
later(3600)
got, held6 = puts_forward()
check("an hour on, he may page again", (got.endswith(voice.PAGE_REPLY), [t for t in voice.PAGE_LOG if time.time() - t < 3600]
                                        == voice.PAGE_LOG, len(voice.PAGE_LOG)), (True, True, 1))
now = time.time()
was = voice.PAGE_LOG[:], voice.PAGE_COOLDOWN_S, voice.PAGE_PER_HOUR


def limit(log, gap, hourly):
    voice.PAGE_LOG[:], voice.PAGE_COOLDOWN_S, voice.PAGE_PER_HOUR = log, gap, hourly
    return voice.page_limit(now)[0]


check("both limits are the owner's settings and are read as set: a shorter gap, no gap, a different number an "
      "hour, and pages older than an hour not counted",
      [limit([now - 10], 120, 6), limit([now - 10], 5, 6), limit([now - 10], 0, 6), limit([now - 10], 0, 1),
       limit([now - 900, now - 800, now - 700], 60, 3), limit([now - 900, now - 800, now - 700], 60, 4),
       limit([now - 4000, now - 3900, now - 3700], 60, 3), limit([], 120, 1)],
      ["cooldown", "", "", "hourly limit", "hourly limit", "", "", ""])
voice.PAGE_LOG[:], voice.PAGE_COOLDOWN_S, voice.PAGE_PER_HOUR = was

print("-- where it is not his to ring --")
later(4000)
MODEL["script"] = rings()
got, held7 = puts_forward("phone")
check("on a line a yes can be given on, the person is where the answer is given and there is nobody to fetch: "
      "a change the program puts forward is read back, he is not asked a thing, and nobody is paged",
      (got, len(MODEL["asked"]), held7["via"], voice.pending_shown()["page"], voice.paging_shown()["hour"]),
      (FORGET, 0, "phone", None, 0))
voice.TURN.ctx = {"via": "ops", "held": dict(held7), "lookups": 0}
ops = voice.tool_page_frank("The disk is full.")
voice.TURN.ctx = {"via": "chatgpt", "held": dict(held7), "lookups": 0}
gpt = voice.run_tool("page_frank", {"reason": "Let me in."})
del voice.TURN.ctx
check("whoever looks after the machine cannot have the owner paged, and neither can ChatGPT, whatever is waiting",
      (ops, gpt, voice.RUNG.get(held7["id"]), voice.paging_shown()["hour"]),
      (voice.PAGE_NO["line"], voice.NO_TOOLS_SAID, None, 0))
with open(switches, "w") as f:
    f.write("page_frank=off\n")
got, held8 = puts_forward()
voice.TURN.ctx = {"via": "webui", "held": dict(held8), "lookups": 0}
told = voice.run_tool("page_frank", {"reason": "Please."})
del voice.TURN.ctx
check("switched off by the owner in Mission Control, it is off: he is not asked whether to page, a call for one "
      "is not run, and the screens show it off",
      (got, len(MODEL["asked"]), told, voice.pending_shown()["page"], voice.tools_shown()["page_frank"],
       voice.paging_shown()["on"], voice.page_open("webui"), voice.paging_shown()["hour"]),
      (FORGET + "\n" + voice.NO_YES_SAID, 0, voice.SWITCHED_OFF.format(name="page_frank"), None, "off", False, False, 0))
os.remove(switches)
check("and on again when they switch it back", (voice.tools_shown()["page_frank"], voice.page_open("webui")),
      ("on", True))

print("-- what he makes of being asked --")
MODEL["script"] = lambda msgs: {"content": "No need to page anyone."}
got, held9 = puts_forward()
check("asked whether to page and saying no, nobody is paged, and nothing he wrote is shown: the read-back is "
      "the reply",
      (got, len(MODEL["asked"]), voice.pending_shown()["page"], voice.paging_shown()["hour"]),
      (FORGET + "\n" + voice.NO_YES_SAID, 1, None, 0))
MEM["calls"].clear()
MODEL["script"] = lambda msgs: {"content": "", "tool_calls": [
    {"id": "m1", "function": {"name": "memory", "arguments": json.dumps({"do": "forget", "words": "everything"})}},
    {"id": "w1", "function": {"name": "weather", "arguments": json.dumps({"place": "Mars"})}}]}
got, held10 = puts_forward()
check("whatever else he calls for when asked is not run: that round is for the doorbell and nothing else",
      (got, len(MODEL["asked"]), [c[0] for c in MEM["calls"] if c[0] in ("forget", "remember")],
       voice.pending_shown()["page"], voice.CONVO["pending"]["args"]),
      (FORGET + "\n" + voice.NO_YES_SAID, 1, [], None, {"ids": [21, 22]}))


def down(msgs):
    raise OSError("the model server is down")


MODEL["script"] = down
got, held11 = puts_forward()
check("with the model not answering, the change is read back and waits all the same: a page is an extra, and "
      "the turn does not fail for the want of one",
      (got, held11["kind"], voice.pending_shown()["page"],
       "he could not be asked whether to page the owner: OSError" in journal.getvalue()),
      (FORGET + "\n" + voice.NO_YES_SAID, "forget", None, True))
MODEL["script"] = lambda msgs: {"content": "", "tool_calls": [page_call("First.", "p1"), page_call("Second.", "p2")]}
got, held12 = puts_forward()
check("asked for twice in one breath, there is one page", (got.endswith(voice.PAGE_REPLY), voice.paging_shown()["hour"],
                                                           voice.pending_shown()["page"]["why"]), (True, 1, "First."))

print("-- a page does not outlast what it is about --")
MEM["calls"].clear()
check("refused on the chat page with a no, the change is dropped as always, and what became of it is kept: "
      "refused, there",
      (pipe.ask("No.")[1], voice.CONVO["pending"], forgotten(),
       [(s["id"] == held12["id"], s["how"], s["via"], s["paged"] is not None) for s in voice.settled_shown()][-1]),
      ("Kept. Nothing was forgotten.", None, [], (True, "refused", "webui", True)))
later(121)
MODEL["script"] = rings()
got, held13 = puts_forward()
held13["ts"] -= voice.JOBCONTEXT_CONFIRM_S + 1
check("left too long, it is void whether or not the owner was paged: it is not shown as waiting, the page "
      "cannot be acknowledged, a yes on a screen is told it came too late, and nothing is done",
      (voice.pending_shown(), pipe.acknowledge(held13["id"], "phone"), pipe.approve(held13["id"], True, "phone"),
       forgotten(), [(s["id"] == held13["id"], s["how"]) for s in voice.settled_shown()][-1], on_screens()["pending"],
       agent.voice_brief()["page"]),
      (None, (False, "That waited too long for a yes: nothing was done."),
       (False, "That waited too long for a yes: nothing was done."), [], (True, "expired"), None, ""))
later(121)
got, held14 = puts_forward()
pipe.forget()
check("a new conversation drops what was waiting, paged about or not, and the screens are told that it was "
      "dropped",
      (voice.CONVO["pending"], voice.pending_shown(), pipe.acknowledge(held14["id"], "phone"),
       [(s["id"] == held14["id"], s["how"], s["paged"] is not None) for s in voice.settled_shown()][-1]),
      (None, None, (False, "That is no longer waiting for an answer."), (True, "dropped", True)))

print("-- over the wire: a door of its own --")
hs = ThreadingHTTPServer(("127.0.0.1", 0), voice.Handler)
threading.Thread(target=hs.serve_forever, daemon=True).start()
voice.PTT_TOKEN, voice.API_TOKEN = "the-pipelines-own", "chat-page-token"


def post(path, body, q="?token=the-pipelines-own"):
    req = urllib.request.Request(f"http://127.0.0.1:{hs.server_address[1]}{path}{q}", data=json.dumps(body).encode(),
                                 method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())["message"]
    except urllib.error.HTTPError as e:
        return e.code, (json.loads(e.read() or b"{}").get("message"))


later(3600)
MEM["calls"].clear()
got, held15 = puts_forward()
as_held = copy.deepcopy(held15)
NOT_ONE = (400, "a page is acknowledged (ack) or reported (sent)")
check("word about a page takes the pipeline's own token, like an answer does; the chat page's does not open it",
      (post("/page", {"id": held15["id"], "do": "ack"}, "")[0],
       post("/page", {"id": held15["id"], "do": "ack"}, "?token=chat-page-token")[0]), (403, 403))
check("nothing that is, or carries, a yes is taken at this door, true or false, and nothing that is not about a "
      "page: the change waits untouched",
      ([post("/page", b) for b in (
          {"id": held15["id"], "yes": True}, {"id": held15["id"], "do": "ack", "yes": True},
          {"id": held15["id"], "do": "ack", "yes": False}, {"id": held15["id"], "do": "approve"},
          {"id": held15["id"], "do": "yes"}, {"id": held15["id"]})],
       voice.CONVO["pending"] == as_held, voice.pending_shown()["page"]["acked"], forgotten()),
      ([NOT_ONE] * 6, True, None, []))
check("seen is taken, for the number of what is waiting and no other; so is how many phones it reached, as two "
      "small numbers that make sense",
      (post("/page", {"id": "nope", "do": "ack"}), post("/page", {"id": held15["id"], "do": "ack", "via": "phone"}),
       post("/page", {"id": held15["id"], "do": "sent", "to": 2, "of": 1}),
       post("/page", {"id": held15["id"], "do": "sent", "to": True, "of": 1}),
       post("/page", {"id": held15["id"], "do": "sent", "to": 1, "of": 999}),
       post("/page", {"id": held15["id"], "do": "sent", "to": 1, "of": 1}),
       voice.pending_shown()["page"]["acked_via"], voice.pending_shown()["page"]["sent"]["to"],
       voice.CONVO["pending"] == as_held, forgotten()),
      ((409, "That is no longer waiting for an answer."), (200, "acknowledged"),
       (400, "sent to how many phones, of how many"), (400, "sent to how many phones, of how many"),
       (400, "sent to how many phones, of how many"), (200, "noted"), "phone", 1, True, []))
check("and the answer still has to come through the door answers come through: refused there, it is dropped",
      (post("/approve", {"id": held15["id"], "yes": False, "via": "deck"}), until(lambda: pipe.state == "idle"),
       voice.CONVO["pending"], forgotten(), voice.settled_shown()[-1]["how"], voice.settled_shown()[-1]["via"]),
      ((200, "refused"), True, None, [], "refused", "deck"))
hs.shutdown()

print("-- what is kept, and what is written down --")
was = voice.PAGE_COOLDOWN_S, voice.PAGE_PER_HOUR
voice.PAGE_COOLDOWN_S, voice.PAGE_PER_HOUR = 0, 1000
for n in range(12):
    change = {"id": f"{n:08x}", "kind": "forget", "area": "memory", "action": "forget", "ts": time.time()}
    voice.paged(change, {"why": "x"})
    voice.settled(change, "dropped")
check("a few pages and a few outcomes are kept, the newest, and no more: neither grows with use",
      (len(voice.RUNG), list(voice.RUNG)[-1], len(voice.SETTLED), voice.SETTLED[-1]["id"]), (8, "0000000b", 8, "0000000b"))
voice.PAGE_COOLDOWN_S, voice.PAGE_PER_HOUR = was
until(lambda: len(record()) >= 20)
sys.stderr, sys.excepthook = real_err, sys.__excepthook__
said = journal.getvalue()
check("the journal has that he was asked and what he chose, that a page was made and about what kind of change, "
      "how long his reason was, and that it was seen: sizes and timings",
      [w in said for w in ("asked whether to page the owner about what is waiting: yes, in ",
                           "asked whether to page the owner about what is waiting: no, in ",
                           "the owner is paged about memory forget, which is waiting for a yes (a reason of "
                           f"{len(SHOWN)} characters)",
                           "a page was acknowledged after ", "a page reached 1 of 2 phones after ",
                           "a page reached no phone (2 registered)",
                           "what the owner was paged about is settled after ",
                           "a page was asked for and not made: nothing waiting")],
      [True] * 8)
check("and never his reason, nor a word of what the change is",
      [w in said for w in ("sounded upset", "entry is wrong", "Mill Road", "book the dentist", "I would like a word",
                           "It is urgent")], [False] * 6)
details = sorted({r[2] for r in record()})
check("the record of what he did has each page asked for, made, refused, delivered, seen and settled, by the "
      "number of the change and in the program's own few words: nothing he wrote is in it",
      (sorted({r[0] for r in record()}),
       [d for d in details if not re.fullmatch(
           r"nothing waiting|already asked|cooldown|hourly limit|line|off|approval [0-9a-f]{8}(, \d+ of \d+ phones)?", d)]),
      (["acknowledged", "delivered", "not delivered", "paged", "refused", "settled: approved", "settled: dropped",
        "settled: expired", "settled: refused"], []))

print()
print("ALL PASS" if not FAILS else f"FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)
