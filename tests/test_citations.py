"""Exercise citation preparation and reconciliation through the public CLI."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "skills/fish-writing/scripts/citations.py"


class CitationAudit(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.audit = self.root / "audit/round1"

    def cli(self, action, *flags, code=0):
        proc = subprocess.run([sys.executable, str(SCRIPT), action, "audit/round1", *flags],
                              cwd=self.root, capture_output=True, text=True)
        self.assertEqual(proc.returncode, code, proc.stderr + proc.stdout)
        return proc.stderr

    def put(self, name, text):
        (self.root / name).write_text(text, encoding="utf-8")

    def test_chapters_comments_biblatex_and_extra_printed_entries(self):
        (self.root / "chapters").mkdir()
        self.put("main.aux", "%\\citation{unused}\n\\@input{chapters/a.aux}\n"
                             "\\citation{B,a:2}\n\\bibcite{B}{1}\n")
        self.put("chapters/a.aux", "\\abx@aux@cite{0}{a:2}\n\\abx@aux@cite{C}\n")
        self.put("main.bbl", "\\bibitem[Foo {et al.}%\n(1990)]{a:2}\n\\bibitem{B}\n"
                             "\\entry{C}{book}{}\n\\entry{D}{book}{}\n")
        self.cli("prepare", "--aux", "main.aux", "--bbl", "main.bbl")
        self.assertEqual((self.audit / "keys.txt").read_text().splitlines(), ["B", "C", "D", "a:2"])
        self.put("chapters/a.aux", "\\citation{new}")
        self.assertIn("Changed input", self.cli("check", code=1))

    def test_missing_record_invalid_input_and_wildcard(self):
        self.put("doc.aux", r"\citation{A,Z}")
        self.put("doc.bbl", r"\bibitem{A}")
        self.assertIn("Missing from .bbl: Z",
                      self.cli("prepare", "--aux", "doc.aux", "--bbl", "doc.bbl", code=2))
        for text in [r"\citation{*}", r"\abx@aux@nociteall", r"\citation{\bad}",
                     r"\abx@aux@cite{0}{\bad}", r"\@input{../a.aux}"]:
            self.put("doc.aux", text)
            self.cli("prepare", "--aux", "doc.aux", code=2)
        self.put("doc.aux", r"\citation{*}")
        self.cli("prepare", "--aux", "doc.aux", "--bbl", "doc.bbl")
        self.assertEqual((self.audit / "keys.txt").read_text(), "A\n")

    def test_no_overwrite(self):
        self.put("doc.bbl", r"\bibitem{A}")
        self.cli("prepare", "--bbl", "doc.bbl")
        self.put(self.audit / "gemini.tsv", "kept")
        self.cli("prepare", "--bbl", "doc.bbl", code=2)
        self.assertEqual((self.audit / "gemini.tsv").read_text(), "kept")

    def test_project_reached_via_symlink(self):
        self.put("doc.aux", r"\citation{A}")
        alias = self.root / "subdir" / "paper"
        alias.parent.mkdir()
        try:
            alias.symlink_to(self.root, target_is_directory=True)
        except OSError:
            self.skipTest("symlink creation not available")
        directory = alias / "audit/round1"
        for action, extra, code in (("prepare", ["--aux", alias / "doc.aux"], 0),
                                    ("check", [], 1)):
            result = subprocess.run([sys.executable, str(SCRIPT), action, directory, *extra],
                                    cwd=self.root, capture_output=True, text=True)
            self.assertEqual(result.returncode, code, result.stderr)
        self.assertIn("pending", result.stderr)

    def test_reconciliation_pending_missing_extra_disagreement_and_changed_input(self):
        self.put("doc.aux", r"\citation{A}")
        self.put("doc.tex", r"\cite{A}")
        self.put("doc.bib", "@book{A,title={Example}}")
        self.cli("prepare", "--aux", "doc.aux", "--source", "doc.tex", "--bib", "doc.bib")
        self.assertIn("pending", self.cli("check", code=1))
        header = (self.audit / "gpt.tsv").read_text().splitlines()[0] + "\n"
        line = "A\tverified\tbook-A\thttps://example.org/a\tpage 1\n"
        for name in ("gemini", "gpt", "scan"):
            self.put(self.audit / (name + ".tsv"), header + line)
        self.assertIn("Missing raw scan", self.cli("check", code=1))
        self.put(self.audit / "hallucinator.txt", "simulated scanner output for tests")
        self.cli("check")
        self.put(self.audit / "scan.tsv", header + line.replace("verified", "resolved"))
        self.cli("check")
        for bad in ["", line * 2, line.replace("book-A", "book-B"), line.replace("A\t", "X\t"),
                    line.replace("verified", "resolved"), line.replace("verified", "not_found"),
                    line.replace("page 1", "")]:
            self.put(self.audit / "gpt.tsv", header + bad)
            self.cli("check", code=1)
        self.put(self.audit / "gpt.tsv", header + line)
        self.put("doc.bib", "@book{A,title={Different}}")
        self.assertIn("doc.bib", self.cli("check", code=1))
        self.put("doc.tex", "new claim")
        self.assertIn("doc.tex", self.cli("check", code=1))


if __name__ == "__main__":
    unittest.main()
