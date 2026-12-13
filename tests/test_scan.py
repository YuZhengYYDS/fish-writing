"""Offline reconciliation tests using a fake Hallucinator process."""

import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/fish-writing/scripts"))
import scan


def result(doi, status="verified", valid=True, **more):
    return dict(status=status, effective_status=status, doi_info={"doi": doi, "valid": valid}, **more)


class Scan(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.ledger = self.folder / "scan.tsv"
        self.bibs = []
        self.reports = []

    def prepare(self, *keys):
        (self.folder / "keys.txt").write_text("\n".join(keys) + "\n")
        self.ledger.write_text("\t".join(scan.COLUMNS) + "\n" +
                               "".join(f"{key}\tpending\t\t\t\n" for key in keys))

    def add(self, bib, rows):
        path = self.folder / f"Ref {len(self.bibs)}.bib"
        path.write_text(bib)
        self.bibs.append(path)
        self.reports.append((bib, rows))

    def fake(self, command, cwd, timeout, **kwargs):
        bib, rows = self.reports.pop(0)
        self.assertEqual(timeout, 5)
        self.assertEqual((cwd / command[-1]).read_text(), bib)
        (cwd / command[command.index("-o") + 1]).write_text("Raw scan\n")
        data = json.dumps([{"references": rows}])
        (cwd / command[command.index("--json") + 1]).write_text(data)
        return subprocess.CompletedProcess(command, 0)

    def process(self):
        with patch.object(scan.subprocess, "run", side_effect=self.fake):
            scan.run(self.folder, self.bibs, "hallucinator-cli", 5)
        with self.ledger.open() as stream:
            return {r["key"]: r for r in csv.DictReader(stream, delimiter="\t")}

    def test_multiple_sources_normalization_and_unresolved_verdicts(self):
        self.prepare("A", "B", "C", "D", "E")
        self.add('@article{A,title={some, {nested} title},DOI="https://doi.org/10.1000/AB"}'
                 '@book(B,doi={10.1000/b})',
                 [result("10.1000/b", "mismatch", False), result("10.1000/ab")])
        self.add('@book{C, doi={10.1000/c}} @book{D,doi={10.1000/d}} @book{E,doi={10.1000/e}}',
                 [result("10.1000/c", valid=False), result("10.1000/d", inconclusive=True),
                  result("10.1000/e", "not_found")])
        rows = self.process()
        self.assertEqual(rows["A"]["status"], "verified")
        self.assertEqual(rows["A"]["work_id"], "doi:10.1000/ab")
        self.assertIn("hallucinator-1.json#/0/references/1", rows["A"]["evidence"])
        self.assertEqual(rows["B"]["status"], "mismatch")
        self.assertTrue(all(rows[k]["status"] == "pending" for k in "CDE"))
        self.assertEqual((self.folder / "hallucinator.txt").read_text().count("Raw scan"), 2)
        self.assertEqual(len(list(self.folder.glob("*.json"))), 2)

    def test_ambiguous_keys_dois_title_contents_and_reports(self):
        self.prepare("A", "B", "C", "D", "E", "F")
        self.add('@book{A,doi={10.1000/a}} @book{B,doi={10.1000/a}} '
                 '@book{C,title={Quoted, doi={10.1000/c}}} '
                 '@book{D,doi={10.1000/d}} @book{D,doi={10.1000/other}} '
                 '@book{E,doi={10.1000/e}} @book{F,doi={10.1000/f}}',
                 [result("10.1000/" + suffix) for suffix in "acdee"])
        self.add("@book{G, doi=x}", [result("10.1000/f")])
        self.assertTrue(all(row["status"] == "pending" for row in self.process().values()))

    def test_preserve_user_files_and_fail_closed_on_timeout(self):
        self.prepare("A")
        self.add("@book{A,doi={10.1000/a}}", [result("10.1000/a")])
        before = self.ledger.read_bytes()
        self.ledger.write_text("Reviewed")
        with self.assertRaises(ValueError):
            self.process()
        self.assertEqual(self.ledger.read_text(), "Reviewed")
        self.ledger.write_bytes(before)
        with patch.object(scan.subprocess, "run", side_effect=subprocess.TimeoutExpired("fake", 5)):
            with self.assertRaises(ValueError):
                scan.run(self.folder, self.bibs, "fake", 5)
        self.assertEqual(before, self.ledger.read_bytes())
        (self.folder / "hallucinator.txt").write_text("old report")
        with self.assertRaises(ValueError):
            self.process()
        self.assertEqual((self.folder / "hallucinator.txt").read_text(), "old report")


if __name__ == "__main__":
    unittest.main()
