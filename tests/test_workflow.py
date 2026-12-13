"""Run the user-facing commands against throwaway projects."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/fish-writing/scripts"


class Workflow(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.paper = self.root / "论文 draft"
        self.paper.mkdir()

    def call(self, *args, code=0):
        result = subprocess.run(args, cwd=self.paper, text=True, capture_output=True)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        return result.stdout

    def cli(self, name, *args, code=0):
        return self.call(sys.executable, SCRIPTS / name, *args, code=code)

    def test_init_preserves_existing_manuscript(self):
        guide = self.paper / "WRITING_GUIDE.md"
        guide.write_bytes(b"custom rules\r\n")
        self.cli("init.py", ".")
        self.cli("init.py", ".")
        self.cli("init.py", "--demo", ".", code=2)
        self.assertEqual(guide.read_bytes(), b"custom rules\r\n")
        self.assertFalse((self.paper / "main.tex").exists())
        self.assertTrue((self.paper / "PAPER_MAP.md").is_file())
        self.cli("green.py", "check", "fish-review.tex")

    def test_select_caption_only(self):
        self.cli("init.py", "--demo", ".")
        marks = self.cli("green.py", "list", "main.tex").splitlines()
        self.assertEqual(len(marks), 3)
        caption, = [line for line in marks if "RRF scores" in line]
        self.cli("green.py", "accept", "main.tex", "--id", caption.split()[0], "--apply")
        pending = self.cli("green.py", "check", "main.tex", "fish-review.tex", code=1)
        self.assertEqual(len(pending.splitlines()), 2)
        self.assertNotIn("RRF scores", pending)
        self.assertIn(r"\caption{RRF scores", (self.paper / "main.tex").read_text())

    def test_review_git_subdirectory(self):
        self.call("git", "init", "-q", "..")
        tex = self.paper / "引言 draft.tex"
        tex.write_text("Keep.\n" + r"\green{Pending.}", encoding="utf-8")
        other = self.root / "outside.tex"
        other.write_text("outside")
        self.call("git", "add", "..")
        self.call("git", "-c", "user.name=Tester", "-c", "user.email=test@example.org",
                  "commit", "-qm", "Baseline")
        other.write_text("ignore outside project")
        tex.write_text("Keep.\n" + r"\green{Updated.}" + "\n" + r"\green{Added.}")
        self.cli("review.py")
        tex.write_text("Rephrased.\n" + r"\green{Updated.}")
        self.call("git", "add", ".")
        out = self.cli("review.py", "--base", "HEAD", code=1)
        self.assertIn("+Rephrased.", out)
        self.assertNotIn("Updated.", out)
        self.assertNotIn("outside.tex", out)
        tex.unlink()
        extra = self.paper / "new.tex"
        extra.write_text(r"\green{Only pending.}")
        out = self.cli("review.py", code=1)
        self.assertIn("[deleted]", out)
        self.assertIn("[new] new.tex", out)
        extra.write_text(r"\green{oops")
        self.cli("review.py", code=2)
        self.cli("review.py", "--base", "does-not-exist", code=2)


if __name__ == "__main__":
    unittest.main()
