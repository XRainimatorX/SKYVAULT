"""Phase 26: the imperial AI rules' first rule as a failing test.

No closed model API (OpenAI, Claude, Gemini and their like) may sit under
SKYVAULT's core: not as an import, not as a host, not as a dependency.
"""

from pathlib import Path

from skyvault.worldgen.guard import (
    closed_api_dependencies,
    closed_api_uses,
    imports_in,
)

ROOT = Path(__file__).resolve().parents[2]


def test_the_core_uses_no_closed_model_api():
    assert closed_api_uses(ROOT / "src") == []
    assert closed_api_uses(ROOT / "data" / "worldgen") == []


def test_skyvault_depends_on_no_closed_model_api():
    assert closed_api_dependencies(ROOT / "pyproject.toml") == []


def test_the_guard_catches_an_import(tmp_path):
    (tmp_path / "a.py").write_text("import openai\n", encoding="utf-8")
    (tmp_path / "b.py").write_text(
        "from anthropic import Anthropic\n", encoding="utf-8"
    )
    (tmp_path / "c.py").write_text(
        "import google.generativeai as g\n", encoding="utf-8"
    )
    (tmp_path / "d.py").write_text("from google import genai\n", encoding="utf-8")
    hits = closed_api_uses(tmp_path)
    assert len(hits) == 4
    assert any("openai" in h for h in hits)
    assert any("google.genai" in h for h in hits)


def test_the_guard_catches_a_host(tmp_path):
    (tmp_path / "client.py").write_text(
        'URL = "https://api.openai.com/v1/chat/completions"\n', encoding="utf-8"
    )
    (tmp_path / "settings.json").write_text(
        '{"endpoint": "https://api.anthropic.com/v1/messages"}', encoding="utf-8"
    )
    assert len(closed_api_uses(tmp_path)) == 2


def test_the_guard_catches_a_dependency(tmp_path):
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text(
        'dependencies = [\n  "pydantic>=2",\n  "openai>=1.0",\n'
        '  "google-generativeai",\n]\n',
        encoding="utf-8",
    )
    hits = closed_api_dependencies(pyproject)
    assert len(hits) == 2


def test_an_open_runtime_is_not_a_closed_api(tmp_path):
    (tmp_path / "ok.py").write_text(
        "from llama_cpp import Llama\nimport openpyxl\nimport cohere_like\n",
        encoding="utf-8",
    )
    assert closed_api_uses(tmp_path) == []


def test_relative_imports_are_not_read_as_packages():
    assert imports_in("from . import openai\n") == []
