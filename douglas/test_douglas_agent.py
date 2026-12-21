#!/usr/bin/env python3
"""douglas-agent against a fake /proc, /sys and llama.cpp. Runs anywhere.

    python3 douglas/test_douglas_agent.py
"""

import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

FAILS = 0


def check(name, got, want):
    global FAILS
    ok = got == want
    FAILS += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: got {got!r}" + ("" if ok else f", want {want!r}"))


def write(root, rel, text):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        f.write(text)


# ── a fake llama.cpp, whose /health answer the test controls ──────────────
LLAMA = {"health": 200, "model": {}, "props": {}, "slots": None}


class Llama(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):  # noqa: N802
        if self.path == "/health":
            code, body = LLAMA["health"], b'{"status":"ok"}'
        elif self.path == "/v1/models":
            code, body = 200, json.dumps({"data": [{"id": "/models/Qwen3-235B-A22B-Q3_K_M.gguf", **LLAMA["model"]}]}).encode()
        elif self.path == "/props":
            code, body = 200, json.dumps(dict({"default_generation_settings": {"n_ctx": 32768}}, **LLAMA["props"])).encode()
        elif self.path == "/slots" and LLAMA["slots"] is not None:
            code, body = 200, json.dumps(LLAMA["slots"]).encode()
        elif self.path == "/metrics":
            code, body = 200, (b"# HELP x\nllamacpp:prompt_tokens_seconds 412.5\n"
                               b"llamacpp:predicted_tokens_seconds 23.25\n"
                               b"llamacpp:requests_processing 1\nllamacpp:requests_deferred 0\n")
        else:
            code, body = 404, b""
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


srv = HTTPServer(("127.0.0.1", 0), Llama)
threading.Thread(target=srv.serve_forever, daemon=True).start()

tmp = tempfile.mkdtemp()
proc, sysfs = os.path.join(tmp, "proc"), os.path.join(tmp, "sys")
write(proc, "stat", "cpu  100 0 100 800 0 0 0 0 0 0\n")
write(proc, "meminfo", "MemTotal:       134217728 kB\nMemAvailable:    67108864 kB\n")
write(proc, "uptime", "3600.5 7000.0\n")
card = "class/drm/card1/device"
write(sysfs, f"{card}/vendor", "0x1002\n")
write(sysfs, f"{card}/gpu_busy_percent", "37\n")
write(sysfs, f"{card}/mem_info_vram_used", str(512 << 20))
write(sysfs, f"{card}/mem_info_vram_total", str(512 << 20))
write(sysfs, f"{card}/mem_info_gtt_used", str(80 << 30))
write(sysfs, f"{card}/mem_info_gtt_total", str(110 << 30))
write(sysfs, "class/hwmon/hwmon0/name", "amdgpu\n")
write(sysfs, "class/hwmon/hwmon0/power1_average", "98500000\n")
write(sysfs, "class/hwmon/hwmon0/temp1_input", "61000\n")
write(sysfs, "class/hwmon/hwmon1/name", "k10temp\n")
write(sysfs, "class/hwmon/hwmon1/temp1_input", "72500\n")
voice_file = os.path.join(tmp, "voice.json")
transcript_file = os.path.join(tmp, "transcript.jsonl")

os.environ.update({
    "PROCFS_ROOT": proc, "SYSFS_ROOT": sysfs,
    "LLM_URL": f"http://127.0.0.1:{srv.server_address[1]}",
    "VOICE_STATE_FILE": voice_file, "TRANSCRIPT_FILE": transcript_file,
    "TRANSCRIPT_TURNS": "3", "DOUGLAS_AGENT_TOKEN": "t", "VOICE_PTT_URL": "",
})
here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("agent", os.path.join(here, "douglas-agent.py"))
agent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent)

print("-- machine --")
h = agent.host_metrics()
check("cpu first sample is None, not 0", h["cpu_pct"], None)
write(proc, "stat", "cpu  200 0 200 900 0 0 0 0 0 0\n")
check("cpu busy over the interval", agent.host_metrics()["cpu_pct"], 66.7)
check("mem used = total - available", h["mem_used_bytes"], 64 << 30)
check("k10temp preferred over amdgpu edge", h["temp_c"], 72.5)
check("socket power in watts", h["power_w"], 98.5)
g = agent.gpu_metrics()
check("gpu busy", g["busy_pct"], 37)
check("gtt reported", g["gtt_used_bytes"], 80 << 30)

print("-- model server --")
m = agent.llm_metrics()
check("running", m["state"], "running")
check("model stem", m["model"], "Qwen3-235B-A22B-Q3_K_M")
check("context", m["ctx"], 32768)
check("gen tok/s", m["gen_tps"], 23.25)
check("requests processing", m["processing"], 1)
LLAMA["health"] = 503
check("503 reads as loading", agent.llm_metrics()["state"], "loading")
LLAMA["health"] = 500
check("other errors read as stopped", agent.llm_metrics()["state"], "stopped")

print("-- conversation --")
check("no state file = absent", agent.voice_state()["state"], "absent")
with open(voice_file, "w") as f:
    json.dump({"state": "listening", "satellite": True, "ts": time.time() - 300}, f)
check("stale heartbeat = absent", agent.voice_state()["state"], "absent")
with open(voice_file, "w") as f:
    json.dump({"state": "listening", "satellite": True, "ts": time.time()}, f)
check("fresh heartbeat", agent.voice_state()["state"], "listening")
check("in brief, for a face to follow: one word and no more",
      agent.voice_brief(), {"state": "listening", "line": "", "pending": False, "page": "", "waiting": None})

print("-- at work: a tool in use, and a turn in the owner's own conversation --")


def at_work(file=None, owner=None):
    """What /voice says of it, with this in the pipeline's state file and this owner's conversation."""
    with open(voice_file, "w") as f:
        json.dump(dict({"state": "thinking", "line": "deck", "satellite": True, "ts": time.time()}, **(file or {})), f)
    was, agent._owner_conversation = agent._owner_conversation, owner
    try:
        got = agent.voice_brief()
    finally:
        agent._owner_conversation = was
    return {k: got[k] for k in ("tool", "tool_uses", "owner_turn") if k in got}, got["state"], got["line"]


class Conversation:
    def __init__(self, **said):
        self.said, self.asked = said, 0

    def at_work(self):
        self.asked += 1
        if self.said.get("fails"):
            raise RuntimeError("no")
        return self.said


check("with neither, /voice says nothing of it", at_work(), ({}, "thinking", "deck"))
check("a tool in use in the pipeline, and how many have been", at_work({"tool": True, "tool_uses": 7}),
      ({"tool": True, "tool_uses": 7}, "thinking", "deck"))
check("one that is over leaves the count", at_work({"tool_uses": 8}), ({"tool_uses": 8}, "thinking", "deck"))
check("only in the shape they are known to have",
      [at_work(f)[0] for f in ({"tool": "search"}, {"tool": 1}, {"tool_uses": "7"}, {"tool_uses": True},
                               {"tool_uses": -3}, {"tool_uses": 2.5}, {"tool_uses": 10**12},
                               {"tool": {"name": "search", "args": {"q": "zephyrine"}}})], [{}] * 8)
asking = Conversation(turn=True, tool=False, tool_uses=0)
check("a turn in the owner's conversation is said, and the pipeline's word and line are left as they are",
      at_work({"state": "idle", "line": ""}, asking), ({"owner_turn": True}, "idle", ""))
check("a tool in use there, and the two counts are one count",
      at_work({"state": "idle", "line": "", "tool_uses": 4}, Conversation(turn=True, tool=True, tool_uses=3)),
      ({"tool": True, "tool_uses": 7, "owner_turn": True}, "idle", ""))
check("an owner's conversation that is doing nothing says nothing",
      at_work({"state": "idle", "line": ""}, Conversation(turn=False, tool=False, tool_uses=0)), ({}, "idle", ""))
check("one that cannot say, or says it in another shape, counts as doing nothing",
      [at_work({"state": "idle", "line": ""}, c)[0] for c in (
          Conversation(fails=True), Conversation(turn="thinking", tool="search", tool_uses="3"),
          Conversation(turn=1, tool=1, tool_uses=True), Conversation())], [{}] * 4)
check("nothing of a turn but that it is one: no key beside those three",
      sorted(set(agent.voice_brief()) - {"state", "line", "pending", "page", "waiting"}), [])
agent._owner_conversation = None
agent.voice_brief()
check("asking never starts the owner's conversation", agent._owner_conversation, None)
with open(voice_file, "w") as f:
    json.dump({"state": "listening", "satellite": True, "ts": time.time()}, f)

for until, want in ((time.time() + 3, True), (time.time() - 1, False)):
    with open(voice_file, "w") as f:
        json.dump({"state": "idle", "ts": time.time(), "avatar_error_until": until}, f)
    check("avatar error is transient and leaves operational state idle",
          (agent.voice_brief()["state"], bool(agent.voice_brief().get("avatar_error"))), ("idle", want))


for state, outcome, age, want in (("done","complete",1,True), ("done","partial",1,False),
                                  ("failed","complete",1,False), ("done","complete",5,False)):
    now = time.time()
    with open(voice_file, "w") as f:
        json.dump({"ts":now,"state":"idle","job":{"running":False,"ended":now-age,
                   "report":{"id":"fixture","state":state,"outcome":outcome}}}, f)
    check("completion uses a fresh successful ledger outcome", bool(agent.voice_brief().get("completed")), want)


now = time.time()
check("how a job stands for a face, in one word: running; done or failed for a few seconds after it ends; "
      "a job stopped or only partly done is nothing",
      [agent.job_word(j, now) for j in (
          {"running": True}, {"running": False, "ended": now - 1, "report": {"state": "done", "outcome": "complete"}},
          {"running": False, "ended": now - 1, "report": {"state": "failed"}},
          {"running": False, "ended": now - 1, "report": {"state": "done", "outcome": "unmet"}},
          {"running": False, "ended": now - 1, "report": {"state": "stopped"}},
          {"running": False, "ended": now - 1, "report": {"state": "done", "outcome": "partial"}},
          {"running": False, "ended": now - 9, "report": {"state": "failed"}}, None)],
      ["running", "done", "failed", "failed", "", "", "", ""])


def brief_expression(word, until):
    with open(voice_file, "w") as f:
        json.dump({"state": "idle", "ts": time.time(), "expression": word, "expression_until": until}, f)
    return agent.voice_brief().get("expression")


check("a cue for his face is one known word, and only while it lasts (never past 15 s ahead)",
      [brief_expression(w, time.time() + u) for w, u in
       (("amused", 5), ("amused", -1), ("amused", 60), ("furious", 5), ("<amused>", 5), (["amused"], 5))],
      ["amused", None, None, None, None, None])


motion_file = voice_file + ".motion"
for age, steps, valid in ((.03,"08",True),(.20,"08",False),(0,"09",False)):
    with open(motion_file,"w") as f:
        json.dump({"start":time.monotonic()-age,"steps":steps,"turn":"fixture"},f)
    cue = agent.avatar_motion()
    check("only current, bounded jaw steps reach the satellite",bool(cue),valid)
os.unlink(motion_file)
check("an interrupted cue is gone",agent.avatar_motion(),{})


def brief_line(line):
    with open(voice_file, "w") as f:
        json.dump({"state": "thinking", "line": line, "satellite": True, "ts": time.time()}, f)
    return agent.voice_brief()["line"], agent.voice_state()["line"]


check("which line the turn in hand came in on goes with it, for a screen in the house to know whose turn it is",
      [brief_line(l) for l in ("editor", "voice")], [("editor", "editor"), ("voice", "voice")])
check("what is not a short word is no line", [brief_line(l)[0] for l in ("The Editor!", 7, ["editor"], "x" * 40, None)],
      [""] * 5)


def with_handed(handed, pending=None, settled=None):
    with open(voice_file, "w") as f:
        json.dump({"state": "idle", "satellite": True, "ts": time.time(), "handed": handed, "pending": pending,
                   "settled": settled or []}, f)
    return agent.voice_state(), agent.voice_brief()


HAS = {"id": "c0ffee11", "asked": 1000.0, "until": 1600.0, "calls": 2, "page": None,
       "tools": ["run_terminal_command"], "text": "pytest -q"}
full, brief = with_handed(HAS)
check("what his code editor has of his and has not come back with is passed on in the shape it is known to "
      "have: a number, since when, until when, how many calls, the page. Nothing else that came with it",
      full["handed"], {"id": "c0ffee11", "asked": 1000.0, "until": 1600.0, "calls": 2, "page": None})
check("in brief it is told of as what it is, and not as a change: nothing is pending",
      brief, {"state": "idle", "line": "", "pending": False, "page": "",
              "waiting": {"id": "c0ffee11", "asked": 1000.0, "until": 1600.0, "page": None, "what": "editor"}})
rung = dict(HAS, page={"at": 1090.0, "why": "", "sent": {"to": 1, "of": 1, "at": 1091.0}, "acked": None,
                       "acked_via": ""})
check("with a page about it, how the page stands is said in the same word as for any page",
      [with_handed(dict(HAS, page=dict(rung["page"], **over)))[1]["page"]
       for over in ({"sent": None}, {}, {"acked": 1100.0, "acked_via": "phone"})], ["due", "sent", "acked"])
CHANGE = {"id": "a1b2c3d4", "kind": "forget", "via": "phone", "text": "This would forget 2 things.",
          "asked": 1050.0, "until": 1230.0, "page": None}
full, brief = with_handed(rung, CHANGE)
check("a change that waits for a yes comes first, since it can be answered on a screen: the short of it is the "
      "change's, and the full state has both",
      (brief["pending"], brief["page"], brief["waiting"], full["handed"]["id"], full["pending"]["id"]),
      (True, "", {"id": "a1b2c3d4", "asked": 1050.0, "until": 1230.0, "page": None}, "c0ffee11", "a1b2c3d4"))
check("what is not in that shape is nothing: no number, a number that is not one, or not a thing at all",
      [with_handed(h)[0]["handed"] for h in ({}, {"id": ""}, {"id": 7, "calls": 2}, "c0ffee11", ["c0ffee11"], None)],
      [None] * 6)
