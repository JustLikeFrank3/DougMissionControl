"""Private phone and Flight Deck requests through both real HTTP handlers, using a synthetic provider."""
import hmac
import importlib.util
import json
import os
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

root = Path(__file__).resolve().parent


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def start(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def post(server, path, body, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}" + path,
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as err:
        return err.code, json.load(err)


agent = load("career_agent", root/"douglas-agent.py")
deck = load("career_deck", root.parent/"pi"/"deck-api"/"deck_api.py")
broker = load("broker", root/"douglas_private_chat.py")
runtime = broker.load_runtime()
runtime.JOBCONTEXT_URL = "http://127.0.0.1"
runtime.JOBCONTEXT_TOKEN = "fixture"
actions = {"status": {"about": "Status", "needs": [], "takes": [], "text": "Status"},
           "add": {"about": "Add a note", "needs": ["note"], "takes": [], "text": "Add a note"}}
runtime.JC.update(areas={"applications": {"actions": actions, "props": {"note": {"string"}}}},
                  catalogue="applications: status, add(note)")
runtime.offer_tools()
broker_instance = agent._career_chat = broker.PrivateChat(runtime)
agent._owner_conversation = broker_instance.app
broker_instance.app.refreshed = time.monotonic()
runtime.switches_seen = lambda:None
runtime.switched_off = lambda: frozenset(set(runtime.TOOLS)-{"jobcontext","memory"})
issued = []
def record(area, args):
    issued.append((area, args))
    return ("Fictional cobalt record" if args["action"] == "status" else "✓ Synthetic note accepted", False)
runtime.jc_call = record
def reply(messages, tools, *generation):
    assert "jobcontext" in [s["function"]["name"] for s in tools or []]
    if messages[-1]["role"] == "tool":
        return {"role":"assistant", "content":messages[-1]["content"]}
    action = "add" if "write" in messages[-1]["content"] else "status"
    fields = {"area":"applications", "action":action, "args":{"note":"synthetic"} if action=="add" else {}}
    return {"role":"assistant", "content":"", "tool_calls":[
        {"id":"one","type":"function","function":{"name":"jobcontext","arguments":json.dumps(fields)}}]}
runtime.complete = reply
deck.DECK_TOKEN, agent.TOKEN = "fixture-exclusive", "fixture-transport"
deck.DOUGLAS_AGENT_TOKEN = agent.TOKEN
secret = hmac.digest(deck.DECK_TOKEN.encode(), b"douglas-owner-memory-v1", "sha256").hex()
os.environ["DOUGLAS_OWNER_MEMORY_RELAY"] = secret
a = start(agent.Handler)
deck.DOUGLAS_HOST, deck.DOUGLAS_AGENT_PORT = "127.0.0.1", a.server_port
web = start(deck.Handler)
route = "/api/douglas/jobcontext"
headers = {"Authorization":"Bearer " + deck.DECK_TOKEN}
try:
    assert post(web, route, {"op":"career_status"})[0] == 403
    assert post(web, route+"?token="+deck.DECK_TOKEN, {"op":"career_status"})[0] == 403
    assert post(a, "/jobcontext?token="+agent.TOKEN, {"op":"career_status"})[0] == 403
    def ask(**body):
        code, result = post(web, route, body, headers)
        assert code == 200
        return result
    assert ask(op="career_status")["areas"] == ["applications"]
    initial = ask(op="career_chat", text="read status")
    assert "Fictional cobalt record" in initial["text"], initial
    change = ask(op="career_chat", text="write my application note", session=initial["session"])
    assert "synthetic" in change["text"] and len(issued) == 1
    approval = dict(op="career_confirm", session=change["session"], approval=change["approval"], approve=True)
    assert not ask(**dict(approval, approval="unrelated"))["ok"]
    assert not ask(**dict(approval, session="different"))["ok"]
    assert post(web, route, approval)[0] == 403
    assert ask(**approval)["text"].startswith("Saved.")
    assert not ask(**approval)["ok"] and len(issued) == 2
    second = ask(op="career_chat", text="write another application note", session=change["session"])
    assert ask(op="career_confirm", session=second["session"], approval=second["approval"], approve=False)["ok"]
    assert len(issued) == 2
    assert ask(op="career_close", session=change["session"])["ok"]
    assert not ask(op="career_chat", text="read status", session=change["session"])["ok"]
    runtime.JC["areas"]["insights"] = {"actions":{"session_context":{
        "about":"Session overview","needs":[],"takes":[],"text":"Session overview"}},"props":{}}
    assert runtime.jc_kind("insights","session_context",{}) == "read"
    runtime.TURN.ctx = {"via":"phone","said":["Read my career session context"],"spoken":False}
    full = "Synthetic overview\n\n" + ("x" * 10000) + "\n\nCobalt marker."
    runtime.jc_call = lambda area, args:(full,False)
    excerpt = runtime.tool_jobcontext("insights","session_context")
    assert "Synthetic overview" in excerpt and "Cobalt marker" not in excerpt and len(excerpt)<5000
    assert "Cobalt marker" in runtime.tool_jobcontext("insights","session_context",find="Cobalt")
    assert broker_instance.app.volatile
finally:
    for server in (web, a):
        server.shutdown()
        server.server_close()
print("Private phone chat: owner-only read, write preview, confirmation, replay, cancellation and close passed.")
