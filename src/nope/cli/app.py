from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import sqlalchemy as sa
import typer

from nope.branding import PRODUCT_TITLE
from nope.cli.campaign import campaign_app
from nope.cli.candidate import candidate_app
from nope.cli.discovery import discovery_app
from nope.cli.doctor import doctor_payload
from nope.cli.email import email_app
from nope.cli.inspection import ledger_app, release_app
from nope.cli.model import model_app
from nope.cli.pilot import pilot_app
from nope.cli.safety import safety_app
from nope.cli.shadow import shadow_app
from nope.config.loader import ConfigurationLoadError, load_settings
from nope.contracts.enums import RuntimeMode
from nope.persistence.engine import DEFAULT_DATABASE_URL, create_sqlite_engine, migrate_database
from nope.reporting.export import generate_reports
from nope.runtime.vertical_slice import run_offline_vertical_slice

app = typer.Typer(
    no_args_is_help=True,
    help=f"{PRODUCT_TITLE}: high-throughput job application campaign engine.",
)
DEFAULT_REPORT_OUTPUT = Path("artifacts/report")
DEFAULT_OFFLINE_OUTPUT = Path("artifacts/offline-run")
app.add_typer(candidate_app, name="candidate")
app.add_typer(campaign_app, name="campaign")
app.add_typer(discovery_app, name="discovery")
app.add_typer(email_app, name="email")
app.add_typer(ledger_app, name="ledger")
app.add_typer(model_app, name="model")
app.add_typer(pilot_app, name="pilot")
app.add_typer(release_app, name="release")
app.add_typer(safety_app, name="safety")
app.add_typer(shadow_app, name="shadow")


@app.callback()
def main() -> None:
    """Run the Networked Opportunity Pipeline Engine."""


class _SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


@app.command("run")
def run_campaign(
    mode: Annotated[RuntimeMode, typer.Option("--mode")] = RuntimeMode.OFFLINE_FIXTURE,
    output: Annotated[Path, typer.Option("--output")] = DEFAULT_OFFLINE_OUTPUT,
    database_url: Annotated[str | None, typer.Option("--database-url")] = None,
    config: Annotated[Path | None, typer.Option("--config", exists=True, dir_okay=False)] = None,
) -> None:
    """Run the deterministic, network-blocked offline campaign proof."""

    if mode is not RuntimeMode.OFFLINE_FIXTURE:
        typer.echo(
            "FAILED: only offline_fixture is enabled in nope run; "
            "use the separately guarded mode command",
            err=True,
        )
        raise typer.Exit(code=2)
    try:
        settings = load_settings(config)
    except ConfigurationLoadError as error:
        typer.echo(f"FAILED: {error}", err=True)
        raise typer.Exit(code=1) from error
    safety = settings.safety()
    if any(
        (
            safety.model_provider != "mock",
            safety.web_provider != "fixture",
            safety.submission_enabled,
            safety.external_network_enabled,
        )
    ):
        typer.echo(
            "FAILED: offline run requires mock/fixture/no-network/no-submit settings",
            err=True,
        )
        raise typer.Exit(code=2)
    if output.exists():
        typer.echo("FAILED: output path already exists; choose a new --output", err=True)
        raise typer.Exit(code=2)
    output.mkdir(parents=True, mode=0o700)
    resolved_database_url = database_url or f"sqlite:///{(output / 'nope.db').resolve()}"
    migrate_database(resolved_database_url)
    engine = create_sqlite_engine(resolved_database_url)
    try:
        result = asyncio.run(run_offline_vertical_slice(engine, output, _SystemClock()))
    finally:
        engine.dispose()
    typer.echo(
        json.dumps(
            {
                "database_url": resolved_database_url,
                **result.model_dump(mode="json"),
            },
            sort_keys=True,
        )
    )


@app.command()
def doctor(
    assert_no_paid_ai: Annotated[bool, typer.Option("--assert-no-paid-ai")] = False,
    assert_submit_disabled: Annotated[bool, typer.Option("--assert-submit-disabled")] = False,
    assert_schema_current: Annotated[bool, typer.Option("--assert-schema-current")] = False,
    config: Annotated[Path | None, typer.Option("--config", exists=True, dir_okay=False)] = None,
    database_url: Annotated[str | None, typer.Option("--database-url")] = None,
) -> None:
    """Inspect resolved safety settings and fail when requested invariants do not hold."""

    try:
        settings = load_settings(config)
    except ConfigurationLoadError as error:
        typer.echo(f"FAILED: {error}", err=True)
        raise typer.Exit(code=1) from error
    payload = doctor_payload(settings, database_url=database_url)
    failures: list[str] = []
    if assert_no_paid_ai and settings.model_provider != "mock":
        failures.append("MODEL_PROVIDER must resolve to mock")
    if assert_submit_disabled and settings.submission_enabled:
        failures.append("SUBMISSION_ENABLED must resolve to false")
    if assert_schema_current and not payload["database"]["schema_current"]:
        failures.append("database schema must be at the current Alembic revision")

    typer.echo(json.dumps(payload, sort_keys=True))
    if failures:
        for failure in failures:
            typer.echo(f"FAILED: {failure}", err=True)
        raise typer.Exit(code=1)


database_app = typer.Typer(help="Local SQLite operational-ledger maintenance.")
app.add_typer(database_app, name="database")


@database_app.command("migrate")
def database_migrate(
    database_url: Annotated[str, typer.Option("--database-url")] = DEFAULT_DATABASE_URL,
) -> None:
    """Apply checked-in migrations to an explicitly selected SQLite ledger."""

    migrate_database(database_url)
    typer.echo(json.dumps({"database_url": database_url, "migration": "head"}, sort_keys=True))


@app.command("report")
def report(
    output: Annotated[Path, typer.Option("--output")] = DEFAULT_REPORT_OUTPUT,
    database_url: Annotated[str, typer.Option("--database-url")] = DEFAULT_DATABASE_URL,
    latest: Annotated[bool, typer.Option("--latest")] = False,
) -> None:
    """Generate local redacted JSON, CSV, and static HTML campaign reports."""

    # V1 reports are ledger-wide and therefore latest by definition. Keeping
    # the explicit switch preserves the documented CLI without inventing a UI.
    _ = latest
    url = sa.engine.make_url(database_url)
    if (
        isinstance(url.database, str)
        and url.database not in {"", ":memory:"}
        and not Path(url.database).exists()
    ):
        typer.echo("FAILED: configured database does not exist", err=True)
        raise typer.Exit(code=1)
    engine = create_sqlite_engine(database_url)
    try:
        generated = generate_reports(engine, output, generated_at=datetime.now(UTC))
    finally:
        engine.dispose()
    typer.echo(json.dumps({key: str(path) for key, path in generated.items()}, sort_keys=True))
