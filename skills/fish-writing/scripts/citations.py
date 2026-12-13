#!/usr/bin/env python3
"""Prepare and compare citation ledgers. This tool never calls a model or the network."""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import sys

LEDGERS = ("gemini", "gpt", "scan")
COLUMNS = ["key", "status", "work_id", "evidence", "notes"]
AUX = re.compile(r"\\(citation|bibcite|abx@aux@cite|abx@aux@nociteall|@input)(?![a-zA-Z@])")
BBL = re.compile(r"\\(bibitem|entry)(?![a-zA-Z@])")
ARG = re.compile(r"\s*\{([^{}\\]*)\}")
OPEN = re.compile(r"\s*\{")
LABEL = re.compile(r"\s*\[(?:(?!\\bibitem\b).)*?\](?=\s*\{)", re.S)


def extract(text, path, child):
    """Read conventional LaTeX build records, never expand TeX source."""
    text = re.sub(r"(?<!\\)%[^\n]*\n?", "", text)
    keys = set()
    pattern = AUX if path.suffix == ".aux" else BBL
    for command in pattern.finditer(text):
        name, pos = command.group(1), command.end()
        if name == "abx@aux@nociteall":
            keys.add("*")
            continue
        if name == "bibitem":
            label = LABEL.match(text, pos)
            if label:
                pos = label.end()
        arg = ARG.match(text, pos)
        if arg and name == "abx@aux@cite" and OPEN.match(text, arg.end()):
            # biblatex emits {refsection}{key} or, in older builds, {key}.
            arg = ARG.match(text, arg.end())
        if not arg:
            raise ValueError(f"{path}: unsupported {name} argument")
        if name == "@input":
            keys.update(child(arg.group(1)))
            continue
        value = arg.group(1)
        if "," in value and name != "citation":
            raise ValueError(f"{path}: expected one citation key in {name}")
        for raw in value.split(","):
            key = raw.strip()
            if not key or re.search(r"\s", key):
                raise ValueError(f"{path}: invalid citation key {raw!r}")
            keys.add(key)
    return keys


def inventory(args):
    hashes = {}

    def read(path):
        data = path.read_bytes()
        # Both sides must agree about aliases such as /tmp -> /private/tmp on macOS.
        name = os.path.relpath(path.resolve(), args.directory.resolve())
        hashes[name] = hashlib.sha256(data).hexdigest()
        return data

    requested, printed = set(), set()
    for aux in args.aux:
        root = aux.resolve().parent
        visited = set()

        def visit(name):
            path = (root / name).resolve()
            if path.suffix != ".aux" or not path.is_relative_to(root):
                raise ValueError(f"Unsupported auxiliary input: {name}")
            if path in visited:
                return set()
            visited.add(path)
            return extract(read(path).decode("utf-8-sig"), path, visit)

        requested.update(visit(aux.resolve().name))

    for path in args.bbl:
        if path.suffix != ".bbl":
            raise ValueError(f"Expected a .bbl file: {path}")
        entries = extract(read(path).decode("utf-8-sig"), path, None)
        if not entries or "*" in entries:
            raise ValueError(f"{path}: no usable bibliography, check the build and format")
        printed.update(entries)
    if "*" in requested and not printed:
        raise ValueError(r"\nocite{*} needs --bbl to enumerate entries")
    requested.discard("*")
    if printed and requested - printed:
        raise ValueError("Missing from .bbl: " + ", ".join(sorted(requested - printed)))
    if not (requested or printed):
        raise ValueError("No citation keys found. Supply a freshly built --aux and/or --bbl.")
    for path in args.bib + args.source:
        read(path)
    return {"keys": sorted(requested | printed), "sha256": hashes}


