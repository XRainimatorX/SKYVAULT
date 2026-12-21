"""How much a draft value is trusted (Phase 26, step AH).

Important:
SKYVAULT sets every confidence itself, by the formula registered in
data/worldgen/criteria.json; a model's opinion of its own answer is never
asked for. For a value read from text:

    base        0.9 for a NEXUS (or customer) task; for an EIDEN-01 document
                the Admiralty code: reliability (A 0.95 ... E 0.3, F 0.5) times
                credibility (1 1.0 ... 5 0.3, 6 0.6)
    quote       a quote that is not in the source it names, or does not say
                the value (criteria 1.1: the number, the word or the place's
                name is in the quote), drops the base to 0.3 (a model citing
                words nobody wrote, or words that say something else)
    × 0.5       the source leaves several values open (alternatives)
    × 0.7       the two extractors read different values
    cap 0.5     the model did not qualify on the benchmark

Real-data values take 0.9 and STARTX values their assumption's probability.
Template values are not judged here: they are the committed site, and the
provenance says so.
"""

import json
import re
from pathlib import Path
from typing import Any

CRITERIA = Path(__file__).resolve().parents[3] / "data" / "worldgen" / "criteria.json"


def criteria() -> dict[str, Any]:
    return dict(json.loads(CRITERIA.read_text(encoding="utf-8")))


def normalise(text: str) -> str:
    """Lower case with no whitespace: CJK quotes differ only in spacing."""
    return re.sub(r"\s+", "", text).casefold()


def quote_verified(quote: str, source_text: str) -> bool:
    """Whether the quote is really in the source's text."""
    wanted = normalise(quote)
    return bool(wanted) and wanted in normalise(source_text)


# words that say an enum value, beside the value itself
SAYS: dict[str, tuple[str, ...]] = {
    "aggressive": ("aggressive", "攻勢", "攻擊性"),
    "overwatch": ("overwatch", "掩護"),
    "defensive": ("defensive", "守勢", "防守"),
    "hold": ("hold", "死守", "固守", "守住", "defend"),
    "delay": ("delay", "遲滯"),
    "flood": ("flood", "surge", "洪", "淹", "水災"),
    "fire": ("fire", "火"),
    "substation_failure": ("substation", "變電站", "grid"),
    "low": ("low", "低空"),
    "medium": ("medium", "中空"),
    "military": (
        "assault",
        "attack",
        "seize",
        "soldier",
        "squad",
        "platoon",
        "hostile",
        "enemy",
        "攻",
        "敵",
        "兵",
        "人",
    ),
    "city": (
        "city",
        "flood",
        "fire",
        "substation",
        "grid",
        "crew",
        "城",
        "火",
        "洪",
        "變電",
        "修復",
    ),
    "airspace": ("drone", "wave", "air", "無人機", "波", "空"),
}
NUMBER_SAYS = {
    1: ("one", "一"),
    2: ("two", "兩", "二"),
    3: ("three", "三"),
    4: ("four", "四"),
    5: ("five", "五"),
    6: ("six", "六"),
    7: ("seven", "七"),
    8: ("eight", "八"),
    9: ("nine", "九"),
    10: ("ten", "十"),
    11: ("eleven",),
    12: ("twelve",),
}


def quote_says(value: Any, quote: str, aliases: tuple[str, ...] = ()) -> bool:
    """Whether the quote says the value: its number, its word or its name."""
    text = normalise(quote)
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        numbers = re.findall(r"\d*\.?\d+", text)
        if any(float(n) == float(value) for n in numbers):
            return True
        if isinstance(value, int) or float(value).is_integer():
            return any(w in text for w in NUMBER_SAYS.get(int(value), ()))
        return False
    words = (
        str(value),
        str(value).replace("_", " "),
        *SAYS.get(str(value), ()),
        *aliases,
    )
    return any(normalise(w) in text for w in words if w)


def base_confidence(source: dict[str, Any], rules: dict[str, Any]) -> float:
    """What the source is worth before its quote is checked."""
    if source["kind"] == "intel":
        return float(
            rules["intel_reliability"][source["reliability"]]
            * rules["intel_credibility"][source["credibility"]]
        )
    if source["kind"] == "nexus_task":
        return float(rules["text_quote_verified"]["NEXUS"])
    if source["kind"] == "startx":
        return float(source["probability"])
    return float(rules["real_data"])


def score(
    item: dict[str, Any],
    known: dict[str, dict[str, Any]],
    disagree: bool = False,
    capped: bool = False,
    rules: dict[str, Any] | None = None,
    aliases: tuple[str, ...] = (),
) -> float | None:
    """The confidence of one draft value; None for a template value."""
    rules = rules or criteria()["confidence"]
    if item["origin"] == "template":
        return None
    if item["origin"] == "real_data":
        return float(rules["real_data"])
    source = known.get(item["source_id"])
    if source is None:
        return 0.0
    if item["origin"] == "startx":
        return float(source["probability"])
    value = base_confidence(source, rules)
    if not quote_verified(item["quote"], source["text"]) or not quote_says(
        item["value"], item["quote"], aliases
    ):
        value = float(rules["quote_not_verified"])
    if len(item["alternatives"]) > 1:
        value *= float(rules["alternatives_factor"])
    if disagree:
        value *= float(rules["extractors_disagree_factor"])
    if capped:
        value = min(value, 0.5)
    return round(value, 4)
