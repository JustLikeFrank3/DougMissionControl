#!/usr/bin/env python3
"""The AI USAGE card's route: each provider's newest true reading, kept across
a failed asking, a Windows boot and a restart, and cut to numbers. The
workstation is stood in for; no Pi and no sign-in needed to run this."""
import json, os, pathlib, sys, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
os.environ["DEFAULT_SURFACE"] = "evals"
os.environ["DECK_USAGE_FILE"] = str(pathlib.Path(tempfile.mkdtemp()) / "usage.json")
import deck_api as d

d.LINUX_MEDIA_TOKEN = "a-token"
d.linux_host = lambda: "192.0.2.50"

fails = []
def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f" want {want!r}"))
    if not ok: fails.append(label)

ASKED = []
REPLY = [None]
def ws_json(url, payload=None, timeout=3, most=256_000, headers=None):
    ASKED.append(url.split("?")[0])
    return REPLY[0]
d._ws_json = ws_json

CLOCK = [1_797_600_000.0]
d.time.time = lambda: CLOCK[0]

def boot(os_now):
    d.DECK.mutate(lambda s: s["workstation"].__setitem__("os", os_now))
def card():
    return d.plan_usage(d.DECK.state["workstation"]["os"])
def of(got, pid):
    return next(p for p in got["providers"] if p["id"] == pid)

WEEK = {"label": "WEEKLY", "used_pct": 68.0, "resets_at": 1_797_657_991, "window_min": 10080}
def reading(at, **more):
    return {"at": at, "providers": [
        {"id": "claude", "ok": False, "at": at, "windows": [], "extras": [], "note": "no sign-in"},
        {"id": "chatgpt", "ok": True, "at": at, "plan": "prolite", "windows": [WEEK],
         "extras": [{"k": "FREE RESETS", "v": "1"}], "note": "", **more}]}

print("\n-- under Linux the workstation is asked, and the reading is kept --")
boot("linux")
REPLY[0] = reading(1_797_600_000, accountId="an-account-id", email="someone@example.com")
got = card()
check("asked of the media agent", ASKED, ["http://192.0.2.50:%d/usage" % d.LINUX_MEDIA_PORT])
check("a reading with no reason attached", (got["source"], got["reason"]), ("linux", None))
check("ChatGPT's window as sent", of(got, "chatgpt")["windows"], [WEEK])
check("its plan and extras", (of(got, "chatgpt")["plan"], of(got, "chatgpt")["extras"]),
      ("prolite", [{"k": "FREE RESETS", "v": "1"}]))
check("Claude, unread, has a reason and no numbers",
      (of(got, "claude")["ok"], of(got, "claude")["windows"], of(got, "claude")["note"]), (False, [], "no sign-in"))
check("anything else the workstation sent is dropped",
      [w for w in ("an-account-id", "someone@example.com") if w in json.dumps(got)], [])
check("and never written down",
      [w for w in ("an-account-id", "someone@example.com") if w in d.USAGE_FILE.read_text()], [])

print("\n-- at most once a minute --")
del ASKED[:]
CLOCK[0] += 30
card()
check("half a minute on, nothing is asked", ASKED, [])
CLOCK[0] += 31
card()
check("a minute on, it is asked again", len(ASKED), 1)

print("\n-- a failed asking never erases a true reading --")
CLOCK[0] += 61
REPLY[0] = {"at": int(CLOCK[0]), "providers": [
    {"id": "chatgpt", "ok": False, "at": int(CLOCK[0]), "windows": [], "extras": [],
     "note": "ChatGPT is signed out on the workstation"}]}
got = of(card(), "chatgpt")
check("the last numbers stay, under their own time", (got["windows"], got["at"]), ([WEEK], 1_797_600_000))
check("marked as not answered, with the reason", (got["ok"], got["note"]),
      (False, "ChatGPT is signed out on the workstation"))
CLOCK[0] += 61
REPLY[0] = None
got = card()
check("an agent that does not answer is a reason, not an empty card",
      (bool(got["reason"]), of(got, "chatgpt")["windows"]), (True, [WEEK]))

print("\n-- in Windows nothing is dialled, and the kept reading is shown --")
boot("windows")
del ASKED[:]
CLOCK[0] += 61
got = card()
check("nothing asked", ASKED, [])
check("the reason is said", (got["source"], "Linux" in (got["reason"] or "")), (None, True))
check("the kept numbers are still there", of(got, "chatgpt")["windows"], [WEEK])

print("\n-- a restart reads the kept reading back --")
d._usage["kept"] = None
check("from the file", of(card(), "chatgpt")["windows"], [WEEK])

print("\n-- what the workstation sends is cut to shape --")
row = d._usage_row({"id": "chatgpt", "ok": True, "plan": "x" * 80, "note": 7, "at": "soon",
                    "windows": [{"label": "A", "used_pct": "68"}, {"label": "B", "used_pct": float("nan")},
                                {"label": "C", "used_pct": True}, "junk",
                                {"used_pct": 250, "resets_at": -5, "window_min": "week"}]
                               + [{"label": "W", "used_pct": 1}] * 9,
                    "extras": [{"k": "K", "v": "V"}, {"k": "K"}, "junk", {"k": 1, "v": 2}]})
check("numbers that are not numbers are not windows", [w["label"] for w in row["windows"]], ["LIMIT", "W"])
check("a wild reading is kept as sent, a bad time and length are unknown", row["windows"][0],
      {"label": "LIMIT", "used_pct": 250.0, "resets_at": None, "window_min": None})
check("text is cut and wrong types are empty", (len(row["plan"]), row["note"], row["at"]), (24, "", 0))
check("extras need both halves", row["extras"], [{"k": "K", "v": "V"}])
check("ok needs a window to stand on", d._usage_row({"id": "claude", "ok": True, "windows": []})["ok"], False)
check("a provider nobody named is not a row", d._usage_row({"id": "someone-else", "ok": True}), None)

print()
sys.exit(1 if fails else 0)
