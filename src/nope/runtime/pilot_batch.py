from __future__ import annotations

import hashlib
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal

import sqlalchemy as sa
import yaml
from pydantic import Field, model_validator
from sqlalchemy import Engine

from nope.ats import FrozenFillPlan
from nope.browser import (
    BrowserManager,
    FrozenSubmissionPermit,
    PlaywrightSubmissionGateway,
    SubmissionGuardian,
)
from nope.config.settings import NoPeSettings
from nope.contracts.base import ContractModel
from nope.contracts.enums import (
    ApplicationState,
    ATSKind,
    ReleaseState,
    SubmissionOutcome,
)
from nope.contracts.releases import ReleaseHashes, RunRelease
from nope.contracts.runtime import RuntimeCapabilities, SubmissionCommand, SubmissionResult
from nope.persistence.models import SubmissionIntent, SubmissionReceiptRecord
from nope.persistence.schema_v1 import submission_attempts
from nope.persistence.uow import UnitOfWork
from nope.ports.mail import MailGateway
from nope.providers.model import AzureCompatibleModelGateway
from nope.runtime.hashing import sha256_contract
from nope.runtime.release_state import require_release_transition
from nope.runtime.shadow_batch import (
    ShadowBatchManifest,
    ShadowBatchOptions,
    ShadowJobResult,
    ShadowJobSeed,
    _advance,
    _read_resume,
    _read_verified_context,
    _write_private_json,
)

PilotScenario = Literal[
    "standard_form",
    "custom_free_text",
    "sponsorship_location_demographic",
]


class PilotJobSeed(ShadowJobSeed):
    scenario: PilotScenario


class PilotBatchManifest(ContractModel):
    version: Literal[1] = 1
    jobs: tuple[PilotJobSeed, ...] = Field(min_length=3, max_length=3)

    @model_validator(mode="after")
    def exact_scenarios_and_unique_jobs(self) -> PilotBatchManifest:
        required = {
            "standard_form",
            "custom_free_text",
            "sponsorship_location_demographic",
        }
        if {job.scenario for job in self.jobs} != required:
            raise ValueError("pilot requires exactly one job for each mandatory scenario")
        if len({job.seed_id for job in self.jobs}) != 3 or len({job.url for job in self.jobs}) != 3:
            raise ValueError("pilot jobs and URLs must be unique")
        return self

    @classmethod
    def load(cls, path: Path) -> PilotBatchManifest:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
            return cls.model_validate(payload)
        jobs: list[PilotJobSeed] = []
        for raw_job in payload["jobs"]:
            if not isinstance(raw_job, dict) or not isinstance(raw_job.get("ats_kind"), str):
                return cls.model_validate(payload)
            jobs.append(
                PilotJobSeed.model_validate({**raw_job, "ats_kind": ATSKind(raw_job["ats_kind"])})
            )
        return cls(version=payload.get("version", 1), jobs=tuple(jobs))

    def shadow_manifest(self) -> ShadowBatchManifest:
        return ShadowBatchManifest(
            jobs=tuple(
                ShadowJobSeed.model_validate(job.model_dump(exclude={"scenario"}))
                for job in self.jobs
            )
        )


class PilotBatchResult(ContractModel):
    run_id: str
    release_id: str
    database_url: str
    output_path: str
    deployment: str
    job_count: Literal[3] = 3
    model_call_count: int
    model_input_tokens: int
    model_output_tokens: int
    estimated_cost_usd: Decimal
    submit_attempt_count: int
    confirmed_count: int
    uncertain_count: int
    campaign_stopped: bool
    jobs: tuple[ShadowJobResult, ...]


