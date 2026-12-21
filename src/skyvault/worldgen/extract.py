"""Reading a draft out of a request's words (Phase 26, step AH).

Important:
Two extractors speak the same interface, extract(request, retrieved) ->
draft:

    RuleExtractor   patterns in English and Traditional Chinese; no model.
                    It is the baseline every model is compared with and the
                    cross-check the pipeline runs beside a model.
    LLMExtractor    a registered open-weights model (models.TextModel) asked
                    twice with a JSON schema the output must follow: first
                    the domain and site, then that domain's fields. Each value
                    comes with the quote and source id the model says support
                    it; worldgen.confidence checks the quote is really there.

Only text inputs are read here (the NEXUS task and EIDEN-01 documents). Real
data and STARTX assumptions are structured and enter the draft directly
(worldgen.pipeline).
"""

import json
import re
from typing import Any

from .draft import DESCRIPTIONS, FIELDS, coerce, entry, fields_for, sites
from .models import Completion, TextModel
from .request import sources

NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "一": 1,
    "二": 2,
    "兩": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}
N = (
    r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
    r"|[一二兩三四五六七八九十])"
)
F = r"(\d*\.\d+|[01](?:\.0+)?)"
DOCTRINE_WORDS = {
    "aggressive": "aggressive",
    "攻勢": "aggressive",
    "overwatch": "overwatch",
    "掩護": "overwatch",
    "defensive": "defensive",
    "守勢": "defensive",
}
D = r"(aggressive|overwatch|defensive|攻勢|掩護|守勢)"

# (field, pattern, how the groups become a value): "n" a number, "range" a
# number with the second as an alternative, "pair" attacker and defender
PATTERNS: dict[str, list[tuple[str, str, str]]] = {
    "common": [
        ("duration_ticks", rf"(?:within|over|run|in) {N} (?:turns|ticks|phases)", "n"),
        ("duration_ticks", rf"{N} turns", "n"),
        ("duration_ticks", rf"(?:限時|模擬)\s*{N}\s*回合", "n"),
    ],
    "military": [
        ("attacker_units", rf"{N}\s*(?:against|vs\.?|對)\s*{N}", "pair"),
        ("attacker_units", rf"platoon of {N}", "n"),
        ("attacker_units", rf"{N} soldiers", "n"),
        ("attacker_units", rf"我方投入\s*{N}\s*人", "n"),
        (
            "defender_units",
            rf"between {N} and {N} (?:hostiles|enemies|defenders)",
            "range",
        ),
        ("defender_units", rf"squad of {N}", "n"),
        ("defender_units", rf"{N} (?:hostiles|enemies|defenders)", "n"),
        ("defender_units", rf"敵軍約?\s*{N}\s*人", "n"),
    ],
    "city": [
        (
            "hazard_onset_tick",
            rf"(?:starting at|from|at|around) (?:tick|phase) {N}",
            "n",
        ),
        ("hazard_onset_tick", rf"第\s*{N}\s*回合", "n"),
        ("hazard_duration_ticks", rf"(?:lasting|for) {N} (?:ticks|phases)", "n"),
        ("hazard_duration_ticks", rf"持續\s*{N}\s*回合", "n"),
        ("hazard_severity", rf"severity {F}", "f"),
        ("hazard_severity", rf"嚴重度\s*{F}", "f"),
        ("repair_crews", rf"{N} repair crews?", "n"),
        ("repair_crews", rf"{N}\s*個修復班", "n"),
    ],
    "airspace": [
        ("waves", rf"{N} to {N} waves", "range"),
        ("waves", rf"{N} waves", "n"),
        ("waves", rf"{N}\s*波", "n"),
        ("drones_per_wave", rf"waves? of {N}", "n"),
        ("drones_per_wave", rf"每波\s*{N}\s*架", "n"),
        (
            "first_wave_tick",
            rf"first wave (?:at|arrives at|at tick)? ?(?:tick )?{N}",
            "n",
        ),
        ("first_wave_tick", rf"第一波於?\s*第\s*{N}\s*回合", "n"),
    ],
}
WORDS: dict[str, list[tuple[str, str, str]]] = {
    "military": [
        ("defender_mission", r"delaying|delay action|遲滯", "delay"),
        ("defender_mission", r"\bhold\b|死守|固守|守住", "hold"),
    ],
    "city": [
        (
            "hazard",
            r"(?:sabotage|attack|破壞|攻擊)[^.。]{0,60}(?:substation|grid|變電站)"
            r"|(?:substation|變電站)[^.。]{0,30}(?:attack|sabotage|破壞|攻擊)",
            "substation_failure",
        ),
        ("hazard", r"flood|surge|洪水|淹水|水災", "flood"),
        ("hazard", r"\bfire\b|火災", "fire"),
    ],
    "airspace": [
        ("altitude", r"low[- ]altitude|flying low|\blow\b|低空", "low"),
        ("altitude", r"medium[- ]altitude|\bmedium\b|中空", "medium"),
    ],
}


