#!/usr/bin/env python3
"""Tests for douglas-chatgpt.py: the MCP exchange, the secret path, and that
ChatGPT's conversation carries the persona and nothing of the owner's."""

import importlib.util
import json
import re
import os
import threading
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["CHATGPT_SECRET"] = "s" * 30
spec = importlib.util.spec_from_file_location("dc", os.path.join(HERE, "douglas-chatgpt.py"))
dc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dc)


class Bridge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seen = []

        def fake(msgs):
            cls.seen.append(msgs)
            return "<think>hm</think>Hello, other robot."
        dc.ask.__defaults__ = (fake,)
        cls.srv = dc.ThreadingHTTPServer(("127.0.0.1", 0), dc.Handler)
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def post(self, path, body, sid=None):
        h = {"Content-Type": "application/json"}
        if sid:
            h["Mcp-Session-Id"] = sid
        req = urllib.request.Request(self.url + path, json.dumps(body).encode(), h)
        with urllib.request.urlopen(req, timeout=5) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None), r.headers.get("Mcp-Session-Id")

    def test_wrong_path_is_404(self):
        for p in ("/mcp", "/" + "t" * 30 + "/mcp", "/"):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.post(p, {"jsonrpc": "2.0", "id": 1, "method": "ping"})
            self.assertEqual(e.exception.code, 404)

    def test_conversation(self):
        p = f"/{'s' * 30}/mcp"
        code, r, sid = self.post(p, {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                     "params": {"protocolVersion": "2025-06-18"}})
        self.assertEqual(r["result"]["protocolVersion"], "2025-06-18")
        self.assertTrue(sid)
        code, r, _ = self.post(p, {"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
        self.assertEqual(code, 202)
        _, r, _ = self.post(p, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, sid)
        self.assertEqual([t["name"] for t in r["result"]["tools"]], ["ask_douglas"])
        for i, text in enumerate(("hi", "again")):
            _, r, _ = self.post(p, {"jsonrpc": "2.0", "id": 3 + i, "method": "tools/call",
                                    "params": {"name": "ask_douglas",
                                               "arguments": {"message": text}}}, sid)
            self.assertFalse(r["result"]["isError"])
            self.assertTrue(r["result"]["content"][0]["text"].startswith("Hello, other robot.\n\n[conversation_id: "))
        msgs = self.seen[-1]
        self.assertEqual(msgs[0]["content"], dc.PERSONA)
        self.assertEqual([m["role"] for m in msgs], ["system", "user", "assistant", "user"])
        self.assertNotIn("Frank", json.dumps(msgs))

    def test_too_long(self):
        text, err = dc.ask(None, {"message": "x" * (dc.MESSAGE_MAX + 1)})
        self.assertTrue(err)


class Himself(unittest.TestCase):
    """With the pipeline's line set, ChatGPT talks to Douglas himself."""

    @classmethod
    def setUpClass(cls):
        cls.seen, cls.answer = [], {"code": 200}

        class Line(dc.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                cls.seen.append((self.path, self.headers.get("Authorization"), body))
                code = cls.answer["code"]
                out = json.dumps({"choices": [{"message": {"role": "assistant", "content": "Your owner takes his coffee black."}}]}
                                 if code == 200 else
                                 {"error": {"message": "Douglas is busy (thinking): try again in a moment"}}).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        cls.line = dc.ThreadingHTTPServer(("127.0.0.1", 0), Line)
        threading.Thread(target=cls.line.serve_forever, daemon=True).start()
        cls.was = (dc.ask.__defaults__, dc.LINE_URL, dc.LINE_TOKEN)
        dc.ask.__defaults__ = (dc.complete,)
        dc.LINE_URL, dc.LINE_TOKEN = f"http://127.0.0.1:{cls.line.server_port}/v1", "the-connectors-own-token"
        dc.RECENT.clear()

    @classmethod
    def tearDownClass(cls):
        dc.ask.__defaults__, dc.LINE_URL, dc.LINE_TOKEN = cls.was
        cls.line.shutdown()

    def test_it_is_douglas_who_answers(self):
        import contextlib
        import io
        sid = dc.SESSIONS.new()
        journal = io.StringIO()
        with contextlib.redirect_stdout(journal):
            first = dc.ask(sid, {"message": "How does your owner take his coffee?", "new_conversation": True})
            second = dc.ask(sid, {"message": "And his tea?"})
        self.assertTrue(first[0].startswith("Your owner takes his coffee black.\n\n[conversation_id: "))
        self.assertFalse(first[1])
        self.assertFalse(second[1])
        path, auth, body = self.seen[-1]
        # Over the pipeline's line, with this program's own token, and no persona of its own:
        # the session's conversation so far and the message, and nothing else.
        self.assertEqual((path, auth), ("/v1/chat/completions", "Bearer the-connectors-own-token"))
        self.assertEqual((body["model"], body["stream"]), ("douglas", False))
        cid = re.search(r"\[conversation_id: ([\w-]+)\]", second[0]).group(1)
        self.assertEqual(body["metadata"], {"conversation": cid, "participant": "chatgpt"},
                         "the id goes along, for the papers to file it under, and who said it, by its address")
        self.assertEqual([(m["role"], m["content"]) for m in body["messages"]],
                         [("user", "How does your owner take his coffee?"), ("assistant", "Your owner takes his coffee black."),
                          ("user", "And his tea?")])
        # What was said is in Douglas's own record, not in this program's journal.
        self.assertIn("chatgpt and douglas: 12 characters asked", journal.getvalue())
        self.assertNotIn("coffee", journal.getvalue())
        self.assertNotIn("tea", journal.getvalue())

    def test_the_tool_says_what_it_is_now(self):
        for fact in ("persistent memory","restricted line","own development","Private records","cannot save"):
            self.assertIn(fact, dc.tool()["description"])
        self.assertEqual(dc.tool()["name"], "ask_douglas")
        self.assertEqual(dc.tool()["inputSchema"], dc.TOOL["inputSchema"])
        r, _ = dc.rpc({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, None)
        self.assertEqual(r["result"]["tools"][0]["description"], dc.HIMSELF)

    def test_busy_too_long_and_not_answering(self):
        self.answer["code"] = 503
        self.assertEqual(dc.ask(None, {"message": "Are you there?"}),
                         ("Douglas is busy (thinking): try again in a moment.", True))
        self.answer["code"] = 401                 # the line does not know this program's token
        self.assertEqual(dc.ask(None, {"message": "Are you there?"}), ("Douglas is not answering right now.", True))
        self.answer["code"] = 200
        n = len(self.seen)
        text, err = dc.ask(None, {"message": "x" * (dc.LINE_MAX + 1)})
        self.assertTrue(err)
        self.assertIn(str(dc.LINE_MAX), text)
        self.assertEqual(len(self.seen), n)       # not sent at all

    def test_without_the_line_it_is_as_it_was(self):
        was, dc.LINE_TOKEN = dc.LINE_TOKEN, ""
        try:
            self.assertFalse(dc.on_the_line())
            self.assertEqual(dc.tool(), dc.TOOL)
        finally:
            dc.LINE_TOKEN = was


CID = re.compile(r"\[conversation_id: ([A-Za-z0-9_-]+)\]")


class Continuity(unittest.TestCase):
    """Over the MCP interface itself, as ChatGPT uses it: a new MCP session for
    every tool call, the conversation carried by the conversation_id that
    comes back with each reply."""

    @classmethod
    def setUpClass(cls):
        cls.seen = []

        def fake(msgs):
            cls.seen.append(msgs)
            return "Noted."
        cls.was = dc.ask.__defaults__
        dc.ask.__defaults__ = (fake,)
        cls.srv = dc.ThreadingHTTPServer(("127.0.0.1", 0), dc.Handler)
        cls.url = f"http://127.0.0.1:{cls.srv.server_port}/{'s' * 30}/mcp"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        dc.ask.__defaults__ = cls.was
        cls.srv.shutdown()

    def setUp(self):
        dc.RECENT.clear()

    def post(self, body, sid=None):
        h = {"Content-Type": "application/json"}
        if sid:
            h["Mcp-Session-Id"] = sid
        with urllib.request.urlopen(urllib.request.Request(self.url, json.dumps(body).encode(), h), timeout=5) as r:
            raw = r.read()
            return (json.loads(raw) if raw else None), r.headers.get("Mcp-Session-Id")

    def say(self, message, sid="fresh", **args):
        """One tool call. sid="fresh": initialize first, as ChatGPT does for each call."""
        if sid == "fresh":
            _, sid = self.post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                "params": {"protocolVersion": "2025-06-18"}})
        r, _ = self.post({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
            "name": "ask_douglas", "arguments": {"message": message, **args}}}, sid)
        text = r["result"]["content"][0]["text"]
        return text, CID.search(text).group(1), self.seen[-1]

    def words(self, msgs):
        return [m["content"] for m in msgs if m["role"] != "system"]

    def test_six_turns_across_new_sessions(self):
        script = ["New hypothetical archive, codename Copper Lantern: 640 GB budget; destructive operations "
                  "need signed operator approval.",
                  "Three categories: photographs, engineering drawings and disk images. Drawings come first.",
                  "Revise the budget to 480 GB and keep everything else. Should we compress?",
                  "Whole-disk imaging or file-level archival?",
                  "Recall the codename, the revised budget, the priority category and the approval rule.",
                  "Summarize what came before from this conversation, without searching memory."]
        _, cid, _ = self.say(script[0], new_conversation=True)
        for i, line in enumerate(script[1:], 1):
            _, again, msgs = self.say(line, conversation_id=cid)
            self.assertEqual(again, cid)
            said = self.words(msgs)
            self.assertEqual(said[-1], line)
            self.assertEqual(said[:-1:2], script[:i], "every earlier message, in order")
        joined = " ".join(self.words(msgs))
        for fact in ("Copper Lantern", "640 GB", "480 GB", "Drawings come first", "signed operator approval"):
            self.assertIn(fact, joined)
        self.assertLess(joined.index("640 GB"), joined.index("480 GB"), "the revision comes after what it revises")

    def test_recall_after_unrelated_turns_and_by_session(self):
        _, sid = self.post({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        _, cid, _ = self.say("The kettle is called Brass Owl.", sid=sid)
        for chat in ("What is a good tea?", "And the weather on Mars?"):
            self.say(chat, sid=sid)                     # a client that keeps its session needs no id
        _, again, msgs = self.say("What is the kettle called?", conversation_id=cid)
        self.assertEqual(again, cid)
        self.assertIn("The kettle is called Brass Owl.", self.words(msgs))

    def test_conversations_stay_apart_and_reset(self):
        _, a, _ = self.say("Alpha's secret word is heron.", new_conversation=True)
        _, b, _ = self.say("Beta's secret word is otter.", new_conversation=True)
        self.assertNotEqual(a, b)
        _, _, msgs = self.say("What word?", conversation_id=b)
        self.assertNotIn("heron", " ".join(self.words(msgs)))
        _, _, msgs = self.say("What word?", conversation_id=a)
        self.assertNotIn("otter", " ".join(self.words(msgs)))
        _, c, msgs = self.say("Start over.", conversation_id=a, new_conversation=True)
        self.assertNotEqual(c, a)
        self.assertEqual(self.words(msgs), ["Start over."])
        _, again, msgs = self.say("Still there?", conversation_id=a)
        self.assertEqual(again, a, "a reset starts a new conversation and leaves the old one as it was")
        _, fresh, msgs = self.say("Hello.", new_conversation=True)
        self.assertNotIn(fresh, (a, b, c))
        self.assertEqual(self.words(msgs), ["Hello."], "new_conversation: a new conversation, whatever came before")

    def test_without_id_or_kept_session_the_latest_conversation_goes_on(self):
        # As ChatGPT does: a new MCP session each call, no conversation_id, new_conversation=false.
        _, first, _ = self.say("For a fictional exercise, our project is Violet Compass, due in 72 hours.",
                               new_conversation=True)
        _, again, _ = self.say("Revise the deadline to 96 hours.", new_conversation=False)
        _, again2, msgs = self.say("Recall the codename and the deadline.", new_conversation=False)
        self.assertEqual((again, again2), (first, first))
        said = " ".join(self.words(msgs))
        self.assertIn("Violet Compass", said)
        self.assertLess(said.index("72 hours"), said.index("96 hours"))
        was, dc.CARRY_ON_S = dc.CARRY_ON_S, 0
        try:
            _, alone, msgs = self.say("Recall the codename.")
        finally:
            dc.CARRY_ON_S = was
        self.assertNotEqual(alone, first)
        self.assertEqual(self.words(msgs), ["Recall the codename."], "switched off: each such message stands alone")

    def test_the_journal_names_what_came_never_its_values(self):
        import contextlib, io
        journal = io.StringIO()
        with contextlib.redirect_stdout(journal):
            dc.rpc({"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {
                "name": "ask_douglas", "arguments": {"message": "Hush, the parrot is called Quill.",
                                                     "new_conversation": True},
                "_meta": {"openai/subject": "subject-value-xyz", "openai/locale": "en-US"}}}, None)
        out = journal.getvalue()
        self.assertIn("session absent; arguments message,new_conversation; _meta openai/locale,openai/subject", out)
        self.assertNotIn("subject-value-xyz", out)

    def test_a_gone_or_made_up_id_is_said_to_be_gone(self):
        for made_up in ("x" * 24, "../../etc/passwd", "a" * 200):
            text, cid, msgs = self.say("Do you remember me?", conversation_id=made_up)
            self.assertIn("not one this line still has", text)
            self.assertNotEqual(cid, made_up)
            self.assertEqual(self.words(msgs), ["Do you remember me?"])


if __name__ == "__main__":
    unittest.main()
