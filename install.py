#!/usr/bin/env python3
"""Install one local copy of fish-writing, without overwriting an existing skill."""

import argparse
from pathlib import Path
import shutil


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skills-dir", type=Path, default=Path.home() / ".agents/skills",
                        help="skills directory, defaults to ~/.agents/skills")
    args = parser.parse_args()
    source = Path(__file__).resolve().parent / "skills/fish-writing"
    target = args.skills_dir.expanduser().resolve() / source.name
    if source in target.parents:
        parser.error("select a directory outside the source tree")
    try:
        shutil.copytree(source, target, ignore=shutil.ignore_patterns(".*", "__pycache__", "*.pyc"))
    except FileExistsError:
        parser.error(f"{target} already exists. Existing files kept.")
    except OSError as error:
        parser.error(str(error))
    print(f"Installed fish-writing at {target}")


if __name__ == "__main__":
    main()
