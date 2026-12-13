#!/usr/bin/env python3
"""Automate alternating manuscript reviews and blind citation audits via agy and codex."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from time import monotonic

from audit_inputs import AuditInputs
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
    hashes, parts = {}, []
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
        label = path.name if path.is_absolute() or ".." in path.parts else path.as_posix()
        if any(item["file"] == label for item in parts):
            raise ValueError(f"Ambiguous file label {label}. Use distinct relative paths.")
        parts.append({"kind": kind, "file": label, "text": text})
        print(f"Selected input: {path} ({len(data)} bytes)", flush=True)
    material = json.dumps({"focus": getattr(args, "focus", ""), "files": parts}, ensure_ascii=False)
    return material, hashes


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
    problems = [(name, key, item["notes"]) for name in citations.LEDGERS
                for key, item in rows[name].items() if item["status"] != "verified"]
    if problems:
        lines.extend(["", "## 待核原因", ""])
        for name, key, notes in problems:
            reason = notes.rsplit(" | ", 1)[-1] or "暂无核查记录"
            if len(reason) > 460:
                reason = reason[:170] + " … " + reason[-270:]
            lines.append(f"- `{key}` · {name} · `{reason.replace(chr(96), '')}`")
    lines += ["", "详见 [Gemini](gemini.tsv)、[GPT](gpt.tsv) 和 [扫描](scan.tsv) 的逐条证据。",
              "标识一致仍须核对原文与论断。未核实和冲突项均保留待查。"]
    with (folder / "REPORT.md").open("x", encoding="utf-8") as out:
        out.write("\n".join(lines) + "\n")


def scan_snapshot(folder, bibs, timeout):
    """Use only the original snapshot, even if a bibliography changes during review."""
    try:
        with tempfile.TemporaryDirectory() as tmp:
            copies = []
            for index, item in enumerate(bibs, 1):
                path = Path(tmp) / f"{index}-{Path(item['file']).name}"
                path.write_bytes(item["text"].encode("utf-8"))
                copies.append(path)
            scan.run(folder, copies, find_cli("hallucinator-cli"), timeout)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Scan incomplete: {exc}", file=sys.stderr)


def run(args):
    start = monotonic()
    if args.command == "doctor":
        return doctor()
    folder = args.directory
    if folder.exists() or folder.is_symlink():
        raise ValueError("Use a new output directory. Previous runs are never overwritten.")
    material, hashes = snapshot(args)
    audit = args.command == "audit"
    if audit:
        args.source = args.source + args.evidence
        inventory = citations.inventory(args)
        compiled = {(folder / p).resolve(): digest for p, digest in inventory["sha256"].items()}
        if any(compiled.get(p.resolve()) != value for p, value in hashes.items()):
            raise ValueError("Source changed while preparing the audit")
        hashes = compiled
        keys = inventory["keys"]
        plan = AuditInputs(material, keys, args.full_context)
        bibs = plan.bib.files if plan.full else plan.bib.select(keys)
        count = (len(keys) + args.batch_size - 1) // args.batch_size
        print(f"Citation keys: {len(keys)}. Batches per reviewer: {count}. Model requests: {count * 2}.")
        if plan.sources.fallback:
            print(f"Full manuscript fallback: {plan.sources.fallback}")
        if args.dry_run:
            sizes = [len(dual_citations.prompt_for(keys[i:i + args.batch_size], material, plan).encode())
                     for i in range(0, len(keys), args.batch_size)]
            print(f"Both reviewers: {2 * sum(sizes):,} UTF-8 prompt bytes. Largest request: {max(sizes):,}.")
        if not args.no_scan:
            detail = "full bibliography" if bibs is plan.bib.files else "cited entries and dependencies"
            print(f"Hallucinator database scope: {detail}.")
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
        # Neither CLI has access to the scanner's outputs or the other ledger.
        with ThreadPoolExecutor(max_workers=1) as worker:
            job = None if args.no_scan else worker.submit(scan_snapshot, folder, bibs, args.timeout)
            dual_citations.run(folder, material, pair, args.batch_size, plan)
            if job:
                job.result()
        audit_report(folder)
    else:
        review_cycles.run(folder, material, pair, args.rounds, args.until_clear)
    print(f"Elapsed: {monotonic() - start:.1f}s")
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
                         help="authorize this .tex file for both providers, repeat for each chapter")
        cli.add_argument("--bib", action="append", type=Path, default=[], required=cli is audit,
                         help="authorize this .bib for both providers and scan during audit (repeatable)")
        cli.add_argument("--gemini-model", help="Gemini slug, defaults to the first numbered Gemini in agy models")
        cli.add_argument("--gpt-model", help="GPT model supported by Codex")
        cli.add_argument("--timeout", type=int, default=600, help="seconds per provider call")
        cli.add_argument("--dry-run", action="store_true", help="inspect scope offline")
    review.add_argument("--rounds", type=int, choices=range(1, 6), default=2)
    review.add_argument("--until-clear", action="store_true",
                        help="stop early only if both reviewers explicitly agree in the same round")
    review.add_argument("--focus", default="", help="specific review instructions")
    review.add_argument("--guide", type=Path, default=Path("WRITING_GUIDE.md"))
    review.add_argument("--map", type=Path, default=Path("PAPER_MAP.md"))
    for flag in ("aux", "bbl"):
        audit.add_argument("--" + flag, action="append", type=Path, default=[],
                           help="local compilation output for key inventory (repeatable)")
    audit.add_argument("--evidence", type=Path, default=[], action="append",
                       help="send original supporting text (.txt/.md) to both providers (repeatable)")
    audit.add_argument("--batch-size", type=int, default=5)
    audit.add_argument("--full-context", action="store_true",
                       help="include every supplied source and bibliography in every batch")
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
