from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any, NoReturn

import typer


def emit_json(payload: Mapping[str, Any]) -> None:
    """Emit one deterministic, machine-readable JSON record."""

    typer.echo(json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True))


def fail(message: str, *, code: int = 1) -> NoReturn:
    """Return a controlled CLI failure without echoing exception or input details."""

    typer.echo(f"FAILED: {message}", err=True)
    raise typer.Exit(code=code)
