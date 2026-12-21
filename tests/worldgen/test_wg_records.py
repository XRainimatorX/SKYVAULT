"""Phase 26: generations and corrections as fine-tuning data."""

import json

import pytest

from skyvault.worldgen.records import (
    correct,
    corrected_values,
    examples,
    export_jsonl,
    label,
)


def record(verdict="auto"):
    exchange = {
        "messages": [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "u"},
        ],
        "schema": {"required": ["attacker_units", "defender_units"]},
        "completion": '{"attacker_units": {"value": 9}}',
        "seconds": 1.0,
    }
    return {
        "record_id": "gen_x",
        "model": {"model_id": "m", "weights_sha256": "0"},
        "draft": {
            "site": {
                "value": "junction",
                "quote": "bridge",
                "source_id": "N",
                "alternatives": [],
            },
            "attacker_units": {
                "value": 9,
                "quote": "9 soldiers",
                "source_id": "N",
                "alternatives": [],
            },
        },
        "exchanges": [exchange],
        "verdict": verdict,
        "corrections": [],
    }


def test_an_automatic_world_teaches_the_model_its_own_answer():
    found = examples(record("auto"))
    assert label(record("auto")) == "auto_accepted"
    assert found[0]["messages"][-1] == {
        "role": "assistant",
        "content": '{"attacker_units": {"value": 9}}',
    }


def test_a_correction_is_validated_and_kept_with_who_made_it():
    corrected = correct(
        record("review"),
        {"attacker_units": 12},
        by="NEXUS",
        note="the platoon is twelve",
    )
    assert corrected["corrections"] == [
        {
            "by": "NEXUS",
            "note": "the platoon is twelve",
            "changes": {"attacker_units": {"from": 9, "to": 12}},
        }
    ]
    assert corrected_values(corrected)["attacker_units"] == 12
    assert label(corrected) == "human_correction"
    target = json.loads(examples(corrected)[0]["messages"][-1]["content"])
    assert target["attacker_units"] == {
        "value": 12,
        "quote": "",
        "source": "",
        "alternatives": [],
    }
    assert target["defender_units"]["value"] is None
    with pytest.raises(ValueError, match="not a value"):
        correct(record(), {"attacker_units": 99}, by="NEXUS")
    with pytest.raises(ValueError, match="names who"):
        correct(record(), {"attacker_units": 3}, by="")


def test_export_leaves_out_what_nobody_decided(tmp_path):
    folder = tmp_path / "records"
    folder.mkdir()
    (folder / "a.json").write_text(json.dumps(record("auto")), encoding="utf-8")
    (folder / "b.json").write_text(json.dumps(record("review")), encoding="utf-8")
    fixed = correct(record("review"), {"attacker_units": 8}, by="SOVEREIGN")
    (folder / "c.json").write_text(json.dumps(fixed), encoding="utf-8")
    out = tmp_path / "train.jsonl"
    counts = export_jsonl(folder, out)
    assert counts == {"human_correction": 1, "auto_accepted": 1, "unreviewed": 0}
    lines = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert {line["label"] for line in lines} == {"auto_accepted", "human_correction"}
    assert all(line["messages"][-1]["role"] == "assistant" for line in lines)
    counts = export_jsonl(folder, out, include_unreviewed=True)
    assert counts["unreviewed"] == 1
