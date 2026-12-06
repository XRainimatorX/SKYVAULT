"""The language models world generation talks to (Phase 26, step AF).

Important:
Every model sits behind one interface, TextModel.complete(messages, schema,
seed) -> Completion, so a family can be swapped for another by its id alone
(imperial AI source rules, fifth rule).

load_model admits only what data/worldgen/models.json registers, and the
registry admits only a model whose weights can be downloaded, modified, run
locally, retrained and replaced (the rules' iron law). There is no closed
API client anywhere in SKYVAULT: tests/worldgen/test_guard.py fails if one
appears.

ReplayModel answers from committed recordings of real completions, keyed by
the exact prompt, so tests and acceptance run with no weights and no
network; RecordingModel writes those recordings while a real model runs.
"""

import hashlib
import json
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Protocol

DATA = Path(__file__).resolve().parents[3] / "data" / "worldgen"
REGISTRY = DATA / "models.json"
RECORDINGS = DATA / "recordings"
# what the iron law asks of a core model: all five, or it is not loaded
SOVEREIGN_PROPERTIES = (
    "downloadable",
    "modifiable",
    "runs_locally",
    "retrainable",
    "replaceable",
)


class ModelRefused(ValueError):
    """A model the registry or the imperial AI rules do not admit."""


class ReplayMiss(LookupError):
    """A prompt no recording answers."""


@dataclass
class Completion:
    """What a model answered, and which weights answered it."""

    text: str
    model_id: str
    weights_sha256: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0
    replayed: bool = False
    runtime: dict[str, str] = field(default_factory=dict)


class TextModel(Protocol):
    """The one interface every backend speaks."""

    model_id: str

    def complete(
        self,
        messages: list[dict[str, str]],
        schema: dict[str, Any],
        seed: int = 0,
    ) -> Completion: ...


def model_dir() -> Path:
    """Where weights live: SKYVAULT_MODEL_DIR, else ~/.cache/skyvault/models."""
    configured = os.environ.get("SKYVAULT_MODEL_DIR")
    if configured:
        return Path(configured)
    return Path.home() / ".cache" / "skyvault" / "models"


def registry(path: Path = REGISTRY) -> dict[str, dict[str, Any]]:
    """Every registered model by id, each checked against the iron law."""
    data = json.loads(path.read_text(encoding="utf-8"))
    models: dict[str, dict[str, Any]] = {}
    for entry in data["models"]:
        missing = [p for p in SOVEREIGN_PROPERTIES if entry.get(p) is not True]
        if missing:
            raise ModelRefused(
                f"{entry.get('model_id')!r} is not a core model: "
                f"not {', '.join(missing)} (imperial AI rules, iron law)"
            )
        models[entry["model_id"]] = entry
    return models


def weights_path(entry: dict[str, Any]) -> Path:
    """The local file a registered model's weights are kept in."""
    return model_dir() / entry["source"]["file"]


def sha256_of(path: Path) -> str:
    """The file's sha256, read in chunks (weights are gigabytes)."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def prompt_key(messages: list[dict[str, str]], schema: dict[str, Any]) -> str:
    """The recording key: the exact messages and output schema."""
    canonical = json.dumps(
        {"messages": messages, "schema": schema},
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class LlamaCppModel:
    """A registered GGUF model run locally by llama.cpp, deterministically."""

    def __init__(
        self,
        model_id: str,
        threads: int | None = None,
        verify: bool = True,
        path: Path | None = None,
    ):
        entry = registry(REGISTRY if path is None else path).get(model_id)
        if entry is None:
            raise ModelRefused(f"{model_id!r} is not in the model registry")
        self.model_id = model_id
        self.entry = entry
        self.file = weights_path(entry)
        if not self.file.exists():
            raise FileNotFoundError(
                f"{self.file} missing: run scripts/data/fetch_models.py {model_id}"
            )
        expected = entry["source"]["sha256"]
        if verify and sha256_of(self.file) != expected:
            raise ModelRefused(f"{self.file}: sha256 is not the registered one")
        self.weights_sha256 = expected
        self.threads = threads or max(1, (os.cpu_count() or 1))
        self._llama: Any = None

    def _load(self) -> Any:
        if self._llama is None:
            from llama_cpp import Llama

            self._llama = Llama(
                model_path=str(self.file),
                n_ctx=int(self.entry.get("context", 4096)),
                n_threads=self.threads,
                seed=0,
                verbose=False,
            )
        return self._llama

    def complete(
        self,
        messages: list[dict[str, str]],
        schema: dict[str, Any],
        seed: int = 0,
    ) -> Completion:
        import llama_cpp

        llama = self._load()
        started = time.perf_counter()
        answer = llama.create_chat_completion(
            messages=messages,
            response_format={"type": "json_object", "schema": schema},
            temperature=0.0,
            seed=seed,
            max_tokens=512,
        )
        usage = answer.get("usage") or {}
        return Completion(
            text=answer["choices"][0]["message"]["content"] or "",
            model_id=self.model_id,
            weights_sha256=self.weights_sha256,
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            seconds=round(time.perf_counter() - started, 3),
            runtime={"llama_cpp_python": llama_cpp.__version__},
        )


class ReplayModel:
    """Answers from recordings of a real model's completions."""

    def __init__(self, model_id: str, recordings: Path = RECORDINGS):
        self.model_id = model_id
        self.folder = recordings / model_id

    def complete(
        self,
        messages: list[dict[str, str]],
        schema: dict[str, Any],
        seed: int = 0,
    ) -> Completion:
        key = prompt_key(messages, schema)
        path = self.folder / f"{key}.json"
        if not path.exists():
            raise ReplayMiss(f"{self.model_id}: no recording for prompt {key[:12]}")
        record = json.loads(path.read_text(encoding="utf-8"))
        completion = Completion(**record["completion"])
        completion.replayed = True
        return completion


class RecordingModel:
    """
    Runs a model and keeps every completion as a replayable recording.

    A prompt already recorded is answered from its recording, so a long run
    that stops can start again where it stopped.
    """

    def __init__(self, inner: TextModel, recordings: Path = RECORDINGS):
        self.inner = inner
        self.model_id = inner.model_id
        self.folder = recordings / inner.model_id

    def complete(
        self,
        messages: list[dict[str, str]],
        schema: dict[str, Any],
        seed: int = 0,
    ) -> Completion:
        key = prompt_key(messages, schema)
        if (self.folder / f"{key}.json").exists():
            return ReplayModel(self.model_id, self.folder.parent).complete(
                messages, schema, seed
            )
        completion = self.inner.complete(messages, schema, seed)
        self.folder.mkdir(parents=True, exist_ok=True)
        record = {
            "key": key,
            "seed": seed,
            "messages": messages,
            "schema": schema,
            "completion": asdict(completion),
        }
        (self.folder / f"{key}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return completion


def load_model(model_id: str, replay: bool | None = None) -> TextModel:
    """
    The model registered as model_id.

    replay=True answers from recordings, False runs the weights, None runs
    the weights when they are present and replays otherwise.
    """
    entry = registry().get(model_id)
    if entry is None:
        raise ModelRefused(f"{model_id!r} is not in the model registry")
    if replay is None:
        replay = not weights_path(entry).exists()
    if replay:
        return ReplayModel(model_id)
    return LlamaCppModel(model_id)
