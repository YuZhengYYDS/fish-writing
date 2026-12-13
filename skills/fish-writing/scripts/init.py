#!/usr/bin/env python3
"""Create missing Fish Writing starter files. Existing manuscript files stay untouched."""

import argparse
from pathlib import Path


ASSETS = Path(__file__).resolve().parents[1] / "assets"
STARTERS = ("WRITING_GUIDE.md", "PAPER_MAP.md", "fish-review.tex")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path, help="paper root, created if needed")
    cli.add_argument("--demo", action="store_true", help="start a worked example in an empty folder")
    args = cli.parse_args()
    root = args.directory
    try:
        root.mkdir(parents=True, exist_ok=True)
        if args.demo and any(root.iterdir()):
            cli.error("the demo needs an empty directory")
        files = {name: ASSETS / name for name in STARTERS}
        if args.demo:
            for name in ("WRITING_GUIDE.md", "PAPER_MAP.md", "main.tex", "refs.bib"):
                files[name] = ASSETS / "demo" / name
        for name, src in files.items():
            dst = root / name
            data = src.read_bytes()
            try:
                with dst.open("xb") as output:
                    output.write(data)
            except FileExistsError:
                print(f"Kept existing {dst}")
            else:
                print(f"Created {dst}")
    except OSError as exc:
        cli.error(str(exc))
    if not args.demo:
        print(r"Fill in the guide and map. Check for macro conflicts before adding \input{fish-review} to the preamble.")


if __name__ == "__main__":
    main()
