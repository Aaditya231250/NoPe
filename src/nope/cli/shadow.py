from __future__ import annotations

import asyncio
import os
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated, cast

import typer

from nope.cli._output import emit_json, fail
from nope.config.loader import ConfigurationLoadError, load_settings
from nope.contracts.gateway import DestinationProvenance
from nope.persistence.engine import create_sqlite_engine, migrate_database
from nope.providers.model import (
    AzureCompatibleModelGateway,
    AzureResponsesTransport,
    PinnedHttpsJsonClient,
)
from nope.providers.model.azure_responses import ReasoningEffort
from nope.runtime.shadow_batch import (
    ShadowBatchManifest,
    ShadowBatchOptions,
    build_shadow_release,
    execute_shadow_batch,
)
from nope.security.network_guard import SystemHostResolver, admit_destination

shadow_app = typer.Typer(no_args_is_help=True, help="Run bounded, submit-disabled shadow checks.")
_REASONING_EFFORTS = frozenset({"none", "low", "medium", "high", "xhigh", "max"})


@shadow_app.command("batch")
def shadow_batch(
    manifest_path: Annotated[Path, typer.Option("--manifest", exists=True, dir_okay=False)],
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    resume: Annotated[Path, typer.Option("--resume", exists=True, dir_okay=False)],
    endpoint: Annotated[str, typer.Option("--endpoint", help="Exact Azure /responses URL.")],
    deployment: Annotated[str, typer.Option("--deployment")],
    output: Annotated[Path, typer.Option("--output")],
    database_url: Annotated[str | None, typer.Option("--database-url")] = None,
    concurrency: Annotated[int, typer.Option("--concurrency", min=1, max=4)] = 4,
    assessment_concurrency: Annotated[
        int, typer.Option("--assessment-concurrency", min=1, max=20)
    ] = 20,
    reasoning_effort: Annotated[str, typer.Option("--reasoning-effort")] = "low",
    input_cost_per_million_usd: Annotated[str, typer.Option("--input-cost-per-million-usd")] = "5",
    output_cost_per_million_usd: Annotated[
        str, typer.Option("--output-cost-per-million-usd")
    ] = "30",
    execute_paid_calls: Annotated[
        bool,
        typer.Option(
            "--execute-paid-calls",
            help="Acknowledge paid Azure calls and public ATS navigation.",
        ),
    ] = False,
    headed: Annotated[bool, typer.Option("--headed")] = False,
    persistent_profile_root: Annotated[
        Path | None, typer.Option("--persistent-profile-root")
    ] = None,
) -> None:
    """Assess and fill up to twenty ATS forms, stopping before every submission."""

    if not execute_paid_calls:
        fail("shadow batch requires the explicit --execute-paid-calls acknowledgement", code=2)
    if output.exists():
        fail("output path already exists; choose a new --output", code=2)
    api_key = os.environ.get("AZURE_OPENAI_API_KEY", "")
    if not api_key.strip():
        fail("AZURE_OPENAI_API_KEY is not set", code=2)
    if reasoning_effort not in _REASONING_EFFORTS:
        fail("unsupported reasoning effort", code=2)
    try:
        input_price = _price(input_cost_per_million_usd)
        output_price = _price(output_cost_per_million_usd)
        manifest = ShadowBatchManifest.load(manifest_path)
        settings = load_settings(
            config,
            environment={},
            cli_overrides={
                "app_mode": "shadow",
                "model_provider": "azure",
                "web_provider": "fixture",
                "submission_enabled": False,
                "external_network_enabled": True,
            },
        )
        safety = settings.safety()
        if not (
            safety.app_mode == "shadow"
            and safety.model_provider == "azure"
            and safety.web_provider == "fixture"
            and safety.external_network_enabled
            and not safety.submission_enabled
        ):
            fail("shadow batch safety settings did not resolve fail-closed", code=2)
        run_id = f"shadow-batch-{uuid.uuid4().hex}"
        release = build_shadow_release(settings=settings, resume_path=resume, manifest=manifest)
        capabilities = settings.capabilities(run_id=run_id, release=release, attended=True)
        resolver = SystemHostResolver()
        admission = admit_destination(
            endpoint,
            provenance=DestinationProvenance(kind="operator_seed", source_id=run_id),
            offline=False,
            resolver=resolver,
        )
        transport = AzureResponsesTransport(
            api_key=api_key,
            reasoning_effort=cast(ReasoningEffort, reasoning_effort),
            input_cost_per_million_usd=input_price,
            output_cost_per_million_usd=output_price,
            maximum_output_tokens=4_000,
            client=PinnedHttpsJsonClient(timeout_seconds=60),
        )
        gateway = AzureCompatibleModelGateway(
            capabilities=capabilities,
            endpoint=admission,
            deployment=deployment,
            api_version="v1",
            transport=transport,
            resolver=resolver,
            timeout_seconds=70,
        )
        output.mkdir(parents=True, mode=0o700)
        output.chmod(0o700)
        resolved_database_url = database_url or f"sqlite:///{(output / 'nope.db').resolve()}"
        migrate_database(resolved_database_url)
        engine = create_sqlite_engine(resolved_database_url)
        try:
            result = asyncio.run(
                execute_shadow_batch(
                    engine=engine,
                    settings=settings,
                    manifest=manifest,
                    options=ShadowBatchOptions(
                        endpoint=endpoint,
                        deployment=deployment,
                        resume_path=resume.resolve(),
                        output_path=output.resolve(),
                        database_url=resolved_database_url,
                        concurrency=concurrency,
                        reasoning_effort=reasoning_effort,
                        input_cost_per_million_usd=input_price,
                        output_cost_per_million_usd=output_price,
                        headed=headed,
                        persistent_profile_root=(
                            persistent_profile_root.resolve()
                            if persistent_profile_root is not None
                            else None
                        ),
                        assessment_concurrency=assessment_concurrency,
                    ),
                    model_gateway=gateway,
                    run_id=run_id,
                    release=release,
                )
            )
        finally:
            engine.dispose()
    except (ConfigurationLoadError, OSError, ValueError) as error:
        fail(f"shadow batch was rejected: {error}")
    emit_json(result.model_dump(mode="json"))


def _price(value: str) -> Decimal:
    try:
        parsed = Decimal(value)
    except InvalidOperation as error:
        raise ValueError("model price must be a decimal") from error
    if not parsed.is_finite() or parsed <= 0:
        raise ValueError("model price must be finite and positive")
    return parsed
