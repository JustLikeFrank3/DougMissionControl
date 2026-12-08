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
deck.relay_owner_chat = lambda body, name="conversation": (relayed.append((name, body)) or
                                                          (200, {"ok": True, "entries": [], "exchanges": 0, "conversations": 0}))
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
    assert post({"op": "papers_rewrite"}, **owner)[0] == 400              # only the three, not anything papers-like
    assert len(relayed) == 3
finally:
    web.shutdown()
    web.server_close()
print("The Douglas Papers' journal and export reach Douglas on the owner's credential alone.")