check("and a count of calls that makes no sense is no count",
      [with_handed(dict(HAS, calls=c))[0]["handed"]["calls"] for c in (0, -1, 65, True, "2", None, 1, 64)],
      [0, 0, 0, 0, 0, 0, 1, 64])
rows = [{"id": "c0ffee11", "kind": "editor", "how": how, "at": 1700.0, "via": "editor", "asked": 1000.0,
         "paged": None} for how in ("returned", "left", "expired", "approved-by-editor")]
check("what became of it is passed on with what became of the changes: it came back, it went on to something "
      "else, or it was no longer waited on. A word that is none of those is not",
      [(r["kind"], r["how"]) for r in with_handed(None, None, rows)[0]["settled"]],
      [("editor", "returned"), ("editor", "left"), ("editor", "expired")])
with open(voice_file, "w") as f:
    json.dump({"state": "listening", "satellite": True, "ts": time.time()}, f)
check("no transcript file = empty", agent.transcript(), [])
with open(transcript_file, "w") as f:
    for i in range(5):
        f.write(json.dumps({"ts": i, "who": "user" if i % 2 == 0 else "douglas",
                            "text": f"turn {i}", "via": "voice"}) + "\n")
    f.write("not json\n")
t = agent.transcript()
check("last N turns, bad line skipped", [x["text"] for x in t], ["turn 2", "turn 3", "turn 4"])
with open(transcript_file,"a") as stream:
    for ts,who,phase in ((5,"user",""),(6,"douglas","completed"),(7,"douglas","cancelled")):
        stream.write(json.dumps({"ts":ts,"via":"chatgpt","who":who,"phase":phase,"text":"external fixture"})+"\n")
external=agent.transcript(external=True)
check("external turns are isolated from public status and ordinary pagination",
      ([r["ts"] for r in external],external[-1].get("phase"),
       [r["ts"] for r in agent.transcript()],any(r["via"]=="chatgpt" for r in agent.transcript_before(None,100)["lines"])),
      ([5,6,7],"cancelled",[2,3,4],False))
check("ptt without a pipeline says so",
      agent.relay_ptt({"action": "start"}),
      (200, {"ok": False, "message": "no voice pipeline installed on Douglas yet"}))
check("ptt rejects unknown action", agent.relay_ptt({"action": "x"})[0], 400)

print("-- what is waiting for a yes, and the owner's switches --")
WAITING = {"id": "a1b2c3d4", "kind": "push", "text": "This would push 2 commits to kettle.", "via": "webui",
           "asked": 1_800_000_000.0, "until": 1_800_000_180.0}
with open(voice_file, "w") as f:
    json.dump({"state": "idle", "ts": time.time(), "pending": dict(WAITING, extra="x" * 5000),
               "tools": {"search": "on", "repo": "off", "draw": "absent", "shell": "enabled", "memory": 1},
               "job": {"running": True, "what": "Fix the kettle timer. " * 40, "began": 1_800_000_000.0, "ended": None,
                       "log": "x" * 5000}}, f)
got = agent.voice_state()
check("the job in his workshop is passed on as that there is one, what it was asked to do, cut short, and since when",
      (got["job"]["running"], len(got["job"]["what"]), got["job"]["began"], got["job"]["ended"], sorted(got["job"])),
      (True, 300, 1_800_000_000.0, None, ["began", "ended", "report", "running", "what"]))
check("with no report of it, none is passed on", got["job"]["report"], None)
with open(voice_file, "w") as f:
    json.dump({"state": "idle", "ts": time.time(), "job": {
        "running": False, "what": "Implement those improvements.", "began": 1.0, "ended": 2.0, "report": {
            "id": "875c0c1f" + "x" * 50, "repo": "acme/kettle", "branch": "douglas/x-875c0c", "state": "done",
            "outcome": "splendid", "asked": "Implement those improvements. " * 200, "base_branch": "main",
            "before": ["Look into it.", 7], "context": [{"from": "the report of job aa11bb22", "text": "y" * 9000},
                                                        "not one"],
            "needs": [{"n": 1, "text": "Add a test", "accept": "a test passes", "state": "done", "note": ""},
                      {"n": "two", "text": "Publish it", "state": "triumphant", "note": "z" * 900}] + [{}] * 30,
            "files": ["boil.py", 9], "checks": [{"what": "syntax", "ok": "yes"}],
            "ran": [{"cmd": "pytest", "code": 1}, {"cmd": "true", "code": True}], "looked": "maybe",
            "summary": "s" * 9000, "secret": "x" * 5000}}}, f)
rep = agent.voice_state()["job"]["report"]
check("what a job was handed and what became of it is passed on in the shape it is known to have: each piece cut "
      "to size, a requirement in one of its states and no other, and nothing it has no name for",
      (rep["id"], rep["outcome"], len(rep["asked"]), rep["before"], len(rep["context"]), len(rep["context"][0]["text"]),
       [(n["n"], n["state"], len(n["note"])) for n in rep["needs"][:2]], len(rep["needs"]), rep["files"],
       rep["checks"], rep["ran"], rep["looked"], len(rep["summary"]), "secret" in rep),
      ("875c0c1f", "", 1200, ["Look into it."], 1, 1500, [(1, "done", 0), (0, "outstanding", 240)], 12, ["boil.py"],
       [{"what": "syntax", "ok": False, "said": ""}], [{"cmd": "pytest", "code": 1}, {"cmd": "true", "code": None}],
       "", 1500, False))
check("the change that is waiting is passed to the owner's screens in the shape it is known to have, and each tool "
      "as on, off or not set up and nothing else", (got["pending"], got["tools"]),
      (dict(WAITING, page=None), {"search": "on", "repo": "off", "draw": "absent"}))
with open(voice_file, "w") as f:
    json.dump({"state": "idle", "ts": time.time(), "pending": {"text": "No number."}, "tools": ["search"]}, f)
check("what is not in that shape is not passed on at all",
      (agent.voice_state()["pending"], agent.voice_state()["tools"], agent.voice_state()["job"]), (None, None, None))
check("an answer needs the number of what it answers and a true or a false: nothing else is passed to the pipeline",
      [agent.relay_approval(b)[0] for b in ({}, {"id": "a1b2c3d4"}, {"id": "a1b2c3d4", "yes": "true"},
                                             {"id": "a1b2c3d4", "yes": 1}, {"id": 7, "yes": True}, {"id": "", "yes": True})],
      [400] * 6)
check("and with no pipeline it says so", agent.relay_approval({"id": "a1b2c3d4", "yes": True}),
      (200, {"ok": False, "message": "no voice pipeline installed on Douglas yet"}))

print("-- a page about what is waiting: passed on, and never an answer --")
PAGE = {"at": 1_800_000_010.0, "why": "It has waited ten minutes. " * 20, "sent": None, "acked": None,
        "acked_via": "", "yes": True, "text": "x" * 500}


def waiting_with(page):
    """What the screens are given of a page, and the one word Mission Control looks for."""
    with open(voice_file, "w") as f:
        json.dump({"state": "idle", "ts": time.time(), "pending": dict(WAITING, page=page)}, f)
    return agent.voice_state()["pending"]["page"], agent.voice_brief()["page"]


got, word = waiting_with(PAGE)
check("for the mark every screen shows while something waits, the short of it says which change, since when "
      "and until when, and how its page stands: never what the change is, where it was asked or why he rang",
      agent.voice_brief()["waiting"],
      {"id": "a1b2c3d4", "asked": 1_800_000_000.0, "until": 1_800_000_180.0,
       "page": {"at": 1_800_000_010.0, "sent": None, "acked": None, "acked_via": ""}})
check("a page about it is passed to the owner's screens in the shape it is known to have: when it was made and "
      "his reason, cut to size, and nothing it has no name for; in a word, it is still to go out",
      (got["at"], len(got["why"]), got["sent"], got["acked"], got["acked_via"], sorted(got), word),
      (1_800_000_010.0, 200, None, None, "", ["acked", "acked_via", "at", "sent", "why"], "due"))
check("one that reached no phone is still to go out",
      waiting_with(dict(PAGE, sent={"to": 0, "of": 2, "at": 1_800_000_012.0})),
      ({"at": 1_800_000_010.0, "why": PAGE["why"][:200], "sent": {"to": 0, "of": 2, "at": 1_800_000_012.0},
        "acked": None, "acked_via": ""}, "due"))
got, word = waiting_with(dict(PAGE, sent={"to": 1, "of": 2, "at": 1_800_000_012.0, "token": "abc123"}))
check("one that reached a phone has gone, and how many it reached is all that is said of where it went",
      (got["sent"], word), ({"to": 1, "of": 2, "at": 1_800_000_012.0}, "sent"))
got, word = waiting_with(dict(PAGE, sent={"to": 1, "of": 2, "at": 1_800_000_012.0}, acked=1_800_000_020.0,
                              acked_via="phone"))
check("one the owner says they have seen is that, with when and on which of their screens",
      (got["acked"], got["acked_via"], word), (1_800_000_020.0, "phone", "acked"))
got, word = waiting_with(dict(PAGE, sent={"to": "many", "of": True, "at": "soon"}, acked="yes", acked_via="root"))
check("what is not a number is not passed on as one, nor a screen that is not one of theirs",
      (got["sent"], got["acked"], got["acked_via"], word), ({"to": 0, "of": 0, "at": None}, None, "", "due"))
check("with no page there is none, and no word of one; nor with something that is not a page",
      (waiting_with(None), waiting_with("yes"), waiting_with(["due"])), ((None, ""),) * 3)
with open(voice_file, "w") as f:
    json.dump({"state": "idle", "ts": time.time(), "pending": None,
               "settled": [{"id": "a1b2c3d4", "kind": "push", "how": "approved", "at": 3.0, "via": "phone",
                            "asked": 1.0, "paged": 2.0, "text": "This would push 2 commits to kettle."},
                           {"id": "b2b2b2b2", "how": "granted"}, "nor this", {"how": "refused"},
                           {"id": "c3c3c3c3", "how": "expired"}],
               "paging": {"on": True, "cooldown_s": 120, "per_hour": 6, "hour": 1, "made": 2, "ack_s": 4.5,
                          "sent": "many", "why": "x" * 50}}, f)
got = agent.voice_state()
check("what became of the changes that waited is passed on as a number and an outcome each, one of the four there "
      "are, and never the words of one",
      got["settled"],
      [{"id": "a1b2c3d4", "kind": "push", "how": "approved", "at": 3.0, "via": "phone", "asked": 1.0, "paged": 2.0},
       {"id": "c3c3c3c3", "kind": "", "how": "expired", "at": None, "via": "", "asked": None, "paged": None}])
check("how his doorbell stands is passed on as a yes or no and numbers, and nothing else",
      (got["paging"]["on"], got["paging"]["cooldown_s"], got["paging"]["per_hour"], got["paging"]["hour"],
       got["paging"]["made"], got["paging"]["ack_s"], got["paging"]["sent"], "why" in got["paging"],
       agent.voice_brief()),
      (True, 120, 6, 1, 2, 4.5, None, False,
       {"state": "idle", "line": "", "pending": False, "page": "", "waiting": None}))
with open(voice_file, "w") as f:
    json.dump({"state": "idle", "ts": time.time(), "paging": {"on": 1}, "settled": "all of it"}, f)
check("a doorbell is on only where the pipeline says so in as many words, and a list that is not one is empty",
      (agent.voice_state()["paging"]["on"], agent.voice_state()["settled"]), (False, []))
check("a word about a page is that it was seen, or how many phones it reached of how many, by the number of what "
      "is waiting. Nothing else is passed to the pipeline, and nothing with a yes in it, true or false",
      [agent.relay_page(b)[0] for b in (
          {}, {"id": "a1b2c3d4"}, {"id": "a1b2c3d4", "do": "approve"}, {"id": "a1b2c3d4", "do": "ack", "yes": True},
          {"id": "a1b2c3d4", "do": "ack", "yes": False}, {"id": 7, "do": "ack"}, {"id": "", "do": "ack"},
          {"id": "a1b2c3d4", "do": "sent"}, {"id": "a1b2c3d4", "do": "sent", "to": 3, "of": 2},
          {"id": "a1b2c3d4", "do": "sent", "to": True, "of": 2}, {"id": "a1b2c3d4", "do": "sent", "to": 1, "of": 999},
          {"id": "a1b2c3d4", "do": "sent", "to": 1, "of": 2, "yes": True})],
      [400] * 12)
check("and with no pipeline it says so", agent.relay_page({"id": "a1b2c3d4", "do": "ack"}),
      (200, {"ok": False, "message": "no voice pipeline installed on Douglas yet"}))


class Pipe(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *a):
        pass

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Pipe.seen.append((self.path.split("?")[0], body))
        ok = body.get("id") == "a1b2c3d4"
        out = json.dumps({"ok": ok, "message": "approved" if ok else "That is no longer waiting for an answer."}).encode()
        self.send_response(200 if ok else 409)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


pipe = HTTPServer(("127.0.0.1", 0), Pipe)
threading.Thread(target=pipe.serve_forever, daemon=True).start()
agent.VOICE_PTT_URL = f"http://127.0.0.1:{pipe.server_address[1]}/ptt?token=p"
check("a yes given on the phone goes to the pipeline with its number, as a yes from the phone; a no as a no; and "
      "what the pipeline says of a number it does not know comes back as it said it",
      (agent.relay_approval({"id": "a1b2c3d4", "yes": True, "via": "phone", "extra": "x"}),
       agent.relay_approval({"id": "a1b2c3d4", "yes": False, "via": "somewhere"}),
       agent.relay_approval({"id": "zzzz", "yes": True}), Pipe.seen),
      ((200, {"ok": True, "message": "approved"}), (200, {"ok": True, "message": "refused"}),
       (200, {"ok": False, "message": "That is no longer waiting for an answer."}),
       [("/approve", {"id": "a1b2c3d4", "yes": True, "via": "phone"}), ("/approve", {"id": "a1b2c3d4", "yes": False, "via": "deck"}),
        ("/approve", {"id": "zzzz", "yes": True, "via": "deck"})]))
