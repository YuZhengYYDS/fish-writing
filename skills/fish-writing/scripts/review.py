#!/usr/bin/env python3
r"""Show edits outside \green marks in .tex files under the current directory."""

import argparse
import difflib
import hashlib
import os
from pathlib import Path
import subprocess
import sys

from green import spans


def git(*args):
    proc = subprocess.run(["git", *args], capture_output=True)
    if proc.returncode:
        raise ValueError(proc.stderr.decode(errors="replace").strip())
    return proc.stdout


def outside(source):
    parts = []
    cursor = 0
    for start, end in spans(source):
        parts.append(source[cursor:start])
        cursor = end
    parts.append(source[cursor:])
    # A new green sentence on its own line should leave no phantom line.
    # The full Git diff remains authoritative for whitespace and paragraph breaks.
    return [line.rstrip() for line in "".join(parts).splitlines() if line.strip()]


def same_blob(data, oid):
    # Compare raw bytes even if Git filters or an assume-unchanged flag hide edits.
    digest = hashlib.new("sha1" if len(oid) == 40 else "sha256", usedforsecurity=False)
    digest.update(b"blob %d\0" % len(data))
    digest.update(data)
    return digest.hexdigest() == oid


def review(base):
    # Restrict discovery to this subtree, even in a larger repository.
    revision = git("rev-parse", "--verify", "--end-of-options", base + "^{commit}").strip().decode()
    tracked = git("ls-tree", "-rz", revision, "--", ".")
    current = git("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", ".")
    before = {}
    for record in tracked.split(b"\0"):
        if record:
            header, name = record.split(b"\t", 1)
            before[name] = header.split()[-1].decode("ascii")
    paths = before.keys() | set(current.split(b"\0"))
    names = sorted(name for name in paths if name.lower().endswith(b".tex"))
    if not names:
        raise ValueError("no .tex sources found in this Git directory")
    flagged = 0
    for raw in names:
        path = Path(os.fsdecode(raw))
        if path.is_symlink() or any(p.is_symlink() for p in path.parents):
            raise ValueError(f"{path}: review symlink manually")
        exists = path.exists()
        if raw not in before and not exists:
            continue
        new = path.read_bytes() if exists else b""
        if raw in before and exists and same_blob(new, before[raw]):
            continue
        old = git("cat-file", "blob", before[raw]) if raw in before else b""
        try:
            left, right = outside(old.decode("utf-8-sig")), outside(new.decode("utf-8-sig"))
        except ValueError as error:
            raise ValueError(f"{path}: {error}") from error
        if left != right or raw not in before or not exists:
            flagged += 1
            change = "new" if raw not in before else "deleted" if not exists else "changed"
            print(f"[{change}] {path}")
            for line in difflib.unified_diff(left, right, f"{base}/{path}", str(path), n=1, lineterm=""):
                print(line)
    print(f"{flagged} file(s) need review. Green spans omitted. Check the full Git diff as well.")
    return int(bool(flagged))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="HEAD", help="approved Git commit or ref (default HEAD)")
    args = parser.parse_args()
    try:
        return review(args.base)
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    sys.exit(main())
