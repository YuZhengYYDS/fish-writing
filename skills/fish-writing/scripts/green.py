#!/usr/bin/env python3
r"""List, check or selectively unwrap exact \green{...} marks in UTF-8 LaTeX."""

import argparse
import difflib
import hashlib
import os
import re
import stat
import sys
import tempfile
from pathlib import Path

# Mask literal text without shifting source offsets. This is a conservative
# scanner for ordinary LaTeX, not a TeX interpreter.
TOKEN = re.compile(r"\\(?:[A-Za-z@]+|.)|%[^\r\n]*", re.DOTALL)
LITERAL = re.compile(
    r"\s*\{(verbatim\*?|Verbatim\*?|lstlisting|minted|comment|filecontents\*?)\}"
)
DEFINITION = re.compile(
    r"\\(?:(?:newcommand|renewcommand|providecommand|DeclareRobustCommand|"
    r"(?P<xparse>(?:New|Renew|Provide|Declare)DocumentCommand))\*?\s*"
    r"(?P<name>\{\s*\\[A-Za-z@]+\s*\}|\\[A-Za-z@]+)"
    r"|(?P<env>newenvironment|renewenvironment)\*?\s*\{[^{}]*\}"
    r"|(?:gdef|xdef|edef|def)\s*(?P<primitive>\\[A-Za-z@]+)[^{]*)"
    r"\s*(?:\[[^\]]*\]\s*)*\{"
)
GREEN = re.compile(r"\\green(?![A-Za-z@])")
NEXT_GROUP = re.compile(r"\s*\{")


def mask_literals(source):
    parts = []
    offset = 0
    while (token := TOKEN.search(source, offset)):
        start, end = token.span()
        cmd = token.group()
        if cmd == r"\begin" and (env := LITERAL.match(source, end)):
            closing = r"\end{" + env[1] + "}"
            stop = source.find(closing, env.end())
            if stop < 0:
                raise ValueError(f"missing {closing}")
            end = stop + len(closing)
        elif cmd == r"\verb":
            if source.startswith("*", end):
                end += 1
            stop = source.find(source[end:end + 1], end + 1)
            if stop < 0 or re.search(r"[\r\n]", source[end:stop + 1]):
                raise ValueError(r"unterminated \verb")
            end = stop + 1
        elif cmd in (r"\catcode", r"\lstinline", r"\mintinline", r"\Verb"):
            raise ValueError(f"review {cmd} manually, unsupported syntax")
        elif cmd.startswith("\\") and cmd not in (r"\\", r"\{", r"\}", r"\%"):
            parts.append(source[offset:end])
            offset = end
            continue
        parts.extend((source[offset:start], " " * (end - start)))
        offset = end
    return "".join(parts) + source[offset:]


def spans(source):
    """Yield sorted half-open character ranges including each green wrapper."""
    text = mask_literals(source)
    stack, groups = [], {}
    for token in re.finditer(r"[{}]", text):
        if token.group() == "{":
            stack.append(token.start())
        elif stack:
            groups[stack.pop()] = token.start() + 1
        else:
            raise ValueError("unmatched closing brace")
    if stack:
        raise ValueError("unclosed group")

    # A literal or unexpanded control sequence can look like a review mark.
    if re.search(r"\\(?:string|noexpand|protect)\s*\\green(?![A-Za-z@])", text):
        raise ValueError(r"review prefixed \green manually")
    for literal in re.finditer(r"\\(?:detokenize|url|path)\s*\{", text):
        if GREEN.search(text, literal.end(), groups[literal.end() - 1]):
            raise ValueError(r"review literal \green manually")

    # Skip declarations of the marker itself. Do not rewrite reusable macro
    # bodies (including xparse argument specifications and definitions).
    targets = set()
    for definition in DEFINITION.finditer(text):
        end = groups[definition.end() - 1]
        if definition["xparse"] or definition["env"]:
            body = NEXT_GROUP.match(text, end)
            if body is None:
                raise ValueError("missing definition body")
            end = groups[body.end() - 1]
        name_end = max(definition.end("name"), definition.end("primitive"), definition.start())
        if target := GREEN.search(text, definition.start(), name_end):
            targets.add(target.start())
        if GREEN.search(text, name_end, end):
            raise ValueError(r"review \green inside a macro definition manually")

    previous_end = 0
    for match in GREEN.finditer(text):
        start, brace = match.span()
        if start in targets:
            continue
        if start < previous_end:
            raise ValueError(r"nested \green marks require manual review")
        if brace not in groups:
            raise ValueError(r"expected exact \green{...} syntax")
        previous_end = groups[brace]
        yield start, previous_end


def read_marks(path):
    if path.suffix.lower() != ".tex" or not path.is_file():
        raise ValueError("expected a .tex file")
    source = path.read_bytes().decode("utf-8")
    version = hashlib.sha256(os.fsencode(path.resolve()) + b"\0" + source.encode())
    prefix = version.hexdigest()[:16]
    marks = {f"{prefix}-{i}": span for i, span in enumerate(spans(source), 1)}
    return source, marks


def replace(path, source, edited):
    if path.is_symlink():
        raise ValueError("use the original file, not a symlink")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        tmp = Path(temp.name)
    try:
        tmp.write_bytes(edited.encode())
        tmp.chmod(stat.S_IMODE(path.stat().st_mode))
        if path.read_bytes() != source.encode():
            raise ValueError("file changed during review, list marks again")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def accept(path, source, marks, ids, apply):
    if set(ids) - marks.keys():
        raise ValueError("unknown or stale ID, list marks again")
    edited = source
    for start, end in sorted({marks[key] for key in ids}, reverse=True):
        inner = edited[start + len(r"\green{"):end - 1]
        # Stripping braces must not turn e.g. \green{\LaTeX}paper into \LaTeXpaper.
        before, after = edited[:start], edited[end:]
        for left, right in ((before, inner + after), (before + inner, after)):
            if re.match(r"[A-Za-z@]", right) and re.search(r"\\[A-Za-z@]+\Z", left):
                raise ValueError("unwrapping would join a control word, review manually")
        edited = before + inner + after
    for line in difflib.unified_diff(source.splitlines(), edited.splitlines(),
                                     str(path), str(path), lineterm=""):
        print(line)
    if apply:
        replace(path, source, edited)
    else:
        print("Dry run. Use --apply only after approval.", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("list", "check"):
        commands.add_parser(name).add_argument("files", type=Path, nargs="+")
    approve = commands.add_parser("accept")
    approve.add_argument("file", type=Path)
    approve.add_argument("--id", action="append", required=True)
    approve.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    pending = False
    for path in ([args.file] if args.command == "accept" else args.files):
        try:
            source, marks = read_marks(path)
            if args.command == "accept":
                accept(path, source, marks, args.id, args.apply)
            else:
                for key, (start, end) in marks.items():
                    line = source.count("\n", 0, start) + 1
                    print(f"{key}  {path}:{line}  {source[start:end]!r}")
                    pending = True
        except (OSError, ValueError) as exc:
            print(f"{path}: {exc}", file=sys.stderr)
            return 2
    return int(args.command == "check" and pending)


if __name__ == "__main__":
    sys.exit(main())