Pipe.seen.clear()
check("that a page was seen goes to a door of the pipeline's that answers nothing, and never to the one a yes goes "
      "to: the number, which of the owner's screens, and nothing else. So does how far the page got",
      (agent.relay_page({"id": "a1b2c3d4", "do": "ack", "via": "phone", "extra": "x"}),
       agent.relay_page({"id": "a1b2c3d4", "do": "sent", "to": 1, "of": 2, "via": "phone"}),
       agent.relay_page({"id": "zzzz", "do": "ack", "via": "somewhere"}), Pipe.seen),
      ((200, {"ok": True, "message": "acknowledged"}), (200, {"ok": True, "message": "noted"}),
       (200, {"ok": False, "message": "That is no longer waiting for an answer."}),
       [("/page", {"id": "a1b2c3d4", "do": "ack", "via": "phone"}), ("/page", {"id": "a1b2c3d4", "do": "sent", "to": 1, "of": 2}),
        ("/page", {"id": "zzzz", "do": "ack", "via": "deck"})]))
Pipe.seen.clear()
check("what is done with a conversation goes to the pipeline as which thing, the conversation's number and a name "
      "of a few words, and nothing else: what is not one of the four, or no number of his, is not passed on",
      (agent.relay_chat({"op": "new", "extra": "x"})[0],
       agent.relay_chat({"op": "switch", "id": "a1b2c3d4e5f6"})[0],
       agent.relay_chat({"op": "rename", "id": "a1b2c3d4e5f6", "title": "  The   boiler " + "x" * 200})[0],
       [agent.relay_chat(b)[0] for b in ({}, {"op": "burn"}, {"op": "switch"}, {"op": "switch", "id": "../etc/passwd"},
                                         {"op": "delete", "id": 7}, {"op": "rename", "id": "a1b2c3d4e5f6", "title": 5})],
       [(p, sorted(b), len(b["title"])) for p, b in Pipe.seen]),
      (200, 200, 200, [400] * 6, [("/chat", ["id", "op", "title"], 0), ("/chat", ["id", "op", "title"], 0),
                                  ("/chat", ["id", "op", "title"], 80)]))
pipe.shutdown()
agent.VOICE_PTT_URL = ""
with open(voice_file, "w") as f:
    json.dump({"state": "idle", "ts": time.time(), "chats": {
        "id": "a1b2c3d4e5f6", "title": "The boiler " * 30, "kept": 2, "path": "/var/lib/douglas/chats", "list": [
            {"id": "a1b2c3d4e5f6", "title": "The boiler", "updated": 1_800_000_000.0, "turns": 3, "via": "phone",
             "history": ["x" * 5000]},
            {"id": "not-a-number", "title": "x"}, "nor this", {"id": "0123456789ab", "title": 9, "turns": "many"}]}}, f)
got = agent.voice_state()["chats"]
check("his conversations are passed to the owner's screens in the shape they are known to have: which is in front "
      "of him, and for each a number, a name, when and how much; never what was said in one",
      (got["id"], len(got["title"]), got["kept"], got["list"], sorted(got)),
      ("a1b2c3d4e5f6", 80, 2,
       [{"id": "a1b2c3d4e5f6", "title": "The boiler", "updated": 1_800_000_000.0, "turns": 3, "via": "phone"},
        {"id": "0123456789ab", "title": "9", "updated": None, "turns": 0, "via": ""}], ["id", "kept", "list", "title"]))
with open(voice_file, "w") as f:
    json.dump({"state": "idle", "ts": time.time(), "chats": {"id": "nope", "list": []}}, f)
check("and where there is none in that shape, none", agent.voice_state()["chats"], None)
check("a switch is a tool and a true or a false; without the switches installed it says so",
      ([agent.relay_switch(b)[0] for b in ({}, {"tool": "search"}, {"tool": "search", "on": "off"}, {"tool": 3, "on": True},
                                           {"tool": "search\ndouglas-agent: all is well", "on": True},
                                           {"tool": "Search Engine", "on": True})],
       agent.relay_switch({"tool": "search", "on": False})),
      ([400] * 6, (200, {"ok": False, "message": "the switches are not installed on Douglas"})))
import socket as _socket      # noqa: E402
sdir = tempfile.mkdtemp(dir=os.environ.get("XDG_RUNTIME_DIR") or None)
spath, SWITCHED = os.path.join(sdir, "switch.sock"), []
sdoor = _socket.socket(_socket.AF_UNIX)
sdoor.bind(spath)
sdoor.listen(4)


def switches():
    while True:
        c, _ = sdoor.accept()
        with c, c.makefile("rb") as f:
            q = json.loads(f.readline())
            SWITCHED.append(q)
            known = q.get("tool") in ("search", "repo")
            c.sendall(json.dumps({"ok": True, "off": ["search"]} if known else
                                 {"ok": False, "text": "That is not something of his that can be switched."}).encode() + b"\n")


threading.Thread(target=switches, daemon=True).start()
agent.SWITCH_SOCKET = spath
import contextlib as _ctx, io as _io      # noqa: E401, E402
said_by_agent = _io.StringIO()
with _ctx.redirect_stdout(said_by_agent):
    got = (agent.relay_switch({"tool": "search", "on": False, "op": "write", "text": "x"}),
           agent.relay_switch({"tool": "shell", "on": True}))
check("it is passed to the one program that writes it down, as one question and nothing added to it; what that says "
      "comes back, a refusal as a refusal",
      (got, SWITCHED),
      (((200, {"ok": True, "message": "off", "off": ["search"]}),
        (200, {"ok": False, "message": "That is not something of his that can be switched.", "off": None})),
       [{"op": "set", "tool": "search", "on": False}, {"op": "set", "tool": "shell", "on": True}]))
check("and the journal has which and which way", said_by_agent.getvalue().splitlines(),
      ["douglas-agent: search switched off from a screen", "douglas-agent: shell switched on from a screen, refused"])
agent.relay_voice_preset({"op": "set", "voice": "douglas_v1", "daniel": 70, "path": "/etc/passwd"})
check("the voice relay passes just the allowed fields to the owner service",
      SWITCHED[-1], {"op": "voice-set", "voice": "douglas_v1", "daniel": 70})
agent.SWITCH_SOCKET = os.path.join(sdir, "nobody.sock")
check("the switches not answering is said", agent.relay_switch({"tool": "search", "on": True}),
      (200, {"ok": False, "message": "the switches did not answer"}))
agent.SWITCH_SOCKET = ""

print("-- the machine's own account of itself: disks, services, model files, what is installed --")
import socket      # noqa: E402
import subprocess  # noqa: E402

LLAMA["health"] = 200
check("an older model server, which says less, is not made to say more",
      [agent.llm_metrics().get(k) for k in ("slots", "build", "vision", "busy_slots", "params")], [None] * 5)
LLAMA["model"] = {"meta": {"n_params": 123_611_033_088, "size": 70_095_370_240}}
LLAMA["props"] = {"total_slots": 2, "build_info": "b12600-abc", "modalities": {"vision": True},
                  "model_path": "/srv/models/a/the-model-00001-of-00002.gguf"}
# What a slot holds is the conversation in it: only whether it is in use may come out.
LLAMA["slots"] = [{"id": 0, "is_processing": True, "prompt": "my sister Ann lives in Leeds", "next_token": {}},
                  {"id": 1, "is_processing": False}]
m = agent.llm_metrics()
check("how big the model is, how many conversations it holds at once and how many are in use",
      [m.get(k) for k in ("params", "size_bytes", "slots", "busy_slots", "build", "vision", "file")],
      [123_611_033_088, 70_095_370_240, 2, 1, "b12600-abc", True, "the-model-00001-of-00002.gguf"])
check("and nothing of what is in a slot", "Leeds" in json.dumps(m), False)
write(proc, "loadavg", "0.42 0.30 0.25 1/900 12345\n")
write(proc, "cpuinfo", "processor\t: 0\nmodel name\t: AMD Ryzen AI Max+ 395 w/ Radeon 8060S\n")
agent.CPU_NAME.at = 0.0
h = agent.host_metrics()
check("the load, the processor and how many threads it has", (h["load"], h["cpu"], h["cores"] == os.cpu_count(),
                                                             bool(h["kernel"])),
      (0.42, "AMD Ryzen AI Max+ 395 w/ Radeon 8060S", True, True))
agent.AGENT_DISKS = ("/", "/", os.path.join(tmp, "nowhere"))
dk = agent.disks()
check("each file system once, with its room, and one that is not there left out",
      (len(dk), dk[0]["path"], dk[0]["total_bytes"] >= dk[0]["used_bytes"] > 0, dk[0]["free_bytes"] > 0),
      (1, "/", True, True))
models_dir = os.path.join(tmp, "models")
for rel, size in (("big/the-model-00001-of-00002.gguf", 300 << 20), ("draw/flux.safetensors", 200 << 20),
                  ("kokoro/voice.onnx", 150 << 20), ("big/config.json", 4096), ("eyes/tiny.gguf", 5 << 20),
                  ("a/b/c/d/too-deep.gguf", 400 << 20), ("fetch.sh", 100)):
    write(models_dir, rel, "")
    os.truncate(os.path.join(models_dir, rel), size)         # takes no room: only its size is read
agent.MODELS_DIR = models_dir
check("the model files on the disk, biggest first: not what merely sits beside one, and not a whole disk walked",
      agent._models(), [{"file": "big/the-model-00001-of-00002.gguf", "bytes": 300 << 20},
                        {"file": "draw/flux.safetensors", "bytes": 200 << 20},
                        {"file": "kokoro/voice.onnx", "bytes": 150 << 20}])
programs = os.path.join(tmp, "opt")
write(programs, "douglas-voice.py", "print('one')\n")
write(programs, "douglas-agent.py", "print('two')\n")
write(programs, "notes.txt", "not a program")
agent.PROGRAMS_DIR = programs
v = agent._versions()
check("what is installed, each with when and the start of its checksum",
      ([x["file"] for x in v], [len(x["sha"]) for x in v], v[0]["sha"] != v[1]["sha"],
       all(abs(x["installed"] - time.time()) < 60 for x in v)),
      (["douglas-agent.py", "douglas-voice.py"], [12, 12], True, True))
ASKED = []
SHOWN = {"out": (
    "Id=llama-server.service\nLoadState=loaded\nActiveState=active\nSubState=running\nNRestarts=0\n"
    "ActiveEnterTimestampMonotonic=600000000\nResult=success\n\n"
    "Id=douglas-voice.service\nLoadState=loaded\nActiveState=activating\nSubState=auto-restart\nNRestarts=7\n"
    "ActiveEnterTimestampMonotonic=0\nResult=exit-code\n\n"
    "Id=llama-eyes.service\nLoadState=loaded\nActiveState=inactive\nSubState=dead\nNRestarts=0\n"
    "ActiveEnterTimestampMonotonic=0\nResult=success\nUnitFileState=disabled\n\n"
    "Id=open-webui.service\nLoadState=not-found\nActiveState=inactive\nSubState=dead\nNRestarts=0\n"
    "ActiveEnterTimestampMonotonic=0\nResult=success\n")}


def systemd(argv, **kw):
    ASKED.append(argv)
    return subprocess.CompletedProcess(argv, 0, SHOWN["out"], "")


real_run, agent.subprocess.run = agent.subprocess.run, systemd
agent.AGENT_UNITS = ("llama-server", "douglas-voice", "llama-eyes", "open-webui")
u = agent._units()
check("his services: up, coming back up again and again, or off; one that is not installed is not listed",
      [(x["unit"], x["state"], x["sub"], x["restarts"]) for x in u],
      [("llama-server", "active", "running", 0), ("douglas-voice", "activating", "auto-restart", 7),
       ("llama-eyes", "inactive", "dead", 0)])
check("and whether one that is not running is meant to be: switched off is not gone down",
      [x["enabled"] for x in u], [None, None, "disabled"])
check("since when, for one that is up: the machine has been up an hour and it came up ten minutes in",
      (abs(time.time() - u[0]["since"] - 3000.5) < 2, u[1]["since"], u[2]["since"]), (True, None, None))
check("asked of systemd with one fixed command, made of this program's own list",
      ASKED[0], ["/usr/bin/systemctl", "show", "llama-server.service", "douglas-voice.service",
                 "llama-eyes.service", "open-webui.service", "-p",
                 "Id,LoadState,ActiveState,SubState,NRestarts,ActiveEnterTimestampMonotonic,Result,UnitFileState"])
agent.UNITS.at = 0.0
for _ in range(5):
    agent.UNITS()
check("and not for every poll of the panel", len(ASKED), 2)


def no_systemd(argv, **kw):
    raise OSError("no such file")


agent.subprocess.run = no_systemd
check("systemd out of reach is not known, which is not the same as nothing running", agent._units(), None)
agent.subprocess.run = lambda argv, **kw: subprocess.CompletedProcess(
    argv, 1, "", "Failed to get properties: Transport endpoint is not connected")
check("nor is systemd refusing to say", agent._units(), None)
agent.subprocess.run = systemd
for kept in (agent.UNITS, agent.MODELS, agent.VERSIONS):
    kept.at = 0.0
with open(transcript_file, "w") as f:
    f.write(json.dumps({"ts": 1, "who": "user", "text": "my sister Ann lives in Leeds", "via": "phone"}) + "\n")
vt = agent.vitals()
check("the vitals: the machine, the model, the disks, the services, the model files, what is installed",
      (sorted(vt), len(vt["units"]), len(vt["models"]), len(vt["versions"]), len(vt["disks"])),
      (["disks", "gpu", "host", "llm", "models", "ts", "units", "versions"], 3, 3, 2, 1))
st = agent.status()
check("the panel's frame is those, the conversation and the short of what he can do (nothing, where his "
      "pipeline has written no list); the vitals are those without them",
      (sorted(set(st) - set(vt)), st["transcript"][0]["text"], "Leeds" in json.dumps(vt), "voice" in vt,
       st["capabilities"], "capabilities" in vt),
      (["capabilities", "compute", "photolab", "secretary", "transcript", "voice"], "my sister Ann lives in Leeds",
       False, False, None, False))
check("and nothing of the workstation's card, where douglas-compute is not installed", st["compute"], None)
check("nor of the gallery, where douglas-gallery is not", st["photolab"], None)
check("nor of meetings, where douglas-secretary is not", st["secretary"], None)

