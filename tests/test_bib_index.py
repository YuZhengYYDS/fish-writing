"""Offline per-batch selection, dependency closure and ambiguity handling."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/fish-writing/scripts"))
from bib_index import BibIndex


def bib(text, name="refs.bib"):
    return {"kind": "bibliography", "file": name, "text": text}


class Selection(unittest.TestCase):
    def test_nested_strings_comments_keys_and_order(self):
        source = {"kind": "source", "file": "main.tex", "text": "Manuscript"}
        selected = r'''@article{a+b:2026-X_1.2/3,
  title = {A nested {term, "Q"} and \{a\}, @book{Decoy,doi={10.9999/fake}}},
  % doi = {10.9999/ignored},
  note = "a comma, {\"o}, {more, data}",
  DOI = "https://doi.org/10.1234/AbC.14"
}'''
        macro = '@string{venue = "Conference"}'
        files = [source, bib("% @book{Nope, doi={10.5555/x}}\n" + macro + "\n" +
                             "@comment{ignore @book{Commented,doi={10.5555/y}}}\n" +
                             selected + "\n@book{Another, title={omit}}"),
                 bib("@book{NotNeeded,title={irrelevant}}", "unused.bib")]
        index = BibIndex(files)
        key = "a+b:2026-X_1.2/3"
        self.assertEqual(index.dois, {key: "10.1234/abc.14"})
        self.assertEqual(index.select([key]), [source, bib(macro + "\n\n" + selected)])
        self.assertEqual(index.select(["Decoy"]), files)
        self.assertIn("Another", files[1]["text"])

    def test_transitive_links_across_files(self):
        files = [bib('@string{conf="Venue"} @book(unused,title="Skip") '
                     '@proceedings(Conf, title=conf, xdata={D1, D2})'),
                 bib('@xdata{D1,year={2020}} @xdata{D2,year={2021}} '
                     '@inproceedings{Item,crossref="Conf"}', "part.bib")]
        selected = BibIndex(files).select(["Item"])
        self.assertEqual([f["file"] for f in selected], ["refs.bib", "part.bib"])
        joined = "".join(f["text"] for f in selected)
        for title in ("@string", "Conf,", "@xdata{D1", "@xdata{D2", "Item,"):
            self.assertIn(title, joined)
        self.assertNotIn("unused", joined)

    def test_duplicate_keys_do_not_assert_identity(self):
        files = [bib("@book{A,doi={10.1234/a}} @book{B,doi={10.1234/b}}"),
                 bib("@article{A,doi={10.1234/c}}", "two.bib")]
        index = BibIndex(files)
        self.assertEqual(index.duplicates, {"A"})
        self.assertEqual(index.dois, {"B": "10.1234/b"})
        self.assertEqual(index.select(["B"]), files)

    def test_fallback_and_nonliteral_doi(self):
        for text in ('@article{a,title={unclosed}', '@article{a,crossref={missing}}',
                     '@book{a,xdata=macro}', '@book{b,year=2009}', '@book{a,title=foo,title=bar}'):
            files = [bib("@book{extra,title={keep}} " + text)]
            self.assertEqual(BibIndex(files).select(["a"]), files)
        records = [bib('@book{a,doi={10.1234/x} # suffix} @book{b,doi=macro} '
                       '@book{c,doi={10.1234/c},title={100%}}')]
        self.assertEqual(BibIndex(records).dois, {"c": "10.1234/c"})


if __name__ == "__main__":
    unittest.main()
