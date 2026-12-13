#!/usr/bin/env python3
"""Install fish-writing for Codex or Antigravity. Updates keep the old copy."""

import argparse
from pathlib import Path
import shutil
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    location = parser.add_mutually_exclusive_group()
    location.add_argument("--skills-dir", type=Path, default=Path.home() / ".agents/skills",
                          help="skills directory, defaults to ~/.agents/skills")
    location.add_argument("--antigravity", action="store_true",
                          help="install for Antigravity App and CLI in ~/.gemini/config/skills")
    parser.add_argument("--update", action="store_true",
                        help="move the previous fish-writing to a backup before updating")
    args = parser.parse_args()
    source = Path(__file__).resolve().parent / "skills/fish-writing"
    directory = Path.home() / ".gemini/config/skills" if args.antigravity else args.skills_dir
    target = directory.expanduser().resolve() / source.name
    if target == source or source in target.parents or target in source.parents or target.is_symlink():
        parser.error("select a directory outside the source tree")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            stage = Path(tmp) / source.name
            shutil.copytree(source, stage, ignore=shutil.ignore_patterns(".*", "__pycache__", "*.pyc"))
            backup = None
            if target.exists():
                if not args.update:
                    raise FileExistsError()
                if "name: fish-writing" not in (target / "SKILL.md").read_text(encoding="utf-8").splitlines():
                    parser.error(f"Unrecognized skill at {target}")
                backups = target.parent.parent / "fish-writing-backups"
                backups.mkdir(mode=0o700, exist_ok=True)
                backup = Path(tempfile.mkdtemp(dir=backups)) / "previous"
                target.rename(backup)
                print(f"Backup: {backup}")
            try:
                stage.rename(target)
            except OSError:
                if backup and not target.exists():
                    backup.rename(target)
                raise
    except FileExistsError:
        parser.error(f"{target} already exists. Existing files kept.")
    except OSError as error:
        parser.error(str(error))
    print(f"Installed fish-writing at {target}")


if __name__ == "__main__":
    main()
