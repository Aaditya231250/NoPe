from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.offline

ROOT = Path(__file__).parents[2]
SOURCE = ROOT / "src" / "nope"
MODEL_PROVIDER_IMPORTS = {
    "anthropic",
    "azure.ai",
    "azure.identity",
    "google.generativeai",
    "openai",
}
WEB_CLIENT_IMPORTS = {
    "aiohttp",
    "http.client",
    "httpx",
    "requests",
    "urllib.request",
}


def imports_for(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module)
    return imports


def test_contracts_only_depend_on_contracts_stdlib_and_pydantic() -> None:
    for path in (SOURCE / "contracts").glob("*.py"):
        external = {
            name
            for name in imports_for(path)
            if not (
                name.startswith("nope.contracts")
                or name.startswith("pydantic")
                or name in {"__future__", "datetime", "decimal", "enum", "math", "typing"}
            )
        }
        assert external == set(), f"{path} crosses a package boundary: {sorted(external)}"


def _matches(imported: str, prefixes: set[str]) -> bool:
    return any(imported == prefix or imported.startswith(prefix + ".") for prefix in prefixes)


def test_model_sdks_are_only_imported_by_model_gateway_adapters() -> None:
    violations: dict[str, list[str]] = {}
    for path in SOURCE.rglob("*.py"):
        relative_parts = path.relative_to(SOURCE).parts
        if relative_parts[:2] == ("providers", "model"):
            continue
        forbidden = sorted(
            imported for imported in imports_for(path) if _matches(imported, MODEL_PROVIDER_IMPORTS)
        )
        if forbidden:
            violations[str(path.relative_to(ROOT))] = forbidden
    assert violations == {}


def test_http_clients_are_only_imported_by_gateway_adapters() -> None:
    violations: dict[str, list[str]] = {}
    for path in SOURCE.rglob("*.py"):
        relative_parts = path.relative_to(SOURCE).parts
        if relative_parts[:2] in {("providers", "web"), ("providers", "model")}:
            continue
        forbidden = sorted(
            imported for imported in imports_for(path) if _matches(imported, WEB_CLIENT_IMPORTS)
        )
        if forbidden:
            violations[str(path.relative_to(ROOT))] = forbidden
    assert violations == {}


def test_v1_has_no_automated_guardrail_relaxation_module() -> None:
    paths = {str(path.relative_to(SOURCE)) for path in SOURCE.rglob("*.py")}
    assert not any("remediat" in path.lower() or "relax" in path.lower() for path in paths)
