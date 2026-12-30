#!/usr/bin/env python3
"""GET /api/panel: whether the page on the Pi's own panel is up.

The kiosk's watchdog asks it. The answer is the number of event streams held
from this machine itself: the panel's page holds one for as long as it is
alive. A stream a proxy passed on is the phone's and does not count. A real
deck-api handler on a loopback port; no Pi needed to run this."""
import json, os, pathlib, sys, tempfile, threading, time
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
os.environ["DEFAULT_SURFACE"] = "evals"
import deck_api as d

d.RUN_DIR = pathlib.Path(tempfile.mkdtemp(prefix="deck-panel-test-"))
d.DECK_TOKEN = "a-token"
web = ThreadingHTTPServer(("127.0.0.1", 0), d.Handler)
threading.Thread(target=web.serve_forever, daemon=True).start()
ADDR = f"127.0.0.1:{web.server_port}"
PHONE = {"X-Forwarded-For": "203.0.113.7"}      # an address kept for documentation

fails = []
def check(label, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got!r}" + ("" if ok else f" want {want!r}"))
    if not ok: fails.append(label)

def ask(path="/api/panel", **headers):
    conn = HTTPConnection(ADDR, timeout=5)
    try:
        conn.request("GET", path, headers=headers)
        res = conn.getresponse()
        return res.status, json.loads(res.read())
    finally:
        conn.close()

def listen(path="/api/events", **headers):
    """Open an event stream and read its first frame, as a page does."""
    conn = HTTPConnection(ADDR, timeout=5)
    conn.request("GET", path, headers=headers)
    res = conn.getresponse()
    assert res.status == 200, res.status
    assert res.readline().startswith(b"data: ")
    return conn, res

def pages_after(want, within=5.0):
    """The count, once deck-api has noticed. It learns that a stream is gone
    when it next writes to it, so the state is nudged as a change would."""
    end = time.time() + within
    while True:
        got = ask()[1]["streams"]
        if got == want or time.time() > end:
            return got
        d.DECK.mutate(lambda state: None)
        time.sleep(0.05)

print("-- nobody listening --")
check("the panel has no page", ask(), (200, {"streams": 0}))

print("\n-- the panel's page --")
page = listen()
check("one page is up", pages_after(1), 1)

print("\n-- the phone, through tailscale serve --")
check("a proxied request without the token is refused", ask(**PHONE)[0], 403)
phone = listen("/api/events?token=a-token", **PHONE)
check("its stream is not the panel's", ask()[1]["streams"], 1)
check("and it may ask too, with the token", ask("/api/panel?token=a-token", **PHONE), (200, {"streams": 1}))

print("\n-- the panel's page goes away --")
page[1].close(); page[0].close()
check("no page is up, the phone still listening", pages_after(0), 0)

print("\n-- and comes back, as a reload does --")
page = listen()
check("one page is up again", pages_after(1), 1)
again = listen()
check("two while the old stream and the new overlap", pages_after(2), 2)
for conn, res in (page, again, phone):
    res.close(); conn.close()
check("none when all are closed", pages_after(0), 0)

print()
web.shutdown()
sys.exit(1 if fails else 0)
