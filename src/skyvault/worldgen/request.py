"""What a world is generated from: the four inputs (Phase 26, step AG).

Important:
A generation request carries any of:

    nexus_task     NEXUS's natural-language task          §11.3 manual_input
    intel          EIDEN-01 documents with an Admiralty   §11.3 EIDEN_01
                   reliability (A-F) and credibility (1-6)
    real_data      Phase 24 records: a GIS site, a        §11.3 external_data /
                   historical record                      historical_record
    startx_branch  a STARTX strategic branch: assumptions §11.3 STARTX
                   that set draft fields with a probability

The edition decides which inputs it takes: an input from a system the
edition does not mount (commercial mounts none) is refused, never dropped
silently. A commercial customer's own task arrives as nexus_task with
issued_by "customer".
"""

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..editions.manifest import allows
from .draft import FIELDS


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NexusTask(_Strict):
    task_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    issued_at: str = ""
    issued_by: str = "NEXUS"


class IntelDocument(_Strict):
    doc_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    reported_at: str = ""
    reliability: Literal["A", "B", "C", "D", "E", "F"]
    credibility: Literal["1", "2", "3", "4", "5", "6"]


class RealData(_Strict):
    kind: Literal["geo_site", "historical"]
    id: str | None = None
    dataset: str | None = None
    record: str | None = None


class StartxAssumption(_Strict):
    assumption_id: str = Field(min_length=1)
    statement: str = Field(min_length=1)
    field: str
    value: Any
    probability: float = Field(ge=0.0, le=1.0)


class StartxBranch(_Strict):
    branch_id: str = Field(min_length=1)
    parent: str = ""
    assumptions: list[StartxAssumption] = Field(default_factory=list)


class GenerationRequest(_Strict):
    request_id: str = Field(min_length=1)
    domain_hint: str | None = None
    nexus_task: NexusTask | None = None
    intel: list[IntelDocument] = Field(default_factory=list)
    real_data: list[RealData] = Field(default_factory=list)
    startx_branch: StartxBranch | None = None


class RequestRefused(ValueError):
    """A request the edition does not take, or one with nothing in it."""


def validate_request(data: dict[str, Any]) -> dict[str, Any]:
    """The request, validated; RequestRefused for an empty or broken one."""
    request = GenerationRequest.model_validate(data).model_dump()
    if not (
        request["nexus_task"]
        or request["intel"]
        or request["real_data"]
        or request["startx_branch"]
    ):
        raise RequestRefused(f"{request['request_id']}: the request has no input")
    branch = request["startx_branch"]
    for assumption in branch["assumptions"] if branch else []:
        if assumption["field"] not in FIELDS:
            raise RequestRefused(
                f"STARTX assumption {assumption['assumption_id']} sets "
                f"{assumption['field']!r}, which is not a draft field"
            )
    return request


def gate(request: dict[str, Any], edition: dict[str, Any]) -> None:
    """RequestRefused when the edition does not take one of the inputs."""
    needs: list[tuple[str, str]] = []
    task = request["nexus_task"]
    if task and task["issued_by"] == "NEXUS":
        needs.append(("NEXUS", "a NEXUS task"))
    if request["intel"]:
        needs.append(("EIDEN_01", "EIDEN-01 intelligence"))
    if request["startx_branch"]:
        needs.append(("STARTX", "a STARTX branch"))
    refused = [what for system, what in needs if not allows(edition, "system", system)]
    if refused:
        raise RequestRefused(
            f"the {edition['edition_id']} edition does not take " + ", ".join(refused)
        )


def sources(request: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Every input a value may cite, by source id, with its text."""
    found: dict[str, dict[str, Any]] = {}
    task = request["nexus_task"]
    if task:
        found[task["task_id"]] = {
            "kind": "nexus_task",
            "source_type": "manual_input",
            "text": task["text"],
            "timestamp": task["issued_at"],
            "by": task["issued_by"],
        }
    for doc in request["intel"]:
        found[doc["doc_id"]] = {
            "kind": "intel",
            "source_type": "EIDEN_01",
            "text": doc["text"],
            "timestamp": doc["reported_at"],
            "by": "EIDEN-01",
            "reliability": doc["reliability"],
            "credibility": doc["credibility"],
        }
    for record in request["real_data"]:
        if record["kind"] == "geo_site":
            key = f"geo:{record['id']}"
            found[key] = {
                "kind": "real_data",
                "source_type": "external_data",
                "text": "",
                "timestamp": "",
                "by": "Phase 24 GIS",
                "ref": record,
            }
        else:
            key = f"history:{record['dataset']}:{record['record']}"
            found[key] = {
                "kind": "real_data",
                "source_type": "historical_record",
                "text": "",
                "timestamp": "",
                "by": "Phase 24 historical data",
                "ref": record,
            }
    branch = request["startx_branch"]
    for assumption in branch["assumptions"] if branch else []:
        key = f"{branch['branch_id']}:{assumption['assumption_id']}"
        found[key] = {
            "kind": "startx",
            "source_type": "STARTX",
            "text": assumption["statement"],
            "timestamp": "",
            "by": "STARTX",
            "probability": assumption["probability"],
        }
    return found


def request_digest(request: dict[str, Any]) -> str:
    """A short, stable id for exactly this request."""
    canonical = json.dumps(request, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
