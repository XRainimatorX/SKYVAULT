"""Phase 26: skyvault worldgen generate / correct / export / models."""

import json

from skyvault.cli import main


def write(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(path)


def test_generate_correct_and_export(tmp_path, capsys):
    request = write(
        tmp_path / "req.json",
        {
            "request_id": "cli",
            "nexus_task": {
                "task_id": "N1",
                "text": "Three waves of 4 low-altitude drones attack the power "
                "station, the first wave at tick 2. Run 30 ticks.",
            },
        },
    )
    out = tmp_path / "out"
    assert main(["worldgen", "generate", request, "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "verdict auto" in printed and "airspace at power_station" in printed
    records = list((out / "records").glob("*.json"))
    assert len(records) == 1
    generation = records[0].stem
    assert (out / generation / "package.json").exists()
    assert (out / generation / "world_b0.json").exists()
    library = list((out / "library" / "scenarios").rglob("v0.1.json"))
    assert len(library) == 1
    assert (
        main(
            [
                "worldgen",
                "correct",
                str(records[0]),
                "--set",
                "waves=2",
                "--by",
                "NEXUS",
                "--note",
                "two waves",
            ]
        )
        == 0
    )
    record = json.loads(records[0].read_text(encoding="utf-8"))
    assert record["corrections"][0]["changes"]["waves"] == {"from": 3, "to": 2}
    assert (
        main(
            [
                "worldgen",
                "export",
                str(out / "records"),
                "--out",
                str(tmp_path / "t.jsonl"),
            ]
        )
        == 0
    )
    assert "human_correction 0" in capsys.readouterr().out  # the rule asks no model


def test_a_refused_request_is_a_failed_command(tmp_path, capsys):
    request = write(
        tmp_path / "req.json",
        {
            "request_id": "x",
            "intel": [
                {"doc_id": "E", "text": "t", "reliability": "A", "credibility": "1"}
            ],
        },
    )
    assert (
        main(
            [
                "worldgen",
                "generate",
                request,
                "--edition",
                "commercial",
                "--out",
                str(tmp_path),
            ]
        )
        == 1
    )
    assert "does not take" in capsys.readouterr().err
    bad = write(
        tmp_path / "rec.json",
        {"draft": {"site": {"value": "junction"}}, "corrections": []},
    )
    assert (
        main(["worldgen", "correct", bad, "--set", "attacker_units=99", "--by", "N"])
        == 1
    )


def test_models_lists_the_registry(capsys):
    assert main(["worldgen", "models"]) == 0
    printed = capsys.readouterr().out
    for family in ("Qwen2.5", "Llama 3.2", "Mistral"):
        assert family in printed
