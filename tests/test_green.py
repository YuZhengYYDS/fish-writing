"""Black-box tests of the green review CLI."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / "skills/fish-writing/scripts/green.py"


class GreenTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tex = Path(temp.name) / "论文 draft.tex"

    def cli(self, *args, status=0):
        result = subprocess.run([sys.executable, str(CLI), *args],
                                capture_output=True, text=True)
        self.assertEqual(status, result.returncode, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return result.stdout

    def ids(self):
        return [line.split()[0] for line in self.cli("list", self.tex).splitlines()]

    def test_selective_review_preserves_source(self):
        inner = (r"修订 \emph{term} $\frac{x_{1}}{\{2\}}$ 20\% % } \green{ignore}"
                 "\r\n" r"and \cite{example}")
        source = (r"\green{" + inner + "}\r\n" r"Keep \green{same} \green{same}.")
        self.tex.write_bytes(source.encode())
        first, second, third = self.ids()
        self.cli("check", self.tex, status=1)
        args = ["accept", self.tex, "--id", first, "--id", third]
        diff = self.cli(*args)
        self.assertIn(r"+Keep \green{same} same.", diff)
        self.assertEqual(self.tex.read_bytes(), source.encode())
        self.cli(*args, "--apply")
        expected = inner + "\r\n" r"Keep \green{same} same."
        self.assertEqual(self.tex.read_bytes(), expected.encode())
        self.cli("accept", self.tex, "--apply", "--id", second, status=2)
        self.assertEqual(len(self.ids()), 1)
        self.cli("accept", self.tex, "--apply", "--id", self.ids()[0])
        self.cli("check", self.tex)

    def test_literal_examples_and_declarations(self):
        safe = r"""
\DeclareRobustCommand{\green}[1]{\textcolor{FishReviewGreen}{#1}}
\AtBeginDocument{\ifdefined\pdfstringdefDisableCommands\pdfstringdefDisableCommands{\def\green#1{#1}}\fi}
\newcommand*{\green}[1]{#1}
\def\green#1{#1}
\NewDocumentCommand\green{m}{#1}
\greenish{foo} \\green{ignored} % \green{note}
\verb|\green{literal}| \verb*+\green{literal}+
\begin{verbatim}
\green{oops
\end{verbatim}
\begin{minted}{python}
print("\green{literal}")
\end{minted}
"""
        self.tex.write_text(safe)
        self.cli("check", self.tex)
        self.tex.write_text(safe + r"\green{real}")
        mark, = self.ids()
        self.cli("accept", self.tex, "--id", mark, "--apply")
        self.assertEqual(self.tex.read_text(), safe + "real")

    def test_stale_and_partial_id_sets(self):
        source = r"\green{test}"
        self.tex.write_text(source)
        key, = self.ids()
        twin = self.tex.with_name("other.tex")
        twin.write_text(source)
        self.cli("accept", twin, "--id", key, "--apply", status=2)
        self.cli("accept", self.tex, "--id", key, "--id", "bad", "--apply", status=2)
        self.assertEqual(self.tex.read_text(), source)
        self.tex.write_text(source + " changed")
        self.cli("accept", self.tex, "--id", key, "--apply", status=2)
        self.assertEqual(self.tex.read_text(), source + " changed")
        self.cli("check", twin, self.tex, status=1)

    def test_reject_ambiguous_or_malformed(self):
        for source in (r"\green{broken", r"\green text", r"\green{\green{nested}}",
                       r"\verb|\green{x}", r"\begin{verbatim}\green{a}",
                       r"\newcommand{\helper}{\green{example}}",
                       r"\newcommand{\helper}[1][\green{example}]{#1}",
                       r"\newenvironment{helper}{}{\green{example}}",
                       r"\NewDocumentCommand\green{m}",
                       r"\NewDocumentCommand\helper{m}{\green{#1}}",
                       r"\detokenize{\green{example}}", r"\string\green{example}",
                       r"\lstinline|\green{a}|", r"\section{\green{oops}"):
            with self.subTest(source=source):
                self.tex.write_text(source)
                self.cli("check", self.tex, status=2)
                self.assertEqual(self.tex.read_text(), source)

    def test_control_word_join_is_unsafe(self):
        for source in (r"\green{\LaTeX}paper", r"\TeX\green{paper}"):
            self.tex.write_text(source)
            self.cli("accept", self.tex, "--id", self.ids()[0], "--apply", status=2)
            self.assertEqual(self.tex.read_text(), source)


if __name__ == "__main__":
    unittest.main()