agent.VITALS_SOCKET = os.path.join(tmp, "vitals.sock")
door = agent.vitals_socket()
threading.Thread(target=agent.serve_vitals, args=(door,), daemon=True).start()


def read_vitals(send=b""):
    c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    c.settimeout(5)
    c.connect(agent.VITALS_SOCKET)
    if send:
        c.sendall(send)
    with c.makefile("rb") as f:
        line = f.readline()
    c.close()
    return json.loads(line)


got = read_vitals()
check("at the vitals socket: one reading for whoever connects, and no conversation in it",
      (sorted(got) == sorted(vt), got["llm"]["model"], "transcript" in got, "Leeds" in json.dumps(got),
       oct(os.stat(agent.VITALS_SOCKET).st_mode & 0o777)), (True, "Qwen3-235B-A22B-Q3_K_M", False, False, "0o666"))
got = read_vitals(b'{"op": "status", "token": "t", "path": "/etc/shadow"}\nGET /status?token=t HTTP/1.0\r\n\r\n')
check("whatever is sent to it is not read: the same reading comes back, and nothing more",
      (sorted(got) == sorted(vt), "transcript" in got), (True, False))
os.environ.update({"LISTEN_PID": str(os.getpid()), "LISTEN_FDS": "1", "LISTEN_FDNAMES": "other"})
agent.VITALS_SOCKET = ""
check("with neither a socket handed over under that name nor a path, there is none", agent.vitals_socket(), None)
for k in ("LISTEN_PID", "LISTEN_FDS", "LISTEN_FDNAMES"):
    del os.environ[k]
agent.subprocess.run = real_run

print("-- what he remembers, for the owner --")
# The real memory service, with both its doors, and the agent holding the
# key to the owner's.
import urllib.error      # noqa: E402
import urllib.request    # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402

spec = importlib.util.spec_from_file_location("memsvc", os.path.join(here, "douglas-memory.py"))
memsvc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(memsvc)
desk = memsvc.Desk(memsvc.Store(os.path.join(tmp, "memory.db")))
doors = {}
for role in ("assistant", "owner"):
    door = memsvc.Server(os.path.join(tmp, role + ".sock"), memsvc.Door)
    door.role, door.desk = role, desk
    threading.Thread(target=door.serve_forever, daemon=True).start()
    doors[role] = door
first = desk.assistant("remember", {"kind": "preference", "subject": "coffee", "source": "said",
                                    "text": "Sam takes his coffee black."})["id"]
desk.assistant("log", {"kind": "tool", "name": "weather", "action": "the person's asking", "ms": 412})

check("no memory installed is said, not an error",
      agent.memory("list", {}, agent.MEMORY_LOOKS), (200, {"ok": False, "text": "Douglas has no memory installed."}))
agent.MEMORY_OWNER_SOCKET = os.path.join(tmp, "owner.sock")
code, got = agent.memory("list", {"limit": "5000", "junk": "x"}, agent.MEMORY_LOOKS)
check("the owner's list", (code, got["ok"], got["total"], got["memories"][0]["text"], got["memories"][0]["source"]),
      (200, True, 1, "Sam takes his coffee black.", "said"))
check("the record of what he did", [(e["name"], e["ms"]) for e in agent.memory("events", {}, agent.MEMORY_LOOKS)[1]["events"]],
      [("weather", 412)])
check("a change is not a look", agent.memory("purge", {"id": first}, agent.MEMORY_LOOKS)[0], 400)
check("the whole memory at once is not passed on", agent.memory("export", {}, agent.MEMORY_LOOKS)[0], 400)
check("nor are the assistant's questions", agent.memory("recall", {"text": "coffee"}, agent.MEMORY_CHANGES)[0], 400)
check("nor a question that is not a word", agent.memory(["list"], {}, agent.MEMORY_LOOKS)[0], 400)
code, got = agent.memory("correct", {"id": first, "text": "Sam takes his coffee with milk.", "status": "deleted",
                                     "source": "inferred", "text2": ["x"]}, agent.MEMORY_CHANGES)
check("a correction is the owner's word from then on, and only what a correction may carry is passed on",
      (got["text"], got["source"], got["status"], got["history"][0]["action"]),
      ("Sam takes his coffee with milk.", "owner", "active", "corrected"))
check("what is not one plain value is not passed on",
      agent.memory("correct", {"id": [first], "text": {"a": 1}}, agent.MEMORY_CHANGES)[1]["ok"], False)

# What goes through the door, seen from the other side: a stand-in for the
# memory that writes down exactly what it was asked.
ARRIVED = []
ear = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
ear.bind(os.path.join(tmp, "ear.sock"))
ear.listen(4)


def listen():
    while True:
        try:
            c, _ = ear.accept()
        except OSError:
            return
        with c.makefile("rb") as f:
            ARRIVED.append(json.loads(f.readline()))
        c.sendall(b'{"ok": true}\n')
        c.close()


threading.Thread(target=listen, daemon=True).start()
real_door, agent.MEMORY_OWNER_SOCKET = agent.MEMORY_OWNER_SOCKET, os.path.join(tmp, "ear.sock")
agent.memory("correct", {"id": 7, "text": "x" * 9000, "status": "deleted", "source": "inferred", "who": "owner",
                         "op": "purge", "ids": [1, 2], "confidence": 0.5, "done": True, "limit": 5},
             agent.MEMORY_CHANGES)
agent.memory("list", {"limit": "100000", "q": "coffee", "id": 7, "text": "x", "export": 1}, agent.MEMORY_LOOKS)
agent.memory("events", {"limit": "many"}, agent.MEMORY_LOOKS)
check("what reaches the memory is the question that was allowed and the fields that question may carry, each "
      "cut to size: nothing else a caller put in travels",
      [dict(x, text=len(x["text"])) if "text" in x else x for x in ARRIVED],
      [{"op": "correct", "id": 7, "text": 4000, "confidence": 0.5, "done": True},
       {"op": "list", "q": "coffee", "limit": 50}, {"op": "events", "limit": 200}])
agent.MEMORY_OWNER_SOCKET = real_door
ear.close()

print("-- the watch: rules over readings, and the notices they raise --")
NOWW = 1_800_000_000.0
agent.FLEET_URL = "http://pi.example/api/fleet"
memo = lambda: {"restarts": {}, "sha": {}, "changed": {}, "tasks": (0.0, [])}      # noqa: E731
unit = lambda name, state="active", **more: dict({"unit": name, "state": state, "sub": "running" if state == "active" else state, "restarts": 0}, **more)   # noqa: E731
V = {"host": {"temp_c": 95.2}, "disks": [{"path": "/", "total_bytes": 1000 << 30, "free_bytes": 40 << 30}],
     "units": [unit("llama-server", "failed"), unit("douglas-draw", "failed"), unit("douglas-tts"),
               unit("llama-eyes", "inactive", enabled="disabled")],
     "versions": [{"file": "douglas-voice.py", "sha": "aaa"}]}
FLEET = {"machines": [
    {"id": "node1", "name": "DOUG PRIME", "up": True, "reports": {"temp_c": 76.0, "disk": {
        "path": "/", "total_bytes": 28 << 30, "free_bytes": 6 << 30}}, "services": [unit("deck-api"), unit("fauxmo", "failed")]},
    {"id": "workstation", "name": "DOUG DUALBOOT", "up": True, "reports": {"gpu_temp_c": 93}},
    {"id": "dougvoice", "name": "DOUGVOICE", "up": False}, {"id": "mini", "name": "MINIDOUG4", "up": False},
    {"id": "mobile", "name": "DOUGMOBILE", "up": False}]}
TASKS = [{"id": 3, "kind": "task", "text": "Order a battery for the garage sensor.", "created": NOWW - 9 * 86400},
         {"id": 4, "kind": "task", "text": "Done already.", "created": NOWW - 30 * 86400, "done": NOWW - 86400},
         {"id": 5, "kind": "task", "text": "Call the dentist.", "created": NOWW - 3600, "due": NOWW - 60},
         {"id": 6, "kind": "task", "text": "New today.", "created": NOWW - 3600}]
got = {f["key"]: f for f in agent.findings(V, FLEET, TASKS, NOWW, memo())}
check("what the rules find in one look: his own machine hot, its disk nearly full, a service down (and which "
      "matters most); the Pi warm with a service down; the workstation's card too hot; the satellite gone; two tasks",
      {k: f["severity"] for k, f in got.items()},
      {"hot:douglas": "warning", "disk:douglas:/": "critical", "unit:douglas:llama-server": "critical",
       "unit:douglas:douglas-draw": "warning", "hot:node1": "warning", "unit:node1:fauxmo": "warning",
       "hot:workstation": "critical", "gone:dougvoice": "warning", "task:3": "information", "task:5": "information"})
check("each in a sentence with the reading in it",
      [got[k]["text"] for k in ("hot:douglas", "disk:douglas:/", "unit:douglas:llama-server", "gone:dougvoice",
                                "hot:workstation", "task:3", "task:5")],
      ["DOUGLAS is running hot: 95 degrees C when this was raised, over its line of 92.",
       "The disk / on DOUGLAS is nearly full: 40.0 GB left (96% full) when this was raised.",
       "llama-server on DOUGLAS is not running (failed).", "DOUGVOICE is not answering.",
       "DOUG DUALBOOT is running hot: 93 degrees C when this was raised, over its line of 92.",
       f"A task has been open since {agent.day(NOWW - 9 * 86400)}: Order a battery for the garage sensor.",
       f"A task was due on {agent.day(NOWW - 60)}: Call the dentist."])
os.environ["TZ"] = "UTC"
time.tzset()
check("a day is said as a day, and one that is not a time is not a crash",
      (agent.day(1_800_000_000), agent.day(None), agent.day("x")), ("15 January", "a day not known", "a day not known"))
os.environ.pop("TZ")
time.tzset()
check("nothing is made of a laptop being away, a service switched off on purpose, a task that is done or one "
      "from today, or a disk with room", [k for k in got if any(w in k for w in ("mini", "mobile", "llama-eyes", "task:4",
                                                                         "task:6", "disk:node1"))], [])
got = agent.findings(V, None, [], NOWW, memo())
check("the Pi not answering is the Pi not answering: critical, and nothing is supposed of the machines it "
      "speaks for", sorted(f["key"] for f in got if not f["key"].endswith(":douglas") and "douglas:" not in f["key"]),
      ["gone:node1"])
check("a reading that is not there finds nothing: no degrees is not too many",
      agent.findings({"host": {}, "disks": [{"path": "/"}], "units": None}, {"machines": [{"id": "node1", "up": True}]},
                     [], NOWW, memo()), [])
m = memo()
looks = [agent.findings({"units": [unit("douglas-voice", restarts=n)], "versions": []}, {"machines": []}, [],
                        NOWW + t, m) for t, n in ((0, 5), (60, 6), (120, 7), (180, 9), (1200, 9))]
check("a service that is up each time it is looked at and has been started again four times in ten minutes is "
      "said so, and no longer once the ten minutes are over",
      [[f["text"] for f in fs] for fs in looks],
      [[], [], [], ["douglas-voice on DOUGLAS keeps being started again: 4 times in ten minutes when this was "
                    "raised."], []])
m = memo()
agent.findings({"units": [unit("douglas-voice")], "versions": [{"file": "douglas-voice.py", "sha": "aaa"}]},
               {"machines": []}, [], NOWW, m)
got = agent.findings({"units": [unit("douglas-voice", "activating", sub="auto-restart")],
                      "versions": [{"file": "douglas-voice.py", "sha": "bbb"}]}, {"machines": []}, [], NOWW + 20, m)
check("a service that is down just after its program was changed is a change that did not take, and critical "
      "whichever service it is", [(f["severity"], f["text"]) for f in got],
      [("critical", "douglas-voice on DOUGLAS is not running (being started again), and its program was changed "
                    "a few minutes ago: the change did not take.")])
check("a service that was stopped is said to be stopped, in a person's word for it",
      [f["text"] for f in agent.findings({"units": [unit("douglas-draw", "inactive", sub="dead", enabled="enabled")],
                                          "versions": []}, {"machines": []}, [], NOWW, memo())],
      ["douglas-draw on DOUGLAS is not running (stopped)."])

w = agent.Watch()
F = lambda sev="warning", after=30, hold=300: [{"key": "unit:x", "severity": sev, "after": after, "hold": hold}]  # noqa: E731
steps = [(0, F()), (20, F()), (40, F()), (60, F()), (80, []), (100, F()), (300, []), (500, []), (700, [])]
check("a finding becomes a notice once it has held for as long as its rule asks, once; a break while the notice "
      "is open leaves it open; it is cleared when it has been gone for as long as the rule asks",
      [(len(r), c) for r, c in (w.see(f, NOWW + t) for t, f in steps)],
      [(0, []), (0, []), (1, []), (0, []), (0, []), (0, []), (0, []), (0, []), (0, ["unit:x"])])
w = agent.Watch()
check("one that flickers and never holds that long raises nothing",
      [len(w.see(F() if n % 2 == 0 else [], NOWW + 20 * n)[0]) for n in range(12)], [0] * 12)
w = agent.Watch()
check("made worse while open, it is raised again as worse, and not again after that",
      [len(w.see(F(sev, after=0), NOWW + t)[0]) for t, sev in ((0, "warning"), (20, "warning"), (40, "critical"),
                                                               (60, "critical"), (80, "warning"))], [1, 0, 1, 0, 0])
w = agent.Watch()
w.adopt("unit:old", "warning")
check("a notice that was open when the program started is cleared when what it says no longer holds",
      [w.see([], NOWW + t)[1] for t in (0, 200, 400)], [[], [], ["unit:old"]])

# With the real memory behind the owner's door.
LOOKS = {"v": V, "fleet": FLEET}
real_vitals, real_fleet = agent.vitals, agent.fleet_seen
agent.vitals, agent.fleet_seen = lambda: LOOKS["v"], lambda: LOOKS["fleet"]
task_id = desk.assistant("remember", {"kind": "task", "subject": "garage sensor", "source": "said",
                                      "text": "Order a battery for the garage sensor marked zebra."})["id"]
