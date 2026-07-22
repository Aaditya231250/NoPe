from __future__ import annotations

import json

import typer

from nope.config.defaults import ResolvedSafetySettings

app = typer.Typer(no_args_is_help=True, help="NoPe local campaign engine.")


@app.callback()
def main() -> None:
    """NoPe local campaign engine."""


@app.command()
def doctor(
    assert_no_paid_ai: bool = typer.Option(False, "--assert-no-paid-ai"),
    assert_submit_disabled: bool = typer.Option(False, "--assert-submit-disabled"),
) -> None:
    """Inspect resolved safety settings and fail when requested invariants do not hold."""

    settings = ResolvedSafetySettings.from_environment()
    failures: list[str] = []
    if assert_no_paid_ai and settings.model_provider != "mock":
        failures.append("MODEL_PROVIDER must resolve to mock")
    if assert_submit_disabled and settings.submission_enabled:
        failures.append("SUBMISSION_ENABLED must resolve to false")

    typer.echo(json.dumps(settings.model_dump(mode="json"), sort_keys=True))
    if failures:
        for failure in failures:
            typer.echo(f"FAILED: {failure}", err=True)
        raise typer.Exit(code=1)
