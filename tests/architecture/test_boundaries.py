from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.offline

ROOT = Path(__file__).parents[2]
SOURCE = ROOT / "src" / "nope"
FORBIDDEN_DIRECT_IMPORTS = {
    "anthropic",
    "azure.ai",
    "azure.identity",
    "google.generativeai",
    "httpx",
    "openai",
    "requests",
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


def test_provider_sdks_are_not_imported_outside_gateway_adapters() -> None:
    violations: dict[str, list[str]] = {}
    for path in SOURCE.rglob("*.py"):
        if "gateways" in path.parts:
            continue
        forbidden = sorted(
            imported
            for imported in imports_for(path)
            if any(
                imported == prefix or imported.startswith(prefix + ".")
                for prefix in FORBIDDEN_DIRECT_IMPORTS
            )
        )
        if forbidden:
            violations[str(path.relative_to(ROOT))] = forbidden
    assert violations == {}


def test_v1_has_no_automated_guardrail_relaxation_module() -> None:
    paths = {str(path.relative_to(SOURCE)) for path in SOURCE.rglob("*.py")}
    assert not any("remediat" in path.lower() or "relax" in path.lower() for path in paths)
