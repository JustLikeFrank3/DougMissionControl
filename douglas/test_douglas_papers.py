"""The Douglas Papers: the record, the journal and the owner's export."""
import contextlib
import csv
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("douglas_papers", Path(__file__).with_name("douglas_papers.py"))
dp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dp)


class PapersTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, "papers")
        self.p = dp.Papers(self.dir)
        self.p.record("conv-one", "Our project is Violet Compass.", "Noted.", True,
                      {"seconds": 5.2, "prompt_tokens": 1900, "cached_tokens": 1700, "earlier_messages": 0,
                       "memory_reads": 0, "model_calls": 3})
        self.p.record("conv-one", "Recall the codename.", "Violet Compass.", True,
                      {"seconds": 6.1, "prompt_tokens": 2000, "earlier_messages": 2})

    def test_kept_for_his_user_alone(self):
        self.assertEqual(os.stat(self.dir).st_mode & 0o777, 0o700)
        self.assertEqual(os.stat(os.path.join(self.dir, "exchanges.jsonl")).st_mode & 0o777, 0o600)

    def test_quiet_conversations_wait_for_an_entry_once(self):
        last = self.p.exchanges()[-1]["at"]
        self.assertEqual(self.p.waiting_for_journal(600, now=last + 10), [])
        waiting = self.p.waiting_for_journal(600, now=last + 700)
        self.assertEqual([len(c["exchanges"]) for c in waiting], [2])
        self.p.write_journal("conv-one", last, "ChatGPT and I planned Violet Compass.")
        self.assertEqual(self.p.waiting_for_journal(600, now=last + 700), [])
        self.p.record("conv-one", "One more thing.", "Go on.", True, {})
        later = self.p.waiting_for_journal(600, now=self.p.exchanges()[-1]["at"] + 700)
        self.assertEqual([[r["chatgpt"] for r in c["exchanges"]] for c in later], [["One more thing."]],
                         "only what the last entry did not cover")
        self.assertEqual(len(later[0]["earlier"]), 2)

    def test_a_deleted_entry_is_gone_and_a_cut_line_is_passed_over(self):
        a = self.p.write_journal("conv-one", 1, "First entry.")
        self.p.write_journal("conv-one", 2, "Second entry.")
        with open(os.path.join(self.dir, "journal.jsonl"), "a") as f:
            f.write('{"id": "half')
        self.assertTrue(self.p.delete_journal(a))
        self.assertFalse(self.p.delete_journal(a))
        self.assertFalse(self.p.delete_journal("../../x"))
        self.assertEqual([e["text"] for e in self.p.journal()], ["Second entry."])
        self.assertEqual([e["text"] for e in self.p.recent_journal()], ["Second entry."])

    def test_recent_journal_fits_its_budget_newest_kept(self):
        for i in range(10):
            self.p.write_journal("conv-one", i, f"Entry {i} " + "x" * 300)
        got = self.p.recent_journal(most_chars=1000, most=8)
        self.assertEqual([e["text"][:8] for e in got], ["Entry 7 ", "Entry 8 ", "Entry 9 "])

    def test_export_markdown_jsonl_csv(self):
        self.p.write_journal("conv-one", self.p.exchanges()[-1]["at"], "ChatGPT kept its facts straight.")
        md = self.p.export("md")
        for part in ("# The Douglas Papers", "conversation conv-one", "**ChatGPT**", "> Our project is Violet Compass.",
                     "**Douglas** · 5.2 seconds, 1900 prompt tokens, 1700 cached tokens", "> Violet Compass.",
                     "*Douglas's journal", "> ChatGPT kept its facts straight."):
            self.assertIn(part, md)
        self.assertLess(md.index("Recall the codename."), md.index("ChatGPT kept its facts straight."))
        rows = [json.loads(line) for line in self.p.export("jsonl").splitlines()]
        self.assertEqual([r["kind"] for r in rows], ["exchange", "exchange", "journal"])
        table = list(csv.DictReader(io.StringIO(self.p.export("csv"))))
        self.assertEqual([(r["seconds"], r["prompt_tokens"], r["earlier_messages"]) for r in table],
                         [("5.2", "1900", "0"), ("6.1", "2000", "2")])
        self.assertEqual(self.p.export("md", since=self.p.exchanges()[-1]["at"] + 1).count("**ChatGPT**"), 0)

    def test_conversations_are_listed_and_read_one_at_a_time(self):
        self.p.record("conv-two", "Hello from Claude, six chars.", "Hello.", True, {}, participant="claude",
                      model="m-b")
        self.p.record("conv-two", "No answer to this one.", "", False, {}, participant="claude")
        self.p.record("", "Kept with no conversation.", "Fine.", True, {})
        self.p.write_journal("conv-one", 9, "A note about conv-one.", "m", "chatgpt")
        listed = {c["id"]: c for c in self.p.conversations()}
        self.assertEqual(set(listed), {"conv-one", "conv-two", "none"})
        self.assertEqual((listed["conv-one"]["participant"], listed["conv-one"]["exchanges"],
                          listed["conv-one"]["journal"]), ("chatgpt", 2, 1))
        self.assertEqual((listed["conv-two"]["participant"], listed["conv-two"]["exchanges"],
                          listed["conv-two"]["answered"]), ("claude", 2, 1))
        self.assertEqual(listed["conv-one"]["opening"], "Our project is Violet Compass.")
        ends = [c["ended"] for c in self.p.conversations()]
        self.assertEqual(ends, sorted(ends, reverse=True), "newest first")
        one = self.p.conversation("conv-one")
        self.assertEqual([(x["asked"], x["answered"]) for x in one["exchanges"]],
                         [("Our project is Violet Compass.", "Noted."), ("Recall the codename.", "Violet Compass.")])
        self.assertEqual([n["text"] for n in one["journal"]], ["A note about conv-one."])
        two = self.p.conversation("conv-two")
        self.assertEqual([(x["participant"], x["ok"]) for x in two["exchanges"]], [("claude", True), ("claude", False)])
        self.assertEqual(self.p.conversation("none")["exchanges"][0]["asked"], "Kept with no conversation.")
        self.assertIsNone(self.p.conversation("conv-missing"))
        self.assertEqual(one["journal"] and self.p.conversation("conv-two")["journal"], [])

    def test_a_long_conversation_is_cut_to_its_newest_and_a_long_side_is_said_to_be_cut(self):
        for i in range(7):
            self.p.record("conv-long", f"Question {i}", "x " * 50 if i < 6 else "y" * 30, True, {})
        got = self.p.conversation("conv-long", most=3, side_max=20)
        self.assertEqual([x["asked"] for x in got["exchanges"]], ["Question 4", "Question 5", "Question 6"])
        self.assertEqual((got["earlier"], got["cut"]), (4, True))
        self.assertEqual(len(got["exchanges"][0]["answered"]), 20)
        self.assertFalse(self.p.conversation("conv-one", most=10, side_max=1000)["cut"])

    def test_the_owners_command(self):
        jid = self.p.write_journal("conv-one", 1, "An entry to delete.")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(dp.main(["--dir", self.dir, "journal"]), 0)
            self.assertEqual(dp.main(["--dir", self.dir, "journal", "delete", jid]), 0)
            self.assertEqual(dp.main(["--dir", self.dir, "journal", "delete", jid]), 1)
            self.assertEqual(dp.main(["--dir", self.dir, "export", "--format", "csv"]), 0)
        self.assertIn(jid + "  ", out.getvalue())
        self.assertIn("deleted", out.getvalue())
        self.assertIn("no such entry", out.getvalue())
        self.assertIn("conversation,ok,seconds", out.getvalue())


if __name__ == "__main__":
    unittest.main()
