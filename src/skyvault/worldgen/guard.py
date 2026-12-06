"""The imperial AI rules as a check: no closed API under SKYVAULT's core.

Important:
First rule: OpenAI, Claude, Gemini and their like may be tried, never built
on. closed_api_uses scans Python sources for an import of a closed model
API's client library, and any text file for a closed model API's host;
closed_api_dependencies scans pyproject.toml. tests/worldgen/test_guard.py
runs both over src/ and the project and fails on any hit; acceptance runs
them again (world_generation).
"""

import ast
import re
from pathlib import Path

# client libraries whose only purpose is a hosted, closed model API
CLOSED_CLIENTS = (
    "openai",
    "anthropic",
    "google.generativeai",
    "google.genai",
    "google.ai.generativelanguage",
    "vertexai",
    "cohere",
    "mistralai",
    "groq",
    "together",
    "fireworks",
    "replicate",
    "ai21",
    "voyageai",
    "boto3.bedrock",
    "langchain_openai",
    "langchain_anthropic",
    "langchain_google_genai",
    "litellm",
)
CLOSED_HOSTS = (
    "api.openai.com",
    "api.anthropic.com",
    "generativelanguage.googleapis.com",
    "aiplatform.googleapis.com",
    "api.cohere.ai",
    "api.cohere.com",
    "api.mistral.ai",
    "api.groq.com",
    "api.together.xyz",
    "bedrock-runtime",
    "openai.azure.com",
)
PACKAGES = {name.split(".")[0].replace("_", "-") for name in CLOSED_CLIENTS} | {
    "google-generativeai",
    "google-genai",
    "langchain-openai",
    "langchain-anthropic",
    "langchain-google-genai",
}
# a pip requirement's name: everything before a version, extra or marker
REQUIREMENT = re.compile(r"""["']\s*([A-Za-z0-9][A-Za-z0-9._-]*)""")


def _closed(module: str) -> bool:
    return any(
        module == client or module.startswith(client + ".") for client in CLOSED_CLIENTS
    )


def imports_in(source: str) -> list[str]:
    """Every module a Python source imports."""
    names: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.append(node.module)
            names.extend(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def closed_api_uses(root: Path) -> list[str]:
    """'path: what' for every closed API import or host under root."""
    hits: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        if path.suffix not in {".py", ".json", ".toml", ".yaml", ".yml", ".txt"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if path.suffix == ".py":
            named = {m for m in imports_in(text) if _closed(m)}
            # `from x import y` reads as x and x.y: report the shortest
            for module in sorted(named):
                if not any(module.startswith(o + ".") for o in named if o != module):
                    hits.append(f"{path}: imports {module}")
        if path.name == "guard.py":
            continue  # this file lists the hosts it looks for
        for host in CLOSED_HOSTS:
            if host in text:
                hits.append(f"{path}: names {host}")
    return hits


def closed_api_dependencies(pyproject: Path) -> list[str]:
    """Every closed API client pyproject.toml asks to install."""
    hits: list[str] = []
    for name in REQUIREMENT.findall(pyproject.read_text(encoding="utf-8")):
        normalised = name.lower().replace("_", "-")
        if normalised in PACKAGES:
            hits.append(f"{pyproject}: depends on {name}")
    return hits