@dataclass(frozen=True, slots=True)
class PilotBatchOptions:
    endpoint: str
    deployment: str
    resume_path: Path
    output_path: Path
    database_url: str
    reasoning_effort: str
    input_cost_per_million_usd: Decimal
    output_cost_per_million_usd: Decimal
    headed: bool = False
    verification_desk: bool = False
    email_poll_interval_seconds: int = 3
    email_timeout_seconds: int = 90

    def shadow_options(self) -> ShadowBatchOptions:
        return ShadowBatchOptions(
            endpoint=self.endpoint,
            deployment=self.deployment,
            resume_path=self.resume_path,
            output_path=self.output_path,
            database_url=self.database_url,
            concurrency=1,
            reasoning_effort=self.reasoning_effort,
            input_cost_per_million_usd=self.input_cost_per_million_usd,
            output_cost_per_million_usd=self.output_cost_per_million_usd,
        )


class _SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


def build_pilot_release(
    *, settings: NoPeSettings, resume_path: Path, manifest: PilotBatchManifest
) -> RunRelease:
    resume_sha256, resume_text = _read_resume(resume_path)
    verified_context = _read_verified_context(settings)
    hashes = ReleaseHashes(
        config_sha256=settings.sha256(),
        dossier_sha256=hashlib.sha256(f"{resume_text}\n{verified_context}".encode()).hexdigest(),
        resume_sha256=resume_sha256,
        prompts_sha256=sha256_contract({"prompt": "pilot_fit_v1.1"}),
        code_contract_sha256=sha256_contract({"runtime": "pilot_batch_v1.1"}),
    )
    release_id = f"pilot-release-{uuid.uuid4().hex}"
    return RunRelease(
        release_id=release_id,
        version=int(time.time_ns()),
        state=ReleaseState.DRAFT,
        hashes=hashes,
        release_sha256=sha256_contract(
            {"release_id": release_id, "hashes": hashes, "manifest": manifest}
        ),
    )


def begin_pilot_release(engine: Engine, draft: RunRelease) -> RunRelease:
    now = datetime.now(UTC)
    require_release_transition(ReleaseState.DRAFT, ReleaseState.POLICY_FROZEN)
    require_release_transition(ReleaseState.POLICY_FROZEN, ReleaseState.PILOT_IN_PROGRESS)
    with UnitOfWork(engine) as ledger:
        ledger.insert_release(draft)
        ledger.transition_release(
            draft.release_id,
            from_state=ReleaseState.DRAFT,
            to_state=ReleaseState.POLICY_FROZEN,
            occurred_at=now,
        )
        ledger.transition_release(
            draft.release_id,
            from_state=ReleaseState.POLICY_FROZEN,
            to_state=ReleaseState.PILOT_IN_PROGRESS,
            occurred_at=now,
        )
        return ledger.get_release(draft.release_id)


async def execute_pilot_batch(
    *,
    engine: Engine,
    settings: NoPeSettings,
    manifest: PilotBatchManifest,
    options: PilotBatchOptions,
    model_gateway: AzureCompatibleModelGateway,
    run_id: str,
    release: RunRelease,
    mail_gateway: MailGateway | None = None,
) -> PilotBatchResult:
    # The pilot must exercise the same checkpointed browser, email-verification,
    # receipt, and release-promotion path as the subsequent campaign. Keep the
    # scenario-validated pilot manifest and release, but delegate execution to
    # that production engine rather than maintaining a divergent submit loop.
    from nope.runtime.campaign_batch import (
        CampaignManifest,
        CampaignOptions,
        execute_campaign,
    )

    campaign_result = await execute_campaign(
        engine=engine,
        settings=settings,
        manifest=CampaignManifest(jobs=manifest.shadow_manifest().jobs),
        options=CampaignOptions(
            deployment=options.deployment,
            resume_path=options.resume_path,
            output_path=options.output_path,
            database_url=options.database_url,
            reasoning_effort=options.reasoning_effort,
            input_cost_per_million_usd=options.input_cost_per_million_usd,
            output_cost_per_million_usd=options.output_cost_per_million_usd,
            budget_hard_stop_usd=settings.paid_ai.hard_stop_usd,
            headed=options.headed,
            verification_desk=options.verification_desk,
            email_poll_interval_seconds=options.email_poll_interval_seconds,
            email_timeout_seconds=options.email_timeout_seconds,
        ),
        model_gateway=model_gateway,
        run_id=run_id,
        release=release,
        mail_gateway=mail_gateway,
    )

    with engine.connect() as connection:
        submit_attempt_count = int(
            connection.execute(
                sa.select(sa.func.count()).select_from(submission_attempts)
            ).scalar_one()
        )
    pilot_result = PilotBatchResult(
        run_id=run_id,
        release_id=release.release_id,
        database_url=options.database_url,
        output_path=str(options.output_path),
        deployment=options.deployment,
        model_call_count=campaign_result.model_call_count,
        model_input_tokens=campaign_result.model_input_tokens,
        model_output_tokens=campaign_result.model_output_tokens,
        estimated_cost_usd=campaign_result.estimated_cost_usd,
        submit_attempt_count=submit_attempt_count,
        confirmed_count=campaign_result.confirmed_count,
        uncertain_count=campaign_result.uncertain_count,
        campaign_stopped=campaign_result.stopped,
        jobs=campaign_result.jobs,
    )
    _write_private_json(options.output_path / "summary.json", pilot_result.model_dump(mode="json"))
    return pilot_result