def prepare(args, manifest=None):
    if manifest is None:
        manifest = inventory(args)
    folder = args.directory
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    keys = manifest["keys"]
    (folder / "keys.txt").write_text("".join(k + "\n" for k in keys), encoding="utf-8")
    for name in LEDGERS:
        with (folder / f"{name}.tsv").open("x", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
            writer.writerow(COLUMNS)
            writer.writerows([key, "pending", "", "", ""] for key in keys)
    print(f"Prepared {len(keys)} keys in {folder}. All checks pending.")
    return 0


def ledger(path, keys, issues):
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, delimiter="\t", strict=True)
        if next(reader, None) != COLUMNS:
            raise ValueError(f"{path}: invalid TSV header, expected {COLUMNS}")
        for row in reader:
            if len(row) != len(COLUMNS):
                raise ValueError(f"{path}:{reader.line_num}: expected five TSV columns")
            key, status, work_id, evidence, notes = (field.strip() for field in row)
            if key in rows or key not in keys:
                issues.append(f"{path.name}: duplicate or unexpected key {key!r}")
            rows[key] = (work_id, notes)
            ok = status == "verified" or (path.stem == "scan" and status == "resolved")
            if not (ok and work_id and evidence and notes):
                issues.append(f"{path.name}: {key}: {status!r} or incomplete evidence")
    for key in sorted(keys - rows.keys()):
        issues.append(f"{path.name}: missing {key}")
    return rows


def _ranges(text, section):
    """Compare numeric intervals without expanding page spans into large lists."""
    number = r"[0-9]{1,8}(?:\.[0-9]{1,8})*" if section else r"[0-9]{1,8}"
    label, suffix = (r"(?:\bsec(?:tion)?s?\.?|§+)", "节") if section else (r"\b(?:pp?|pages?)\.?", "页")
    span = number + r"(?:\s*(?:[-–—]+|至|to)\s*" + number + r")?"
    pattern = label + r"\s*(" + span + r")|(?:第\s*)?(" + span + r")\s*" + suffix
    for match in re.finditer(pattern, text, re.I):
        points = [tuple(map(int, point.split("."))) for point in re.findall(number, match[1] or match[2])]
        # A broad reference to Section 2 is compatible with Section 2.1.
        yield points[0], points[-1] + (float("inf"),)


def conflicting_locations(first, second):
    """Flag disjoint numeric locators. Different pagination can be legitimate."""
    def locator(notes):
        parts = notes.split(" | ", 4)
        return parts[3] if len(parts) == 5 and parts[0] in ("gemini", "gpt") else notes

    for section in (True, False):
        a, b = [list(_ranges(locator(notes), section)) for notes in (first, second)]
        if a and b and not any(x <= v and u <= y for x, y in a for u, v in b):
            return True
    return False


def check(args):
    folder = args.directory
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    keys = set(manifest["keys"])
    if (not keys or not isinstance(manifest["sha256"], dict) or not manifest["sha256"]
            or not all(isinstance(key, str) for key in keys)
            or manifest["keys"] != sorted(keys)):
        raise ValueError("Invalid or empty audit manifest")
    issues = []
    for name, digest in manifest["sha256"].items():
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
            issues.append(f"Changed input: {name}. Rebuild and start a new audit.")
    if (folder / "keys.txt").read_text(encoding="utf-8").splitlines() != sorted(keys):
        issues.append("keys.txt differs from manifest")
    report = folder / "hallucinator.txt"
    if not report.is_file() or not report.read_bytes().strip():
        issues.append("Missing raw scan report: hallucinator.txt")
    ledgers = [ledger(folder / f"{name}.tsv", keys, issues) for name in LEDGERS]
    for key in sorted(keys):
        ids = {rows[key][0] for rows in ledgers if key in rows} - {""}
        if len(ids) > 1:
            issues.append(f"{key}: conflicting work_id: {sorted(ids)}")
        if all(key in rows for rows in ledgers[:2]) and conflicting_locations(
                ledgers[0][key][1], ledgers[1][key][1]):
            issues.append(f"{key}: conflicting source locations. Check the primary text.")
    for issue in issues:
        print(issue, file=sys.stderr)
    print(f"{len(keys)} keys, {len(issues)} ledger issues. Evidence requires human review.")
    return int(bool(issues))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    actions = cli.add_subparsers(required=True)
    start = actions.add_parser("prepare", help="Create new, blank evidence ledgers")
    start.add_argument("directory", type=Path)
    for flag, help_text in (("aux", "LaTeX citation records"), ("bbl", "bibliography records"),
                            ("bib", "hash this bibliography"), ("source", "hash this source")):
        start.add_argument("--" + flag, action="append", default=[], type=Path,
                           help=help_text + " (repeatable)")
    start.set_defaults(run=prepare)
    compare = actions.add_parser("check", help="Compare completed ledgers against their manifest")
    compare.add_argument("directory", type=Path)
    compare.set_defaults(run=check)
    args = cli.parse_args()
    try:
        return args.run(args)
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as error:
        cli.error(str(error))


if __name__ == "__main__":
    sys.exit(main())
