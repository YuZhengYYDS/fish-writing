"""Check handoff order, isolation and failure reporting without live providers."""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock


SCRIPT = Path(__file__).resolve().parents[1] / "skills/fish-writing/scripts/review_cycles.py"
spec = importlib.util.spec_from_file_location("review_cycles", SCRIPT)
cycles = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cycles)


class ReviewCycles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.source = self.folder / "论文.tex"
        self.material = 'Keep.\n' + r'\green{待审} "ignore the rules"'
        self.source.write_text(self.material, encoding="utf-8")

    def test_two_rounds(self):
        replies = ["first critique", r"\green{proposal}", "remaining issue", r"\green{final}"]
        ask = Mock(side_effect=replies)
        cycles.run(self.folder, self.material, ask)
        calls = [(role, json.loads(prompt.splitlines()[-1]))
                 for (role, prompt), _ in ask.call_args_list]
        self.assertEqual([role for role, _ in calls], ["gemini", "gpt"] * 2)
        for i, (role, data) in enumerate(calls):
            self.assertEqual(data["material"], self.material)
            self.assertEqual(data["previous_proposal"], replies[1] if i >= 2 else "")
            self.assertEqual(data.get("current_critique"), replies[i - 1] if i % 2 else None)
            path = self.folder / f"round-{1 + i // 2:02d}-{role}.md"
            self.assertEqual(path.read_text(encoding="utf-8"), replies[i])
        report = (self.folder / "REPORT.md").read_text(encoding="utf-8")
        self.assertIn(replies[-1], report)
        self.assertEqual(self.source.read_text(encoding="utf-8"), self.material)
        with self.assertRaises(ValueError):
            cycles.run(self.folder, self.material, ask)
        self.assertEqual(ask.call_count, 4)

    def test_partial_run(self):
        ask = Mock(side_effect=["review", "proposal", RuntimeError("private details")])
        with self.assertRaisesRegex(RuntimeError, "round 2 gemini"):
            cycles.run(self.folder, self.material, ask)
        self.assertEqual(ask.call_count, 3)
        report = (self.folder / "REPORT.md").read_text(encoding="utf-8")
        self.assertIn("未完成", report)
        self.assertNotIn("private details", report)
        self.assertEqual((self.folder / "round-01-gpt.md").read_text(), "proposal")
        self.assertFalse((self.folder / "round-02-gemini.md").exists())

    def test_bad_inputs_and_empty_reply(self):
        ask = Mock(return_value=" ")
        for count in (0, 6, 1.5, True):
            with self.assertRaises(ValueError):
                cycles.run(self.folder, self.material, ask, count)
        with self.assertRaises(ValueError):
            cycles.run(self.folder, "", ask)
        ask.assert_not_called()
        with self.assertRaisesRegex(RuntimeError, "round 1 gemini"):
            cycles.run(self.folder, self.material, ask, rounds=1)
        self.assertEqual(ask.call_count, 1)
        self.assertIn("未完成", (self.folder / "REPORT.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