async def _submit_current_form(
    *,
    engine: Engine,
    manager: BrowserManager,
    browser_run_id: str,
    plan: FrozenFillPlan,
    capabilities: RuntimeCapabilities,
    run_id: str,
    output_path: Path,
) -> tuple[str, str | None]:
    application_id = plan.package.application_id
    now = datetime.now(UTC)
    with UnitOfWork(engine, run_id=run_id) as ledger:
        application = ledger.get_application(application_id)
    # CAPTCHA widgets can transition from passive to interactive after the
    # final field write. Detect that state before persisting SUBMITTING or
    # marking the irreversible side-effect boundary; a CAPTCHA skip is then
    # provably pre-click and does not poison the campaign with uncertainty.
    await manager.validate_submission_preflight(browser_run_id, application_id)
    _advance(engine, run_id, application_id, (ApplicationState.POLICY_VALIDATED,))
    attempt_id = f"attempt-{application.idempotency_key[:24]}"
    intent = SubmissionIntent(
        attempt_id=attempt_id,
        application_id=application_id,
        idempotency_key=application.idempotency_key,
        release_sha256=plan.package.release_sha256,
        resume_sha256=plan.package.resume_sha256,
        form_signature=plan.package.inspected_form_signature,
        started_at=now,
    )
    with UnitOfWork(engine, run_id=run_id) as ledger:
        current = ledger.get_application(application_id)
        ledger.record_submission_intent(
            intent,
            expected_version=current.version,
            run_id=run_id,
        )
    with UnitOfWork(engine) as ledger:
        ledger.mark_submission_side_effect_started(attempt_id)

    permit = FrozenSubmissionPermit(
        application_id=application_id,
        idempotency_key=application.idempotency_key,
        release_sha256=plan.package.release_sha256,
        resume_sha256=plan.package.resume_sha256,
        form_signature=plan.package.inspected_form_signature,
        ats_kind=plan.form_map.ats_kind,
        policy_validated=True,
        all_required_fields_valid=True,
    )
    command = SubmissionCommand(
        application_id=application_id,
        attempt_id=attempt_id,
        idempotency_key=application.idempotency_key,
        release_sha256=plan.package.release_sha256,
        resume_sha256=plan.package.resume_sha256,
        expected_form_signature=plan.package.inspected_form_signature,
        capabilities=capabilities,
    )
    try:
        gateway = PlaywrightSubmissionGateway(
            permit=permit,
            transport=manager.submission_transport(browser_run_id),
            clock=_SystemClock(),
        )
        result = await SubmissionGuardian(
            permit=permit,
            gateway=gateway,
            fake_submission=False,
        ).submit(command)
        if result.outcome is SubmissionOutcome.FAILED_BEFORE_SIDE_EFFECT:
            result = result.model_copy(
                update={
                    "outcome": SubmissionOutcome.UNCERTAIN,
                    "side_effect_may_have_occurred": True,
                    "diagnostic": (
                        "durable side-effect boundary was entered before transport failure: "
                        f"{result.diagnostic or 'unknown transport failure'}"
                    ),
                }
            )
    except Exception as error:
        # The durable boundary is already committed. Never claim a safe retry.
        result = SubmissionResult(
            application_id=application_id,
            attempt_id=attempt_id,
            outcome=SubmissionOutcome.UNCERTAIN,
            side_effect_may_have_occurred=True,
            provider_submission_id=None,
            response_fingerprint=None,
            completed_at=datetime.now(UTC),
            diagnostic=f"{type(error).__name__}: {error}"[:4000],
        )

    if result.outcome is SubmissionOutcome.EMAIL_VERIFICATION_REQUIRED:
        with UnitOfWork(engine, run_id=run_id) as ledger:
            ledger.record_submission_checkpoint(result, run_id=run_id)
        _advance(
            engine,
            run_id,
            application_id,
            (
                ApplicationState.VERIFICATION_REQUESTED,
                ApplicationState.EMAIL_VERIFICATION_REQUIRED,
                ApplicationState.EMAIL_CODE_WAITING,
            ),
        )
        return "email_verification_required", "EMAIL_VERIFICATION_REQUIRED"

    receipt = None
    if result.outcome is SubmissionOutcome.CONFIRMED:
        receipt_path = output_path / f"receipt-{application_id}.json"
        _write_private_json(receipt_path, result.model_dump(mode="json"))
        receipt = SubmissionReceiptRecord(
            receipt_id=f"receipt-{uuid.uuid4().hex}",
            application_id=application_id,
            attempt_id=attempt_id,
            confirmation_kind="ats_page_response",
            provider_submission_id=result.provider_submission_id,
            response_fingerprint=result.response_fingerprint,
            evidence_ids=result.confirmation_evidence_ids,
            artifact_path=str(receipt_path),
            confirmed_at=result.completed_at,
        )
    with UnitOfWork(engine, run_id=run_id) as ledger:
        ledger.record_submission_result(result, run_id=run_id, receipt=receipt)
    if result.outcome is SubmissionOutcome.CONFIRMED:
        return "submitted_confirmed", None
    if result.outcome is SubmissionOutcome.UNCERTAIN:
        return "submission_uncertain", "SUBMISSION_UNCERTAIN"
    return "submission_failed", f"SUBMISSION_{result.outcome.value.upper()}"


