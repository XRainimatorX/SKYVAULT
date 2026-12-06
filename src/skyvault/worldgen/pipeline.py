"""generate: a request in, a verified generated world out (Phase 26).

Important:
    request ─ validate, edition gate ─ retrieve (BM25)
            ─ extract: the model (if any) and the rule extractor beside it
            ─ draft: real data and STARTX laid in, template for the rest,
              a confidence for every value taken from an input
            ─ branches: one per uncertain value, each composed, built,
              published, compiled and run for every seed
            ─ verdict: auto (no review trigger) or review (a package for
              NEXUS / SOVEREIGN that states facts and chooses nothing)
            ─ record: everything a later fine-tune needs

The generated world is labelled as generated everywhere it is kept: the
scenario id starts gen_, the world's provenance source_type is "generated",
the scenario's section 11.3 provenance says so in its reliability notes,
and the package carries generated: true.
"""

import copy
import json
from pathlib import Path
from typing import Any

from .. import __version__
from ..editions.manifest import load_edition
from ..editions.redact import redact
from ..history.registry import load as load_history
from .branches import compare, plan, run
from .compose import GenerationError, build, compose, documents, template_values
from .confidence import criteria, score
from .draft import coerce, entry, fields_for, sites
from .extract import LLMExtractor, RuleExtractor
from .models import TextModel
from .request import gate, request_digest, sources, validate_request
from .retrieval import retrieve

REPORT = Path(__file__).resolve().parents[3] / "data" / "worldgen" / "report.json"
TRIGGERS = ("low_confidence", "missing_source", "sensitive_input", "branch_divergence")


def qualified(model_id: str, report: Path = REPORT) -> bool:
    """Whether the committed benchmark report qualifies the model."""
    if not report.exists():
        return False
    data = json.loads(report.read_text(encoding="utf-8"))
    return bool(data.get("backends", {}).get(model_id, {}).get("qualified"))


def _merge(
    primary: dict[str, Any], check: dict[str, Any] | None, names: list[str]
) -> tuple[dict[str, Any], set[str]]:
    """The primary extractor's draft, with the cross-check's disagreements."""
    merged: dict[str, Any] = {}
    disagree: set[str] = set()
    for name in names:
        p = copy.deepcopy(primary.get(name))
        c = (check or {}).get(name)
        if p is None and c is not None:
            merged[name] = copy.deepcopy(c)
        elif p is not None:
            if c is not None and c["value"] != p["value"]:
                disagree.add(name)
                options = [
                    p["value"],
                    *p["alternatives"],
                    c["value"],
                    *c["alternatives"],
                ]
                p["alternatives"] = list(dict.fromkeys(options))
            merged[name] = p
    return merged, disagree


