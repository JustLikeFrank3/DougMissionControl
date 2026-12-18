"""The Douglas Papers in Mission Control: his journal and the export go to the owner alone."""
import importlib.util
import json
import threading
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

spec = importlib.util.spec_from_file_location("deck", Path(__file__).with_name("deck_api.py"))
deck = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deck)
deck.DECK_TOKEN = "synthetic-owner"
relayed = []
def relay(body, name="conversation"):
    relayed.append((name, body))
    if body.get("op") == "papers_export":
        return 200, {"ok": True, "markdown": "# The Douglas Papers\n\n> Hello · there\n",
                     "filename": "douglas-papers-2026-12-08.md"}
    return 200, {"ok": True, "entries": [], "exchanges": 0, "conversations": 0}


deck.relay_owner_chat = relay

# A stand-in for the workstation's boot agent: it keeps what /save was sent.
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse
import base64
saved = []


class Agent(BaseHTTPRequestHandler):
    def do_POST(self):
        q = parse_qs(urlparse(self.path).query)
        body = self.rfile.read(int(self.headers["Content-Length"]))
        saved.append((urlparse(self.path).path, q, base64.b64decode(body).decode()))
        out = ("/home/frank/Downloads/" + q["name"][0]).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(out))); self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


agent = ThreadingHTTPServer(("127.0.0.1", 0), Agent)
threading.Thread(target=agent.serve_forever, daemon=True).start()
deck.WS_LAN = "127.0.0.1"
deck.AGENT_PORT = deck.LINUX_AGENT_PORT = agent.server_port
deck._linux_at[0] = "127.0.0.1"
deck.AGENT_TOKEN = "win-token"
deck.LINUX_AGENT_TOKEN = "linux-token"
web = ThreadingHTTPServer(("127.0.0.1", 0), deck.Handler)
threading.Thread(target=web.serve_forever, daemon=True).start()


def post(body, **headers):
    conn = HTTPConnection(f"127.0.0.1:{web.server_port}")
    try:
        data = json.dumps(body)
        conn.request("POST", "/api/douglas/conversation", data,
                     {"Content-Type": "application/json", "Content-Length": str(len(data)), **headers})
        res = conn.getresponse()
        return res.status, json.loads(res.read())
    finally:
        conn.close()


owner = {"Authorization": "Bearer synthetic-owner"}
try:
    for op in ({"op": "papers_journal"}, {"op": "papers_journal_delete", "id": "abcdef12"}, {"op": "papers_export"}):
        before = len(relayed)
        assert post(op)[0] == 403, op                                   # no credential: nothing reaches Douglas
        assert post(op, Authorization="Bearer someone-else")[0] == 403, op
        assert len(relayed) == before
        code, got = post(op, **owner)
        assert code == 200 and got["ok"], (op, code, got)
        assert relayed[-1] == ("conversation", op), relayed[-1]
    assert post({"op": "papers_rewrite"}, **owner)[0] == 400              # only these, not anything papers-like
    assert len(relayed) == 3
    # The reader: the list of conversations, and one to read. Owner's credential alone, as the others.
    for op in ({"op": "papers_conversations"}, {"op": "papers_conversation", "id": "yLGK2_wtjGUJu285"}):
        before = len(relayed)
        assert post(op)[0] == 403 and post(op, Authorization="Bearer someone-else")[0] == 403, op
        assert len(relayed) == before
        code, got = post(op, **owner)
        assert code == 200 and got["ok"], (op, code, got)
        assert relayed[-1] == ("conversation", {**op, "via": "phone"} if "via" in relayed[-1][1] else op), relayed[-1]
    assert len(relayed) == 5
    # Save to workstation: the transcript into the Downloads of whichever system is up.
    assert post({"op": "papers_save"})[0] == 403 and not saved
    for system, token in (("linux", "linux-token"), ("windows", "win-token")):
        deck.DECK.state["workstation"]["os"] = system
        code, got = post({"op": "papers_save"}, **owner)
        assert code == 200 and got["ok"] and got["path"].endswith("douglas-papers-2026-12-08.md"), got
        path, q, text = saved[-1]
        assert path == "/save" and q["token"] == [token] and q["name"] == ["douglas-papers-2026-12-08.md"], q
        assert text == "# The Douglas Papers\n\n> Hello · there\n"
    deck.DECK.state["workstation"]["os"] = "off"
    code, got = post({"op": "papers_save"}, **owner)
    assert code == 200 and not got["ok"] and "off" in got["text"], got
    assert len(saved) == 2
    # A picture he drew in the owner's conversation goes the same way and no other: asked for by the
    # owner's credential alone, and relayed as it was asked.
    op, before = {"op": "picture", "id": "p-0123456789ab", "via": "phone"}, len(relayed)
    assert post(op)[0] == 403 and post(op, Authorization="Bearer someone-else")[0] == 403, op
    assert len(relayed) == before
    code, got = post(op, **owner)
    assert code == 200 and got["ok"] and relayed[-1] == ("conversation", op), (code, got, relayed[-1])
finally:
    web.shutdown()
    web.server_close()
    agent.shutdown()
    agent.server_close()
print("The Douglas Papers' journal and export reach Douglas on the owner's credential alone, "
      "and Save to workstation lands in the booted system's Downloads.")
