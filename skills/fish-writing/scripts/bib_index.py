"""Conservative, in-memory selection of BibTeX records for a citation batch."""

from collections import defaultdict
import re
from typing import NamedTuple


START = re.compile(r'%[^\n]*|@([\w-]+)\s*([{(])|@')
TOKEN = re.compile(r'\\.|[{}),"%]')
KEY = re.compile(r'[^\s,{}"=\\%]+')
LINKS = {"crossref", "xref", "xdata", "related", "entryset"}


def doi(value):
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value.strip().lower())
    return value if re.fullmatch(r"10\.\d{4,9}/[-._;()/:a-z0-9]+", value) else None


class Record(NamedTuple):
    key: str
    text: str
    identifier: str
    dependencies: tuple


def _fields(text, pos, stop):
    """Split only at entry level, preserving braces and quotes inside field values."""
    depth, quoted, fields, parts = 0, False, [], []
    start = pos
    while token := TOKEN.search(text, pos):
        char, pos = token[0], token.end()
        if not depth and not quoted and char == "%":
            parts.append(text[start:token.start()])
            pos = start = text.find("\n", pos)
            if pos < 0:
                break
        elif not depth and not quoted and char in (",", stop):
            parts.append(text[start:token.start()])
            fields.append("".join(parts).strip())
            if char == stop:
                return fields, pos
            start, parts = pos, []
        elif char == "{":
            depth += 1
        elif char == "}":
            if not depth:
                break
            depth -= 1
        elif not depth and char == '"':
            quoted = not quoted
    raise ValueError("Unbalanced BibTeX record")


def records(text):
    """Read literal DOI and reference fields without expanding macros or TeX."""
    pos, result = 0, []
    while match := START.search(text, pos):
        pos = match.end()
        if match[0].startswith("%"):
            continue
        if not match[1]:
            raise ValueError("Unsupported BibTeX directive")
        fields, pos = _fields(text, pos, "}" if match[2] == "{" else ")")
        kind, raw = match[1].lower(), text[match.start():pos]
        if kind == "comment":
            continue
        if kind in {"string", "preamble"}:
            result.append(Record("", raw, "", ()))
            continue
        key = fields[0]
        if not KEY.fullmatch(key):
            raise ValueError("Invalid citation key")
        seen, identifier, links = set(), "", []
        for field in fields[1:]:
            if not field:
                continue
            name, sep, value = field.partition("=")
            name = name.strip().lower()
            if not sep or not value.strip() or not re.fullmatch(r"[\w.:+-]+", name) or name in seen:
                raise ValueError("Unsupported or duplicate field")
            seen.add(name)
            if name not in LINKS and name != "doi":
                continue
            literal = re.fullmatch(r'\{([^{}]*)\}|"([^"]*)"', value.strip())
            data = (literal[1] or literal[2] or "").strip() if literal else ""
            if name == "doi":
                identifier = doi(data) or ""
            elif data and all(KEY.fullmatch(k.strip()) for k in data.split(",")):
                links.extend(k.strip() for k in data.split(","))
            else:
                links.append("")  # Computed references cannot be narrowed reliably.
        result.append(Record(key, raw, identifier, tuple(links)))
    return result


class BibIndex:
    def __init__(self, files):
        self.files = list(files)
        self.duplicates, self.dois = set(), {}
        self._entries, self._shared, self._safe = {}, [], True
        for number, file in enumerate(self.files):
            if file["kind"] != "bibliography":
                continue
            try:
                parsed = records(file["text"])
            except ValueError:
                self._safe = False
                continue
            for offset, entry in enumerate(parsed):
                item = (number, offset, entry)
                if not entry.key:
                    self._shared.append(item)
                elif entry.key in self._entries:
                    self.duplicates.add(entry.key)
                else:
                    self._entries[entry.key] = item
        if self._safe:
            self.dois = {key: r.identifier for key, (_, _, r) in self._entries.items()
                         if key not in self.duplicates and r.identifier}

    def select(self, keys):
        """Return the original snapshot if a reduced view could omit relevant data."""
        if not self._safe or self.duplicates:
            return self.files
        selected, todo = set(), list(keys)
        while todo:
            key = todo.pop()
            if key not in self._entries:
                return self.files
            if key not in selected:
                selected.add(key)
                todo.extend(self._entries[key][2].dependencies)
        parts = defaultdict(list)
        for number, _, record in sorted(self._shared + [self._entries[k] for k in selected]):
            parts[number].append(record.text)
        return [dict(f, text="\n\n".join(parts[i])) if i in parts else f
                for i, f in enumerate(self.files) if i in parts or f["kind"] != "bibliography"]
