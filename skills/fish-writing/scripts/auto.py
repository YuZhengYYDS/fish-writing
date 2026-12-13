#!/usr/bin/env python3
"""Automate alternating manuscript reviews and blind citation audits via agy and codex."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys
import tempfile

import citations
import dual_citations
from providers import Pair, execute, find_cli
import review_cycles
import scan


def doctor():
    failed = False
    with tempfile.TemporaryDirectory() as tmp:
        for name, login in (("agy", ["login", "--status"]), ("codex", ["login", "status"]),
                            ("hallucinator-cli", [])):
            try:
                binary = find_cli(name)
                version = execute([binary, "--version"], tmp, 30).strip()
                if login:
                    execute([binary, *login], tmp, 30)
                print(f"{name}: {version}" + (" · signed in" if login else ""))
            except RuntimeError as exc:
                print(f"{name}: {exc}", file=sys.stderr)
                failed = True
    return int(failed)


def snapshot(args):
    """Send text from selected paths only, never the working tree or shell history."""
    files = [("source", path) for path in args.source]
    files += [("bibliography", path) for path in args.bib]
    if args.command == "review":
        files += [("guide", args.guide), ("map", args.map)]
    else:
        files += [("evidence", path) for path in args.evidence]
    hashes, parts, bibs = {}, [], []
    for kind, path in files:
        allowed = {"source": (".tex",), "bibliography": (".bib",),
                   "guide": (".md",), "map": (".md",), "evidence": (".md", ".txt")}
        if path.suffix.lower() not in allowed[kind] or path.is_symlink() or not path.is_file():
            raise ValueError(f"Expected a regular {kind} text file: {path}")
        if path in hashes:
            raise ValueError(f"Duplicate input: {path}")
        data = path.read_bytes()
        text = data.decode("utf-8-sig")
        if not text.strip():
            raise ValueError(f"Empty input: {path}")
        hashes[path] = hashlib.sha256(data).hexdigest()
        if kind == "bibliography":
            bibs.append((path.name, data))
        label = path.name if path.is_absolute() or ".." in path.parts else path.as_posix()
        parts.append({"kind": kind, "file": label, "text": text})
        print(f"Input for both models: {path} ({len(data)} bytes)", flush=True)
    material = json.dumps({"focus": getattr(args, "focus", ""), "files": parts}, ensure_ascii=False)
    return material, hashes, bibs


def audit_report(folder):
    rows, lines = {}, ["# 引用核查结果", "", "| 键 | Gemini | GPT | Hallucinator | 交叉检查 |",
                       "| --- | --- | --- | --- | --- |"]
    for name in citations.LEDGERS:
        with (folder / f"{name}.tsv").open(encoding="utf-8", newline="") as stream:
            rows[name] = {r["key"]: r for r in csv.DictReader(stream, delimiter="\t")}
    for key in (folder / "keys.txt").read_text(encoding="utf-8").splitlines():
        results = [rows[name][key] for name in citations.LEDGERS]
        ids = {row["work_id"] for row in results if row["work_id"]}
        if len(ids) > 1:
            label = "作品标识冲突"
        elif citations.conflicting_locations(results[0]["notes"], results[1]["notes"]):
            label = "原文位置冲突，须复核"
        elif any(row["status"] != "verified" or not row["work_id"] for row in results):
            label = "待核"
        else:
            label = "标识一致"
        lines.append("| " + " | ".join([key.replace("|", r"\|"), *(r["status"] for r in results), label]) + " |")
    lines += ["", "详见 [Gemini](gemini.tsv)、[GPT](gpt.tsv) 和 [扫描](scan.tsv) 的逐条证据。",
              "标识一致仍须核对原文与论断。未核实和冲突项均保留待查。"]
    with (folder / "REPORT.md").open("x", encoding="utf-8") as out:
        out.write("\n".join(lines) + "\n")


def run(args):
    if args.command == "doctor":
        return doctor()
    folder = args.directory
    if folder.exists() or folder.is_symlink():
        raise ValueError("Use a new output directory. Previous runs are never overwritten.")
    material, hashes, bibs = snapshot(args)
    audit = args.command == "audit"
    if audit:
        args.source = args.source + args.evidence
        inventory = citations.inventory(args)
        compiled = {(folder / p).resolve(): digest for p, digest in inventory["sha256"].items()}
        if any(compiled.get(p.resolve()) != value for p, value in hashes.items()):
            raise ValueError("Source changed while preparing the audit")
        hashes = compiled
        print(f"{len(inventory['keys'])} citation keys. Each batch includes the selected material.")
        if not args.no_scan:
            print("Hallucinator will query databases for all entries in the supplied .bib files.")
    if args.dry_run:
        print("Dry run. No output directory, CLI or network calls.")
        return 0
    pair = Pair(args)
    if audit:
        citations.prepare(args, inventory)
    else:
        folder.mkdir(mode=0o700, parents=True)
    folder.chmod(0o700)
    (folder / ".gitignore").write_text("*\n", encoding="utf-8")
    metadata = {"gemini": pair.gemini, "gpt": pair.gpt or "codex-default",
                "inputs": {str(p): digest for p, digest in hashes.items()}}
    (folder / "run.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    if audit:
        dual_citations.run(folder, material, pair, args.batch_size)
        if not args.no_scan:
            try:
                # Scan exactly the bytes shown to the reviewers, even if the
                # bibliography was edited or replaced while requests ran.
                with tempfile.TemporaryDirectory() as tmp:
                    copies = []
                    for index, (name, data) in enumerate(bibs, 1):
                        path = Path(tmp) / f"{index}-{name}"
                        path.write_bytes(data)
                        copies.append(path)
                    scan.run(folder, copies, find_cli("hallucinator-cli"), args.timeout)
            except (RuntimeError, ValueError) as exc:
                print(f"Scan incomplete: {exc}", file=sys.stderr)
        audit_report(folder)
    else:
        review_cycles.run(folder, material, pair, args.rounds)
    print(f"Report: {folder / 'REPORT.md'}")
    try:
        stale = any(p.is_symlink() or hashlib.sha256(p.read_bytes()).hexdigest() != digest
                    for p, digest in hashes.items())
    except OSError:
        stale = True
    if stale:
        with (folder / "REPORT.md").open("a", encoding="utf-8") as report:
            report.write("\n\n**报告已过期。运行期间输入文件有变，请按新版本重跑。**\n")
        raise ValueError("Manuscript inputs changed during the run. Treat this report as stale.")
    status = citations.check(args) if audit else 0
    return 2 if pair.errors else status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="Check CLI availability and sign-in, without sending a paper")
    review = commands.add_parser("review", help="Gemini critique then GPT revision, repeated")
    audit = commands.add_parser("audit", help="Independent Gemini/GPT verification and Hallucinator")
    for cli in (review, audit):
        cli.add_argument("directory", type=Path, help="new private output directory")
        cli.add_argument("--source", type=Path, action="append", required=True,
                         help="send this .tex file to both providers, repeat for each chapter")
        cli.add_argument("--bib", action="append", type=Path, default=[], required=cli is audit,
                         help="send this entire .bib to both providers and scan during audit (repeatable)")
        cli.add_argument("--gemini-model", help="Gemini slug, defaults to the first numbered Gemini in agy models")
        cli.add_argument("--gpt-model", help="GPT model supported by Codex")
        cli.add_argument("--timeout", type=int, default=600, help="seconds per provider call")
        cli.add_argument("--dry-run", action="store_true", help="inspect scope offline")
    review.add_argument("--rounds", type=int, choices=range(1, 6), default=2)
    review.add_argument("--focus", default="", help="specific review instructions")
    review.add_argument("--guide", type=Path, default=Path("WRITING_GUIDE.md"))
    review.add_argument("--map", type=Path, default=Path("PAPER_MAP.md"))
    for flag in ("aux", "bbl"):
        audit.add_argument("--" + flag, action="append", type=Path, default=[],
                           help="local compilation output for key inventory (repeatable)")
    audit.add_argument("--evidence", type=Path, default=[], action="append",
                       help="send original supporting text (.txt/.md) to both providers (repeatable)")
    audit.add_argument("--batch-size", type=int, default=5)
    audit.add_argument("--no-scan", action="store_true", help="skip scanner, leave scan ledger pending")
    args = parser.parse_args()
    if getattr(args, "timeout", 1) < 1 or getattr(args, "batch_size", 1) < 1:
        parser.error("Timeout and batch size must be positive")
    try:
        return run(args)
    except (OSError, RuntimeError, ValueError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
