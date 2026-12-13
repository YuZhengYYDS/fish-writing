import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import pymupdf
except ImportError:
    pymupdf = None


SCRIPT = Path(__file__).resolve().parents[1] / "skills/fish-writing/scripts/shortlines.py"


def scan(path):
    return subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True, text=True)


@unittest.skipUnless(pymupdf, "optional PyMuPDF is unavailable")
class ShortLinesTest(unittest.TestCase):
    def test_prose_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample paper.pdf"
            with pymupdf.open() as pdf:
                page = pdf.new_page()
                prose = "We present the results for each of the two\n"
                page.insert_text((40, 50), "1 Introduction")
                page.insert_text((40, 90), prose + "models.")
                page.insert_text((40, 150), prose + "different test sets.")
                page.insert_text((40, 210), "Figure 1. The model makes fewer errors with\nmore data.")
                page.insert_text((40, 270), prose + "approaches")
                page = pdf.new_page()
                page.insert_text((300, 50), prose + "control groups.")
                page.insert_text((40, 120), "References")
                page.insert_text((40, 160), prose + "examples.")
                pdf.save(path)
            original = path.read_bytes()
            result = scan(path)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(path.read_bytes(), original)
            hits = [line for line in result.stdout.splitlines() if " -> " in line]
            self.assertEqual(len(hits), 2, result.stdout)
            self.assertRegex(hits[0], r"p\.1 x=40\.0 y=[\d.]+ pt .*two -> models\.")
            self.assertRegex(hits[1], r"p\.2 x=300\.0 .*two -> control groups\.")

    def test_unreadable_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "missing.pdf"
            for contents in (None, b"not a pdf"):
                if contents:
                    path.write_bytes(contents)
                result = scan(path)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
