"""Phase 26: every term of the registered confidence formula, by hand."""

import pytest

from skyvault.worldgen.confidence import (
    criteria,
    normalise,
    quote_says,
    quote_verified,
    score,
)
from skyvault.worldgen.draft import entry

KNOWN = {
    "NEXUS-1": {"kind": "nexus_task", "text": "Seize the junction with 12 soldiers."},
    "EIDEN-B2": {
        "kind": "intel",
        "text": "敵軍約 6 人",
        "reliability": "B",
        "credibility": "2",
    },
    "EIDEN-D4": {
        "kind": "intel",
        "text": "between 4 and 7 hostiles",
        "reliability": "D",
        "credibility": "4",
    },
    "STARTX-1:A1": {"kind": "startx", "text": "reinforced", "probability": 0.3},
}


def test_a_verified_nexus_value_is_point_nine():
    item = entry(12, "extracted", "NEXUS-1", "12 soldiers")
    assert score(item, KNOWN) == 0.9


def test_intelligence_takes_the_admiralty_code():
    item = entry(6, "extracted", "EIDEN-B2", "敵軍約6人")  # spacing differs
    assert score(item, KNOWN) == pytest.approx(0.85 * 0.9)


def test_a_range_halves_and_low_grades_multiply():
    item = entry(
        4, "extracted", "EIDEN-D4", "between 4 and 7 hostiles", alternatives=[4, 7]
    )
    assert score(item, KNOWN) == pytest.approx(0.5 * 0.5 * 0.5)


def test_a_quote_nobody_wrote_is_point_three():
    item = entry(12, "extracted", "NEXUS-1", "a platoon of 12")
    assert score(item, KNOWN) == 0.3


def test_a_quote_that_does_not_say_the_value_is_point_three():
    # the sentence is in the source, but it says 12, not 9
    item = entry(9, "extracted", "NEXUS-1", "Seize the junction with 12 soldiers.")
    assert score(item, KNOWN) == 0.3
    item = entry("defensive", "extracted", "NEXUS-1", "Seize the junction")
    assert score(item, KNOWN) == 0.3


def test_disagreement_and_the_cap():
    item = entry(12, "extracted", "NEXUS-1", "12 soldiers")
    assert score(item, KNOWN, disagree=True) == pytest.approx(0.63)
    assert score(item, KNOWN, capped=True) == 0.5
    assert score(item, KNOWN, disagree=True, capped=True) == 0.5


def test_structured_origins():
    assert score(entry(10, "startx", "STARTX-1:A1"), KNOWN) == 0.3
    assert score(entry(7, "real_data", "history:cdb90:199"), KNOWN) == 0.9
    assert score(entry(25, "template", "template:junction"), KNOWN) is None
    assert score(entry(25, "extracted", "NEXUS-404", "25"), KNOWN) == 0.0


def test_quotes_are_compared_without_case_or_spacing():
    assert normalise(" A  b\nC ") == "abc"
    assert quote_verified("敵軍約 6 人", "偵察回報：山脊頂端有敵軍約6人")
    assert not quote_verified("", "anything")


def test_what_a_quote_says():
    assert quote_says(3, "Three waves")
    assert quote_says(2, "兩波無人機")
    assert quote_says(0.7, "severity 0.7")
    assert not quote_says(0.7, "severity 0.5")
    assert quote_says("delay", "a delaying action")
    assert quote_says("hold", "任務為死守陣地")
    assert quote_says(
        "sub_center", "the Old Center substation", ("Old Center substation",)
    )
    assert not quote_says("harbor", "the Old Center", ("Harbor",))
    assert not quote_says(True, "true")


def test_the_formula_is_the_registered_one():
    rules = criteria()["confidence"]
    assert rules["threshold"] == 0.6
    assert rules["quote_not_verified"] == 0.3
