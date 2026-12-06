"""Phase 26: the model layer: registry, iron law, swap, replay."""

import json

import pytest

from skyvault.worldgen import models
from skyvault.worldgen.models import (
    SOVEREIGN_PROPERTIES,
    Completion,
    LlamaCppModel,
    ModelRefused,
    RecordingModel,
    ReplayMiss,
    ReplayModel,
    load_model,
    prompt_key,
    registry,
)


class Fake:
    model_id = "fake"

    def __init__(self, text='{"a": 1}'):
        self.text = text
        self.calls = 0

    def complete(self, messages, schema, seed=0):
        self.calls += 1
        return Completion(text=self.text, model_id="fake", weights_sha256="0" * 64)


def test_three_families_from_three_organisations_and_countries():
    entries = registry().values()
    assert len({e["family"] for e in entries}) >= 3
    assert len({e["organisation"] for e in entries}) >= 3
    assert len({e["country"] for e in entries}) >= 3
    for entry in entries:
        assert all(entry[p] is True for p in SOVEREIGN_PROPERTIES)
        assert len(entry["source"]["sha256"]) == 64
        assert entry["source"]["url"].endswith(entry["source"]["file"])
        assert entry["license"]


def test_the_iron_law_refuses_a_model_that_cannot_run_locally(tmp_path):
    data = json.loads(models.REGISTRY.read_text(encoding="utf-8"))
    data["models"][0]["runs_locally"] = False
    path = tmp_path / "models.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ModelRefused, match="runs_locally"):
        registry(path)
    del data["models"][0]["runs_locally"]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ModelRefused, match="iron law"):
        registry(path)


def test_an_unregistered_model_is_refused():
    with pytest.raises(ModelRefused):
        load_model("gpt-4o")
    with pytest.raises(ModelRefused):
        LlamaCppModel("claude")


def test_weights_live_outside_the_repository(monkeypatch, tmp_path):
    monkeypatch.setenv("SKYVAULT_MODEL_DIR", str(tmp_path))
    assert models.model_dir() == tmp_path
    monkeypatch.delenv("SKYVAULT_MODEL_DIR")
    assert models.model_dir().parts[-3:] == (".cache", "skyvault", "models")


def test_missing_or_altered_weights_are_refused(monkeypatch, tmp_path):
    monkeypatch.setenv("SKYVAULT_MODEL_DIR", str(tmp_path))
    model_id = "qwen2.5-1.5b-instruct-q4km"
    with pytest.raises(FileNotFoundError, match="fetch_models"):
        LlamaCppModel(model_id)
    entry = registry()[model_id]
    (tmp_path / entry["source"]["file"]).write_bytes(b"not the weights")
    with pytest.raises(ModelRefused, match="sha256"):
        LlamaCppModel(model_id)


def test_without_weights_a_model_replays(monkeypatch, tmp_path):
    monkeypatch.setenv("SKYVAULT_MODEL_DIR", str(tmp_path))
    for model_id in registry():
        model = load_model(model_id)
        assert isinstance(model, ReplayModel)
        assert model.model_id == model_id


def test_a_recording_replays_exactly(tmp_path):
    messages = [{"role": "user", "content": "兩波無人機"}]
    schema = {"type": "object"}
    inner = Fake('{"waves": {"value": 2}}')
    first = RecordingModel(inner, tmp_path).complete(messages, schema)
    again = ReplayModel("fake", tmp_path).complete(messages, schema)
    assert again.text == first.text
    assert again.replayed and not first.replayed
    assert inner.calls == 1
    # a run that starts again does not ask the model what it already answered
    RecordingModel(inner, tmp_path).complete(messages, schema)
    assert inner.calls == 1
    saved = json.loads(
        (tmp_path / "fake" / f"{prompt_key(messages, schema)}.json").read_text(
            encoding="utf-8"
        )
    )
    assert saved["messages"] == messages


def test_a_prompt_nobody_recorded_is_a_miss(tmp_path):
    with pytest.raises(ReplayMiss):
        ReplayModel("fake", tmp_path).complete([{"role": "user", "content": "x"}], {})


def test_the_prompt_key_depends_on_every_word_and_the_schema():
    a = prompt_key([{"role": "user", "content": "a"}], {"type": "object"})
    assert a == prompt_key([{"role": "user", "content": "a"}], {"type": "object"})
    assert a != prompt_key([{"role": "user", "content": "b"}], {"type": "object"})
    assert a != prompt_key([{"role": "user", "content": "a"}], {"type": "array"})


def test_every_recorded_model_is_registered():
    known = set(registry())
    folders = [p.name for p in models.RECORDINGS.iterdir() if p.is_dir()]
    assert set(folders) <= known
    for folder in folders:
        for path in (models.RECORDINGS / folder).glob("*.json"):
            record = json.loads(path.read_text(encoding="utf-8"))
            completion = record["completion"]
            assert completion["model_id"] == folder
            assert (
                completion["weights_sha256"] == registry()[folder]["source"]["sha256"]
            )
            assert path.stem == prompt_key(record["messages"], record["schema"])
