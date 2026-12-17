"""Run the authenticated Deck → Douglas → MCP path and owner tool loop with recorded providers."""
import base64
import importlib.util
import json
import os
import tempfile
import threading
import time
import unittest
from contextlib import ExitStack
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from douglas_private_chat import OwnerConversation, load_runtime
from shopping.mcp import server
from shopping.research import Research
from shopping.service import Store
from test_shopping import AGV, offer, page

ROOT = Path(__file__).resolve().parent.parent


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Routes(unittest.TestCase):
    def test_broker_tools_and_owner_only_panel(self):
        with ExitStack() as stack:
            release = threading.Event()
            started = threading.Event()

            def search(*_):
                started.set()
                if not release.wait(5):
                    raise TimeoutError()
                return [("AGV K6 S", AGV)]

            images = []
            def vision(image):
                images.append(image)
                return {"product":"AGV K6 S", "condition":"Used", "asking_price":"95","currency":"USD"}
            store = Store(stack.enter_context(tempfile.TemporaryDirectory()),
                          Research(search, lambda url, _: (url, page("AGV K6 S", ["Photochromic visor."],
                              offer("AGV K6 S", "K6S-FIXTURE", 115))), vision))
            stack.callback(store.close)
            token = "synthetic-worker-token-for-tests"
            worker = stack.enter_context(server(("127.0.0.1", 0), token, store))
            agent = load(ROOT / "douglas/douglas-agent.py")
            deck = load(ROOT / "pi/deck-api/deck_api.py")
            deck.DECK_TOKEN = "synthetic-owner"
            deck.DOUGLAS_HOST = "127.0.0.1"
            agent.TOKEN = deck.DOUGLAS_AGENT_TOKEN = "synthetic-agent"

            stack.enter_context(patch.dict(os.environ, {
                "DOUG_SHOPPING_URL": f"http://127.0.0.1:{worker.server_port}/mcp", "DOUG_SHOPPING_TOKEN":token,
                "DOUGLAS_OWNER_MEMORY_RELAY":deck.hmac.digest(deck.DECK_TOKEN.encode(), b"douglas-owner-memory-v1", "sha256").hex(),
            }))
            edge = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), agent.Handler))
            deck.DOUGLAS_AGENT_PORT = edge.server_port
            panel = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), deck.Handler))
            for http in (worker, edge, panel):
                threading.Thread(target=http.serve_forever, daemon=True).start()
                stack.callback(http.shutdown)
            stack.callback(release.set)

            def post(http, url, message, **headers):
                conn = HTTPConnection(*http.server_address, timeout=5)
                try:
                    conn.request("POST", url, json.dumps(message), {"Content-Type":"application/json",**headers})
                    r = conn.getresponse()
                    raw = r.read()
                    return r.status, json.loads(raw) if raw else {}
                finally:
                    conn.close()

            def monitor(message, **headers):
                return post(panel, "/api/douglas/shopping", message, **headers)

            owner = {"Authorization":"Bearer synthetic-owner"}
            self.assertEqual(monitor({"op":"status"})[0], 403)
            self.assertEqual(post(panel, "/api/douglas/shopping?token=synthetic-owner", {"op":"status"})[0],403)
            self.assertEqual(post(edge, "/shopping?token=synthetic-agent", {"op":"status"})[0],403)
            self.assertEqual(post(worker, "/mcp", {})[0],401)
            self.assertEqual(post(worker, "/mcp", {}, Authorization="Bearer "+token, Origin="https://example.org")[0],403)
            self.assertEqual(monitor({"op":"start","product":"AGV K6 S"}, **owner)[0],400)

            v = load_runtime()
            v.MEMORY_ROUTING = "legacy"
            v.SWITCHES_FILE = "/nonexistent"
            v.CAPS_ON = False
            v.TONE_FILE = "/dev/null"
            v.SEARCH_KEY = ""
            app = OwnerConversation(v)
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
                    evidence.append(json.loads(seen.removeprefix(v.LOOKED_UP)))
                    return {"content":"Observed USD 115 asking price." if "findings" in request else "Research delegated."}
                self.assertTrue(any(spec["function"]["name"] == "shopping" for spec in tools))
                args = ({"op":"status","id":ident} if "findings" in request else
                        {"op":"start","mode":"listing","use_image":True} if "screenshot" in request else
                        {"op":"start","mode":"prices","product":"AGV K6 S"})
                return {"tool_calls":[{"id":"fixture-call","type":"function",
                                       "function":{"name":"shopping","arguments":json.dumps(args)}}]}
            app.pipe.llm = lambda messages: v.llm(messages, ask=model)
            first = app.call({"op":"turn","text":"Check the price of AGV K6 S.","request_id":"shopping-001"})
            self.assertTrue(first["ok"], first)
            self.assertTrue(started.wait(1))
            ident = evidence[0]["job"]["id"]
            before = time.monotonic()
            other = app.call({"op":"turn","text":"Hello","request_id":"shopping-002"})
            self.assertEqual(other["text"], "Hello, Frank.")
            self.assertLess(time.monotonic()-before, 1)
            current = monitor({"op":"status","id":ident}, **owner)[1]["job"]
            self.assertEqual(current["state"], "running")
            self.assertEqual(monitor({"op":"status","id":ident})[0],403)
            release.set()
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                current = monitor({"op":"status","id":ident}, **owner)[1]["job"]
                if current["state"] == "completed":
                    break
                time.sleep(.02)
            self.assertEqual(current["state"], "completed")
            self.assertEqual(current["result"]["offers"][0]["price"], 115)
            later = app.call({"op":"turn","text":"Give me the shopping findings.","request_id":"shopping-003"})
            self.assertTrue(later["ok"], later)
            self.assertEqual(evidence[-1]["findings"]["offers"][0]["url"], AGV)
            self.assertEqual(evidence[-1]["findings"]["offers"][0]["kind"], "asking")
            image = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip+8AAAAASUVORK5CYII="
            shot = app.call({"op":"turn","text":"Evaluate this listing screenshot.",
                             "request_id":"shopping-004","image":image})
            self.assertTrue(shot["ok"], shot)
            photo_job = evidence[-1]["job"]["id"]
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                current = monitor({"op":"status","id":photo_job}, **owner)[1]["job"]
                if current["state"] == "completed":
                    break
                time.sleep(.02)
            self.assertEqual(current["result"]["listing"]["price"]["price"], 95)
            self.assertEqual(images, [base64.b64decode(image)])
            self.assertNotIn("shopping", load_runtime().TOOLS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