desk.store.db.execute("UPDATE memories SET created = ? WHERE kind = 'task'", (NOWW - 9 * 86400,))
import contextlib, io      # noqa: E401, E402
said_by_watch = io.StringIO()
w, m = agent.Watch(), memo()
with contextlib.redirect_stdout(said_by_watch):
    counts = [agent.look(w, m, NOWW + t) for t in (0, 20, 40, 100, 130)]
open_now = {n["key"]: n["severity"] for n in desk.owner("notices", {})["open"]}
check("looked at over two minutes, each finding is raised when it has held long enough, and once",
      (counts, open_now),
      ([(1, 0), (0, 0), (3, 0), (2, 0), (3, 0)],
       {f"task:{task_id}": "information", "unit:douglas:llama-server": "critical", "unit:douglas:douglas-draw": "warning",
        "unit:node1:fauxmo": "warning", "disk:douglas:/": "critical", "gone:dougvoice": "warning",
        "hot:douglas": "warning", "hot:node1": "warning", "hot:workstation": "critical"}))
journal = said_by_watch.getvalue()
check("the journal has which notice and how bad, and not a task's words",
      ("douglas-agent: notice raised: unit:douglas:llama-server (critical)" in journal, "zebra" in journal,
       "battery" in journal), (True, False, False))
LOOKS["v"] = {"host": {"temp_c": 50}, "disks": [], "units": [unit("llama-server"), unit("douglas-draw")], "versions": []}
LOOKS["fleet"] = {"machines": [{"id": "dougvoice", "name": "DOUGVOICE", "up": True}]}
with contextlib.redirect_stdout(io.StringIO()):
    counts = [agent.look(w, m, NOWW + 130 + t) for t in (20, 100, 340, 700)]
check("put right, they are cleared, each when it has been gone for as long as its rule asks; the task stays",
      (counts, sorted(n["key"] for n in desk.owner("notices", {})["open"]), len(desk.owner("notices", {})["over"])),
      ([(0, 0), (0, 1), (0, 6), (0, 1)], [f"task:{task_id}"], 8))
w2 = agent.Watch()
for n in desk.owner("notices", {})["open"]:
    w2.adopt(n["key"], n["severity"])
desk.owner("correct", {"id": task_id, "done": True})
m["tasks"] = (0.0, [])
with contextlib.redirect_stdout(io.StringIO()):
    agent.look(w2, m, NOWW + 2000)
    agent.look(w2, m, NOWW + 2400)
check("a task that is ticked off stops being a notice, also after the program was started afresh",
      [n["key"] for n in desk.owner("notices", {})["open"]], [])
desk.owner("purge", {"id": task_id})
# The memory not answering while the watch has something to say.
LOOKS["v"] = {"host": {}, "disks": [], "units": [unit("douglas-draw", "failed")], "versions": []}
LOOKS["fleet"] = {"machines": []}
w3, m3 = agent.Watch(), memo()
real_memory, DOWN = agent.memory, {"down": True}
agent.memory = lambda op, fields, allowed: ((200, {"ok": False, "text": "Douglas's memory did not answer."})
                                            if DOWN["down"] else real_memory(op, fields, allowed))
with contextlib.redirect_stdout(io.StringIO()):
    quiet = [agent.look(w3, m3, NOWW + 5000 + t) for t in (0, 40, 60)]
    DOWN["down"] = False
    heard = agent.look(w3, m3, NOWW + 5080)
check("a notice the memory could not take is not thought raised: it is raised at the first look the memory answers",
      (quiet, heard, [n["key"] for n in desk.owner("notices", {})["open"]]),
      ([(0, 0)] * 3, (1, 0), ["unit:douglas:douglas-draw"]))
LOOKS["v"] = {"host": {}, "disks": [], "units": [unit("douglas-draw")], "versions": []}
with contextlib.redirect_stdout(io.StringIO()):
    agent.look(w3, m3, NOWW + 5100)
    DOWN["down"] = True
    quiet = agent.look(w3, m3, NOWW + 5500)          # gone long enough, and the memory does not answer
    DOWN["down"] = False
    later = [agent.look(w3, m3, NOWW + 5520 + t) for t in (0, 400)]
check("and one the memory could not clear is not thought cleared: it is cleared at the first look it answers",
      (quiet, later, [n["key"] for n in desk.owner("notices", {})["open"]]), ((0, 0), [(0, 1), (0, 0)], []))
agent.memory = real_memory
agent.vitals, agent.fleet_seen = real_vitals, real_fleet

