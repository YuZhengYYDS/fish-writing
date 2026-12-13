import contextlib
import csv
import io
import json
import sys
import tempfile
import threading
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/fish-writing/scripts"))
import citations
import dual_citations as dual

RESULT = dict(key="A", status="verified", original_inspected=True, work_id="doi:10.1234/abc",
              evidence="https://doi.org/10.1234/abc", claim="Discussion, paragraph 2: ranking",
              pinpoint="Section 2", notes="A source-specific explanation")


def reply(*items):
    return json.dumps({"results": items})


class AuditTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.audit = Path(temp.name) / "audit"
        aux = Path(temp.name) / "main.aux"
        aux.write_text(r"\citation{A,B,C}")
        with contextlib.redirect_stdout(io.StringIO()):
            citations.prepare(Namespace(directory=self.audit, aux=[aux], bbl=[], source=[], bib=[]))

    def read(self, role):
        with (self.audit / f"{role}.tsv").open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream, delimiter="\t"))

    def test_batches_are_parallel_and_blind(self):
        barrier = threading.Barrier(2, timeout=5)
        calls = {"gemini": [], "gpt": []}

        def ask(role, prompt):
            barrier.wait()
            calls[role].append(prompt)
            keys = ["A", "B"] if len(calls[role]) == 1 else ["C"]
            return reply(*(dict(RESULT, key=k, notes=role + "-private") for k in reversed(keys)))

        dual.run(self.audit, "稿件 text", ask, batch_size=2)
        self.assertEqual(calls["gemini"], calls["gpt"])
        first, second = calls["gpt"]
        self.assertIn('["A", "B"]', first)
        self.assertIn('["C"]', second)
        self.assertNotIn("-private", second)
        self.assertIn("稿件 text", second)
        for role in calls:
            items = self.read(role)
            self.assertEqual([r["key"] for r in items], list("ABC"))
            self.assertTrue(all(r["status"] == "verified" and role + "-private" in r["notes"]
                                and "Section 2" in r["notes"] for r in items))
            raw = self.audit / "model-responses" / f"{role}-002.txt"
            self.assertEqual(raw.read_text(), reply(dict(RESULT, key="C", notes=role + "-private")))
        self.assertTrue(all(r["status"] == "pending" for r in self.read("scan")))

    def test_failure_does_not_erase_other_model_or_later_results(self):
        def ask(role, prompt):
            if role == "gpt":
                if '["A", "B"]' in prompt:
                    raise RuntimeError("request failed")
                return reply(dict(RESULT, key="C"))
            return reply(RESULT, dict(RESULT, key="B", status="mismatch"))

        dual.run(self.audit, "content", ask, batch_size=2)
        self.assertEqual([r["status"] for r in self.read("gpt")], ["pending", "pending", "verified"])
        self.assertEqual([r["status"] for r in self.read("gemini")], ["verified", "mismatch", "pending"])

    def test_reused_evidence_across_batches_is_not_verification(self):
        url = "https://publisher.example/paper"

        def ask(role, prompt):
            if '["A", "B"]' in prompt:
                return reply(dict(RESULT, evidence=url + "#one"), dict(RESULT, key="B"))
            return reply(dict(RESULT, key="C", evidence=url + "#two", work_id="doi:10.1111/other"))

        dual.run(self.audit, "content", ask, batch_size=2)
        for role in ("gemini", "gpt"):
            rows = self.read(role)
            self.assertEqual([r["status"] for r in rows], ["pending", "verified", "pending"])
            self.assertIn("different work IDs", rows[0]["notes"])

    def test_one_reviewer_can_advance_without_waiting_for_the_other(self):
        advanced = threading.Event()

        def ask(role, prompt):
            if role == "gemini" and '["A", "B"]' in prompt:
                self.assertTrue(advanced.wait(3))
            if role == "gpt" and '["C"]' in prompt:
                advanced.set()
            return reply()

        dual.run(self.audit, "content", ask, batch_size=2)
        self.assertTrue(advanced.is_set())

    def test_invalid_claims_stay_pending(self):
        bad = [dict(RESULT, **change) for change in
               (dict(evidence=""), dict(evidence="not a URL"), dict(work_id="doi:10.1234/xyz"),
                dict(status="ok"), dict(key="a"), dict(notes=None), dict(claim=""),
                dict(claim="unknown"), dict(notes="N/A"),
                dict(pinpoint="not found"), dict(notes=" "))]
        responses = [reply(r) for r in bad] + [reply(RESULT, RESULT), "broken", "[]", "{}"]
        for response in responses:
            with self.subTest(raw=response):
                row, = dual.parse(response, ["A"], "gemini")
                self.assertEqual(row[:2], ["A", "pending"])

    def test_arxiv_pins_versions(self):
        item = dict(RESULT, work_id="arxiv:2301.12345v2", evidence="https://arxiv.org/abs/2301.12345v2")
        row, = dual.parse(reply(item), ["A"], "gpt")
        self.assertEqual(row[1], "verified")
        item["work_id"] = "arxiv:2301.12345v1"
        row, = dual.parse(reply(item), ["A"], "gpt")
        self.assertEqual(row[1], "pending")

    def test_mismatched_urls_and_publisher_dois_are_pending(self):
        url = "https://publisher.example/article/123"
        arxiv = "https://arxiv.org/abs/2301.12345v2"
        doi = RESULT["work_id"]
        for work, evidence in [(url, url + "4"), (url, arxiv), (doi, arxiv),
                               (doi, "https://export.arxiv.org/pdf/2301.12345v2"),
                               ("arxiv:2301.12345v2", RESULT["evidence"]),
                               (doi, "https://publisher.example/doi/full/10.1234/abcd"),
                               (doi, "https://publisher.example/content/pdf/10.4567%2Fabc.pdf")]:
            with self.subTest(work=work, evidence=evidence):
                item = dict(RESULT, work_id=work, evidence=evidence)
                row, = dual.parse(reply(item), ["A"], "gpt")
                self.assertEqual(row[1], "pending")
        self.assertTrue(dual.valid_id(url, url))
        self.assertTrue(dual.valid_id(doi, "https://publisher.example/doi/pdf/10.1234/ABC"))
        self.assertTrue(dual.valid_id(doi, "https://publisher.example/content/pdf/10.1234%2Fabc.pdf"))

    def test_inspection_and_source_point_required(self):
        for inspected in (False, None, "true", 1):
            item = dict(RESULT, original_inspected=inspected)
            if inspected is None:
                del item["original_inspected"]
            row, = dual.parse(reply(item), ["A"], "gpt")
            self.assertEqual(row[1], "pending")
        for point, status in [("2024", "pending"), ("Table 1", "pending"),
                              ("p. 12, Eq. 1", "verified"), ("第 2.1 节", "verified")]:
            row, = dual.parse(reply(dict(RESULT, pinpoint=point)), ["A"], "gemini")
            self.assertEqual(row[1], status)

    def test_protect_existing_and_concurrently_edited_ledgers(self):
        target = self.audit / "gemini.tsv"

        def edit_then_answer(role, prompt):
            if role == "gemini":
                target.write_text("human edits")
            return reply(RESULT)

        with self.assertRaisesRegex(ValueError, "changed"):
            dual.run(self.audit, "content", edit_then_answer)
        self.assertEqual(target.read_text(), "human edits")
        ask = Mock()
        with self.assertRaisesRegex(ValueError, "fresh"):
            dual.run(self.audit, "content", ask)
        ask.assert_not_called()


if __name__ == "__main__":
    unittest.main()
