"""Run Hallucinator on explicitly selected BibTeX files and reconcile by DOI."""

from collections import Counter, defaultdict
import csv
import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from citations import COLUMNS


def doi(value):
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value.strip().lower())
    return value if re.fullmatch(r"10\.\d{4,9}/[-._;()/:a-z0-9]+", value) else None


def entries(text):
    """Read literal, top-level DOI fields only. Never expand macros or guess from titles."""
    start = re.compile(r"@(\w+)\s*([{(])|%[^\n]*")
    token = re.compile(r'\\.|[{},"]|\)')
    pos, pairs = 0, []
    while match := start.search(text, pos):
        pos = match.end()
        if not match[1]:
            continue
        stop = "}" if match[2] == "{" else ")"
        depth, quoted, fields = 0, False, []
        for part in token.finditer(text, pos):
            char = part[0]
            if depth == 0 and char == '"':
                quoted = not quoted
            elif depth == 0 and not quoted and char in (",", stop):
                fields.append(text[pos:part.start()].strip())
                pos = part.end()
                if char == stop:
                    break
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
        else:
            return []  # Ambiguous entry boundaries make this input unsafe to map.
        if match[1].lower() in {"comment", "preamble", "string"}:
            continue
        values = [f for f in fields[1:] if re.match(r"doi\s*=", f, re.I)]
        literal = None
        if len(values) == 1:
            literal = re.fullmatch(r'doi\s*=\s*(?:\{([^{}]*)\}|"([^"]*)")', values[0], re.I)
        pairs.append((fields[0], doi(literal[1] or literal[2] or "") if literal else None))
    return pairs


def _run(folder, bibs, executable, timeout):
    keys = (folder / "keys.txt").read_text(encoding="utf-8").splitlines()
    ledger = folder / "scan.tsv"
    original = ledger.read_bytes()
    expected = [COLUMNS] + [[key, "pending", "", "", ""] for key in keys]
    if (not keys or len(set(keys)) != len(keys) or ledger.is_symlink()
            or list(csv.reader(original.decode("utf-8").splitlines(), delimiter="\t")) != expected):
        raise ValueError("Expected a fresh, blank scan.tsv")
    if not bibs or any(p.suffix.lower() != ".bib" or not p.is_file() for p in bibs):
        raise ValueError("Supply one or more authorized .bib files")
    if os.path.dirname(executable):
        executable = str(Path(executable).resolve())
    outputs = [folder / f"hallucinator-{i + 1}.json" for i in range(len(bibs))]
    if any(p.exists() or p.is_symlink() for p in outputs):
        raise ValueError("A Hallucinator JSON file already exists")

    by_key, replies, counts = defaultdict(list), defaultdict(list), Counter()
    stamp = datetime.date.today().isoformat()
    with (folder / "hallucinator.txt").open("xb") as log:
        for bib, target in zip(bibs, outputs):
            data = bib.read_bytes()
            for key, value in entries(data.decode("utf-8-sig")):
                by_key[key].append((target, value))
                counts[value] += 1
            # Feed exactly the parsed bytes and avoid project-local scanner settings.
            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                (base / "refs.bib").write_bytes(data)
                proc = subprocess.run([executable, "check", "--no-color", "--no-searxng",
                                       "-o", "raw.txt", "--json", "results.json", "refs.bib"],
                                      cwd=base, timeout=timeout, stdin=subprocess.DEVNULL,
                                      capture_output=True)
                if proc.returncode and not (base / "raw.txt").is_file():
                    raise ValueError(f"Hallucinator exited with code {proc.returncode} for {bib.name}")
                report = (base / "raw.txt").read_bytes()
                log.write(f"\n{stamp} | {bib.name} | {target.name}\n".encode() + report + b"\n")
                raw = (base / "results.json").read_bytes()
                with target.open("xb") as stream:
                    stream.write(raw)
            result = json.loads(raw)
            if (proc.returncode or not report.strip() or not isinstance(result, list)
                    or len(result) != 1 or not isinstance(result[0].get("references"), list)):
                raise ValueError(f"Hallucinator scan failed or unsupported JSON for {bib.name}")
            for idx, row in enumerate(result[0]["references"]):
                value = doi((row.get("doi_info") or {}).get("doi") or "")
                if value:
                    replies[value].append((target, idx, row))

    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        draft = Path(tmp) / "scan.tsv"
        with draft.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
            writer.writerow(COLUMNS)
            for key in keys:
                items = by_key[key]
                target, value = items[0] if len(items) == 1 else (None, None)
                if (not value or counts[value] != 1 or len(replies[value]) != 1
                        or replies[value][0][0] != target):
                    writer.writerow([key, "pending", "", "", "No unique DOI match. Review manually."])
                    continue
                _, idx, row = replies[value][0]
                status = row.get("status")
                verified = (status == row.get("effective_status") == "verified"
                            and row["doi_info"].get("valid") is True and not row.get("inconclusive")
                            and not row.get("fp_reason") and not row.get("retraction_info"))
                verdict = "verified" if verified else ("mismatch" if status == "mismatch" else "pending")
                writer.writerow([key, verdict, "doi:" + value, f"{target.name}#/0/references/{idx}",
                                 f"Hallucinator {stamp}, raw={status}, effective={row.get('effective_status')}"])
        if ledger.read_bytes() != original:
            raise ValueError("scan.tsv changed while scanning")
        draft.replace(ledger)


def run(folder: Path, bibs: list[Path], executable: str, timeout: int) -> None:
    """Fill the prepared scan ledger. Leave uncertain rows pending for review."""
    try:
        _run(folder, bibs, executable, timeout)
    except (OSError, subprocess.SubprocessError, csv.Error, TypeError, AttributeError) as error:
        raise ValueError(f"Hallucinator failed: {error}") from error
