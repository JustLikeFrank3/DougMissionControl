"""Exercise the existing owner line and a separate shopping worker over verified TLS."""
import importlib.util
import json
import os
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import ExitStack
from http.client import HTTPConnection, HTTPSConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import douglas_shopping
from douglas_private_chat import OwnerConversation, load_runtime
from shopping.mcp import server
from shopping.research import Research
from shopping.service import Store
from test_shopping import AGV, offer, page

ROOT = Path(__file__).resolve().parent.parent
WORKER_NAME = "old-man-doug.example"


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def certificate(directory):
    conf = directory / "openssl.cnf"
    conf.write_text(f"""[req]
distinguished_name=dn
x509_extensions=extensions
prompt=no

[dn]
CN={WORKER_NAME}

[extensions]
subjectAltName=DNS:{WORKER_NAME}
""")
    cert, key = directory / "cert.pem", directory / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-config", str(conf), "-out", str(cert), "-keyout", str(key)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return cert, key


class Routes(unittest.TestCase):
    def test_owner_line_delegates_to_remote_worker(self):
        with ExitStack() as stack:
            directory = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            cert, key = certificate(directory)
            release = threading.Event()
            started = threading.Event()

            def search(*_):
                started.set()
                if not release.wait(5):
                    raise TimeoutError()
                return [("AGV K6 S", AGV)]

            images = []
            store = Store(directory, Research(search, lambda url, _: (url, page(
                "AGV K6 S", ["Photochromic visor."], offer("AGV K6 S", "K6S-FIXTURE", 115))), images.append))
            stack.callback(store.close)
            token = "synthetic-worker-token-for-tests"
            worker = stack.enter_context(server(("127.0.0.1", 0), token, store))
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(cert, key)
            worker.socket = tls.wrap_socket(worker.socket, server_side=True)

            agent = load(ROOT / "douglas/douglas-agent.py")
            deck = load(ROOT / "pi/deck-api/deck_api.py")
            deck.DECK_TOKEN = "synthetic-owner"
            deck.DOUGLAS_HOST = "127.0.0.1"
            agent.TOKEN = deck.DOUGLAS_AGENT_TOKEN = "synthetic-agent"

            stack.enter_context(patch.dict(os.environ, {
                "DOUG_SHOPPING_URL": f"https://{WORKER_NAME}:{worker.server_port}/mcp",
                "DOUG_SHOPPING_TOKEN": token,
                "SSL_CERT_FILE": str(cert),
                "DOUGLAS_OWNER_MEMORY_RELAY":deck.hmac.digest(deck.DECK_TOKEN.encode(),
                                                              b"douglas-owner-memory-v1", "sha256").hex(),
            }))
            resolve = socket.getaddrinfo
            stack.enter_context(patch.object(socket, "getaddrinfo",
                side_effect=lambda host, *args, **kw: resolve("127.0.0.1" if host == WORKER_NAME else host, *args, **kw)))
            edge = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), agent.Handler))
            deck.DOUGLAS_AGENT_PORT = edge.server_port
            panel = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), deck.Handler))
            for http in (worker, edge, panel):
                threading.Thread(target=http.serve_forever, daemon=True).start()
                stack.callback(http.shutdown)
            stack.callback(release.set)

            def post(conn, url, message, **headers):
                try:
                    conn.request("POST", url, json.dumps(message), {"Content-Type":"application/json", **headers})
                    r = conn.getresponse()
                    raw = r.read()
                    return r.status, json.loads(raw) if raw else {}
                finally:
                    conn.close()

            owner = {"Authorization":"Bearer synthetic-owner"}
            conversation = "/api/douglas/conversation"
            turn = {"op":"turn","via":"deck","text":"Check the price of AGV K6 S.","request_id":"shopping-001"}
            self.assertEqual(post(HTTPConnection(*panel.server_address), conversation, turn)[0], 403)
            self.assertEqual(post(HTTPConnection(*edge.server_address), "/conversation?token=synthetic-agent", turn)[0], 403)
            self.assertEqual(post(HTTPSConnection(WORKER_NAME, worker.server_port), "/mcp", {})[0], 401)
            self.assertEqual(post(HTTPSConnection(WORKER_NAME, worker.server_port), "/mcp", {},
                                  Authorization="Bearer "+token, Origin="https://example.org")[0], 403)

            v = load_runtime()
            v.MEMORY_ROUTING = "legacy"
            v.SWITCHES_FILE = "/nonexistent"
            v.CAPS_ON = False
            v.TONE_FILE = "/dev/null"
            v.SEARCH_KEY = ""
            app = OwnerConversation(v)
            agent.get_owner_conversation = lambda: app
            v.EYES_URL = "http://localhost:12345"
            v.looked_at = lambda *_a, **_kw: "An AGV K6 S listing."
            app.pipe.wanted = lambda *_args, **_kwargs: self.fail("ordinary search ran before shopping")
            self.assertIn("shopping", v.TOOLS)
            evidence = []

            def model(messages, tools=None, *_):
                request = [m["content"] for m in messages if m["role"] == "user"][-1]
                if "Hello" in request:
                    return {"content":"Hello, Frank."}
                if messages[-1].get("role") == "tool" and messages[-1]["name"] == "shopping":
                    seen = messages[-1]["content"]
                    if not seen.removeprefix(v.LOOKED_UP).startswith("{"):
                        return {"content":"I queued the shopping job."}
                    evidence.append(json.loads(seen.removeprefix(v.LOOKED_UP)))
                    return {"content":"Observed USD 115 asking price." if "findings" in request else "Research delegated."}
                self.assertTrue(any(spec["function"]["name"] == "shopping" for spec in tools))
                args = ({"op":"status", "id":ident} if "findings" in request else
                        {"op":"start", "mode":"listing", "product":"AGV K6 S", "use_image":True} if "screenshot" in request else
                        {"op":"start", "mode":"prices", "product":"AGV K6 S"})
                return {"tool_calls":[{"id":"fixture-call","type":"function",
                                       "function":{"name":"shopping","arguments":json.dumps(args)}}]}

            def ask(words, ident, **kwargs):
                code, reply = post(HTTPConnection(*panel.server_address), conversation,
                                   dict(turn, text=words, request_id=ident, **kwargs), **owner)
                self.assertEqual(code, 200)
                self.assertTrue(reply["ok"], reply)
                return reply

            def status(ident):
                return douglas_shopping.call("status", {"id":ident})["job"]

            app.pipe.llm = lambda messages: v.llm(messages, ask=model)
            with patch.dict(v.CONVO, {"private":True}), patch.object(app.pipe, "llm") as model_call, \
                    patch.object(douglas_shopping, "call") as outbound:
                reply = ask("Find me a photochromic visor for the AGV K6 S.", "shopping-preflight")["text"]
                self.assertIn("private records", reply)
                self.assertIn("fresh conversation", reply)
                model_call.assert_not_called()
                outbound.assert_not_called()
            for flag, reason in (("private", "private records"), ("camera", "camera content")):
                with self.subTest(flag=flag), patch.dict(v.CONVO, {flag:True}), \
                        patch.object(douglas_shopping, "call") as outbound:
                    reply = ask(turn["text"], "shopping-blocked-" + flag)["text"]
                    outbound.assert_not_called()
                    self.assertFalse(started.is_set())
                    self.assertIn("didn’t start", reply)
                    self.assertIn(reason, reply)
                    self.assertIn("fresh conversation", reply)
                    self.assertNotIn("queued", reply)
                    self.assertEqual(app.history()[-1]["text"], reply)
            with patch.object(app, "volatile", True), patch.object(douglas_shopping, "call") as outbound:
                reply = ask(turn["text"], "shopping-blocked-temporary")["text"]
                outbound.assert_not_called()
                self.assertIn("temporary conversation", reply)
                self.assertIn("fresh conversation", reply)
                self.assertNotIn("queued", reply)
            app.call({"op":"new"})
            self.assertEqual(ask(turn["text"], turn["request_id"])["text"], "Research delegated.")
            self.assertTrue(started.wait(1))
            ident = evidence[0]["job"]["id"]
            before = time.monotonic()
            self.assertEqual(ask("Hello", "shopping-002")["text"], "Hello, Frank.")
            self.assertLess(time.monotonic()-before, 1)
            self.assertEqual(status(ident)["state"], "running")
            release.set()
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                current = status(ident)
                if current["state"] == "completed":
                    break
                time.sleep(.02)
            self.assertEqual(current["state"], "completed")
            with patch.dict(v.CONVO, {"private":True}):
                ask("Find me the shopping findings.", "shopping-003")
            self.assertEqual(evidence[-1]["findings"]["offers"][0]["url"], AGV)
            self.assertEqual(evidence[-1]["findings"]["offers"][0]["kind"], "asking")
            image = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip+8AAAAASUVORK5CYII="
            ask("Evaluate this AGV K6 S listing screenshot.", "shopping-004", image=image)
            photo_job = evidence[-1]["job"]["id"]
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and status(photo_job)["state"] != "completed":
                time.sleep(.02)
            self.assertEqual(status(photo_job)["state"], "completed")
            self.assertEqual(images, [])
            self.assertNotIn("shopping", load_runtime().TOOLS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
