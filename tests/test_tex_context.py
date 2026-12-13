"""Batch excerpts must preserve each claim or fall back to the original source."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/fish-writing/scripts"))
from tex_context import TexContext


def source(text, file="main.tex"):
    return dict(kind="source", file=file, text=text)


class Context(unittest.TestCase):
    def test_section_context_and_repeated_citations(self):
        text = r"""\section{Overview}
Unrelated material.

\subsection[Short]{Long
heading}
More distant background.

Lead in.

First claim \citep*[see {a]}][p.~5]{A,B}.

Adjacent explanation.

Distant conclusion.

\section{Experiment}
\caption{Second claim \Citet{A}.}

\section{Other}
This material concerns only \cite{B}.
"""
        index = TexContext([source(text)], ["A", "B"])
        self.assertEqual(index.fallback, "")
        self.assertEqual(index.locations["A"], ["main.tex:10", "main.tex:17"])
        self.assertEqual(index.locations["B"], ["main.tex:10", "main.tex:20"])
        excerpt, = index.select(["A"])
        self.assertEqual(excerpt["file"], "main.tex")
        self.assertEqual(excerpt["kind"], "source")
        for part in ("Overview", "Long\nheading", "Lead in.", "First claim", "Adjacent explanation.",
                     "Experiment", "Second claim", "% main.tex:1"):
            self.assertIn(part, excerpt["text"])
        for part in ("Unrelated", "Distant conclusion", "only", "Other"):
            self.assertNotIn(part, excerpt["text"])
        self.assertEqual(index.select(["B", "A"])[0]["text"].count("First claim"), 1)

    def test_multiline_and_literal_text(self):
        original = r"""% \cite{A}
\verb|\cite{A}|
\begin{verbatim}
\cite{A}
\end{verbatim}
Result at 25\% \autocite % note
  [see]
  [Table 1]
  {A,% ignored
   B}.
Compare \parencites(see)(also)[p. 1]{B}[p.~3]{A} with \textcite{A}.
"""
        index = TexContext([source(original), source(r"\footcite{A}", "other.tex")], ["A", "B"])
        self.assertEqual(index.fallback, "")
        self.assertEqual(index.locations["A"], ["main.tex:6", "main.tex:11",
                                                "main.tex:11", "other.tex:1"])
        self.assertEqual(index.locations["B"], ["main.tex:6", "main.tex:11"])
        self.assertEqual(len(index.select(["A"])), 2)
        narrow, = index.select(["B"])
        self.assertIn("Result at", narrow["text"])
        self.assertIn("B}.", narrow["text"])

    def test_indented_heading_immediately_follows_citation(self):
        text = ("\\section{A} \t\n"
                "  \\subsection[Short]\n"
                "    {Multi-line heading with \\cite{A}}  \n"
                "Claim ending with \\cite{A}\n"
                "    \\section{Unrelated}\n"
                "Another claim \\cite{B}")
        index = TexContext([source(text)], ["A", "B"])
        self.assertFalse(index.fallback)
        self.assertEqual(index.locations, {"A": ["main.tex:3", "main.tex:4"],
                                           "B": ["main.tex:6"]})
        first = index.select(["A"])[0]["text"]
        self.assertIn(r"\section{A}", first)
        self.assertIn("Multi-line heading", first)
        self.assertIn("Claim ending", first)
        self.assertNotIn("Unrelated", first)
        second = index.select(["B"])[0]["text"]
        self.assertIn("Unrelated", second)
        self.assertNotIn("ending", second)

    def test_unsupported_or_missing_falls_back_to_full_sources(self):
        for risky in (r"\cite{\key}", r"\mycite{A}", r"\nocite{*}", r"\cite[bad{A}",
                      r"\newcommand{\shortcut}{\cite{A}}", r"\paperref{A}",
                      r"\cite{unknown}", r"\catcode", r"\cite{A"):
            with self.subTest(risky=risky):
                files = [source(r"\cite{A}"), source(risky, "more.tex")]
                index = TexContext(files, ["A"])
                self.assertTrue(index.fallback)
                self.assertEqual(index.select(["A"]), files)
        files = [source(r"\cite{A}"), source("% \\cite{B}", "more.tex")]
        index = TexContext(files, ["A", "B"])
        self.assertEqual(index.locations["B"], [])
        self.assertTrue(index.fallback)
        self.assertEqual(index.select(["A"]), files)

    def test_unknown_keys_even_with_fallback(self):
        text = r"""\newcommand{\shortcut}{\cite{unused}}
\NewDocumentCommand{\shortcutTwo}{m}{\cite{#1}}
\nocite{*} \nocite{not-a-claim} \mycite{opaque}
\cite{\macro,A,missing-a} % \cite{comment}
\parencites[see][p. 3]{missing-b}{A}
\verb|\cite{example}|
"""
        files = [source(text), source(r"\Citet*{missing-c}", "other.tex")]
        index = TexContext(files, ["A"])
        self.assertEqual(index.unknown, {"missing-a", "missing-b", "missing-c"})
        self.assertTrue(index.fallback)
        self.assertEqual(index.locations["A"], ["main.tex:4", "main.tex:5"])
        self.assertEqual(index.select(["A"]), files)


if __name__ == "__main__":
    unittest.main()
