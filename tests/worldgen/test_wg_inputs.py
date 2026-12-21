"""Phase 26: the four inputs, the edition gate, and retrieval."""

import pytest
from pydantic import ValidationError

from skyvault.editions.manifest import load_edition
from skyvault.worldgen.request import (
    RequestRefused,
    gate,
    request_digest,
    sources,
    validate_request,
)
from skyvault.worldgen.retrieval import Document, Index, index, retrieve, tokens

FULL = {
    "request_id": "r1",
    "nexus_task": {"task_id": "NEXUS-1", "text": "Seize the bridge with 8 soldiers."},
    "intel": [
        {
            "doc_id": "EIDEN-1",
            "text": "敵軍約 6 人",
            "reliability": "B",
            "credibility": "2",
        }
    ],
    "real_data": [
        {"kind": "geo_site", "id": "gettysburg"},
        {"kind": "historical", "dataset": "cdb90", "record": "199"},
    ],
    "startx_branch": {
        "branch_id": "STARTX-9",
        "assumptions": [
            {
                "assumption_id": "A1",
                "statement": "reinforced",
                "field": "defender_units",
                "value": 10,
                "probability": 0.3,
            }
        ],
    },
}


def test_every_input_becomes_a_source_with_its_section_11_3_type():
    known = sources(validate_request(FULL))
    assert {sid: s["source_type"] for sid, s in known.items()} == {
        "NEXUS-1": "manual_input",
        "EIDEN-1": "EIDEN_01",
        "geo:gettysburg": "external_data",
        "history:cdb90:199": "historical_record",
        "STARTX-9:A1": "STARTX",
    }


def test_a_request_needs_an_input_and_known_fields():
    with pytest.raises(RequestRefused, match="no input"):
        validate_request({"request_id": "empty"})
    bad = {
        **FULL,
        "startx_branch": {
            "branch_id": "S",
            "assumptions": [
                {
                    "assumption_id": "A",
                    "statement": "x",
                    "field": "nukes",
                    "value": 1,
                    "probability": 0.5,
                }
            ],
        },
    }
    with pytest.raises(RequestRefused, match="not a draft field"):
        validate_request(bad)
    with pytest.raises(ValidationError):
        validate_request({**FULL, "intel": [{**FULL["intel"][0], "reliability": "Z"}]})
    with pytest.raises(ValidationError):
        validate_request({**FULL, "surprise": 1})


def test_the_internal_edition_takes_everything():
    gate(validate_request(FULL), load_edition("internal"))


def test_the_commercial_edition_refuses_internal_systems():
    commercial = load_edition("commercial")
    with pytest.raises(RequestRefused) as refused:
        gate(validate_request(FULL), commercial)
    message = str(refused.value)
    assert "NEXUS task" in message and "EIDEN-01" in message and "STARTX" in message
    customer = {
        "request_id": "c",
        "nexus_task": {
            "task_id": "T1",
            "text": "Flood in the Harbor",
            "issued_by": "customer",
        },
    }
    gate(validate_request(customer), commercial)


def test_the_digest_is_stable_and_specific():
    a = validate_request(FULL)
    assert request_digest(a) == request_digest(validate_request(FULL))
    other = validate_request({**FULL, "request_id": "r2"})
    assert request_digest(a) != request_digest(other)


def test_tokens_split_latin_words_and_cjk_pairs():
    assert tokens("Gettysburg 1863") == ["gettysburg", "1863"]
    assert tokens("山脊") == ["山", "脊", "山脊"]


def test_bm25_on_a_worked_example():
    small = Index(
        [Document("a", "x", "bridge bridge river"), Document("b", "x", "river town")]
    )
    ranked = small.search("bridge")
    assert [d.doc_id for d, _ in ranked] == ["a"]
    # idf = ln(1 + (2 - 1 + 0.5) / (1 + 0.5)) = ln 2; tf 2, length 3, average 2.5
    expected = 0.6931471805599453 * 2 * 2.5 / (2 + 1.5 * (0.25 + 0.75 * 3 / 2.5))
    assert ranked[0][1] == pytest.approx(expected)


def test_retrieval_finds_the_site_and_the_battle_from_the_words():
    request = validate_request(
        {
            "request_id": "g",
            "nexus_task": {
                "task_id": "N",
                "text": "Re-run Gettysburg 1863 on Cemetery Ridge",
            },
        }
    )
    found = retrieve(request)
    sites = [r["doc_id"] for r in found if r["kind"] == "site"]
    assert sites[0] == "site:gettysburg"
    battles = [r["doc_id"] for r in found if r["kind"] == "history"]
    assert "history:cdb90:199" in battles


def test_retrieval_reads_traditional_chinese():
    request = validate_request(
        {
            "request_id": "z",
            "nexus_task": {"task_id": "N", "text": "攻佔山脊上的敵軍陣地"},
        }
    )
    assert retrieve(request)[0]["doc_id"] == "site:mountain"


def test_the_index_holds_sites_specs_and_history():
    kinds = {d.kind for d in index().documents}
    assert kinds == {"site", "spec", "history"}
    assert len(index().documents) > 4000
