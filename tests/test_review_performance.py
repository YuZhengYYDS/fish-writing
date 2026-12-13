"""Verify subprocess counts against a real disposable Git repository."""

from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/fish-writing/scripts"))
import review


class ReviewPerformance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name) / "论文 draft"
        folder.mkdir()
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(folder)
        self.git("init", "-q", "..")
        for index in range(100):
            Path(f"{index}.tex").write_bytes(f"Chapter {index}.\n".encode())
        Path("empty.tex").touch()
        Path("binary.tex").write_bytes(b"\xff")
        Path("../outside.tex").write_bytes(b"ignored")
        self.git("add", "..")
        self.git("-c", "user.name=Tester", "-c", "user.email=test@example.org",
                 "commit", "-qm", "Fixture")

    def git(self, *args):
        subprocess.run(["git", *args], check=True, capture_output=True)

    def check(self, status, count):
        output = io.StringIO()
        with patch.object(review, "git", wraps=review.git) as tracked, redirect_stdout(output):
            self.assertEqual(review.review("HEAD"), status)
        self.assertEqual(tracked.call_count, count)
        return output.getvalue()

    def test_only_changed_blobs_require_cat_file(self):
        Path("../outside.tex").write_bytes(b"outside changes")
        self.check(0, 3)
        self.git("update-index", "--assume-unchanged", "10.tex")
        Path("10.tex").write_bytes(b"Changed.\n")
        self.assertIn("+Changed.", self.check(1, 4))
        Path("empty.tex").unlink()
        Path("附录.tex").touch()
        self.git("add", "-u", "empty.tex")
        out = self.check(1, 5)
        self.assertIn("[deleted] empty.tex", out)
        self.assertIn("[new] 附录.tex", out)
        self.assertNotIn("outside.tex", out)

    def test_changed_binary_and_symlink_are_not_skipped(self):
        Path("binary.tex").write_bytes(b"\xff\xff")
        with self.assertRaisesRegex(ValueError, "binary.tex"):
            review.review("HEAD")
        Path("binary.tex").write_bytes(b"\xff")
        Path("empty.tex").unlink()
        Path("target").touch()
        try:
            Path("empty.tex").symlink_to("target")
        except OSError:
            self.skipTest("symlinks unavailable")
        with self.assertRaisesRegex(ValueError, "symlink"):
            review.review("HEAD")


if __name__ == "__main__":
    unittest.main()
