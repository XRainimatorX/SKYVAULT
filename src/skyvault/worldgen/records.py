"""Every generation as data a model can be retrained on (Phase 26, step AK).

Important:
Fourth imperial AI rule: every model must be retrainable on the empire's own
data. Each generation keeps its record: the request, what retrieval found,
every question put to the model and its raw answer, the draft, the verdict
and, later, every correction a person makes. export_jsonl turns the records
into chat-format fine-tuning examples (the format llama.cpp, Hugging Face
TRL and most LoRA tools read), with the answer the model should have given:

    human_correction  a person corrected the draft: the corrected values
    auto_accepted     the world passed without review: the model's own answer
    unreviewed        sent to review and not yet decided: not exported
                      unless asked for
"""

import copy
import json
from pathlib import Path
from typing import Any

from .draft import coerce, sites

LABELS = ("human_correction", "auto_accepted", "unreviewed")


def label(record: dict[str, Any]) -> str:
    """Which answer a record teaches."""
    if record["corrections"]:
        return "human_correction"
    return "auto_accepted" if record["verdict"] == "auto" else "unreviewed"


def correct(
    record: dict[str, Any], changes: dict[str, Any], by: str, note: str = ""
) -> dict[str, Any]:
    """The record with a person's correction of draft values added."""
    record = copy.deepcopy(record)
    site = sites().get(record["draft"]["site"]["value"])
    applied: dict[str, dict[str, Any]] = {}
    for name, value in changes.items():
        fixed = coerce(name, value, site)
        if fixed is None:
            raise ValueError(f"{name}={value!r} is not a value that field takes")
        held = record["draft"].get(name, {}).get("value")
        applied[name] = {"from": held, "to": fixed}
    if not by:
        raise ValueError("a correction names who made it")
    record["corrections"].append({"by": by, "note": note, "changes": applied})
    return record


def corrected_values(record: dict[str, Any]) -> dict[str, Any]:
    """The draft values after every correction, in order."""
    values = {name: item["value"] for name, item in record["draft"].items()}
    for correction in record["corrections"]:
        for name, change in correction["changes"].items():
            values[name] = change["to"]
    return values


def _target(exchange: dict[str, Any], values: dict[str, Any], record: dict) -> str:
    names = exchange["schema"]["required"]
    answer = {}
    for name in names:
        item = record["draft"].get(name)
        changed = any(name in c["changes"] for c in record["corrections"])
        answer[name] = {
            "value": values.get(name) if item or changed else None,
            "quote": "" if changed or item is None else item["quote"],
            "source": "" if changed or item is None else item["source_id"],
            "alternatives": [] if changed or item is None else item["alternatives"],
        }
    return json.dumps(answer, ensure_ascii=False)


def examples(record: dict[str, Any]) -> list[dict[str, Any]]:
    """Chat-format fine-tuning examples from one record."""
    kind = label(record)
    values = corrected_values(record)
    found = []
    for exchange in record["exchanges"]:
        if kind == "auto_accepted":
            target = exchange["completion"]
        else:
            target = _target(exchange, values, record)
        found.append(
            {
                "messages": [
                    *exchange["messages"],
                    {"role": "assistant", "content": target},
                ],
                "label": kind,
                "record_id": record["record_id"],
                "model_id": record["model"]["model_id"] if record["model"] else None,
            }
        )
    return found


def export_jsonl(
    folder: Path, out: Path, include_unreviewed: bool = False
) -> dict[str, int]:
    """Write every record's examples under folder to out; counts by label."""
    counts = {kind: 0 for kind in LABELS}
    lines = []
    for path in sorted(folder.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        kind = label(record)
        if kind == "unreviewed" and not include_unreviewed:
            continue
        for example in examples(record):
            counts[kind] += 1
            lines.append(json.dumps(example, ensure_ascii=False, sort_keys=True))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    return counts