def number(text: str) -> int:
    """A digit string or an English or Chinese number word as an int."""
    text = text.lower()
    return int(text) if text.isdigit() else NUMBER_WORDS[text]


def _texts(request: dict[str, Any]) -> list[tuple[str, str]]:
    """(source id, text) for each text input, the NEXUS task first."""
    return [
        (sid, s["text"])
        for sid, s in sources(request).items()
        if s["kind"] in ("nexus_task", "intel")
    ]


def _put(draft: dict[str, Any], name: str, item: dict[str, Any]) -> None:
    """Keep the first source's value; a later different one is an alternative."""
    held = draft.get(name)
    if held is None:
        draft[name] = item
        return
    for value in [item["value"], *item["alternatives"]]:
        if value != held["value"] and value not in held["alternatives"]:
            held["alternatives"].append(value)
    if held["alternatives"] and held["value"] not in held["alternatives"]:
        held["alternatives"].insert(0, held["value"])


class RuleExtractor:
    """Patterns in two languages; the baseline and the cross-check."""

    name = "rule"

    def choose_site(
        self, request: dict[str, Any], retrieved: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """{domain, site} entries: the site whose aliases the words name most."""
        catalogue = sites()
        best: tuple[int, int, str, str, str] | None = None
        for order, (site_id, site) in enumerate(catalogue.items()):
            for sid, text in _texts(request):
                lowered = text.lower()
                hits = [a for a in site["aliases"] if a.lower() in lowered]
                if hits:
                    quote = max(hits, key=len)
                    start = lowered.index(quote.lower())
                    candidate = (
                        len(hits),
                        -order,
                        site_id,
                        sid,
                        text[start : start + len(quote)],
                    )
                    if best is None or candidate[:2] > best[:2]:
                        best = candidate
        draft: dict[str, Any] = {}
        if best is not None:
            _, _, site_id, sid, quote = best
        else:
            ranked = [r for r in retrieved if r["kind"] == "site"]
            if not ranked:
                return draft
            site_id, sid, quote = ranked[0]["ref"]["site_id"], ranked[0]["doc_id"], ""
        domain = catalogue[site_id]["domain"]
        draft["site"] = entry(site_id, "extracted", sid, quote, self.name)
        draft["domain"] = entry(domain, "extracted", sid, quote, self.name)
        return draft

    def fields(
        self, request: dict[str, Any], domain: str, site: dict[str, Any]
    ) -> dict[str, Any]:
        """The domain's values the patterns find, each with its quote."""
        draft: dict[str, Any] = {}
        texts = _texts(request)
        for scope in ("common", domain):
            for name, pattern, how in PATTERNS.get(scope, []):
                for sid, text in texts:
                    match = re.search(pattern, text, re.IGNORECASE)
                    if not match:
                        continue
                    quote = match.group(0)
                    if how == "pair":
                        _put(
                            draft,
                            "attacker_units",
                            entry(
                                number(match.group(1)),
                                "extracted",
                                sid,
                                quote,
                                self.name,
                            ),
                        )
                        _put(
                            draft,
                            "defender_units",
                            entry(
                                number(match.group(2)),
                                "extracted",
                                sid,
                                quote,
                                self.name,
                            ),
                        )
                    elif how == "range":
                        low, high = number(match.group(1)), number(match.group(2))
                        _put(
                            draft,
                            name,
                            entry(low, "extracted", sid, quote, self.name, [low, high]),
                        )
                    elif how == "f":
                        _put(
                            draft,
                            name,
                            entry(
                                float(match.group(1)),
                                "extracted",
                                sid,
                                quote,
                                self.name,
                            ),
                        )
                    else:
                        _put(
                            draft,
                            name,
                            entry(
                                number(match.group(1)),
                                "extracted",
                                sid,
                                quote,
                                self.name,
                            ),
                        )
            for name, pattern, value in WORDS.get(scope, []):
                if name in draft:
                    continue
                for sid, text in texts:
                    match = re.search(pattern, text, re.IGNORECASE)
                    if match:
                        draft[name] = entry(
                            value, "extracted", sid, match.group(0), self.name
                        )
                        break
        if domain == "military":
            self._doctrines(texts, draft)
        if domain in ("city", "airspace"):
            self._place(texts, site, domain, draft)
        return draft

    def _doctrines(self, texts: list[tuple[str, str]], draft: dict[str, Any]) -> None:
        sides: dict[str, Any] = {}
        for sid, text in texts:
            match = re.search(D, text, re.IGNORECASE)
            if not match:
                continue
            doctrine = DOCTRINE_WORDS[match.group(1).lower()]
            start = max(0, match.start() - 30)
            context = text[start : match.end()].lower()
            kind = "intel" if sid.upper().startswith("EIDEN") else "task"
            if "both" in context or "雙方" in context:
                targets = ["attacker_doctrine", "defender_doctrine"]
            elif kind == "intel" or "enemy" in context or "敵" in context:
                targets = ["defender_doctrine"]
            else:
                targets = ["attacker_doctrine"]
            for target in targets:
                sides.setdefault(
                    target, entry(doctrine, "extracted", sid, match.group(0), self.name)
                )
        for name, item in sides.items():
            draft.setdefault(name, item)

    def _place(
        self,
        texts: list[tuple[str, str]],
        site: dict[str, Any],
        domain: str,
        draft: dict[str, Any],
    ) -> None:
        names = sorted(
            (
                (alias, place)
                for place, aliases in site.get("places", {}).items()
                for alias in aliases
            ),
            key=lambda pair: -len(pair[0]),
        )
        field = "hazard_target" if domain == "city" else "target"
        for sid, text in texts:
            lowered = text.lower()
            for alias, place in names:
                if alias.lower() in lowered:
                    start = lowered.index(alias.lower())
                    draft.setdefault(
                        field,
                        entry(
                            place,
                            "extracted",
                            sid,
                            text[start : start + len(alias)],
                            self.name,
                        ),
                    )
                    return

    def extract(
        self, request: dict[str, Any], retrieved: list[dict[str, Any]]
    ) -> tuple[dict[str, Any], list[Completion]]:
        """(draft, completions): the rule extractor asks no model."""
        draft = self.choose_site(request, retrieved)
        if "site" in draft:
            site = sites()[draft["site"]["value"]]
            draft.update(self.fields(request, site["domain"], site))
        return draft, []


SYSTEM = (
    "You read orders and intelligence for the SKYVAULT simulator and fill in a "
    "world draft. Use only what the sources say. For every field give: value "
    "(null when no source states it), quote (the exact words in the source that "
    "state it, copied character for character), source (the source id, without "
    "brackets) and alternatives (when a source gives a range or several "
    "possibilities, every possible value; otherwise an empty list). "
    "Answer with JSON only."
)


def _source_block(request: dict[str, Any]) -> str:
    lines = []
    for sid, s in sources(request).items():
        if s["kind"] == "intel":
            lines.append(
                f"[{sid}] (EIDEN-01 intelligence, reliability "
                f"{s['reliability']}{s['credibility']}) {s['text']}"
            )
        elif s["kind"] == "nexus_task":
            lines.append(f"[{sid}] ({s['by']} task) {s['text']}")
    return "\n".join(lines)


def _value_schema(name: str, site: dict[str, Any] | None) -> dict[str, Any]:
    _, kind, rule = FIELDS[name]
    if kind == "enum":
        base: dict[str, Any] = {"type": "string", "enum": list(rule)}
    elif kind == "site":
        base = {"type": "string", "enum": list(sites())}
    elif kind == "place":
        base = {"type": "string", "enum": sorted((site or {}).get("places", {}))}
    elif kind == "int":
        base = {"type": "integer"}
    else:
        base = {"type": "number"}
    return base


def _field_schema(names: list[str], site: dict[str, Any] | None) -> dict[str, Any]:
    properties = {}
    for name in names:
        value = _value_schema(name, site)
        properties[name] = {
            "type": "object",
            "properties": {
                "value": {"anyOf": [value, {"type": "null"}]},
                "quote": {"type": "string"},
                "source": {"type": "string"},
                "alternatives": {"type": "array", "items": value, "maxItems": 4},
            },
            "required": ["value", "quote", "source", "alternatives"],
        }
    return {"type": "object", "properties": properties, "required": names}


class LLMExtractor:
    """A registered open-weights model asked for the draft as JSON."""

    def __init__(self, model: TextModel, seed: int = 0):
        self.model = model
        self.name = model.model_id
        self.seed = seed
        # every question and answer of the last extract, for the record
        self.exchanges: list[dict[str, Any]] = []

    def site_messages(self, request: dict[str, Any]) -> list[dict[str, str]]:
        catalogue = "\n".join(
            f"- {s['site_id']} ({s['domain']}): {s['description']} "
            f"Also called: {', '.join(s['aliases'])}."
            for s in sites().values()
        )
        user = (
            f"Sources:\n{_source_block(request)}\n\nSites:\n{catalogue}\n\n"
            "Fields:\n- domain: "
            + DESCRIPTIONS["domain"]
            + "\n- site: "
            + DESCRIPTIONS["site"]
            + "\n\nWhich domain and site do the sources describe?"
        )
        return [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": user},
        ]

    def field_messages(
        self, request: dict[str, Any], site: dict[str, Any], names: list[str]
    ) -> list[dict[str, str]]:
        places = "\n".join(
            f"- {pid}: {', '.join(aliases)}"
            for pid, aliases in site.get("places", {}).items()
        )
        described = "\n".join(f"- {n}: {DESCRIPTIONS[n]}" for n in names)
        user = (
            f"Sources:\n{_source_block(request)}\n\n"
            f"Site {site['site_id']} ({site['domain']}): {site['description']}\n"
            + (f"Places:\n{places}\n" if places else "")
            + f"\nFields:\n{described}\n\nFill in every field."
        )
        return [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": user},
        ]

    def _read(
        self, completion: Completion, names: list[str], site: dict[str, Any] | None
    ) -> dict[str, Any]:
        try:
            answer = json.loads(completion.text)
        except json.JSONDecodeError:
            return {}
        draft: dict[str, Any] = {}
        catalogue = sites()
        for name in names:
            got = answer.get(name) if isinstance(answer, dict) else None
            if not isinstance(got, dict):
                continue
            value = coerce(name, got.get("value"), site, catalogue)
            if value is None:
                continue
            alternatives = [
                v
                for v in (
                    coerce(name, a, site, catalogue)
                    for a in got.get("alternatives") or []
                )
                if v is not None
            ]
            if len(set(map(str, alternatives))) < 2:
                alternatives = []
            elif value not in alternatives:
                alternatives.insert(0, value)
            source = str(got.get("source") or "").strip().strip("[]").strip()
            draft[name] = entry(
                value,
                "extracted",
                source,
                str(got.get("quote") or ""),
                self.name,
                alternatives,
            )
        return draft

    def _keep(
        self, asked: list[dict[str, str]], schema: dict[str, Any], answer: Completion
    ) -> None:
        self.exchanges.append(
            {
                "messages": asked,
                "schema": schema,
                "completion": answer.text,
                "seconds": answer.seconds,
            }
        )

    def extract(
        self, request: dict[str, Any], retrieved: list[dict[str, Any]]
    ) -> tuple[dict[str, Any], list[Completion]]:
        """(draft, completions): two schema-bound questions to the model."""
        self.exchanges = []
        names = ["domain", "site"]
        schema = _field_schema(names, None)
        asked = self.site_messages(request)
        first = self.model.complete(asked, schema, self.seed)
        self._keep(asked, schema, first)
        draft = self._read(first, names, None)
        completions = [first]
        if "site" not in draft:
            return draft, completions
        site = sites()[draft["site"]["value"]]
        names = [n for n in fields_for(site["domain"]) if n not in ("domain", "site")]
        schema = _field_schema(names, site)
        asked = self.field_messages(request, site, names)
        second = self.model.complete(asked, schema, self.seed)
        self._keep(asked, schema, second)
        completions.append(second)
        draft.update(self._read(second, names, site))
        return draft, completions
