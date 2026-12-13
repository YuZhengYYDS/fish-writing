"""Check excerpt coverage and reject plausible but ungrounded verification."""

import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/fish-writing/scripts"))
from audit_inputs import AuditInputs
from dual_citations import parse

SOURCE = r"""First claim \cite{A}.

Another claim \cite{A}.

Explanation.

\section{A separate method}
A different claim \cite{B}."""
BIB = """@article{A,doi={10.1234/abc}}
@article{B,doi={10.1234/def}}
@book{Unused,title={Hidden}}"""
URL = "https://doi.org/10.1234/abc"
RESULT = dict(key="A", status="verified", work_id="doi:10.1234/abc",
              evidence=URL, claim="main.tex:1 first, main.tex:3 second", original_inspected=True,
              pinpoint="Section 2", notes="Both claims are supported by the stated definition")


def snapshot(tex=SOURCE, bib=BIB, evidence=""):
    files = [{"file": "main.tex", "kind": "source", "text": tex},
             {"file": "refs.bib", "kind": "bibliography", "text": bib}]
    if evidence:
        files.append({"file": "excerpt.txt", "kind": "evidence", "text": evidence})
    return json.dumps({"files": files})


def check(plan, urls=(), **overrides):
    raw = json.dumps({"results": [dict(RESULT, **overrides)]})
    row, = parse(raw, ["A"], "gpt", plan, urls)
    return row[1]


class AuditPlanTest(unittest.TestCase):
    def test_packet_preserves_multiple_sites_and_user_full_override(self):
        partial = AuditInputs(snapshot(), ["A", "B"])
        text = partial.packet(["A"])
        self.assertEqual(json.loads(text)["locations"], {"A": ["main.tex:1", "main.tex:3"]})
        self.assertIn("First claim", text)
        self.assertIn("Another claim", text)
        self.assertNotIn("different claim", text)
        self.assertNotIn("Hidden", text)
        self.assertNotIn("10.1234/def", text)
        full = AuditInputs(snapshot(), ["A", "B"], full=True).packet(["A"])
        self.assertIn("different claim", full)
        self.assertIn("Hidden", full)

    def test_another_lookup_cannot_verify_this_key(self):
        plan = AuditInputs(snapshot(), ["A", "B"])
        self.assertEqual(check(plan, [URL + "#page=3"]), "verified")
        self.assertEqual(check(plan, ["https://doi.org/10.1234/def"]), "pending")
        self.assertEqual(check(plan, []), "pending")
        self.assertEqual(check(plan, [URL], claim="main.tex:1 and main.tex:30"), "pending")
        self.assertEqual(check(plan, [URL], claim="main.tex:1 and other/main.tex:3"), "pending")
        wrong = "https://doi.org/10.1234/def"
        self.assertEqual(check(plan, [wrong], work_id="doi:10.1234/def", evidence=wrong), "pending")

    def test_supplied_evidence_bound_to_work(self):
        for source, status in [("Excerpt from 10.1234/abc", "verified"),
                               ("Article https://doi.org/10.1234/abc", "verified"),
                               ("Article 10.1234/abcdef", "pending"),
                               ("Article https://doi.org/10.1234/def", "pending")]:
            plan = AuditInputs(snapshot(evidence=source), ["A", "B"])
            self.assertEqual(check(plan), status)

    def test_direct_site_does_not_clear_unresolved_macro(self):
        for macro in (r"\newcommand{\reuse}{\cite{A}}\reuse", r"\cite{\dynamic}",
                      r"\mycite{A}", r"\paperref{A}"):
            with self.subTest(macro=macro):
                plan = AuditInputs(snapshot(SOURCE + "\n" + macro), ["A", "B"])
                self.assertEqual(check(plan, [URL]), "pending")
        for benign in (r"\nocite{*}", r"\newcommand{\reuse}{\cite{B}}\reuse"):
            plan = AuditInputs(snapshot(SOURCE + "\n" + benign), ["A", "B"])
            self.assertEqual(check(plan, [URL], claim="见main.tex:1和main.tex:3"), "verified")

    def test_stale_inventory_or_duplicate_key(self):
        with self.assertRaisesRegex(ValueError, "missing from build"):
            AuditInputs(snapshot(), ["A"])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            AuditInputs(snapshot(bib=BIB + "\n@book{A,title={Other}}"), ["A", "B"])

    def test_missing_site_or_repeated_same_line(self):
        self.assertEqual(check(AuditInputs(snapshot("No citation."), ["A"]), [URL]), "pending")
        plan = AuditInputs(snapshot(r"\cite{A} and \cite{A}"), ["A"])
        self.assertEqual(check(plan, [URL], claim="main.tex:1 only one"), "pending")
        self.assertEqual(check(plan, [URL], claim="main.tex:1 first; main.tex:1 second"), "verified")


if __name__ == "__main__":
    unittest.main()