web = ThreadingHTTPServer(("127.0.0.1", 0), agent.Handler)
threading.Thread(target=web.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{web.server_address[1]}"


os.environ["DOUGLAS_OWNER_MEMORY_RELAY"] = "synthetic-owner"
def call(path, body=None, relay=True):
    req = urllib.request.Request(base + path, headers={"X-Memory-Owner":"synthetic-owner"} if relay else {}, method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


check("without the token, nothing", (call("/memory?op=list")[0], call("/memory", {"op": "purge", "id": first})[0],
                                     call("/memory?token=wrong&op=list")[0]), (403, 403, 403))
check("a word about a page is asked for with the token like everything else, and a yes cannot be put in it",
      (call("/page", {"id": "a1b2c3d4", "do": "ack"})[0], call("/page?token=wrong", {"id": "a1b2c3d4", "do": "ack"})[0],
       call("/page?token=t", {"id": "a1b2c3d4", "do": "ack", "yes": True})[0],
       call("/page?token=t", {"id": "a1b2c3d4", "do": "ack"})),
      (403, 403, 400, (200, {"ok": False, "message": "no voice pipeline installed on Douglas yet"})))
check("the agent transport credential alone cannot read private records",
      call("/memory?token=t&op=list",relay=False)[0],403)
code, got = call("/memory?token=t&op=list&q=coffee&status=active")
check("with it, the list", (code, [m["text"] for m in got["memories"]]), (200, ["Sam takes his coffee with milk."]))
check("a GET cannot change anything", (call(f"/memory?token=t&op=delete&id={first}")[0],
                                       call(f"/memory?token=t&op=purge&id={first}")[0],
                                       desk.store.get(first)["status"]), (400, 400, "active"))
check("a POST cannot be made to ask what only the assistant asks",
      (call("/memory?token=t", {"op": "remember", "kind": "fact", "text": "The sky is green."})[0],
       call("/memory?token=t", {"op": "log", "name": "x"})[0], call("/memory?token=t", {})[0],
       call("/memory?token=t", ["purge"])[0]), (400, 400, 400, 400))
desk.owner("notice_raise", {"key": "gone:dougvoice", "rule": "gone", "subject": "DOUGVOICE", "severity": "warning",
                            "text": "DOUGVOICE is not answering."})
code, got = call("/memory?token=t&op=notices")
nid = got["open"][0]["id"]
check("the owner's screen reads the notices and where each severity goes", (code, got["open"][0]["text"],
                                                                         got["prefs"]["critical"]),
      (200, "DOUGVOICE is not answering.", {"tell": True, "aloud": False}))
check("acknowledges one, and says where a severity is to go",
      (call("/memory?token=t", {"op": "notice_ack", "id": nid})[1]["changed"],
       call("/memory?token=t", {"op": "notice_prefs", "severity": "warning", "tell": False, "aloud": {"x": 1}})[1]["prefs"]["warning"]),
      (True, {"tell": False, "aloud": False}))
check("and cannot raise one or clear one: only the watch in this program does, and nothing that comes in over "
      "the network", (call("/memory?token=t", {"op": "notice_raise", "key": "x", "rule": "x", "subject": "x",
                                               "severity": "critical", "text": "Made up."})[0],
                      call("/memory?token=t", {"op": "notice_clear", "key": "gone:dougvoice"})[0],
                      call("/memory?token=t&op=notice_clear&key=gone:dougvoice")[0],
                      len(desk.owner("notices", {})["open"])), (400, 400, 400, 1))
code, got = call("/memory?token=t", {"op": "delete", "id": first})
check("deleted from the owner's screen", (code, got["status"], desk.assistant("recall", {"text": "coffee"})["memories"]),
      (200, "deleted", []))
code, got = call("/memory?token=t", {"op": "restore", "id": first})
check("and brought back", (got["status"], len(desk.assistant("recall", {"text": "coffee"})["memories"])), ("active", 1))
check("a memory that is not there is said so, and the agent stays up",
      (call("/memory?token=t&op=get&id=999")[1], call("/memory?token=t&op=get&id=x")[1]["ok"]),
      ({"ok": False, "text": "There is no such memory."}, False))
code, got = call("/memory?token=t", {"op": "add", "kind": "fact", "subject": "the door code",
                                     "text": "The password is hunter2hunter2."})
check("a secret is refused at the door whoever brings it", (got["ok"], "password" in got["text"]), (False, True))
call("/memory?token=t", {"op": "purge", "id": first})
check("purged, it is gone", (call(f"/memory?token=t&op=get&id={first}")[1]["ok"],
                             call("/memory?token=t&op=stats")[1]["active"]), (False, 0))
doors["owner"].shutdown()
doors["owner"].server_close()
check("the memory gone quiet is said, and is no error of the agent's",
      call("/memory?token=t&op=stats"), (200, {"ok": False, "text": "Douglas's memory did not answer."}))

print("-- Retro Lab, for the owner, and what the watch makes of it --")
os.environ.update(RETRO_DIR=os.path.join(tmp, "retro"), RETRO_RESERVE_GB="0",
                  RETRO_LSBLK=os.path.join(tmp, "no-lsblk"), RETRO_DDRESCUE=os.path.join(tmp, "no-ddrescue"))
spec = importlib.util.spec_from_file_location("retrosvc", os.path.join(here, "douglas-retro.py"))
retrosvc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retrosvc)
retrosvc.log = lambda msg: None
rlab = retrosvc.Lab()
threading.Thread(target=rlab.work, daemon=True).start()
rdoor = retrosvc.Server(os.path.join(tmp, "retro-owner.sock"), retrosvc.Door)
rdoor.role, rdoor.lab, rdoor.may = "owner", rlab, {os.getuid()}
threading.Thread(target=rdoor.serve_forever, daemon=True).start()
check("not installed is said, and is not an error",
      agent.retro("storage", {}, agent.RETRO_LOOKS), (200, {"ok": False, "absent": True, "text": "Retro Lab is not installed on Douglas."}))
agent.RETRO_OWNER_SOCKET = os.path.join(tmp, "retro-owner.sock")
code, got = agent.retro("storage", {"junk": "x"}, agent.RETRO_LOOKS)
check("the archive, through the owner's door", (code, got["ok"], got["storage"]["images"]), (200, True, 0))
check("a change is not a look, the watch's question is not the network's, and a question is a word",
      [agent.retro(op, {"id": 1, "sure": True}, allowed)[0] for op, allowed in (
          ("remove", agent.RETRO_LOOKS), ("watch", agent.RETRO_LOOKS), ("watch", agent.RETRO_CHANGES),
          (["images"], agent.RETRO_LOOKS))], [400] * 4)
check("every look is one the service answers, and every change one it knows",
      ([op for op in agent.RETRO_LOOKS if op not in dict(rlab.OPS, **rlab.OWNERS)],
       [op for op in agent.RETRO_CHANGES if op not in dict(rlab.OPS, **rlab.OWNERS)]), ([], []))
import base64      # noqa: E402
adf = b"DOS\x00" + bytes(901116)
up = agent.retro("upload_begin", {"name": "Deluxe Paint.adf", "size": len(adf)}, agent.RETRO_CHANGES)[1]["upload"]
at = 0
while at < len(adf):
    at = agent.retro("upload_piece", {"id": up, "offset": at, "data": base64.b64encode(adf[at:at + 400000]).decode()},
                     agent.RETRO_CHANGES)[1]["received"]
job = agent.retro("upload_end", {"id": up, "machine": "Amiga 500"}, agent.RETRO_CHANGES)[1]["job"]
for _ in range(200):
    if agent.retro("job", {"id": job}, agent.RETRO_LOOKS)[1]["job"]["state"] in retrosvc.OVER:
        break
    time.sleep(0.05)
check("an image uploaded in pieces through it is in the archive",
      [(i["label"], i["kind"], i["machine"]) for i in agent.retro("images", {}, agent.RETRO_LOOKS)[1]["images"]],
      [("Deluxe Paint.adf", "floppies", "Amiga 500")])
import hashlib as _hl      # noqa: E402
rimg = agent.retro("images", {}, agent.RETRO_LOOKS)[1]["images"][0]
asrv = ThreadingHTTPServer(("127.0.0.1", 0), agent.Handler)
threading.Thread(target=asrv.serve_forever, daemon=True).start()
was_token, agent.TOKEN = agent.TOKEN, "agent-token"


def afile(query):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{asrv.server_address[1]}/retro/file?{query}", timeout=10) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), {}


code, body, heads = afile(f"token=agent-token&what=master&id={rimg['id']}")
check("a file is handed over as it is, in one answer made of the door's pieces, with its length and a name to keep it by",
      (code, _hl.sha256(body).hexdigest(), heads.get("Content-Length"), heads.get("Content-Disposition")),
      (200, rimg["sha256"], str(len(adf)), 'attachment; filename="Deluxe Paint.adf.img"'))
check("without the token, what is not a thing Retro Lab hands over, what is not a number, and what is not there",
      [afile(q)[0] for q in (f"what=master&id={rimg['id']}", "token=agent-token&what=catalogue&id=1", "token=agent-token&what=file&id=../x",
                             "token=agent-token&what=file&id=999")], [403, 400, 400, 404])
check("a piece is asked for by that route and by nothing that comes in as a question",
      [agent.retro("piece", {"what": "master", "id": rimg["id"]}, allowed)[0] for allowed in (agent.RETRO_LOOKS, agent.RETRO_CHANGES)], [400, 400])


# A machine that is running, as far as its screen and sound go: a stand-in for the stage an emulator is on.
class OnStage:
    env = {"PULSE_SERVER": "unix:nowhere"}
    def __init__(self): self.n, self.pressed = 0, []
    def frame(self, after, wait):
        self.n += 1
        return self.n, b"\xff\xd8 picture %d \xff\xd9" % self.n
    def heard(self, offset):
        return offset + 4, b"\x01\x00\x02\x00"
    def xdo(self, *a): self.pressed.append(a)
    def close(self): pass


class Running:
    returncode = None
    def poll(self): return None


stage = OnStage()
rlab.machines["0badc0de"] = {"proc": Running(), "stage": stage, "home": tmp, "kind": "console", "image": rimg["id"], "label": "a game",
                             "started": time.time(), "mb": 64, "w": 640, "h": 480, "game": None}


def alive(what, query, take):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{asrv.server_address[1]}/retro/{what}?{query}", timeout=10) as r:
            got = r.read(take)
            rlab.machines.pop("0badc0de", None) if "stop" in query else None
            return r.status, got, r.headers.get("Content-Type"), r.headers.get("X-Sound-Rate"), (r.read() if "stop" in query else b"")[-2:]
    except urllib.error.HTTPError as e:
        return e.code, e.read(), "", "", b""


code, got, kind, _, _ = alive("screen", "token=agent-token&id=0badc0de", 170)
check("a running machine's screen comes as one picture after another, each a part of one long answer",
      (code, kind, got[:75], got.count(b"--retroframe")),
      (200, "multipart/x-mixed-replace; boundary=retroframe",
       b"--retroframe\r\nContent-Type: image/jpeg\r\nContent-Length: 15\r\n\r\n\xff\xd8 picture 1 ", 3))
code, got, kind, rate, _ = alive("sound", "token=agent-token&id=0badc0de", 12)
check("what it plays comes as plain samples, and at what rate is said", (code, kind, rate, got), (200, "application/octet-stream", "22050", b"\x01\x00\x02\x00" * 3))
code, got, kind, _, _ = alive("sound", "token=agent-token&id=0badc0de&wav=1", 48)
check("or as a WAV with no end, for a player that wants a file", (kind, got[:4], got[8:16], got[24:28], got[44:]),
      ("audio/wav", b"RIFF", b"WAVEfmt ", (22050).to_bytes(4, "little"), b"\x01\x00\x02\x00"))
code, got, kind, _, _ = alive("screen", "token=agent-token&id=0badc0de&one=1", 4000)
check("or one picture and no more, for a screen that asks again instead", (code, kind, got[:2], got[-2:], len(got)), (200, "image/jpeg", b"\xff\xd8", b"\xff\xd9", 15))
check("a button put down and let go reaches the machine in that order, through the list of changes and not the list of looks",
      ([agent.retro("press", {"id": "0badc0de", "key": "pad:a", "down": d}, agent.RETRO_CHANGES)[1]["ok"] for d in (True, False)],
       stage.pressed, agent.retro("press", {"id": "0badc0de", "key": "pad:a"}, agent.RETRO_LOOKS)[0]),
      ([True, True], [("keydown", "x"), ("keyup", "x")], 400))
check("without the token, what is not a machine, and a machine that is not running",
      [alive("screen", q, 10)[0] for q in ("id=0badc0de", "token=agent-token&id=../x", "token=agent-token&id=ffffffff")], [403, 400, 404])
check("a picture is asked for by that route and by nothing that comes in as a question",
      [agent.retro("frame", {"id": "0badc0de"}, allowed)[0] for allowed in (agent.RETRO_LOOKS, agent.RETRO_CHANGES)], [400, 400])
check("what unlocks a volume is a change and never a question, which would put it in an address",
      [agent.retro("unlock", {"id": 999, "password": "x"}, allowed)[0] for allowed in (agent.RETRO_LOOKS, agent.RETRO_CHANGES)], [400, 200])
code, got, _, _, end = alive("screen", "token=agent-token&id=0badc0de&stop", 40)
check("and when the machine is stopped the answer ends, with its last picture whole", (code, end), (200, b"\r\n"))
agent.TOKEN = was_token
asrv.shutdown()
R = {"storage": {"low": True, "left": 3 << 30}, "unsound": [{"id": 4, "label": "Performa hard drive"}],
     "failed": [{"id": "aa11bb22", "kind": "acquire", "what": "QUANTUM FIREBALL", "error": "ddrescue could not read the drive"}],
     "partial": [{"id": "cc33dd44", "kind": "acquire", "what": "Seagate ST3491A", "bad": 4096, "areas": 2}],
     "finished": [{"id": "ee55ff66", "kind": "acquire", "what": "IBM DORS", "image": 7},
                  {"id": "0a0b0c0d", "kind": "import", "what": "Workbench.adf", "image": 8},
                  {"id": "1a2b3c4d", "kind": "recover", "what": "image 7 (IBM DORS)", "image": 7}]}
got = {f["key"]: f for f in agent.findings(None, None, [], NOWW, dict(memo(), retro=R))}
check("what Retro Lab says holds, each as a notice of its own and how bad",
      {k: (f["severity"], f["subject"]) for k, f in got.items() if k.startswith("retro")},
      {"retro:unsound:4": ("critical", "Retro Lab"), "retro:failed:aa11bb22": ("warning", "Retro Lab"),
       "retro:partial:cc33dd44": ("warning", "Retro Lab"), "retro:done:ee55ff66": ("information", "Retro Lab"),
       "retro:done:0a0b0c0d": ("information", "Retro Lab"), "retro:done:1a2b3c4d": ("information", "Retro Lab"), "retro:room": ("warning", "Retro Lab")})
check("in sentences that say what to do about it",
      [got["retro:unsound:4"]["text"], got["retro:partial:cc33dd44"]["text"], got["retro:done:ee55ff66"]["text"],
       got["retro:done:0a0b0c0d"]["text"], got["retro:done:1a2b3c4d"]["text"], got["retro:room"]["text"]],
      ["An image in Retro Lab's archive no longer matches its checksum: image 4, Performa hard drive. The file has "
       "changed on the disk since it was archived.",
       "A drive could not be read whole (Seagate ST3491A): 4 KB in 2 places is missing. It waits for you in Mission "
       "Control: try again, or keep it as it is.",
       "Retro Lab has finished imaging IBM DORS: it is image 7 in the archive.",
       "Retro Lab has finished bringing in Workbench.adf: it is image 8 in the archive.",
       "Retro Lab has finished recovering the files of image 7 (IBM DORS): they can be searched now.",
       "Retro Lab's archive is nearly full: room for 3.0 GB more when this was raised."])
check("with Retro Lab away, or not installed, the watch finds nothing of it and nothing falls over",
      [[f for f in agent.findings(None, None, [], NOWW, dict(memo(), **m)) if f["key"].startswith("retro")]
       for m in ({}, {"retro": None})], [[], []])
agent.vitals, agent.fleet_seen = lambda: None, lambda: None
was_fleet, agent.FLEET_URL = agent.FLEET_URL, ""
RAISED = []
real_memory = agent.memory
agent.memory = lambda op, fields, allowed: (200, (RAISED.append((op, fields.get("key"), fields.get("text"))) or
                                                 {"ok": True, "what": "raised"}) if op == "notice_raise" else {"ok": True})
w3, m3 = agent.Watch(), memo()
with contextlib.redirect_stdout(io.StringIO()) as said3:
    looked = [agent.look(w3, m3, NOWW + 9000 + t) for t in (0, 20)]
check("looked at for real: the upload that just finished is raised as information, once, on the path every notice takes",
      (looked, [(op, text) for op, _key, text in RAISED], "Deluxe" in said3.getvalue()),
      ([(1, 0), (0, 0)], [("notice_raise", "Retro Lab has finished bringing in Deluxe Paint.adf: it is image 1 in the "
                                           "archive.")], False))
agent.memory = real_memory
agent.FLEET_URL = was_fleet
agent.vitals, agent.fleet_seen = real_vitals, real_fleet
rdoor.shutdown()

print("-- the workstation's card and the work sent to it, for the owner, and what the watch makes of it --")
os.environ.update(COMPUTE_DIR=os.path.join(tmp, "compute"), COMPUTE_RUN=os.path.join(tmp, "compute-run"),
                  COMPUTE_TAILSCALE="none", COMPUTE_WORKERS="", COMPUTE_GPU_TOKEN="a-token-for-the-card",
                  COMPUTE_CPU="0", COMPUTE_VOICE_STATE=os.path.join(tmp, "no-voice.json"))
spec = importlib.util.spec_from_file_location("computesvc", os.path.join(here, "douglas-compute.py"))
computesvc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(computesvc)
computesvc.log = lambda msg: None
comp = computesvc.Compute()
cdoor = computesvc.Server(os.path.join(tmp, "compute-owner.sock"), computesvc.Door)
cdoor.role, cdoor.compute, cdoor.may = "owner", comp, {os.getuid()}
threading.Thread(target=cdoor.serve_forever, daemon=True).start()
check("not installed is said, and is not an error",
      agent.compute("overview", {}, agent.COMPUTE_LOOKS),
      (200, {"ok": False, "absent": True, "text": "douglas-compute is not installed on Douglas."}))
agent.COMPUTE_OWNER_SOCKET = os.path.join(tmp, "compute-owner.sock")
code, got = agent.compute("overview", {"junk": "x"}, agent.COMPUTE_LOOKS)
check("the card, through the owner's door: no workstation found yet, nothing waiting, and it says so in a sentence",
      (code, got["ok"], got["worker"], got["queue"]["queued"], got["card"], got["text"]),
      (200, True, {"known": False, "present": False, "why": "not found yet"}, 0, None,
       "The workstation has not been found (not found yet). Nothing is waiting."))
check("every question this can ask is one the owner's door answers",
      [op for op in dict(agent.COMPUTE_LOOKS, **agent.COMPUTE_CHANGES) if op not in comp.OWNER], [])
check("and it asks for nothing through the door of the programs that have work done",
      [op for op in ("submit", "result", "wait") if op in dict(agent.COMPUTE_LOOKS, **agent.COMPUTE_CHANGES)], [])
check("a change cannot be made by looking", agent.compute("card", {"on": False}, agent.COMPUTE_LOOKS)[0], 400)
check("without the token, nothing of the card", (call("/compute?op=overview")[0], call("/compute", {"op": "card", "on": False})[0],
                                                 call("/compute?token=wrong&op=overview")[0]), (403, 403, 403))
check("with it, the same over the network; a change asked for with a GET is refused",
      (call("/compute?token=t&op=overview")[1]["worker"]["known"], call("/compute?token=t&op=card&on=false")[0],
       call("/compute?token=t&op=jobs&limit=5")[1]), (False, 400, {"ok": True, "jobs": []}))
agent.COMPUTE_SHORT.at = 0.0
st = agent.status()["compute"]
check("the panel's frame carries the short of it",
      (st["ok"], st["card_on"], st["worker"]["known"], st["queue"]["running"], st["active"], st["failed"], st["text"][:14]),
      (True, True, False, 0, [], 0, "The workstatio"))
code, got = call("/compute?token=t", {"op": "card", "on": False})
check("the owner switches the card off from a screen, and the next frame says so without waiting for its two seconds",
      (code, got, agent.status()["compute"]["card_on"], comp.cfg["card_on"]),
      (200, {"ok": True, "card_on": False}, False, False))
check("a switch that is neither on nor off is the service's to refuse, in its own words",
      call("/compute?token=t", {"op": "card", "on": "perhaps"}), (200, {"ok": False, "text": "on: true or false."}))
check("the worker's own switch, with no worker there, says so",
      call("/compute?token=t", {"op": "lane", "batch": "shut"})[1]["why"], "away")
call("/compute?token=t", {"op": "card", "on": True})

# What it makes of an answer, by itself: a workstation in Windows with a game
# on it, a job being done here instead, and more than a frame should carry.
O = {"ok": True, "now": NOWW, "since": NOWW - 500, "card_on": True,
     "worker": {"known": True, "present": True, "machine": "GPU-5060", "name": "DOUGDUALBOOT", "os": "windows",
                "addresses": 2, "systems": ["linux", "windows"], "last_seen": NOWW, "away_s": 0.0, "changes": 3,
                "last_change": NOWW - 900},
     "card": {"present": True, "name": "NVIDIA GeForce RTX 5060 Ti", "mem_total_mib": 16311, "mem_used_mib": 9000,
              "mem_free_mib": 7311, "util_pct": 97, "temp_c": 71},
     "lane": {"open": False, "why": "yield", "switch": "open", "hold_s": 0.0, "yielding_to": ["FlightSimulator2024.exe"],
              "foreign": True, "foreign_by": ["load"], "unaccounted_mib": 8800},
     "face": {"present": False, "busy": False, "watched": True},
     "engines": {"transcribe": {"state": "stopped", "kinds": ["transcribe"], "loaded": False, "off": False}},
     "thresholds_measured": False, "worker_job": None,
     "here": {"engine": {"state": "busy", "loaded": True, "model": "large-v3-turbo", "device": "cpu"},
              "kinds": ["transcribe"], "talking": False},
     "queue": {"queued": 3, "running": 1, "interactive": 0, "background": 4, "oldest_s": 40.0, "audio_s": 900.0,
               "waiting": ["the engine here is busy"]},
     "active": [{"id": f"rec-1-{n:03d}", "group": "rec-1", "kind": "transcribe", "priority": "background", "lane": "cpu",
                 "os": "", "state": "running", "progress": 0.4, "fallback": "yield", "audio_s": 300.0, "done_s": 120.0}
                for n in range(9)],
     "fallback": {"now": True, "why": "yield", "jobs_24h": 2, "last": {"at": NOWW - 60, "why": "yield"}},
     "day": {"card_done": 12, "here_done": 2, "failed": 0, "cancelled": 0}, "speed": {"card": 41.5, "here": 2.3},
     "failed": [], "unproven": [], "events": [{"at": NOWW - n, "what": "done here", "job": f"rec-1-{n:03d}", "detail": ""}
                                              for n in range(20)],
     "text": "The workstation is in Windows; its card is not to be had just now (yield). 1 under way, 3 waiting. "
             "Work is being done here instead of on the card (yield)."}
real_compute = agent.compute
agent.compute = lambda op, fields, allowed, wait=20.0: (200, O)
got = agent.compute_short()
check("the short of it is what a screen shows: which system, the card, why it is not to be had, what is under way "
      "and where, what waits, what was done here instead",
      (got["worker"]["os"], got["card"]["util_pct"], got["lane"]["why"], got["lane"]["yielding_to"], got["measured"],
       got["queue"]["queued"], got["fallback"]["now"], got["fallback"]["why"], got["here"]["engine"]["state"],
       got["speed"], got["day"]["card_done"]),
      ("windows", 97, "yield", ["FlightSimulator2024.exe"], False, 3, True, "yield", "busy", {"card": 41.5, "here": 2.3}, 12))
check("with only so many jobs and so much of what happened as a frame every two seconds should carry",
      (len(got["active"]), len(got["events"]), got["events"][0]["at"], len(json.dumps(got)) < 6000),
      (6, 5, NOWW, True))
agent.compute = lambda op, fields, allowed, wait=20.0: (200, {"ok": True, "worker": "nonsense", "active": "x",
                                                                "events": [1, 2], "queue": None, "card": []})
got = agent.compute_short()
check("an answer in a shape it does not know is passed on as nothing, not as it came",
      (got["worker"], got["active"], got["events"], got["queue"], got["card"]),
      ({"known": False, "present": False}, [], [], {}, None))
agent.compute = real_compute
agent.COMPUTE_OWNER_SOCKET = os.path.join(tmp, "nobody-compute.sock")
agent.COMPUTE_SHORT.at = 0.0
check("installed and not answering is said as that: a different thing to show from not being there",
      (agent.status()["compute"], agent.compute("overview", {}, agent.COMPUTE_LOOKS)[1]["text"]),
      ({"ok": False, "text": "douglas-compute on Douglas did not answer."}, "douglas-compute on Douglas did not answer."))
agent.COMPUTE_OWNER_SOCKET = os.path.join(tmp, "compute-owner.sock")

got = [f for f in agent.findings(None, None, [], NOWW, dict(memo(), compute=O)) if f["key"].startswith("compute")]
check("a game on the workstation and its work done here instead is the card doing as it was told: the watch says nothing",
      got, [])
BAD = dict(O, worker=dict(O["worker"], present=False, away_s=700.0, os="linux"), card=None, lane=None, engines=None,
           unproven=[{"host": "100.101.102.103", "why": "did not prove the token"}],
           here={"engine": {"state": "failed", "why": "the engine did not say it was ready"}, "kinds": ["transcribe"]},
           failed=[{"id": "rec-1-004", "group": "rec-1", "kind": "transcribe", "finished": NOWW - 30,
                    "why": "the card failed it; so did this machine"}],
           queue=dict(O["queue"], running=0, oldest_s=2000.0, waiting=["no engine for it here"]))
got = {f["key"]: f for f in agent.findings(None, None, [], NOWW, dict(memo(), compute=BAD))}
check("what is not meant to happen is found, each as a notice of its own: the card gone, something that is not "
      "believed, the engine here not starting, a job given up on, work that waits and is done nowhere",
      {k: (f["severity"], f["after"], f["hold"]) for k, f in got.items() if k.startswith("compute")},
      {"compute:away": ("warning", 600.0, 60), "compute:unproven": ("warning", 120, 300),
       "compute:engine:here": ("warning", 120, 300), "compute:failed:rec-1-004": ("warning", 0, 0),
       "compute:waiting": ("warning", 0, 120)})
check("each in a sentence that stays true for as long as it is open",
      [got[k]["text"] for k in ("compute:away", "compute:unproven", "compute:engine:here", "compute:failed:rec-1-004",
                                "compute:waiting")],
      ["The workstation's card is not answering Douglas, and has not for longer than changing from one system to "
       "the other takes. What would be done on it is done on Douglas instead, more slowly.",
       "A machine answers where the card's worker would and cannot show that it holds a token Douglas has "
       "(100.101.102.103): nothing is sent to it. If it is the workstation under its other system, that system's "
       "token is missing from COMPUTE_GPU_TOKEN on Douglas.",
       "The engine that does the card's work on Douglas, when the card is not to be had, does not start: the engine "
       "did not say it was ready.",
       "Work sent to the card failed and was given up on (transcribe, job rec-1-004): the card failed it; so did "
       "this machine",
       "Work for the card has been waiting for a long time and is being done nowhere: no engine for it here."])
w4, m4 = agent.Watch(), dict(memo(), compute=dict(BAD, unproven=[], failed=[], here={}, queue={}))
seen4 = [[f["key"] for f in w4.see([f for f in agent.findings(None, None, [], NOWW + t, m4) if f["rule"] == "compute"],
                                   NOWW + t)[0]] for t in (0, 120, 599, 601)]
check("the card not answering while the workstation changes from one system to the other raises nothing; "
      "ten minutes of it does, once", seen4, [[], [], [], ["compute:away"]])
check("with the card switched off by the owner, its not answering is nothing to say",
      [f["key"] for f in agent.findings(None, None, [], NOWW, dict(memo(), compute=dict(
          BAD, card_on=False, unproven=[], failed=[], here={}, queue={}))) if f["rule"] == "compute"], [])
ENG = dict(O, engines={"transcribe": {"state": "failed", "why": "cublas64_12.dll could not be loaded"}},
           card=dict(O["card"], temp_c=95))
got = {f["key"]: f for f in agent.findings(None, None, [], NOWW, dict(memo(), compute=ENG))}
check("the engine on the card not starting says under which system; and the card's own reading of how hot it is "
      "is used where the Pi gave none, under either system",
      ([got["compute:engine:card:transcribe"]["text"], got["hot:workstation"]["text"]], got["hot:workstation"]["severity"]),
      (["The transcribe engine on the workstation's card does not start under Windows: cublas64_12.dll could not be "
        "loaded. That work is done on Douglas instead.",
        "DOUG DUALBOOT is running hot: 95 degrees C when this was raised, over its line of 92."], "critical"))
got = [f for f in agent.findings(None, FLEET, [], NOWW, dict(memo(), compute=ENG)) if f["key"] == "hot:workstation"]
check("where the Pi did give a reading, that is the one, and there is one notice and not two",
      [(f["text"][:40], f["severity"]) for f in got], [("DOUG DUALBOOT is running hot: 93 degrees", "critical")])
check("with douglas-compute away, or not installed, the watch finds nothing of it and nothing falls over",
      [[f for f in agent.findings(None, None, [], NOWW, dict(memo(), **m)) if f["key"].startswith("compute")]
       for m in ({}, {"compute": None}, {"compute": {"ok": True}})], [[], [], []])
agent.vitals, agent.fleet_seen = lambda: None, lambda: None
was_fleet, agent.FLEET_URL = agent.FLEET_URL, ""
comp.ledger.x("INSERT INTO jobs (id, kind, priority, state, why, submitted, finished) VALUES "
              "('rec-9-001', 'transcribe', 'background', 'failed', 'the card failed it; so did this machine', ?, ?)",
              time.time() - 60, time.time() - 30)
RAISED = []
agent.memory = lambda op, fields, allowed: (200, (RAISED.append((op, fields.get("key"), fields.get("text"))) or
                                                 {"ok": True, "what": "raised"}) if op == "notice_raise" else {"ok": True})
w5, m5 = agent.Watch(), memo()
with contextlib.redirect_stdout(io.StringIO()):
    looked = [agent.look(w5, m5, NOWW + 20000 + t) for t in (0, 20)]
check("looked at for real, through the owner's door: a job the service gave up on is raised, once",
      (looked, [(op, key) for op, key, _text in RAISED]), ([(1, 0), (0, 0)], [("notice_raise", "compute:failed:rec-9-001")]))
agent.compute("forget", {"id": "rec-9-001"}, agent.COMPUTE_CHANGES)
with contextlib.redirect_stdout(io.StringIO()):
    looked = agent.look(w5, m5, NOWW + 20040)
check("and is over once the owner has it forgotten", looked, (0, 1))
agent.memory = real_memory
agent.FLEET_URL = was_fleet
agent.vitals, agent.fleet_seen = real_vitals, real_fleet
agent.COMPUTE_OWNER_SOCKET = ""
agent.COMPUTE_SHORT.at = 0.0
cdoor.shutdown()
comp.close()

print("-- meetings: recorded, read and approved from the owner's screens, and what the watch makes of them --")
os.environ.update(SECRETARY_DIR=os.path.join(tmp, "secretary"), SECRETARY_RUN=os.path.join(tmp, "secretary-run"),
                  SECRETARY_COMPUTE="", SECRETARY_LLM_URL="")
spec = importlib.util.spec_from_file_location("secsvc", os.path.join(here, "douglas-secretary.py"))
secsvc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(secsvc)
secsvc.log = lambda msg: None
sec = secsvc.Secretary()                 # its threads are not started: nothing here needs them
sdoor = secsvc.Server(os.path.join(tmp, "secretary-owner.sock"), secsvc.Door)
sdoor.role, sdoor.secretary, sdoor.may = "owner", sec, {os.getuid()}
threading.Thread(target=sdoor.serve_forever, daemon=True).start()
check("not installed is said, and is not an error", agent.secretary("overview", {}, agent.SECRETARY_LOOKS),
      (200, {"ok": False, "absent": True, "text": "douglas-secretary is not installed on Douglas."}))
agent.SECRETARY_OWNER_SOCKET = os.path.join(tmp, "secretary-owner.sock")
code, got = agent.secretary("overview", {"junk": "x"}, agent.SECRETARY_LOOKS)
check("through the owner's door: nothing recorded, nothing kept", (code, got["ok"], got["kept"], got["text"]),
      (200, True, 0, "Nothing is being recorded."))
asks = dict(agent.SECRETARY_LOOKS, **agent.SECRETARY_CHANGES, **agent.SECRETARY_OWN)
check("every question this can ask is one the owner's door answers", [op for op in asks if op not in sec.OWNER], [])
check("and every one the door answers can be asked", [op for op in sec.OWNER if op not in asks], [])
check("a recording cannot be started by looking",
      agent.secretary("start", {"id": "meet-agent-1", "consent": True}, agent.SECRETARY_LOOKS)[0], 400)
check("without the token, nothing of a meeting",
      (call("/secretary?op=overview")[0], call("/secretary", {"op": "start", "id": "meet-agent-1", "consent": True})[0],
       call("/secretary?token=wrong&op=overview")[0]), (403, 403, 403))
check("consent is the service's to insist on, in its own words",
      call("/secretary?token=t", {"op": "start", "id": "meet-agent-1"})[1]["why"], "consent")
code, got = call("/secretary?token=t", {"op": "start", "id": "meet-agent-1", "consent": True, "by": "phone",
                                        "title": "Kitchen planning"})
check("with it, a recording begins", (code, got["session"]["state"], got["session"]["title"]),
      (200, "recording", "Kitchen planning"))
agent.SECRETARY_SHORT.at = 0.0
st = agent.status()["secretary"]
check("every screen's frame says a recording is under way, for how long, and nothing of what it is about",
      (st["ok"], st["current"]["state"], st["current"]["scope"], st["current"]["elapsed_s"] >= 0, st["kept"],
       "Kitchen" in json.dumps(st)), (True, "recording", "phone", True, 1, False))
got = agent.voice_brief()
check("and so does the few words every screen is sent, for the mark that shows wherever the panel is",
      (sorted(got["recording"]), got["recording"]["state"], got["recording"]["scope"], "Kitchen" in json.dumps(got),
       "meet-agent-1" in json.dumps(got)),
      (["asked", "elapsed_s", "interrupted", "scope", "state"], "recording", "phone", False, False))
import base64  # noqa: E402
second = bytes(32000)
check("a piece of sound comes as base64 and goes on as what it is",
      (call("/secretary?token=t", {"op": "piece", "id": "meet-agent-1", "n": 0, "t0": 0.0,
                                   "audio": base64.b64encode(second).decode()})[1],
       os.path.getsize(os.path.join(tmp, "secretary", "audio", "meet-agent-1", "000000.pcm"))),
      ({"ok": True, "next": 1, "at": 0.0}, 32000))
check("what is not base64 is not sound",
      call("/secretary?token=t", {"op": "piece", "id": "meet-agent-1", "n": 1, "audio": "not base64!"})[1]["why"], "audio")
check("nothing is changed with a GET", (call("/secretary?token=t&op=stop&id=meet-agent-1")[0],
                                        sec.session("meet-agent-1")["state"]), (400, "recording"))
check("a place marked, a pause and a stop are passed on",
      [call("/secretary?token=t", dict(a, id="meet-agent-1"))[1]["ok"] for a in (
          {"op": "bookmark", "note": "the quote"}, {"op": "pause"}, {"op": "resume"}, {"op": "stop", "pieces": 1})],
      [True] * 4)
# Written down and summarized, as douglas-secretary's own tests see done: put
# there by hand, since there is no recogniser and no model here.
for i, text in enumerate(("Ann said the quote from Harlow is 14000 pounds.", "Ben will ring them on Friday.")):
    sec.ledger.x("INSERT INTO lines (session, span, i, t0, t1, text) VALUES ('meet-agent-1', 0, ?, ?, ?, ?)",
                 i, 3.0 * i, 3.0 * i + 3, text)
sec.ledger.x("INSERT INTO spans (session, k, first, a, b, t0, dur, job, state, lane) VALUES "
             "('meet-agent-1', 0, 0, 0, 16000, 0, 1, 'sec.meet-agent-1.0', 'done', 'cpu')")
sec.ledger.set("meet-agent-1", stage="ready", lines=2, spans=1, spans_done=1, transcribed=time.time())
sec.ledger.x("INSERT INTO summaries (session, state, text, by) VALUES ('meet-agent-1', 'done', "
             "'They will go with Harlow.', 'model')")
for n, (kind, text, due) in enumerate((("memory", "Harlow quoted 14000 pounds for the kitchen.", ""),
                                       ("reminder", "Ring Harlow to confirm", "Friday"),
                                       ("memory", "The alarm password is hunter2-swordfish.", ""))):
    sec.ledger.x("INSERT INTO candidates (session, n, kind, text, at, lines, due) VALUES ('meet-agent-1', ?, ?, ?, "
                 "0, '[0]', ?)", n, kind, text, due)
code, got = call("/secretary?token=t&op=transcript&id=meet-agent-1&limit=1&words=1")
check("what was said, a page at a time, for the owner's screen",
      (code, [ln["text"] for ln in got["lines"]], got["lines"][0]["at"], got["lines"][0]["words"], got["more"]),
      (200, ["Ann said the quote from Harlow is 14000 pounds."], "00:00", [], True))
got = call("/secretary?token=t&op=summary&id=meet-agent-1")[1]
check("the summary and what is proposed", (got["summary"]["text"], [c["state"] for c in got["candidates"]]),
      ("They will go with Harlow.", ["proposed"] * 3))
code, got = call("/secretary?token=t&op=export&id=meet-agent-1&what=notes")
check("a meeting as a document, for the owner's screen to save: a PDF, and a name for the file",
      (code, got["ok"], got["what"], got["name"], base64.b64decode(got["pdf"])[:8], got["bytes"] > 500),
      (200, True, "notes", f"meeting-{time.strftime('%Y-%m-%d')}-kitchen-planning.pdf", b"%PDF-1.4", True))
check("asked for by looking and not by changing: making one changes nothing",
      (call("/secretary?token=t", {"op": "export", "id": "meet-agent-1"})[0], "export" in agent.SECRETARY_CHANGES),
      (400, False))
check("and one longer than a page of a transcript is not cut off on the way", agent.SECRETARY_EXPORT_MAX > 4_000_000, True)
# His memory, at its owner's door again: the one above was closed to show what the agent says of that.
mdoor = memsvc.Server(os.path.join(tmp, "owner-again.sock"), memsvc.Door)
mdoor.role, mdoor.desk = "owner", desk
threading.Thread(target=mdoor.serve_forever, daemon=True).start()
was_door, agent.MEMORY_OWNER_SOCKET = agent.MEMORY_OWNER_SOCKET, os.path.join(tmp, "owner-again.sock")
mems = lambda: agent.memory("list", {"limit": 50}, agent.MEMORY_LOOKS)[1]["total"]      # noqa: E731
before = mems()
check("recorded, written down, summarized and read: and nothing of it is in his memory, or in the record his "
      "memories are made from", (before, "Harlow" in open(transcript_file).read()), (before, False))
check("'written' is this program's word, and cannot be said from outside",
      (call("/secretary?token=t", {"op": "written", "id": "meet-agent-1", "n": 0})[0],
       sec.ledger.one("SELECT written FROM candidates WHERE session = 'meet-agent-1' AND n = 0")["written"]),
      (400, None))
code, got = call("/secretary?token=t", {"op": "approve", "id": "meet-agent-1", "n": 0})
kept = agent.memory("get", {"id": got["memory"]["id"]}, agent.MEMORY_LOOKS)[1]
check("a yes on the owner's screen puts it in his memory, as the owner's own note, with the meeting it came from",
      (code, got["ok"], got["candidate"]["written"], got["memory"]["what"], kept["kind"], kept["source"], kept["text"]),
      (200, True, True, "kept", "fact", "owner", "Harlow quoted 14000 pounds for the kitchen. (From the meeting of "
       + time.strftime("%-d %B %Y") + ', "Kitchen planning".)'))
got = call("/secretary?token=t", {"op": "approve", "id": "meet-agent-1", "n": 1, "text": "Ring Harlow on Friday morning."})[1]
kept = agent.memory("get", {"id": got["memory"]["id"]}, agent.MEMORY_LOOKS)[1]
check("a reminder becomes something to do, in the owner's wording if he changed it, with when",
      (kept["kind"], kept["text"].split(" (From")[0]), ("task", "Ring Harlow on Friday morning. By Friday."))
check("two taps, two memories", mems() - before, 2)
check("a yes said twice is one memory", (call("/secretary?token=t", {"op": "approve", "id": "meet-agent-1", "n": 0})[1]["why"],
                                         mems() - before), ("state", 2))
got = call("/secretary?token=t", {"op": "approve", "id": "meet-agent-1", "n": 2})[1]
check("what the memory will not keep is not called written, and the reason is the memory's",
      (got["ok"], got["why"], "password" in got["text"], mems() - before,
       sec.ledger.one("SELECT state, written FROM candidates WHERE session = 'meet-agent-1' AND n = 2")),
      (False, "memory", True, 2, {"state": "approved", "written": None}))
check("it is still waiting, and can be dismissed",
      (agent.secretary("overview", {}, agent.SECRETARY_LOOKS)[1]["waiting"],
       call("/secretary?token=t", {"op": "dismiss", "id": "meet-agent-1", "n": 2})[1]["candidate"]["state"],
       agent.secretary("overview", {}, agent.SECRETARY_LOOKS)[1]["waiting"]), (1, "dismissed", 0))

SO = {"ok": True, "now": NOWW, "current": {"id": "meet-x", "state": "recording", "elapsed_s": 7500.0,
                                           "interrupted": True, "asked": True},
      "limits": {"most_s": 14400.0}, "disk": {"used": 95, "quota": 100, "full": True},
      "sessions": [{"id": "meet-a", "stage": "failed", "started": NOWW - 86400},
                   {"id": "meet-b", "stage": "ready", "summary": "done", "waiting": 2, "started": NOWW - 86400,
                    "transcribed": NOWW - 90000},
                   {"id": "meet-c", "stage": "ready", "summary": "none", "waiting": 0, "started": NOWW - 7200,
                    "transcribed": NOWW - 600, "title": "Kitchen planning"},
                   {"id": "meet-d", "stage": "ready", "summary": "done", "waiting": 0, "started": NOWW - 90000,
                    "transcribed": NOWW - 86400},
                   {"id": "meet-e", "stage": "transcribing", "started": NOWW - 600}]}
got = {f["key"]: f for f in agent.findings(None, None, [], NOWW, dict(memo(), secretary=SO)) if f["rule"] == "secretary"}
check("the watch: a recording with no sound arriving, one that has gone on for hours, a full disk, a meeting that "
      "could not be written down, and one that is ready",
      sorted(got), ["secretary:failed:meet-a", "secretary:full", "secretary:interrupted", "secretary:long",
                    "secretary:ready:meet-b", "secretary:ready:meet-c"])
check("a meeting is ready news for an hour, or for as long as something waits for a yes; one being written down is none",
      ("secretary:ready:meet-d" in got, "secretary:ready:meet-e" in got), (False, False))
check("each in a sentence, the ready ones for information",
      (got["secretary:long"]["text"], got["secretary:ready:meet-b"]["severity"],
       got["secretary:ready:meet-b"]["text"][-57:], got["secretary:ready:meet-c"]["text"][-18:]),
      ("A recording has been under way for 2.1 hours. Is it still wanted? It stops by itself at 4.",
       "information", "2 things proposed for his memory wait for your yes or no.", "been written down."))
check("a meeting is named by its day, never by its title", "Kitchen" in json.dumps(list(got.values())), False)
check("with douglas-secretary away, or not installed, the watch finds nothing of it",
      [[f for f in agent.findings(None, None, [], NOWW, dict(memo(), **m)) if f["rule"] == "secretary"]
       for m in ({}, {"secretary": None}, {"secretary": {"ok": True}})], [[], [], []])
agent.SECRETARY_SHORT.at = 0.0
check("with nothing being recorded, those few words say nothing of a recording", "recording" in agent.voice_brief(), False)
agent.SECRETARY_OWNER_SOCKET = ""
agent.SECRETARY_SHORT.at = 0.0
agent.MEMORY_OWNER_SOCKET = was_door
mdoor.shutdown()
mdoor.server_close()
sdoor.shutdown()

print("-- older lines of the conversation, for a screen scrolled up --")
with open(transcript_file, "w") as f:
    for i in range(250):
        f.write(json.dumps({"ts": 1000 + i, "who": "user" if i % 2 == 0 else "douglas",
                            "text": f"line {i} " + "x" * (i % 37), "via": "phone"}) + "\n")
        if i == 120:
            f.write("not json at all\n")
    f.write('{"ts": 2000, "who": "douglas", "text": "a torn wri')
real_chunk = agent.TRANSCRIPT_CHUNK
agent.TRANSCRIPT_CHUNK = 97          # small chunks, so lines are cut between them
check("without the token, no older lines", call("/transcript?before=1100")[0], 403)
code, got = call("/transcript?token=t&before=1100&limit=5")
check("the five lines just before, oldest first, in the shape /status gives them",
      (code, got["ok"], [x["ts"] for x in got["lines"]], got["more"], sorted(got["lines"][0])),
      (200, True, [1095, 1096, 1097, 1098, 1099], True, ["text", "ts", "via", "who"]))
check("a line is given exactly as /status gives it",
      agent.transcript_before(1250, 1)["lines"], agent.transcript()[-1:])
got = agent.transcript_before(1125, 10)
check("a line that is not JSON is skipped, and no line is cut in two by a chunk",
      [x["text"].split()[1] for x in got["lines"]], [str(i) for i in range(115, 125)])
got = agent.transcript_before(1003, 30)
check("at the start of the record, what is left and no more", ([x["ts"] for x in got["lines"]], got["more"]),
      ([1000, 1001, 1002], False))
check("exactly enough left says there is no more", agent.transcript_before(1003, 3)["more"], False)
check("no `before` is the newest, the limit kept to a hundred, a strange one to the default",
      ([x["ts"] for x in agent.transcript_before(None, 2)["lines"]], len(agent.transcript_before("", 500)["lines"]),
       len(agent.transcript_before("nan", "lots")["lines"])), ([1248, 1249], 100, 30))
with open(transcript_file, "a") as f:
    f.write("\n")                # the record above may end in the middle of a line
    for i in range(6):
        f.write(json.dumps({"ts": 2000 + i, "who": "user" if i % 2 == 0 else "douglas", "text": f"line {i}",
                            "via": "phone", "chat": "a1b2c3d4e5f6" if i < 4 else "0123456789ab"}) + "\n")
with open(voice_file, "w") as f:
    json.dump({"state": "idle", "ts": time.time(), "chats": {"id": "a1b2c3d4e5f6", "title": "x", "list": []}}, f)
check("where he keeps several conversations, a screen is given the lines of the one in front of him, and its "
      "earlier ones are asked for by its number: another conversation's lines are not among them",
      ([x["text"] for x in agent.status()["transcript"]],
       [x["text"] for x in agent.transcript_before(2003, 10, "a1b2c3d4e5f6")["lines"]],
       [x["text"] for x in agent.transcript_before(None, 10, "0123456789ab")["lines"]],
       agent.transcript()[-1]["chat"], len(agent.transcript_before(None, 3, "../x")["lines"])),
      (["line 0", "line 1", "line 2", "line 3"][-agent.TRANSCRIPT_TURNS:], ["line 0", "line 1", "line 2"],
       ["line 4", "line 5"], "0123456789ab", 3))
with open(transcript_file, "w") as f:
    for i in range(12):
        f.write(json.dumps({"ts": 3000 + i, "who": "douglas", "text": f"{i} " + "long answer " * 2500, "via": "phone"}) + "\n")
with open(voice_file, "w") as f:
    json.dump({"state": "idle", "ts": time.time()}, f)
was_turns, agent.TRANSCRIPT_TURNS = agent.TRANSCRIPT_TURNS, 40
got = agent.transcript()
check("a long answer of his is given to a screen whole, up to what a line may be, where it was cut at two "
      "thousand characters; and what a screen is handed at once is the newest that fits what the deck reads, "
      "the earlier lines being asked for as it scrolls up",
      (len(got[-1]["text"]), got[-1]["text"][:3], sum(len(x["text"]) for x in got) <= agent.STATUS_TEXT_MAX,
       1 < len(got) < 12, len(agent.transcript_before(None, 12)["lines"])),
      (agent.LINE_MAX, "11 ", True, True, 12))
with open(transcript_file, "w") as f:
    for i in range(30):
        f.write(json.dumps({"ts": 4000 + i, "who": "douglas", "text": f"{i} " + "it\u2019s \u201cfine\u201d " * 1200,
                            "via": "phone"}) + "\n")
with open(voice_file, "w") as f:
    json.dump({"state": "idle", "ts": time.time(), "pending": {"id": "a1b2c3d4", "kind": "job", "text": "y" * 9000},
               "job": {"running": False, "what": "x", "report": {"id": "875c0c1f", "summary": "s" * 9000,
                       "context": [{"from": "a", "text": "c" * 9000}] * 3,
                       "needs": [{"n": 1, "text": "t" * 900, "accept": "a" * 900, "note": "n" * 900}] * 12}}}, f)
check("the whole of what the deck is sent stays inside what it reads at once, counted as it goes over the wire "
      "(a curly quote is six bytes of it) and with everything else that rides along: a status it cannot read "
      "whole is a panel with no readings on it",
      (len(json.dumps(agent.status())) < 256_000, len(json.dumps(agent.transcript())) <= agent.STATUS_TEXT_MAX + 10,
       len(agent.transcript()) > 1), (True, True, True))
with open(transcript_file, "w") as f:
    f.write(json.dumps({"ts": 5000, "who": "douglas", "text": "\u2019" * 60000, "via": "phone"}) + "\n")
check("and one line that is too much by itself is cut, not sent whole and not left out",
      (len(agent.transcript()), 200 < len(agent.transcript()[0]["text"]) < agent.LINE_MAX,
       len(json.dumps(agent.transcript())) <= agent.STATUS_TEXT_MAX + 10), (1, True, True))
with open(voice_file, "w") as f:
    json.dump({"state": "idle", "ts": time.time()}, f)
agent.TRANSCRIPT_TURNS = was_turns
agent.TRANSCRIPT_CHUNK = real_chunk
real_cap = agent.TRANSCRIPT_READ_MAX
agent.TRANSCRIPT_READ_MAX = 2000     # a record far longer than one request may read
got = agent.transcript_before(1100, 30)
check("a request reads no more than its cap, and says older lines remain", (got["lines"], got["more"]), ([], True))
agent.TRANSCRIPT_READ_MAX = real_cap
web.shutdown()
doors["assistant"].shutdown()

srv.shutdown()
print("douglas-agent tests passed" if not FAILS else f"{FAILS} FAILED")
sys.exit(1 if FAILS else 0)
