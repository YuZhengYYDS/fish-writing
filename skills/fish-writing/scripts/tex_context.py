"""Conservative, line-preserving context for independent citation batches."""

from bisect import bisect_right
from collections import defaultdict
import re

from green import DEFINITION, mask_literals


HEADINGS = ("part", "chapter", "section", "subsection", "subsubsection", "paragraph", "subparagraph")
CITE = re.compile(r"(?:cite(?:t|p|alt|alp|num|author|year(?:par)?|title|date|url|[tp]alias)?"
                  r"|(?:auto|paren|text|smart|foot|footfull|super|full|online)cite|footcitetext)s?")
COMMAND = re.compile(r"\\([a-zA-Z@]+)\*?\s*")
SPACE = re.compile(r"\s*")
LITERAL = re.compile(r"\{([^{}\\]*)\}")


def group(text, pos):
    """Consume a braced argument or an optional note with nested braces."""
    opening = text[pos:pos + 1]
    if opening not in ("{", "[", "("):
        raise ValueError("expected a literal citation or heading argument")
    closing = {"{": "}", "[": "]", "(": ")"}[opening]
    depth = 0
    for i in range(pos + 1, len(text)):
        if depth == 0 and text[i] == closing:
            return text[pos + 1:i], i + 1
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
    raise ValueError("unclosed citation or heading argument")


def argument(text, pos):
    while text[pos:pos + 1] in ("[", "("):
        _, pos = group(text, pos)
        pos = SPACE.match(text, pos).end()
    return group(text, pos)


def index_file(source, locations, unknown, uncertain):
    text = mask_literals(source["text"])
    lines = source["text"].splitlines(keepends=True)
    offsets, offset = [], 0
    for raw in lines:
        offsets.append(offset)
        offset += len(raw)

    def line(pos):
        return bisect_right(offsets, pos) - 1

    # Definitions are not citation sites. An alias can expand in many paragraphs.
    reason, skip_until = "", 0
    active, sections, hits = {}, [0], []
    for match in COMMAND.finditer(text):
        if match.start() < skip_until:
            continue
        cmd, start, pos = match[1].lower(), line(match.start()), match.end()
        try:
            if definition := DEFINITION.match(text, match.start()):
                _, skip_until = group(text, definition.end() - 1)
                if definition["xparse"] or definition["env"]:
                    _, skip_until = group(text, SPACE.match(text, skip_until).end())
                body = text[definition.end():skip_until]
                for nested in COMMAND.finditer(body):
                    name = nested[1].lower()
                    if "cite" not in name or name == "nocite":
                        continue
                    reason = "citation macro definition"
                    # A literal alias may repeat this one key anywhere. A parameter
                    # or a custom citing command can expand to any key in the paper.
                    literal = LITERAL.match(body, nested.end())
                    if not literal or not CITE.fullmatch(name) or name.endswith("s") or "#" in literal[1]:
                        uncertain.update(locations)
                    else:
                        uncertain.update(key.strip() for key in literal[1].split(","))
            elif cmd in HEADINGS:
                _, end = argument(text, pos)
                level = HEADINGS.index(cmd)
                active = {k: v for k, v in active.items() if k < level}
                active[level] = (start, line(end - 1) + 1)
                sections.append(start)
            elif CITE.fullmatch(cmd):
                while True:
                    value, pos = argument(text, pos)
                    for token in value.split(","):
                        key = token.strip()
                        if not key or re.search(r"[{}\\#\s*]", key):
                            reason = "dynamic citation key"
                            uncertain.update(locations)
                        elif key not in locations:
                            unknown.add(key)
                            reason = "citation absent from compiled inventory"
                        else:
                            locations[key].append(f"{source['file']}:{start + 1}")
                            hits.append((key, start, line(pos - 1), list(active.values())))
                    pos = SPACE.match(text, pos).end()
                    if not cmd.endswith("s") or text[pos:pos + 1] not in ("[", "{"):
                        break
            elif ("cite" in cmd and cmd not in ("citestyle", "setcitestyle")
                  or cmd in ("csname", "let")):
                reason = f"unsupported command {match[1]}"
                if "cite" in cmd and cmd != "nocite":
                    uncertain.update(locations)
            elif cmd not in ("label", "ref", "eqref", "pageref"):
                # Unknown wrappers such as \paperref{X} might cite an already seen key.
                literal = LITERAL.match(text, pos)
                if literal and any(x.strip() in locations for x in literal[1].split(",")):
                    reason = "possible citation wrapper"
                    uncertain.update(x.strip() for x in literal[1].split(","))
        except ValueError as error:
            # Keep looking for literal keys absent from the compiled inventory.
            reason = str(error)
            if cmd not in HEADINGS:
                uncertain.update(locations)
    if reason:
        raise ValueError(reason)

    # Include the adjacent paragraphs, stopping at section boundaries.
    cuts = sorted(set(sections + [i for i in range(1, len(lines))
                                  if lines[i].strip() and not lines[i - 1].strip()]))
    sections.append(len(lines))
    cuts.append(len(lines))
    spans = defaultdict(list)
    for key, start, end, headings in hits:
        left = cuts[max(0, bisect_right(cuts, start) - 2)]
        right = cuts[min(len(cuts) - 1, bisect_right(cuts, end) + 1)]
        left = max(left, sections[bisect_right(sections, start) - 1])
        right = min(right, sections[bisect_right(sections, end)])
        spans[key].extend(headings + [(left, right)])
    return lines, spans


class TexContext:
    """Index literal cite calls once. On ambiguity, keep all supplied source files."""

    def __init__(self, files, keys):
        self.files = [f for f in files if f["kind"] == "source"]
        self.locations = {key: [] for key in keys}
        self.unknown = set()
        self.uncertain = set()
        self.fallback = ""
        self.index = []
        for source in self.files:
            try:
                self.index.append(index_file(source, self.locations, self.unknown, self.uncertain))
            except ValueError as error:
                self.fallback = self.fallback or f"{source['file']}: {error}"
        missing = [key for key, places in self.locations.items() if not places]
        if missing and not self.fallback:
            self.fallback = "No direct citation found for " + ", ".join(missing)

    def select(self, batch_keys):
        batch = set(batch_keys)
        if self.fallback or not batch.issubset(self.locations):
            return self.files.copy()
        selected = []
        for source, (lines, spans) in zip(self.files, self.index):
            merged = []
            for left, right in sorted(span for key in batch for span in spans.get(key, ())):
                if merged and left <= merged[-1][1]:
                    merged[-1][1] = max(merged[-1][1], right)
                else:
                    merged.append([left, right])
            if merged:
                excerpts = [f"% {source['file']}:{left + 1}\n" + "".join(lines[left:right])
                            for left, right in merged]
                selected.append(dict(source, text="\n".join(excerpts)))
        return selected