async def resume_email_verification(
    *,
    engine: Engine,
    manager: BrowserManager,
    browser_run_id: str,
    plan: FrozenFillPlan,
    capabilities: RuntimeCapabilities,
    run_id: str,
    output_path: Path,
) -> tuple[str, str | None]:
    """Continue one parked submission after the user enters the emailed code."""

    application_id = plan.package.application_id
    if not await manager.email_verification_ready(browser_run_id, application_id):
        return "email_verification_required", "EMAIL_VERIFICATION_NOT_READY"
    with UnitOfWork(engine, run_id=run_id) as ledger:
        application = ledger.get_application(application_id)
    _advance(
        engine,
        run_id,
        application_id,
        (
            ApplicationState.EMAIL_VERIFICATION_READY,
            ApplicationState.FINAL_SUBMITTING,
            ApplicationState.SUBMITTING,
        ),
    )
    attempt_id = f"attempt-{application.idempotency_key[:24]}"
    permit = FrozenSubmissionPermit(
        application_id=application_id,
        idempotency_key=application.idempotency_key,
        release_sha256=plan.package.release_sha256,
        resume_sha256=plan.package.resume_sha256,
        form_signature=plan.package.inspected_form_signature,
        ats_kind=plan.form_map.ats_kind,
        policy_validated=True,
        all_required_fields_valid=True,
    )
    command = SubmissionCommand(
        application_id=application_id,
        attempt_id=attempt_id,
        idempotency_key=application.idempotency_key,
        release_sha256=plan.package.release_sha256,
        resume_sha256=plan.package.resume_sha256,
        expected_form_signature=plan.package.inspected_form_signature,
        capabilities=capabilities,
    )
    try:
        gateway = PlaywrightSubmissionGateway(
            permit=permit,
            transport=manager.submission_transport(browser_run_id),
            clock=_SystemClock(),
        )
        result = await SubmissionGuardian(
            permit=permit,
            gateway=gateway,
            fake_submission=False,
        ).submit(command)
        if result.outcome is SubmissionOutcome.FAILED_BEFORE_SIDE_EFFECT:
            result = result.model_copy(
                update={
                    "outcome": SubmissionOutcome.UNCERTAIN,
                    "side_effect_may_have_occurred": True,
                    "diagnostic": (
                        "durable verification side-effect boundary was entered before "
                        f"final transport failure: {result.diagnostic or 'unknown failure'}"
                    ),
                }
            )
    except Exception as error:
        result = SubmissionResult(
            application_id=application_id,
            attempt_id=attempt_id,
            outcome=SubmissionOutcome.UNCERTAIN,
            side_effect_may_have_occurred=True,
            provider_submission_id=None,
            response_fingerprint=None,
            completed_at=datetime.now(UTC),
            diagnostic=f"{type(error).__name__}: {error}"[:4000],
        )
    if result.outcome is SubmissionOutcome.EMAIL_VERIFICATION_REQUIRED:
        with UnitOfWork(engine, run_id=run_id) as ledger:
            ledger.record_submission_checkpoint(result, run_id=run_id)
        _advance(
            engine,
            run_id,
            application_id,
            (
                ApplicationState.VERIFICATION_REQUESTED,
                ApplicationState.EMAIL_VERIFICATION_REQUIRED,
                ApplicationState.EMAIL_CODE_WAITING,
            ),
        )
        return "email_verification_required", "EMAIL_VERIFICATION_REQUIRED"

    receipt = None
    if result.outcome is SubmissionOutcome.CONFIRMED:
        receipt_path = output_path / f"receipt-{application_id}.json"
        _write_private_json(receipt_path, result.model_dump(mode="json"))
        receipt = SubmissionReceiptRecord(
            receipt_id=f"receipt-{uuid.uuid4().hex}",
            application_id=application_id,
            attempt_id=attempt_id,
            confirmation_kind="ats_page_response_after_email_verification",
            provider_submission_id=result.provider_submission_id,
            response_fingerprint=result.response_fingerprint,
            evidence_ids=result.confirmation_evidence_ids,
            artifact_path=str(receipt_path),
            confirmed_at=result.completed_at,
        )
    with UnitOfWork(engine, run_id=run_id) as ledger:
        ledger.record_submission_result(result, run_id=run_id, receipt=receipt)
    if result.outcome is SubmissionOutcome.CONFIRMED:
        return "submitted_confirmed", None
    if result.outcome is SubmissionOutcome.UNCERTAIN:
        return "submission_uncertain", "SUBMISSION_UNCERTAIN"
    return "submission_failed", f"SUBMISSION_{result.outcome.value.upper()}"


def mark_email_code_received(*, engine: Engine, run_id: str, application_id: str) -> None:
    _advance(
        engine,
        run_id,
        application_id,
        (ApplicationState.EMAIL_CODE_RECEIVED,),
    )


def mark_email_code_entered(*, engine: Engine, run_id: str, application_id: str) -> None:
    _advance(
        engine,
        run_id,
        application_id,
        (ApplicationState.EMAIL_CODE_ENTERED,),
    )
