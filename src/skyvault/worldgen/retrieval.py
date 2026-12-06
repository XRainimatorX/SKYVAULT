"""Retrieval for world generation: a local BM25 index (Phase 26, step AG).

Important:
Spec §20E asks for RAG. The index holds what SKYVAULT already owns and can
cite: the site catalogue, the committed domain specs, and the Phase 24
historical datasets (CDB90 battles, NOAA storm events, OE-417 outages). It
is plain Python (Okapi BM25, k1 1.5, b 0.75) with no embedding model, so it
runs anywhere the core runs and needs nothing downloaded.

Text is split into lower-case Latin words and digits, and CJK characters
into single characters and pairs, so a Traditional Chinese request finds
the same site as an English one through the catalogue's aliases.
"""

import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from ..history.registry import load
from .draft import ROOT, sites

WORD = re.compile(r"[a-z0-9]+|[㐀-鿿]+")
SPECS = (
    "data/domains/military/scenarios",
    "data/domains/city/scenarios",
    "data/domains/airspace/scenarios",
    "data/domains/city/geo",
)
HISTORY = {
    "cdb90": ("isqno", ("name", "war", "year")),
    "noaa_storm_events": ("event_id", ("state", "cz_name", "event_type", "begin")),
    "oe417": (None, ("area", "event_type", "began")),
}


def tokens(text: str) -> list[str]:
    """Latin words and digits; CJK runs as characters and character pairs."""
    found: list[str] = []
    for run in WORD.findall(text.lower()):
        if run[0] >= "㐀":
            found.extend(run)
            found.extend(run[i : i + 2] for i in range(len(run) - 1))
        else:
            found.append(run)
    return found


@dataclass
class Document:
    doc_id: str
    kind: str
    text: str
    ref: dict[str, Any] = field(default_factory=dict)


@dataclass
class Index:
    documents: list[Document]
    k1: float = 1.5
    b: float = 0.75
    _terms: list[Counter[str]] = field(default_factory=list)
    _df: Counter[str] = field(default_factory=Counter)
    _avg: float = 0.0

    def __post_init__(self) -> None:
        self._terms = [Counter(tokens(d.text)) for d in self.documents]
        for terms in self._terms:
            self._df.update(terms.keys())
        total = sum(sum(t.values()) for t in self._terms)
        self._avg = total / max(1, len(self._terms))

    def score(self, query: list[str], i: int) -> float:
        terms = self._terms[i]
        length = sum(terms.values())
        n = len(self.documents)
        value = 0.0
        for term in set(query):
            tf = terms.get(term, 0)
            if not tf:
                continue
            idf = math.log(1 + (n - self._df[term] + 0.5) / (self._df[term] + 0.5))
            norm = tf + self.k1 * (1 - self.b + self.b * length / self._avg)
            value += idf * tf * (self.k1 + 1) / norm
        return value

    def search(
        self, text: str, k: int = 5, kind: str | None = None
    ) -> list[tuple[Document, float]]:
        """The k best documents for text (of one kind, when given), best first."""
        query = tokens(text)
        scored = [
            (doc, self.score(query, i))
            for i, doc in enumerate(self.documents)
            if kind is None or doc.kind == kind
        ]
        scored = [(d, s) for d, s in scored if s > 0]
        scored.sort(key=lambda pair: (-pair[1], pair[0].doc_id))
        return scored[:k]


def _site_documents() -> list[Document]:
    docs = []
    for site in sites().values():
        places = " ".join(" ".join(names) for names in site.get("places", {}).values())
        text = " ".join(
            [
                site["site_id"],
                site["domain"],
                " ".join(site["aliases"]),
                site["description"],
                places,
            ]
        )
        docs.append(
            Document(
                f"site:{site['site_id']}", "site", text, {"site_id": site["site_id"]}
            )
        )
    return docs


def _spec_documents() -> list[Document]:
    docs = []
    for folder in SPECS:
        for path in sorted((ROOT / folder).glob("*.json")):
            spec = json.loads(path.read_text(encoding="utf-8"))
            docs.append(
                Document(
                    f"spec:{spec['scenario_id']}",
                    "spec",
                    f"{spec['scenario_id']} {spec.get('purpose', '')}",
                    {"path": f"{folder}/{path.name}"},
                )
            )
    return docs


def _history_documents() -> list[Document]:
    docs = []
    for dataset, (key, columns) in HISTORY.items():
        for n, row in enumerate(load(dataset)["records"]):
            record = row[key] if key else str(n)
            text = " ".join(row.get(c, "") for c in columns)
            docs.append(
                Document(
                    f"history:{dataset}:{record}",
                    "history",
                    text,
                    {"dataset": dataset, "record": record},
                )
            )
    return docs


_INDEX: Index | None = None


def index() -> Index:
    """The index over every site, committed spec and historical record."""
    global _INDEX
    if _INDEX is None:
        _INDEX = Index(_site_documents() + _spec_documents() + _history_documents())
    return _INDEX


def retrieve(request: dict[str, Any], k: int = 5) -> list[dict[str, Any]]:
    """What the request's own words find, as citable references."""
    words = []
    if request["nexus_task"]:
        words.append(request["nexus_task"]["text"])
    words.extend(doc["text"] for doc in request["intel"])
    branch = request["startx_branch"]
    words.extend(a["statement"] for a in (branch["assumptions"] if branch else []))
    text = " ".join(words)
    found: list[dict[str, Any]] = []
    if not text.strip():
        return found
    library = index()
    for kind, limit in (("site", 3), ("spec", 2), ("history", k)):
        for doc, score in library.search(text, limit, kind):
            found.append(
                {
                    "doc_id": doc.doc_id,
                    "kind": doc.kind,
                    "score": round(score, 4),
                    "text": doc.text,
                    "ref": doc.ref,
                }
            )
    return found
