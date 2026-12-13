#!/usr/bin/env python3
"""Flag possible one- or two-word endings in English prose for visual review."""

import argparse
import re
import unicodedata


REFERENCES = re.compile(r"(?:\d+\.?\s+)?(?:references|bibliography|works cited)", re.I)
CAPTION = re.compile(r"(?:(?:fig(?:ure)?|table|algorithm)\.?\s+[A-Z]?\d+\s*[:.]|\[\d+\]\s)", re.I)


def candidates(pdf, pymupdf):
    in_references = False
    for page in pdf:
        flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
        for block in page.get_text("dict", flags=flags)["blocks"]:
            previous = None
            for line in block.get("lines", []):
                spans = line["spans"]
                text = "".join(s["text"] for s in spans).strip()
                text = unicodedata.normalize("NFKC", text)
                if not text or line["dir"] != (1, 0):
                    previous = None
                    continue
                if REFERENCES.fullmatch(text):
                    in_references = True
                elif re.match(r"^(?:appendix|appendices|supplementary material)\b", text, re.I):
                    in_references = False
                if in_references:
                    continue
                if CAPTION.match(text):
                    break

                # Text blocks may include several paragraphs. Compare adjacent
                # lines in the same column, even inside a block.
                x, y, right, _ = line["bbox"]
                size = max(spans, key=lambda s: len(s["text"]))["size"]
                if previous and 1 <= len(text.split()) <= 2 and re.search(r"[A-Za-z]{2}", text):
                    old, px, py, width, font = previous
                    if (re.search(r"""[.!?]['"’”)\]]*$""", text)
                            and len(old.split()) >= 5 and right - x < 0.6 * width
                            and abs(x - px) <= 2 * font and 0.6 * font < y - py < 2 * font
                            and abs(size - font) < 0.1 * font
                            and not all(s["flags"] & pymupdf.TEXT_FONT_BOLD for s in spans)):
                        yield f"p.{page.number + 1} x={x:.1f} y={y:.1f} pt | {old[-72:]} -> {text}"
                previous = (text, x, y, right - x, size)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Read only. Coordinates are in points from the top left of the unrotated page. "
               "Looks for short lines with final punctuation after a longer line in the same "
               "text block. Some captions, headings and references are skipped. Scans, equations, "
               "non-English text, complex columns and page breaks need manual inspection.",
    )
    parser.add_argument("pdf", help="compiled manuscript PDF")
    args = parser.parse_args()
    try:
        import pymupdf
    except ImportError:
        parser.error("install PyMuPDF with python3 -m pip install 'PyMuPDF>=1.24.3'")

    try:
        with pymupdf.open(args.pdf) as pdf:
            if not pdf.is_pdf or pdf.needs_pass:
                parser.error("expected a readable, unlocked PDF")
            count = 0
            for count, finding in enumerate(candidates(pdf, pymupdf), 1):
                print(finding)
            print(f"{count} candidate(s) in {len(pdf)} page(s). Verify visually.")
    except (OSError, RuntimeError, ValueError, pymupdf.FileDataError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
