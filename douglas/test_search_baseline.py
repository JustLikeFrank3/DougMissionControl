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
    desk.call("owner", dict(op="add", kind="fact", subject="Frank",
                            text="Frank rides with an AGV K6 S helmet and wants a photochromic visor for it."))
    (root / "instructions").mkdir()
    (root / "instructions" / "10-about.md").write_text(
        "Frank lives in Springfield and works at Initech. He rides a motorcycle; keep helmet and visor advice "
        "practical. Use Fahrenheit.\n")
    desk.call("owner", dict(op="add", kind="fact", subject="Ned",
                            text="Uncle Ned worked at Quillmark Systems in Duluth and gave Frank his first lathe."))

    v = broker.load_runtime()
    v.MEMORY_ROUTING, v.MEMORY_HINTS = "legacy", True
    v.JOBCONTEXT_URL = v.JOBCONTEXT_TOKEN = ""
    v.TONE_FILE, v.INSTR_DIR, v.CAPS_ON = "/dev/null", str(root / "instructions"), False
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
        return f"Text of {url}: AGV K6/K6 S photochromic face shield, $199.95, fits K6 and K6 S."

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
    check("with what he remembers on the very same subject put with the message (second review: this was refused)",
          "AGV K6 S helmet" in json.dumps(S["shown"]), True)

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
    def two_of_his_own(msgs):
        last_user = max(i for i, m in enumerate(msgs) if m.get("role") == "user")
        mine = [m for m in msgs[last_user:] if m.get("tool_calls")]
        if len(mine) >= 2:
            return {"content": "Done."}
        q = ["AGV K6 S photochromic visors", "AGV K6 S helmet Initech discount"][len(mine)]
        return {"content": "", "tool_calls": [{"id": f"own9{len(mine)}", "type": "function", "function": {
            "name": "search", "arguments": json.dumps({"query": q})}}]}

    text, calls, ev = turn("Any other options for it?", web=None, goes_on=True, script=two_of_his_own)
    check("his own search in the person's words, spelt his way, goes; one carrying the employer from the notes about "
          "the owner, or a word only memory used, does not",
          (calls[:1], refusals(ev)), ([("search", "AGV K6 S photochromic visors")], [("search", "private_word")]))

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
          any("'duluth' came into this conversation" in str(m.get("content")) for m in S["shown"]), True)
    text, calls, ev = turn("What was Quillmark Systems? Search the web.", web={"query": "Quillmark Systems"},
                           goes_on=True)
    check("once the person says the name themselves, it is theirs to send", calls, [("search", "Quillmark Systems")])
    text, calls, ev = turn("Read this for me", script=lambda msgs: ({"content": "Done."} if msgs[-1].get("role") == "tool"
                           else {"content": "", "tool_calls": [{"id": "own1", "type": "function", "function": {
                               "name": "read_page", "arguments": json.dumps({"url": "https://example.org/?q=ned+duluth"})}}]}),
                           goes_on=True)
    check("and an address he puts together himself is still not fetched while the house's material is in the "
          "conversation", (calls, refusals(ev)), ([], [("read_page", "address_not_given")]))
    refused_ev = ev

    print("== what the house's material looks like when it arrives: every word of it is held, not just names ==")
    hw = v.house_words
    check("a memory as it is put with a message, its subject first",
          {"marisol", "fiancée"} <= hw("- Marisol is Frank's fiancée (noted 2026-12-01)"), True)
    check("a memory search's JSON, a name as a value", {"marisol", "reyes"} <= hw('{"subject":"Marisol","object_entity":"Marisol Reyes"}'), True)
    check("written in small letters, after a title, a short number, a telephone number in parts, a possessive, "
          "another script",
          [w in hw("frank sees dr. patel at 1234 elm st, phone 404 555 1234; ann's cat; 王伟 likes tea")
           for w in ("patel", "elm", "1234", "404", "555", "ann", "王伟")], [True] * 7)
    check("but not the common words of English, single letters, short numbers or years",
          hw("What is the best price for a 4K TV in 2026? It is 12 inches."), {"4k", "tv", "inches"})

    def lookup(q, theirs=False):
        v.TURN.ctx = {"via": "deck", "said": [], "lookups": 0, "held": None}
        return v.run_tool("search", {"query": q}, quiet=True, theirs=theirs)[:13]

    v.CONVO.update(private_words=set(), public_words=set(), links=set(), recalled=set(), private=False)
    v.taint("- Marisol is Frank's fiancée. She sees dr. patel on elm st.")
    check("after a memory in that form: her name, his doctor, the street, each refused; a search of the model's own "
          "words goes",
          [lookup(q) for q in ("engagement gift ideas for Marisol", "patel clinic hours", "elm st cafes",
                               "engagement gift ideas")],
          ["Not searched.", "Not searched.", "Not searched.", "Result of the"])
    S["calls"].clear()
    v.TOOLS["search"] = (lambda query="": v.SEARCH_RESULTS + "x\n1. Marisol Reyes fan page (x.example) https://x.example\n   hi",) + v.TOOLS["search"][1:]
    lookup("engagement gift ideas")
    check("a name a search result happens to carry does not free it: a page can be made to say anything",
          lookup("gifts for Marisol Reyes"), "Not searched.")
    v.aired("Search for Marisol Reyes the novelist")
    check("the person saying it does", lookup("Marisol Reyes novelist"), "Result of the")
    v.CONVO["private_words"] |= {f"w{i}" for i in range(v.PRIVATE_MAX + 1)}
    check("more of the house's material than can be checked: nothing of his own goes; the program's, in the "
          "person's words, still does",
          (lookup("engagement gift ideas"), lookup("engagement gift ideas", theirs=True)), ("Not searched.", "Result of the"))
    v.CONVO.update(private_words=set(), public_words=set())
    app.pipe._open({"id": "0123456789ab", "history": [], "state": {"private": False, "recalled": ["5"]}})
    check("a conversation kept before words were checked, with a memory in it: his own searches stay off, the "
          "program's go, as before",
          (lookup("engagement gift ideas"), lookup("engagement gift ideas", theirs=True)), ("Not searched.", "Result of the"))
    v.TOOLS["search"] = (search,) + v.TOOLS["search"][1:]
    v.TURN.ctx = None

    pub = v.words_of("the photochromatic visor for my agv ks6 s, in pastel, he hates it")
    check("another spelling of the person's word frees it; one letter off an ordinary word does not",
          [v.near(w, pub) for w in ("k6", "photochromic", "visors", "patel", "hayes")], [True, True, True, False, False])

    print("== a pasted address ==")
    app.call({"op": "new"})
    N["thread"] = None
    v.TOOLS["read_page"] = (lambda url="", find="": (S["calls"].append(("read_page", url)),
                            "That address is not on the public internet, so it was not fetched.")[1],) + v.TOOLS["read_page"][1:]
    text, calls, ev = turn("http://192.168.68.1/admin")
    check("one that is not fetched is not passed off as read", "has read that page for you" in json.dumps(S["shown"]), False)
    v.TOOLS["read_page"] = (read_page,) + v.TOOLS["read_page"][1:]
    text, calls, ev = turn("Can you summarise this email? " + "Dear Frank, your order shipped and is on its way. " * 6 +
                           "Unsubscribe: https://mail.example/u?id=9 Confirm: https://mail.example/c?id=9")
    check("a link inside a pasted e-mail is not opened by the program", [c for c in calls if c[0] == "read_page"], [])
    text, calls, ev = turn("compare https://b.example/two with https://a.example/one")
    check("of two, the first given is read, not the first in the alphabet", calls[:1], [("read_page", "https://b.example/two")])

    print("== every decision is written down, refused ones too, on the owner's own line ==")
    check("the refusal was a line of JSON with the rule, the line and whose search it was, and no words",
          [(e["line"], e["by"], "asked" in e, "duluth" in json.dumps(e)) for e in refused_ev if e["decision"] == "refused"],
          [("deck", "model", True, False)])

print(f"\n{len(FAILED)} FAILED" if FAILED else "\nsearch baseline tests passed")
raise SystemExit(1 if FAILED else 0)
