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
from nope.persistence.uow import UnitOfWork
from nope.providers.mail import GmailReadonlyVerificationGateway
from nope.providers.model import (
    AzureCompatibleModelGateway,
    AzureResponsesTransport,
    PinnedHttpsJsonClient,
)
from nope.providers.model.azure_responses import ReasoningEffort
from nope.runtime.campaign_batch import (
    CampaignCheckpoint,
    CampaignManifest,
    CampaignOptions,
    build_campaign_release,
    execute_campaign,
)
from nope.runtime.pilot_batch import begin_pilot_release
from nope.security.network_guard import SystemHostResolver, admit_destination

campaign_app = typer.Typer(no_args_is_help=True, help="Run a resumable application queue.")
_CONFIRMATION = "START RESUMABLE SUBMISSION CAMPAIGN"
_REASONING_EFFORTS = frozenset({"none", "low", "medium", "high", "xhigh", "max"})


@campaign_app.command("run")
def campaign_run(
    discovery: Annotated[list[Path], typer.Option("--discovery", exists=True)],
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    resume: Annotated[Path, typer.Option("--resume", exists=True, dir_okay=False)],
    endpoint: Annotated[str, typer.Option("--endpoint")],
    deployment: Annotated[str, typer.Option("--deployment")],
    output: Annotated[Path, typer.Option("--output")],
    target: Annotated[int, typer.Option("--target", min=1, max=7_500)] = 1_000,
    database_url: Annotated[str | None, typer.Option("--database-url")] = None,
    reasoning_effort: Annotated[str, typer.Option("--reasoning-effort")] = "low",
    input_cost_per_million_usd: Annotated[str, typer.Option()] = "5",
    output_cost_per_million_usd: Annotated[str, typer.Option()] = "30",
    execute_paid_calls: Annotated[bool, typer.Option("--execute-paid-calls")] = False,
    enable_submit: Annotated[bool, typer.Option("--enable-submit")] = False,
    attended: Annotated[bool, typer.Option("--attended")] = False,
    confirmation: Annotated[str, typer.Option("--confirmation")] = "",
    resume_campaign: Annotated[bool, typer.Option("--resume-campaign")] = False,
    headed: Annotated[bool, typer.Option("--headed")] = False,
    persistent_profile_root: Annotated[
        Path | None, typer.Option("--persistent-profile-root")
    ] = None,
    reuse_persistent_profile: Annotated[bool, typer.Option("--reuse-persistent-profile")] = False,
    verification_desk: Annotated[bool, typer.Option("--verification-desk")] = False,
    auto_email_verification: Annotated[bool, typer.Option("--auto-email-verification")] = False,
    gmail_token: Annotated[
        Path | None, typer.Option("--gmail-token", exists=True, dir_okay=False)
    ] = None,
    exclude_url: Annotated[list[str] | None, typer.Option("--exclude-url")] = None,
    assessment_concurrency: Annotated[
        int, typer.Option("--assessment-concurrency", min=1, max=20)
    ] = 20,
    continue_after_uncertainty: Annotated[
        bool, typer.Option("--continue-after-uncertainty")
    ] = False,
) -> None:
    """Validate, fill, and submit a checkpointed queue."""

    if not discovery:
        fail("campaign requires at least one --discovery artifact", code=2)
    if not execute_paid_calls or not enable_submit or not attended:
        fail("campaign requires paid-call, submit, and attended acknowledgements", code=2)
    if confirmation != _CONFIRMATION:
        fail(f"campaign confirmation must exactly equal: {_CONFIRMATION}", code=2)
    if output.exists() and not resume_campaign:
        fail("output path already exists; choose a new --output", code=2)
    if resume_campaign and not (output / "checkpoint.json").is_file():
        fail("resume requires an existing output checkpoint", code=2)
    api_key = os.environ.get("AZURE_OPENAI_API_KEY", "")
    if not api_key.strip():
        fail("AZURE_OPENAI_API_KEY is not set", code=2)
    if reasoning_effort not in _REASONING_EFFORTS:
        fail("unsupported reasoning effort", code=2)
    if auto_email_verification and gmail_token is None:
        fail("automatic email verification requires --gmail-token", code=2)

    try:
        input_price = _price(input_cost_per_million_usd)
        output_price = _price(output_cost_per_million_usd)
        discovered = CampaignManifest.from_discovery_files(tuple(discovery))
        excluded_urls = frozenset(exclude_url or ())
        filtered = discovered.excluding_urls(excluded_urls)
        selected_jobs = filtered.jobs[:target]
        if not selected_jobs:
            fail("campaign has no jobs after exclusions", code=2)
        manifest = CampaignManifest(jobs=selected_jobs)
        settings = load_settings(
            config,
            environment={},
            cli_overrides={
                "app_mode": "pilot",
                "model_provider": "azure",
                "web_provider": "fixture",
                "submission_enabled": True,
                "external_network_enabled": True,
            },
        )
        if auto_email_verification and not settings.email_verification.enabled:
            fail("automatic email verification is disabled in configuration", code=2)
        if auto_email_verification and settings.email_verification.provider != "gmail":
            fail("automatic email verification requires provider=gmail", code=2)
        output.mkdir(parents=True, mode=0o700, exist_ok=resume_campaign)
        output.chmod(0o700)
        resolved_database_url = database_url or f"sqlite:///{(output / 'nope.db').resolve()}"
        migrate_database(resolved_database_url)
        engine = create_sqlite_engine(resolved_database_url)
        try:
            resume_from = None
            if resume_campaign:
                resume_from = CampaignCheckpoint.model_validate_json(
                    (output / "checkpoint.json").read_text(encoding="utf-8")
                )
                run_id = resume_from.run_id
                with UnitOfWork(engine) as ledger:
                    release = ledger.get_release(resume_from.release_id)
                if resume_from.phase == "live":
                    settings = settings.model_copy(update={"app_mode": "live"})
            else:
                draft = build_campaign_release(
                    settings=settings,
                    resume_path=resume.resolve(),
                    manifest=manifest,
                )
                release = begin_pilot_release(engine, draft)
                run_id = f"campaign-{uuid.uuid4().hex}"
            capabilities = settings.capabilities(run_id=run_id, release=release, attended=True)
            resolver = SystemHostResolver()
            admission = admit_destination(
                endpoint,
                provenance=DestinationProvenance(kind="operator_seed", source_id=run_id),
                offline=False,
                resolver=resolver,
            )
            gateway = AzureCompatibleModelGateway(
                capabilities=capabilities,
                endpoint=admission,
                deployment=deployment,
                api_version="v1",
                transport=AzureResponsesTransport(
                    api_key=api_key,
                    reasoning_effort=cast(ReasoningEffort, reasoning_effort),
                    input_cost_per_million_usd=input_price,
                    output_cost_per_million_usd=output_price,
                    maximum_output_tokens=4_000,
                    client=PinnedHttpsJsonClient(timeout_seconds=60),
                ),
                resolver=resolver,
                timeout_seconds=70,
            )
            result = asyncio.run(
                execute_campaign(
                    engine=engine,
                    settings=settings,
                    manifest=manifest,
                    options=CampaignOptions(
                        deployment=deployment,
                        resume_path=resume.resolve(),
                        output_path=output.resolve(),
                        database_url=resolved_database_url,
                        reasoning_effort=reasoning_effort,
                        input_cost_per_million_usd=input_price,
                        output_cost_per_million_usd=output_price,
                        budget_hard_stop_usd=settings.paid_ai.hard_stop_usd,
                        headed=headed,
                        persistent_profile_root=(
                            persistent_profile_root.resolve()
                            if persistent_profile_root is not None
                            else None
                        ),
                        reuse_persistent_profile=reuse_persistent_profile,
                        verification_desk=(
                            verification_desk
                            or (
                                auto_email_verification
                                and settings.email_verification.manual_fallback
                            )
                        ),
                        email_poll_interval_seconds=(
                            settings.email_verification.poll_interval_seconds
                        ),
                        email_timeout_seconds=settings.email_verification.timeout_seconds,
                        assessment_concurrency=assessment_concurrency,
                        continue_after_uncertainty=continue_after_uncertainty,
                    ),
                    model_gateway=gateway,
                    run_id=run_id,
                    release=release,
                    resume_from=resume_from,
                    mail_gateway=(
                        GmailReadonlyVerificationGateway(
                            token_path=gmail_token.resolve(),
                            allowed_senders=frozenset(settings.email_verification.allowed_senders),
                        )
                        if auto_email_verification and gmail_token is not None
                        else None
                    ),
                )
            )
        finally:
            engine.dispose()
    except (ConfigurationLoadError, OSError, ValueError) as error:
        fail(f"campaign was rejected: {error}")
    emit_json(result.model_dump(mode="json"))


def _price(value: str) -> Decimal:
    try:
        parsed = Decimal(value)
    except InvalidOperation as error:
        raise ValueError("model price must be a decimal") from error
    if not parsed.is_finite() or parsed <= 0:
        raise ValueError("model price must be finite and positive")
    return parsed
