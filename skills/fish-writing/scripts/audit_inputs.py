"""Plan a blind audit from a fixed snapshot, retaining per-key provenance."""

import json
import re
from collections import Counter
from urllib.parse import unquote, urldefrag

from bib_index import BibIndex
from tex_context import TexContext


def url_target(url):
    return unquote(urldefrag(url)[0]).rstrip("/")


class AuditInputs:
    def __init__(self, material, keys, full=False):
        self.full = full
        self.files = json.loads(material)["files"]
        self.sources = TexContext(self.files, keys)
        self.bib = BibIndex([item for item in self.files if item["kind"] == "bibliography"])
        self.evidence = [item for item in self.files if item["kind"] == "evidence"]
        if self.sources.unknown:
            raise ValueError("Cited in source but missing from build. Recompile or check coverage: "
                             + ", ".join(sorted(self.sources.unknown)))
        duplicates = self.bib.duplicates.intersection(keys)
        if duplicates:
            raise ValueError("Duplicate bibliography keys: " + ", ".join(sorted(duplicates)))

    def packet(self, keys):
        # Preserve all surrounding reasoning if one batch covers the whole paper.
        sources = (self.sources.files if len(keys) == len(self.sources.locations)
                   else self.sources.select(keys))
        files = self.files if self.full else sources + self.bib.select(keys) + self.evidence
        sites = {k: self.sources.locations[k] for k in keys if self.sources.locations[k]}
        return json.dumps({"locations": sites, "files": files}, ensure_ascii=False, separators=(",", ":"))

    def problem(self, key, work, url, claim, lookup):
        doi = self.bib.dois.get(key)
        if doi and work != "doi:" + doi:
            return "Work ID disagrees with the BibTeX DOI."
        sites = self.sources.locations[key]
        if key in self.sources.uncertain:
            return "Citation macros may hide further claims. Check expanded citations."
        if not sites:
            return "No direct citation location. Check source coverage and citation macros."
        for site, expected in Counter(sites).items():
            if len(re.findall(r"(?<![a-zA-Z0-9_./-])" + re.escape(site) + r"(?!\d)", claim)) < expected:
                return f"Missing claim at {site}."
        # A search on behalf of one item must not qualify all items in its batch.
        target = url_target(url)
        if any(url_target(seen) == target for seen in lookup):
            return ""
        identifiers = [target]
        if doi:
            identifiers.extend([doi, "https://doi.org/" + doi])
        for item in self.evidence:
            text = unquote(item["text"])
            if any(re.search(r"(?<![\w./])" + re.escape(value) + r"(?![\w./-])", text,
                             flags=re.I if value == doi else 0) for value in identifiers):
                return ""
        return "No matching source URL in lookup results or identifiable supplied evidence."
