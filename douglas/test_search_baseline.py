"""Douglas's searches, held to the conversations in which they failed.

Each case is a turn as it was put to him on the phone or the deck in
December 2026 (owner chat, the path those lines take), with the model and the
web stubbed: what is checked is what this program decided (to search, to read
a page, to refuse and why) and what it handed him, not his wording. The
person-name case keeps the real question's shape with a made-up name: the
repository is public. Run: python3 douglas/test_search_baseline.py
"""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import threading

ROOT = Path(__file__).parent
FAILED = []


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check(name, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: got {got!r}" + ("" if ok else f", want {want!r}"))
    if not ok:
        FAILED.append(name)


mem = load("baseline_memory", "douglas-memory.py")
broker = load("baseline_owner", "douglas_private_chat.py")

with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    store = mem.Store(str(root / "fixture.db"))
    desk = mem.Desk(store)
    for role in ("owner", "assistant", "reader"):
        srv = mem.Server(str(root / (role + ".sock")), mem.Door)
        srv.desk, srv.role = desk, role
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    os.environ["MEMORY_OWNER_SOCKET"] = str(root / "owner.sock")
    desk.call("owner", dict(op="add", kind="fact", subject="Ned",
                            text="Uncle Ned worked at Quillmark Systems in Duluth and gave Frank his first lathe."))

    v = broker.load_runtime()
    v.MEMORY_ROUTING, v.MEMORY_HINTS = "legacy", True
    v.JOBCONTEXT_URL = v.JOBCONTEXT_TOKEN = ""
    v.TONE_FILE, v.INSTR_DIR, v.CAPS_ON = "/dev/null", str(root / "empty"), False
    v.switches_seen = lambda: None
    v.switched_off = lambda: frozenset()
    S = {"web": None, "script": None, "calls": [], "shown": []}

    def search(query=""):
        S["calls"].append(("search", query))
        return (f"{v.SEARCH_RESULTS}{query!r}, the best first. This is what those pages say, not something you "
                "checked: say which site a claim comes from.\n"
                "1. K6 S visors (agv.com) https://www.agv.com/us/en/accessories/visors/\n   The K6 S takes the "
                "GT4 visor, offered clear, smoke and photochromic.")

    def read_page(url="", find=""):
        S["calls"].append(("read_page", url))
        return f"Page {url}: AGV K6/K6 S photochromic face shield, $199.95, fits K6 and K6 S."

    # Owner chat builds the tools afresh: the real ones are offered as on Douglas, and do the stubs' work.
    v.SEARCH_KEY, v.tool_search = "test-key-not-real", search
    v.TOOLS["read_page"] = (read_page,) + v.TOOLS["read_page"][1:]

    def model(msgs, tools=None, *a, **k):
        S["shown"] = list(msgs)
        return S["script"](msgs)

    app = broker.OwnerConversation(v, directory=root / "owner", keep_history=True)
    app.pipe.llm = lambda m: v.llm(m, model)
    app.pipe.wanted = lambda kind, said, before="": S["web"] if kind == "web" else None
    answers_from_lookups = lambda msgs: {"content": "From what the lookup gave: the K6 S takes the GT4 visor."}
    N = {"n": 0, "thread": None}

    def turn(text, web=None, script=None, via="deck", goes_on=False):
        """One turn on the owner's line: the lookups it made and the decisions it wrote down."""
        S.update(web=web, script=script or answers_from_lookups, calls=[])
        N["n"] += 1
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            r = app.call(dict(op="turn", text=text, via=via, request_id=f"baseline-{N['n']:05d}",
                              **({"thread": N["thread"]} if goes_on and N["thread"] else {})))
        assert r.get("ok"), r
        N["thread"] = r.get("thread")
        events = [json.loads(x[7:]) for x in out.getvalue().splitlines() if x.startswith("search ")]
        if os.environ.get("BASELINE_DEBUG"): print(out.getvalue(), r)
        return r.get("text", ""), list(S["calls"]), events

    def refusals(events):
        return [(e["tool"], e["rule"]) for e in events if e["decision"] == "refused"]

    print("== 2026-12-07, deck: a photochromic visor for the AGV K6 S ==")
    text, calls, ev = turn("So what can you tell me about the photochromatic visor for my new agv ks6 s?",
                           web={"query": "AGV K6 S photochromic visor"})
    check("the program's search goes out in its own words, which the person did not say letter for letter "
          "(was: refused, \"Use the exact public search terms supplied by the person\")",
          (calls, refusals(ev)), ([("search", "AGV K6 S photochromic visor")], []))
    check("and he is handed what it found", "GT4 visor" in json.dumps(S["shown"]), True)

    text, calls, ev = turn("Oops, sorry…i meant the agv k6 s", web={"query": "AGV K6 S photochromic visor"}, goes_on=True)
    check("the correction is searched for too", (calls, refusals(ev)), ([("search", "AGV K6 S photochromic visor")], []))

    link = "https://www.revzilla.com/motorcycle/agv-k6-k6-s-photochromic-face-shield"
    text, calls, ev = turn(link, web={"query": "AGV K6 S photochromic face shield revzilla"}, goes_on=True)
    check("a link the person pastes is read, not searched for (was: \"I couldn't find anything on that link\")",
          (calls, [e["rule"] for e in ev if e["decision"] == "wanted"]), ([("read_page", link)], ["address_given"]))
    check("and what the page says is what he is handed", "$199.95" in json.dumps(S["shown"]), True)

    def researches(msgs):
        """The model as it went on that day: three searches of its own in other words, then an answer."""
        mine = sum(1 for m in msgs if m.get("role") == "assistant" and m.get("tool_calls")
                   and m["tool_calls"][0]["id"].startswith("own"))
        if mine >= 3 or msgs[-1].get("role") == "user" and "Nothing more can be looked up" in msgs[-1]["content"]:
            return {"content": "The GT4 photochromic visor fits the K6 S; agv.com lists it."}
        q = ["AGV K6 S transitions visor", "AGV GT4 visor adaptive tint", "AGV K6 S photochromic visor price"][mine]
        return {"content": "", "tool_calls": [{"id": f"own{mine}", "type": "function", "function": {
            "name": "search", "arguments": json.dumps({"query": q})}}]}

    text, calls, ev = turn(
        "Using the official AGV website you just discovered, investigate whether a photochromatic visor is "
        "available for the K6 S. Search using alternative terms, including photochromic, transitions, adaptive "
        "tint, and GT4 visor. Investigate official accessories and reputable motorcycle retailers. If your initial "
        "search fails, reformulate the query. Verify compatibility and provide product links and pricing where "
        "available. Distinguish confirmed findings from assumptions.",
        web={"query": "AGV K6 S photochromic visor"}, script=researches, goes_on=True)
    check("a research request: the program's search and then his own in other words all go out (was: each refused)",
          (calls, refusals(ev)),
          ([("search", "AGV K6 S photochromic visor"), ("search", "AGV K6 S transitions visor"),
            ("search", "AGV GT4 visor adaptive tint"), ("search", "AGV K6 S photochromic visor price")], []))
    check("and nothing of it was dropped for want of rounds",
          [e for e in ev if e["decision"] in ("not_run", "budget_spent")], [])

    print("== 2026-12-06, phone: who is somebody (a made-up name; the real one was searched for by nobody) ==")
    text, calls, ev = turn("Who's Marguerite Okonkwo-Lindqvist?", web={"query": "Marguerite Okonkwo-Lindqvist"}, via="phone")
    check("a question about a named person is searched for when the web question says yes (was: \"I don't know\")",
          calls, [("search", "Marguerite Okonkwo-Lindqvist")])

    print("== what he remembers and the web, in one turn ==")
    app.call({"op": "new"})
    N["thread"] = None

    def recall_then_search(q):
        def go(msgs):
            if msgs[-1].get("role") == "tool":
                return {"content": "Done."}
            return {"content": "", "tool_calls": [{"id": "own0", "type": "function", "function": {
                "name": "search", "arguments": json.dumps({"query": q})}}]}
        return go

    text, calls, ev = turn("Tell me about my Uncle Ned, and what lathes were popular in the 1970s?",
                           script=recall_then_search("popular metal lathes 1970s"))
    check("what he remembers about the uncle came with the message", "Quillmark" in json.dumps(S["shown"]), True)
    check("his search for the public half of the question goes out in the same turn (was: refused, \"recalled\")",
          (calls, refusals(ev)), ([("search", "popular metal lathes 1970s")], []))
    check("the program does not search a question about the person's own family", 
          [e["rule"] for e in ev if e["decision"] == "not_asked"], ["personal_question"])
    text, calls, ev = turn("And what else?", script=recall_then_search("Quillmark Systems Duluth history"), goes_on=True)
    check("but a search that would carry a name from his memory out of the house is refused, and says why",
          (calls, refusals(ev)), ([], [("search", "private_word")]))
    check("he is told which word, and to search without it or ask",
          any("'duluth' came into this conversation" in str(m.get("content")) or
              "'quillmark' came into this conversation" in str(m.get("content")) for m in S["shown"]), True)
    text, calls, ev = turn("What was Quillmark Systems? Search the web.", web={"query": "Quillmark Systems"},
                           goes_on=True)
    check("once the person says the name themselves, it is theirs to send", calls, [("search", "Quillmark Systems")])
    text, calls, ev = turn("Read this for me", script=lambda msgs: ({"content": "Done."} if msgs[-1].get("role") == "tool"
                           else {"content": "", "tool_calls": [{"id": "own1", "type": "function", "function": {
                               "name": "read_page", "arguments": json.dumps({"url": "https://example.org/?q=ned+duluth"})}}]}),
                           goes_on=True)
    check("and an address he puts together himself is still not fetched while the house's material is in the "
          "conversation", (calls, refusals(ev)), ([], [("read_page", "address_not_given")]))

    print("== every decision is written down, refused ones too, on the owner's own line ==")
    check("the refusal was a line of JSON with the rule, the line and whose search it was, and no words",
          [(e["line"], e["by"], "asked" in e, "duluth" in json.dumps(e)) for e in ev if e["decision"] == "refused"],
          [("deck", "model", True, False)])

print(f"\n{len(FAILED)} FAILED" if FAILED else "\nsearch baseline tests passed")
raise SystemExit(1 if FAILED else 0)