def _site(
    request: dict[str, Any], primary: dict[str, Any], check: dict[str, Any] | None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """(site, its draft entry): real data first, then the extractors."""
    catalogue = sites()
    for record in request["real_data"]:
        if record["kind"] == "geo_site":
            for site in catalogue.values():
                if (site.get("real_data") or {}).get("geo_site") == record["id"]:
                    return site, entry(
                        site["site_id"], "real_data", f"geo:{record['id']}"
                    )
    for draft in (primary, check or {}):
        if "site" in draft:
            return catalogue[draft["site"]["value"]], draft["site"]
    raise GenerationError(f"{request['request_id']}: no input says where the world is")


def _aliases(name: str, value: Any, site: dict[str, Any]) -> tuple[str, ...]:
    """The names a quote may use for a site or a place value."""
    if name == "site":
        return tuple(sites().get(str(value), {}).get("aliases", ()))
    if name in ("hazard_target", "target"):
        return tuple(site.get("places", {}).get(str(value), ()))
    return ()


def _other_site(
    site: dict[str, Any], item: dict[str, Any], check: dict[str, Any] | None
) -> dict[str, Any] | None:
    """The cross-check's site, when it reads a different one than the draft."""
    if check is None or "site" not in check or item["origin"] == "real_data":
        return None
    other = check["site"]["value"]
    return None if other == site["site_id"] else sites()[other]


def _historical(request: dict[str, Any], site: dict[str, Any], draft: dict) -> None:
    """A CDB90 battle sets the force ratio the text leaves out."""
    if site["domain"] != "military":
        return
    for record in request["real_data"]:
        if record["kind"] != "historical" or record["dataset"] != "cdb90":
            continue
        rows = {r["isqno"]: r for r in load_history("cdb90")["records"]}
        row = rows.get(str(record["record"]))
        if row is None:
            raise GenerationError(f"CDB90 has no battle {record['record']}")
        attacker, defender = float(row["attacker_str"]), float(row["defender_str"])
        base = template_values(site)
        total = base["attacker_units"] + base["defender_units"]
        a = min(16, max(1, round(total * attacker / (attacker + defender))))
        d = min(16, max(1, total - a))
        source = f"history:cdb90:{record['record']}"
        quote = (
            f"{row['name']} {row['year']}: attacker_str {row['attacker_str']}, "
            f"defender_str {row['defender_str']}"
        )
        for name, value in (("attacker_units", a), ("defender_units", d)):
            if name not in draft:
                draft[name] = entry(value, "real_data", source, quote, "cdb90")


def _startx(request: dict[str, Any], site: dict[str, Any], draft: dict) -> list[str]:
    """Lay each STARTX assumption on its field; the ones that do not fit."""
    branch = request["startx_branch"]
    ignored = []
    for assumption in branch["assumptions"] if branch else []:
        name = assumption["field"]
        value = coerce(name, assumption["value"], site)
        source = f"{branch['branch_id']}:{assumption['assumption_id']}"
        if name not in fields_for(site["domain"]) or value is None:
            ignored.append(source)
            continue
        draft[name].setdefault("startx", []).append(
            {
                "value": value,
                "probability": assumption["probability"],
                "source_id": source,
                "statement": assumption["statement"],
            }
        )
    return ignored


def _provenance(
    request: dict[str, Any],
    draft: dict[str, Any],
    known: dict[str, dict[str, Any]],
    site: dict[str, Any],
    extractor: str,
    scenario_id: str,
) -> dict[str, Any]:
    """The section 11.3 block: every cited input, every value's confidence."""
    cited = {item["source_id"] for item in draft.values()}
    cited |= {a["source_id"] for item in draft.values() for a in item.get("startx", [])}
    entries = []
    for sid, source in known.items():
        values = [
            i["confidence"]
            for i in draft.values()
            if i["source_id"] == sid and i["confidence"] is not None
        ]
        if source["kind"] == "startx":
            values.append(source["probability"])
        entries.append(
            {
                "source_id": sid,
                "source_type": source["source_type"],
                "timestamp": source["timestamp"],
                "confidence": (
                    round(min(values), 4)
                    if values
                    else (0.9 if source["kind"] == "nexus_task" else 0.5)
                ),
                "version": "",
                "modified_by": source["by"],
            }
        )
    entries.append(
        {
            "source_id": f"template:{site['site_id']}",
            "source_type": "manual_input",
            "timestamp": "",
            "confidence": 1.0,
            "version": site["template"],
            "modified_by": "SKYVAULT committed template",
        }
    )
    return {
        "scenario_id": scenario_id,
        "sources": entries,
        "timestamps": {},
        "confidence": {
            n: i["confidence"] for n, i in draft.items() if i["confidence"] is not None
        },
        "modified_by": f"SKYVAULT world generation ({extractor})",
        "input_version": request_digest(request),
        "reliability_notes": [
            "GENERATED WORLD: composed by SKYVAULT world generation from the "
            "request below; values not taken from an input are the template's.",
            *(
                f"{n}: {i['origin']} from {i['source_id']}"
                + (f" (\"{i['quote']}\")" if i["quote"] else "")
                for n, i in sorted(draft.items())
            ),
            *(
                f"cited but not used for a value: {s}"
                for s in sorted(set(known) - cited)
            ),
        ],
        "missing_data": sorted(
            n for n, i in draft.items() if i["origin"] == "template"
        ),
    }


def _assumptions(draft: dict[str, Any], threshold: float) -> dict[str, Any]:
    """The section 11.2 registry: every value not firmly from an input."""
    found, critical = [], []
    for name, item in sorted(draft.items()):
        if name in ("domain", "site"):
            continue
        conf = item["confidence"]
        weak = item["origin"] == "template" or (conf is not None and conf < threshold)
        if not weak and not item.get("startx"):
            continue
        aid = f"generated_{name}"
        found.append(
            {
                "assumption_id": aid,
                "description": (
                    f"{name} = {item['value']!r} ({item['origin']} from "
                    f"{item['source_id']})"
                ),
                "category": "generated_world",
                "value": item["value"],
                "confidence": 0.5 if conf is None else conf,
                "criticality": (
                    "high"
                    if item.get("startx") or item["alternatives"]
                    else "medium" if item["origin"] != "template" else "low"
                ),
            }
        )
        if item.get("startx") or item["alternatives"]:
            critical.append(aid)
    return {"assumptions": found, "critical_assumptions": critical}


def triggers_for(
    request: dict[str, Any],
    draft: dict[str, Any],
    known: dict[str, dict[str, Any]],
    divergence: float,
    rules: dict[str, Any],
) -> dict[str, list[str]]:
    """Every review trigger set off, with the facts that set it off."""
    threshold = rules["confidence"]["threshold"]
    fired: dict[str, list[str]] = {}
    for name, item in sorted(draft.items()):
        if item["origin"] == "template":
            continue
        if item["confidence"] is not None and item["confidence"] < threshold:
            fired.setdefault("low_confidence", []).append(
                f"{name} = {item['value']!r}: confidence {item['confidence']}"
                f" < {threshold}"
            )
        if item["source_id"] not in known and not item["source_id"].startswith("geo:"):
            fired.setdefault("missing_source", []).append(
                f"{name} = {item['value']!r} cites {item['source_id']!r}, "
                "which the request does not contain"
            )
    if request["intel"]:
        fired.setdefault("sensitive_input", []).append(
            f"EIDEN-01 intelligence: {', '.join(d['doc_id'] for d in request['intel'])}"
        )
    if request["startx_branch"]:
        fired.setdefault("sensitive_input", []).append(
            f"STARTX branch {request['startx_branch']['branch_id']}"
        )
    limit = rules["branching"]["divergence_threshold"]
    if divergence > limit:
        fired["branch_divergence"] = [
            f"pass rate differs by {divergence} between branches (> {limit})"
        ]
    return {t: fired[t] for t in TRIGGERS if t in fired}


def generate(
    data: dict[str, Any],
    model: TextModel | None = None,
    edition_id: str = "internal",
    seeds: int | None = None,
    qualified_models: set[str] | None = None,
) -> dict[str, Any]:
    """
    The generation package for a request (see the module docstring).

    qualified_models: the models whose values are not capped; None reads the
    committed benchmark report (the benchmark itself passes an empty set, so
    its runs do not depend on the report they produce).
    """
    rules = criteria()
    threshold = rules["confidence"]["threshold"]
    request = validate_request(data)
    edition = load_edition(edition_id)
    gate(request, edition)
    known = sources(request)
    retrieved = retrieve(request)

    rule = RuleExtractor()
    exchanges: list[dict[str, Any]] = []
    if model is not None:
        llm = LLMExtractor(model)
        primary, completions = llm.extract(request, retrieved)
        check: dict[str, Any] | None = rule.extract(request, retrieved)[0]
        extractor = model.model_id
        exchanges = llm.exchanges
        weights = completions[0].weights_sha256 if completions else ""
    else:
        primary, _ = rule.extract(request, retrieved)
        check, extractor, weights = None, rule.name, ""

    site, site_item = _site(request, primary, check)
    domain = site["domain"]
    names = [n for n in fields_for(domain) if n not in ("domain", "site")]
    draft, disagree = _merge(primary, check, names)
    _historical(request, site, draft)
    if model is None:
        capped = False
    elif qualified_models is None:
        capped = not qualified(model.model_id)
    else:
        capped = model.model_id not in qualified_models
    for name, item in draft.items():
        item["confidence"] = score(
            item,
            known,
            name in disagree,
            capped and item["extractor"] == extractor,
            rules["confidence"],
            _aliases(name, item["value"], site),
        )
    site_item = copy.deepcopy(site_item)
    other = _other_site(site, site_item, check)
    if other is not None:
        site_item["alternatives"] = [site["site_id"], other["site_id"]]
    site_item["confidence"] = score(
        site_item,
        known,
        other is not None,
        capped and site_item["extractor"] == extractor,
        rules["confidence"],
        _aliases("site", site_item["value"], site),
    )
    draft["site"] = site_item
    draft["domain"] = entry(
        domain,
        site_item["origin"],
        site_item["source_id"],
        site_item["quote"],
        site_item["extractor"],
    )
    draft["domain"]["confidence"] = site_item["confidence"]
    base = template_values(site)
    for name in names:
        if name not in draft and name in base:
            draft[name] = entry(base[name], "template", f"template:{site['site_id']}")
    ignored = _startx(request, site, draft)

    generation_id = f"gen_{request['request_id']}_{request_digest(request)[:8]}"
    branches, skipped = plan(
        {n: draft[n] for n in fields_for(domain) if n in draft},
        base,
        threshold,
        rules["branching"]["max_branches"],
    )
    if other is not None and check is not None:
        # the cross-check reads a different place: that world is a branch
        # too, made of the cross-check's own values for its site
        values = template_values(other)
        values.update(
            {
                n: i["value"]
                for n, i in check.items()
                if n in fields_for(other["domain"]) and n not in ("domain", "site")
            }
        )
        branch = {
            "branch_id": f"b{len(branches) + len(skipped)}",
            "changes": {"site": other["site_id"]},
            "why": "extractors_disagree_on_site",
            "source_id": check["site"]["source_id"],
            "site": other["site_id"],
            "values": values,
        }
        (
            branches if len(branches) < rules["branching"]["max_branches"] else skipped
        ).append(branch)
    seeds = seeds or rules["branching"]["seeds_per_branch"]
    purpose = (request["nexus_task"] or {}).get("text") or (
        f"Generated from {', '.join(known)}"
    )
    built: dict[str, Any] = {}
    runs: dict[str, Any] = {}
    refused: list[dict[str, Any]] = []
    for branch in branches:
        scenario_id = f"{generation_id}_{branch['branch_id']}"
        place = sites()[branch.get("site", site["site_id"])]
        try:
            spec = compose(branch["values"], place, scenario_id, purpose)
            compiled = build(spec, place["domain"])
        except GenerationError as error:
            # the base world must build; a branch that changes one value into
            # a world the builder refuses (a substation failure aimed at a
            # district) is reported, not run
            if branch["branch_id"] == "b0":
                raise
            refused.append({**branch, "refused": str(error)})
            continue
        compiled["world_contract"]["world_id"] = scenario_id
        compiled["world_contract"]["data_provenance"] = {
            "source_type": "generated",
            "source_quality": "medium" if branch["branch_id"] == "b0" else "low",
            "timestamp": "",
            "version": f"skyvault {__version__} worldgen",
        }
        provenance = _provenance(request, draft, known, place, extractor, scenario_id)
        world, scenario, again = documents(
            compiled, provenance, _assumptions(draft, threshold)
        )
        built[branch["branch_id"]] = {
            "spec": spec,
            "world": world,
            "scenario": scenario,
        }
        runs[branch["branch_id"]] = run(again, seeds)
    branches = [b for b in branches if b["branch_id"] in runs]
    comparison = compare(runs)
    fired = triggers_for(request, draft, known, comparison["divergence"], rules)
    verdict = "review" if fired else "auto"
    authorities = edition["decision_authorities"]
    package: dict[str, Any] = {
        "package_type": "world_generation",
        "generation_id": generation_id,
        "generated": True,
        "runtime_version": __version__,
        "edition": edition["edition_id"],
        "request": request,
        "retrieved": [
            {k: r[k] for k in ("doc_id", "kind", "score")} for r in retrieved
        ],
        "extractor": extractor,
        "model": (
            {
                "model_id": model.model_id,
                "weights_sha256": weights,
                "qualified": not capped,
            }
            if model is not None
            else None
        ),
        "site": site["site_id"],
        "domain": domain,
        "draft": draft,
        "ignored_assumptions": ignored,
        "branches": [
            {k: b[k] for k in b if k != "values"} | {"run": runs[b["branch_id"]]}
            for b in branches
        ],
        "branches_not_run": [
            {k: b[k] for k in b if k != "values"} for b in skipped + refused
        ],
        "comparison": comparison,
        "worlds": built,
        "verdict": verdict,
        "review": None,
    }
    if fired:
        package["review"] = {
            "package_type": "generation_review",
            "authorities": authorities,
            "triggers": list(fired),
            "facts": fired,
            "requested_decision": (
                "approve, correct or reject the generated world; where branches "
                "differ, the choice between them is yours"
            ),
            "skyvault_position": (
                "SKYVAULT generated these worlds, verified them against the world "
                "contract and the scenario grammar, and ran every branch. It does "
                "not choose between branches and does not approve its own world."
            ),
            "may_execute_final_decision": False,
        }
    package["record"] = {
        "record_id": generation_id,
        "request": request,
        "retrieved": [r["doc_id"] for r in retrieved],
        "model": package["model"],
        "extractor": extractor,
        "exchanges": exchanges,
        "draft": draft,
        "verdict": verdict,
        "corrections": [],
    }
    if edition["edition_id"] != "internal":
        package = redact(package, edition)
    return package
